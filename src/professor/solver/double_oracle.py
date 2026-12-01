"""Double-oracle interdiction solver (BUILD_PLAN §6.2), for graphs too large for the exact MIP.

The defender and attacker take turns, each best-responding to the other:

* **Defender oracle**: a MIP over a *restricted* set of attacker routes ``R_p`` per persona::

      max  Σ_p π_p η_p
      s.t. η_p ≤ Σ_{a ∈ r} (c_a^p + M_p x_a + uplift_a w_noise^p z_a)   for every r ∈ R_p
           η_p ≤ M_p,   Σ r_a x_a + Σ q_a z_a ≤ B,   x_a + z_a ≤ 1

  Fix variables exist only for edges on some known route, so the master stays small however large
  the graph is. Because the attacker is restricted to ``R_p``, the master value is an *upper bound*
  on the true optimum.

* **Attacker oracle**: each persona's shortest path against the master's fixes
  (:class:`AttackerOracle`). Its value is the true objective of those fixes, so the best one seen
  is a *lower bound*. Any route cheaper than ``η_p`` is added to ``R_p``.

The loop stops when the bounds meet (then the plan is optimal) or the time or iteration limit is
hit (then the incumbent is returned with its gap). The master model persists between iterations
(route sets only grow) and is warm-started with the incumbent's value as an objective floor.
(OR-Tools 9.15's SCIP rejects solution hints on re-solves with ``INVALIDCALL``, so hints are not
used.) The reported objective comes from a
feasible plan, so it never beats the exact MIP.
"""

import logging
import time
from typing import Any

from ortools.linear_solver import pywraplp

from professor.errors import SolverError
from professor.solver.problem import Action, AttackerOracle, Plan, Problem, evaluate, objective_of

log = logging.getLogger(__name__)

SOLVER_NAME = "double-oracle"
_TOL = 1e-6


class _Master:
    """The restricted defender MIP, grown in place."""

    def __init__(self, problem: Problem, backend: str) -> None:
        solver = pywraplp.Solver.CreateSolver(backend)
        if solver is None:
            raise SolverError(f"OR-Tools backend {backend!r} is not available")
        solver.SetNumThreads(1)
        self.problem = problem
        self.solver: Any = solver
        self.x: dict[str, Any] = {}
        self.z: dict[str, Any] = {}
        self.budget: Any = solver.Constraint(0.0, problem.budget, "budget")
        self.eta: dict[str, Any] = {}
        self.routes: dict[str, set[tuple[str, ...]]] = {}
        objective = solver.Objective()
        for p in problem.personas.personas:
            self.eta[p.key] = solver.NumVar(0.0, problem.big_m[p.key], f"eta_{p.key}")
            objective.SetCoefficient(self.eta[p.key], p.prior)
            self.routes[p.key] = set()
        objective.SetMaximization()
        self.objective: Any = objective
        self.floor: Any = solver.Constraint(-solver.infinity(), solver.infinity(), "floor")
        for p in problem.personas.personas:
            self.floor.SetCoefficient(self.eta[p.key], p.prior)

    def _vars_for(self, edge_id: str) -> None:
        opt = self.problem.options.get(edge_id)
        if opt is None or edge_id in self.x or edge_id in self.z:
            return
        k = len(self.x) + len(self.z)
        if opt.can_remove and opt.removal_cost is not None:
            self.x[edge_id] = self.solver.BoolVar(f"x{k}")
            self.budget.SetCoefficient(self.x[edge_id], opt.removal_cost)
        if opt.can_detect and opt.detection_cost is not None:
            self.z[edge_id] = self.solver.BoolVar(f"z{k}")
            self.budget.SetCoefficient(self.z[edge_id], opt.detection_cost)
        if edge_id in self.x and edge_id in self.z:
            one = self.solver.Constraint(0.0, 1.0, f"one{k}")
            one.SetCoefficient(self.x[edge_id], 1.0)
            one.SetCoefficient(self.z[edge_id], 1.0)

    def add_route(self, persona: str, route: tuple[str, ...]) -> bool:
        """Add ``η_p ≤ cost(route)``; returns False if the route was already known."""
        if route in self.routes[persona]:
            return False
        self.routes[persona].add(route)
        p = self.problem
        base = sum(p.base_cost(persona, e) for e in route)
        c = self.solver.Constraint(
            -self.solver.infinity(), base, f"r_{persona}_{len(self.routes[persona])}"
        )
        c.SetCoefficient(self.eta[persona], 1.0)
        m = p.big_m[persona]
        for e in route:
            self._vars_for(e)
            if e in self.x:
                c.SetCoefficient(self.x[e], c.GetCoefficient(self.x[e]) - m)
            if e in self.z:
                c.SetCoefficient(
                    self.z[e], c.GetCoefficient(self.z[e]) - p.detect_uplift(persona, e)
                )
        return True

    def raise_floor(self, lower: float) -> None:
        """Warm start: require ``Σ π η ≥ lower`` (the incumbent's true value).

        Valid because the master overestimates any fixed plan (it sees a subset of routes), so
        the master optimum is at least the incumbent's value. Prunes the branch-and-bound tree.
        """
        self.floor.SetLb(lower - _TOL * max(1.0, abs(lower)))

    def minimize_spend(self, floor: float) -> None:
        """Switch to the polish objective: keep ``Σ π η ≥ floor`` and minimize spend."""
        self.floor.SetLb(floor)
        self.objective.Clear()
        for e, v in self.x.items():
            self.objective.SetCoefficient(v, self.problem.options[e].removal_cost or 0.0)
        for e, v in self.z.items():
            self.objective.SetCoefficient(v, self.problem.options[e].detection_cost or 0.0)
        self.objective.SetMinimization()

    def solve(self, time_limit_s: float) -> tuple[list[tuple[str, Action]], float, bool] | None:
        """Solve; returns ``(decisions, upper bound, proven optimal)`` or None on failure."""
        self.solver.SetTimeLimit(max(1, int(time_limit_s * 1000)))
        status = self.solver.Solve()
        if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
            return None
        optimal = status == pywraplp.Solver.OPTIMAL
        bound = float(self.objective.Value() if optimal else self.objective.BestBound())
        # (In polish mode the "bound" is a spend figure and is ignored by the caller.)
        decisions: list[tuple[str, Action]] = [
            (e, "remove") for e, v in self.x.items() if v.solution_value() > 0.5
        ]
        decisions += [(e, "detect") for e, v in self.z.items() if v.solution_value() > 0.5]
        return sorted(decisions), bound, optimal


