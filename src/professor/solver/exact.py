"""Exact interdiction MIP (BUILD_PLAN §6.2): the inner shortest path is dualized into node
potentials, giving one mixed-integer program solved with OR-Tools (SCIP).

For each persona ``p`` and node ``v`` a potential ``φ_v^p ∈ [0, M_p]`` is a lower bound on the
attacker's distance from the start set; ``φ_s^p = 0`` at every start. For each planning edge
``a = (u, v)``::

    φ_v^p - φ_u^p - M_p · x_a - uplift_a · w_noise^p · z_a ≤ c_a^p

and the program maximizes ``Σ_p π_p · φ_T0^p`` subject to ``Σ r_a x_a + Σ q_a z_a ≤ B`` and
``x_a + z_a ≤ 1``. The upper bound ``M_p`` on ``φ`` caps a contained persona at exactly ``M_p``.

A second pass fixes the objective at its optimum and minimizes spend, so among equally good plans
the cheapest one is returned. SCIP runs single-threaded, so the same input gives the same plan.

Size: ``P·V`` continuous and ``≤ 2E`` binary variables, ``P·E`` constraints. Used as ground truth
where it solves within the time limit (default 60 s).
"""

import logging
import time
from typing import Any

from ortools.linear_solver import pywraplp

from professor.errors import SolverError
from professor.kinds import T0_ID
from professor.solver.problem import Action, Plan, Problem, evaluate

log = logging.getLogger(__name__)

SOLVER_NAME = "exact"
_OBJ_TOL = 1e-6


def _status_ok(status: int) -> bool:
    return status in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE)


def _decisions(x: dict[str, Any], z: dict[str, Any]) -> list[tuple[str, Action]]:
    out: list[tuple[str, Action]] = [
        (e, "remove") for e, v in x.items() if v.solution_value() > 0.5
    ]
    out += [(e, "detect") for e, v in z.items() if v.solution_value() > 0.5]
    return out


def solve_exact(problem: Problem, *, time_limit_s: float = 60.0, backend: str = "SCIP") -> Plan:
    """Solve ``problem`` to optimality (or to the time limit).

    Returns a :class:`Plan` whose ``optimal`` flag says whether optimality was proven and whose
    ``bound`` is the solver's best upper bound on the objective.
    """
    t0 = time.perf_counter()
    g = problem.graph
    if not problem.starts:
        return evaluate(problem, [], solver=SOLVER_NAME, optimal=True)

    solver = pywraplp.Solver.CreateSolver(backend)
    if solver is None:
        raise SolverError(f"OR-Tools backend {backend!r} is not available")
    solver.SetNumThreads(1)
    solver.SetTimeLimit(max(1, int(time_limit_s * 1000)))

    edge_ids = sorted(problem.options)
    x: dict[str, Any] = {}
    z: dict[str, Any] = {}
    budget = solver.Constraint(0.0, problem.budget, "budget")
    for i, e in enumerate(edge_ids):
        opt = problem.options[e]
        if opt.can_remove and opt.removal_cost is not None:
            x[e] = solver.BoolVar(f"x{i}")
            budget.SetCoefficient(x[e], opt.removal_cost)
        if opt.can_detect and opt.detection_cost is not None:
            z[e] = solver.BoolVar(f"z{i}")
            budget.SetCoefficient(z[e], opt.detection_cost)
        if e in x and e in z:
            one = solver.Constraint(0.0, 1.0, f"one{i}")
            one.SetCoefficient(x[e], 1.0)
            one.SetCoefficient(z[e], 1.0)

    nodes = g.node_ids()
    starts = set(problem.starts)
    objective = solver.Objective()
    t0_vars: dict[str, Any] = {}
    for p in problem.personas.personas:
        m = problem.big_m[p.key]
        phi = {
            n: solver.NumVar(0.0, 0.0 if n in starts else m, f"phi_{p.key}_{k}")
            for k, n in enumerate(nodes)
        }
        for k, edge in enumerate(g.edges()):
            c = solver.Constraint(-solver.infinity(), p.cost(edge.cost), f"d_{p.key}_{k}")
            c.SetCoefficient(phi[edge.dst], 1.0)
            c.SetCoefficient(phi[edge.src], -1.0)
            if edge.id in x:
                c.SetCoefficient(x[edge.id], -m)
            if edge.id in z:
                c.SetCoefficient(z[edge.id], -problem.detect_uplift(p.key, edge.id))
        t0_vars[p.key] = phi[T0_ID]
        objective.SetCoefficient(phi[T0_ID], p.prior)
    objective.SetMaximization()

    status = solver.Solve()
    if not _status_ok(status):
        log.warning("exact MIP returned status %s; reporting the empty plan", status)
        return evaluate(problem, [], solver=SOLVER_NAME, runtime_s=time.perf_counter() - t0)
    optimal = status == pywraplp.Solver.OPTIMAL
    best = float(objective.Value())
    bound = float(objective.BestBound()) if not optimal else best
    decisions = _decisions(x, z)

    if optimal:
        # Pass 2: keep the optimum, spend as little as possible.
        keep = solver.Constraint(best - _OBJ_TOL * max(1.0, abs(best)), solver.infinity(), "keep")
        for p in problem.personas.personas:
            keep.SetCoefficient(t0_vars[p.key], p.prior)
        objective.Clear()
        for e, v in x.items():
            objective.SetCoefficient(v, problem.options[e].removal_cost or 0.0)
        for e, v in z.items():
            objective.SetCoefficient(v, problem.options[e].detection_cost or 0.0)
        objective.SetMinimization()
        remaining = time_limit_s - (time.perf_counter() - t0)
        solver.SetTimeLimit(max(1, int(remaining * 1000)))
        if _status_ok(solver.Solve()):
            decisions = _decisions(x, z)

    plan = evaluate(
        problem,
        decisions,
        solver=SOLVER_NAME,
        optimal=optimal,
        bound=bound,
        runtime_s=time.perf_counter() - t0,
    )
    if optimal and abs(plan.objective - best) > 1e-4 * max(1.0, abs(best)):
        log.warning("MIP objective %.6f differs from evaluated %.6f", best, plan.objective)
    return plan