Responses = dict[str, tuple[float, tuple[str, ...]] | None]


def _value(problem: Problem, responses: Responses) -> float:
    return objective_of(problem, {k: None if r is None else r[0] for k, r in responses.items()})


def _split(decisions: list[tuple[str, Action]]) -> tuple[list[str], list[str]]:
    return [e for e, a in decisions if a == "remove"], [e for e, a in decisions if a == "detect"]


def _add_routes(master: _Master, responses: Responses) -> bool:
    added = False
    for key, r in responses.items():
        if r is not None:
            added |= master.add_route(key, r[1])
    return added


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= _TOL * max(1.0, abs(a), abs(b))


def _polish(
    problem: Problem,
    master: _Master,
    oracle: AttackerOracle,
    best: list[tuple[str, Action]],
    lower: float,
    deadline: float,
) -> list[tuple[str, Action]]:
    """Cheapest plan whose *true* value still reaches ``lower`` (route sets grow as needed)."""
    floor = lower - _TOL * max(1.0, abs(lower))
    master.minimize_spend(floor)
    while time.perf_counter() < deadline:
        result = master.solve(deadline - time.perf_counter())
        if result is None:
            break
        decisions, _, _ = result
        responses = oracle.best_responses(*_split(decisions))
        if _value(problem, responses) >= floor:
            return decisions
        if not _add_routes(master, responses):
            break
    return best


def solve_double_oracle(
    problem: Problem,
    *,
    time_limit_s: float = 60.0,
    max_iterations: int = 10_000,
    backend: str = "SCIP",
    route_pool: dict[str, set[tuple[str, ...]]] | None = None,
) -> Plan:
    """Solve ``problem`` by double oracle. ``optimal`` is True when the bounds met.

    ``route_pool`` (persona -> routes, as planning edge ids) seeds the master and receives every
    route found, so related problems on the same planning graph (robust-mode samples) can warm
    start each other.

    Each iteration solves one small MIP and ``P`` Dijkstra runs; the number of iterations is at
    most the number of distinct simple routes but is small in practice. When optimality is
    proven, a final pass returns the cheapest plan with the optimal value, as the exact solver
    does.
    """
    t0 = time.perf_counter()
    deadline = t0 + time_limit_s
    oracle = AttackerOracle(problem)
    if not problem.starts:
        return evaluate(problem, [], solver=SOLVER_NAME, optimal=True, oracle=oracle)

    master = _Master(problem, backend)
    best: list[tuple[str, Action]] = []
    responses = oracle.best_responses([], [])
    lower = _value(problem, responses)
    if not _add_routes(master, responses):
        return evaluate(problem, [], solver=SOLVER_NAME, optimal=True, bound=lower, oracle=oracle)
    if route_pool:
        for key in problem.personas.keys:
            for route in sorted(route_pool.get(key, ())):
                master.add_route(key, route)

    upper = float("inf")
    iterations = 0
    proven = False
    while iterations < max_iterations and time.perf_counter() < deadline:
        iterations += 1
        master.raise_floor(lower)
        result = master.solve(deadline - time.perf_counter())
        if result is None:
            log.warning("double-oracle master failed at iteration %d", iterations)
            break
        decisions, bound, master_optimal = result
        upper = min(upper, bound)
        responses = oracle.best_responses(*_split(decisions))
        value = _value(problem, responses)
        if value > lower and not _close(value, lower):
            lower, best = value, decisions
        if master_optimal and (upper <= lower or _close(upper, lower)):
            proven = True
            break
        if not _add_routes(master, responses):
            # Every best response is already known, so the master value is exact for its fixes.
            proven = master_optimal
            break

    if proven:
        best = _polish(problem, master, oracle, best, lower, deadline)
    if route_pool is not None:
        for key, routes in master.routes.items():
            route_pool.setdefault(key, set()).update(routes)
    return evaluate(
        problem,
        best,
        solver=SOLVER_NAME,
        optimal=proven,
        bound=None if upper == float("inf") else max(upper, lower),
        runtime_s=time.perf_counter() - t0,
        iterations=iterations,
        oracle=oracle,
    )
