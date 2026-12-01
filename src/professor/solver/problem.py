"""The budgeted interdiction problem shared by every solver (BUILD_PLAN §6.2).

::

    max_{x ∈ X}  Σ_p π_p · min_{y ∈ Y} Σ_a (c_a^p + d_a x_a) y_a
    X = { x ∈ {0,1}^A : Σ_a r_a x_a ≤ B,  x_a = 0 if locked or not removable }

Two fix actions exist per edge. *Remove* sets ``d_a = M_p`` (a big-M larger than any simple path,
so the edge is effectively gone). *Detect* sets ``d_a = noise_uplift_a · w_noise^p`` (partial
interdiction) and stays available on vetoed (locked) edges, as §6.4 requires. An edge takes at
most one action.

Each persona's value is capped at ``M_p``: an attacker with no path to Tier Zero scores exactly
``M_p`` (contained), so cutting a path twice is never worth more than cutting it once.

Solvers work on a *prepared* problem: the graph pruned to nodes that reach ``T0`` and are
reachable from the start set, with MemberOf pass-through chains contracted. Plans are reported in
original edge ids.
"""

import math
from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Literal

from professor.errors import SolverError
from professor.graph import Graph
from professor.kinds import T0_ID
from professor.moscow import Contraction, contract_memberof_chains, prune_to_tier_zero
from professor.moscow.view import WeightedView
from professor.rio.cost_cards import CardSet
from professor.solver.personas import PersonaSet

Action = Literal["remove", "detect"]
_TOL = 1e-6


@dataclass(frozen=True, slots=True)
class FixOption:
    """What the defender may do to one planning edge, and what it costs.

    ``remove_target`` / ``detect_target`` name the original edge each action is applied to (they
    differ from the planning edge only for contracted chains).
    """

    edge_id: str
    removal_cost: float | None = None
    remove_target: str | None = None
    detection_cost: float | None = None
    noise_uplift: float = 0.0
    detect_target: str | None = None

    @property
    def can_remove(self) -> bool:
        """Whether removal is allowed."""
        return self.removal_cost is not None

    @property
    def can_detect(self) -> bool:
        """Whether a detection (partial interdiction) is allowed."""
        return self.detection_cost is not None and self.noise_uplift > 0


@dataclass(frozen=True, slots=True)
class Fix:
    """One chosen fix: ``action`` applied to original edge ``edge_id`` at ``cost`` admin-hours."""

    edge_id: str
    action: Action
    cost: float
    planning_edge: str


@dataclass(frozen=True, slots=True)
class Outcome:
    """A persona's cheapest route cost after the plan; ``None`` means contained."""

    persona: str
    cost: float | None

    @property
    def contained(self) -> bool:
        """True when the persona has no route to Tier Zero."""
        return self.cost is None


@dataclass(frozen=True, slots=True)
class Plan:
    """A solver's answer. ``objective`` is recomputed exactly from ``fixes`` by :func:`evaluate`;
    ``bound`` is the solver's proven upper bound when it has one."""

    solver: str
    fixes: tuple[Fix, ...]
    spend: float
    budget: float
    objective: float
    outcomes: tuple[Outcome, ...]
    optimal: bool
    bound: float | None = None
    runtime_s: float = 0.0
    iterations: int = 0

    @property
    def gap(self) -> float | None:
        """Relative optimality gap ``(bound - objective) / objective``, if a bound is known."""
        if self.bound is None:
            return None
        return max(0.0, self.bound - self.objective) / max(abs(self.objective), _TOL)

    def key(self) -> tuple[tuple[str, str], ...]:
        """Canonical identity of the plan's fixes (ignores runtime)."""
        return tuple(sorted((f.edge_id, f.action) for f in self.fixes))


@dataclass(frozen=True, slots=True)
class Problem:
    """A prepared interdiction instance."""

    graph: Graph
    original: Graph
    contraction: Contraction
    starts: tuple[str, ...]
    personas: PersonaSet
    budget: float
    options: Mapping[str, FixOption]
    big_m: Mapping[str, float] = field(default_factory=dict)

    def base_cost(self, persona: str, edge_id: str) -> float:
        """``c_a^p``: scalarized attacker cost of a planning edge."""
        return self.personas.get(persona).cost(self.graph.edge(edge_id).cost)

    def detect_uplift(self, persona: str, edge_id: str) -> float:
        """``d_a`` for a detection fix on a planning edge."""
        opt = self.options.get(edge_id)
        if opt is None or not opt.can_detect:
            return 0.0
        return opt.noise_uplift * self.personas.get(persona).noise


def fix_options(graph: Graph, cards: CardSet | None = None) -> dict[str, FixOption]:
    """Fix options for every edge of an *original* (uncontracted) graph. O(E).

    Removal follows ``Edge.interdictable``. Detection comes from the edge's cost card
    (``detectable``, ``detection_cost``, ``noise_uplift``) and ignores ``locked``.
    """
    out: dict[str, FixOption] = {}
    for e in graph.edges():
        removal = e.removal_cost if e.interdictable else None
        det_cost: float | None = None
        uplift = 0.0
        if cards is not None and e.detectable:
            card = cards.card_for(e.kind)
            if card.detectable and card.noise_uplift > 0:
                det_cost, uplift = card.detection_cost, card.noise_uplift
        if removal is None and det_cost is None:
            continue
        out[e.id] = FixOption(
            e.id,
            removal_cost=removal,
            remove_target=e.id if removal is not None else None,
            detection_cost=det_cost,
            noise_uplift=uplift,
            detect_target=e.id if det_cost is not None else None,
        )
    return out


def _lift(edge_id: str, members: tuple[str, ...], base: Mapping[str, FixOption]) -> FixOption:
    """Fix option of a contracted edge: cheapest removable member, cheapest detectable member."""
    opts = [base[m] for m in members if m in base]
    removable = [o for o in opts if o.can_remove]
    detectable = [o for o in opts if o.can_detect]
    rem = min(removable, key=lambda o: o.removal_cost or 0.0, default=None)
    det = min(detectable, key=lambda o: (o.detection_cost or 0.0, -o.noise_uplift), default=None)
    return FixOption(
        edge_id,
        removal_cost=rem.removal_cost if rem else None,
        remove_target=rem.remove_target if rem else None,
        detection_cost=det.detection_cost if det else None,
        noise_uplift=det.noise_uplift if det else 0.0,
        detect_target=det.detect_target if det else None,
    )


def _forward(graph: Graph, starts: Iterable[str]) -> set[str]:
    seen = {s for s in starts if graph.has_node(s)}
    queue = deque(sorted(seen))
    while queue:
        u = queue.popleft()
        for e in graph.out_edges(u):
            if e.dst not in seen:
                seen.add(e.dst)
                queue.append(e.dst)
    return seen


def prepare(
    graph: Graph,
    starts: Iterable[str],
    personas: PersonaSet,
    budget: float,
    options: Mapping[str, FixOption] | None = None,
    *,
    contract: bool = True,
) -> Problem:
    """Build a :class:`Problem` from a priced graph that already has the ``T0`` super-sink.

    ``options`` defaults to :func:`fix_options` without cards (removal only). O(V + E).
    """
    if not graph.has_node(T0_ID):
        raise SolverError("graph has no T0 super-sink; call with_super_sink first")
    if budget < 0 or not math.isfinite(budget):
        raise SolverError(f"budget must be a finite non-negative number, got {budget}")
    base = dict(options) if options is not None else fix_options(graph)
    pruned = prune_to_tier_zero(graph)
    start_tuple = tuple(dict.fromkeys(s for s in starts if pruned.has_node(s)))
    live = _forward(pruned, start_tuple) | {T0_ID}
    restricted = pruned.subgraph(n for n in pruned.node_ids() if n in live)
    contraction = (
        contract_memberof_chains(restricted, start_tuple) if contract else Contraction(restricted)
    )
    planning = contraction.graph
    lifted = {
        e.id: _lift(e.id, contraction.originals(e.id), base)
        for e in planning.edges()
        if any(m in base for m in contraction.originals(e.id))
    }
    lifted = {k: v for k, v in lifted.items() if v.can_remove or v.can_detect}
    big_m = {}
    for p in personas.personas:
        total = sum(p.cost(e.cost) for e in planning.edges())
        total += sum(o.noise_uplift * p.noise for o in lifted.values())
        big_m[p.key] = total + 1.0
    return Problem(
        planning, graph, contraction, start_tuple, personas, float(budget), lifted, big_m
    )


def make_fix(problem: Problem, planning_edge: str, action: Action) -> Fix:
    """Translate a planning-edge decision into a :class:`Fix` on an original edge."""
    opt = problem.options.get(planning_edge)
    if opt is None:
        raise SolverError(f"edge {planning_edge} has no fix options")
    if action == "remove":
        if opt.removal_cost is None or opt.remove_target is None:
            raise SolverError(f"edge {planning_edge} cannot be removed")
        return Fix(opt.remove_target, "remove", opt.removal_cost, planning_edge)
    if opt.detection_cost is None or opt.detect_target is None:
        raise SolverError(f"edge {planning_edge} cannot be detected")
    return Fix(opt.detect_target, "detect", opt.detection_cost, planning_edge)


class AttackerOracle:
    """Attacker best responses for a fixed :class:`Problem`.

    One Moscow view per persona is built once (O(P(V + E))); each query is then
    O(P (V + E) log V) Dijkstra runs with removed edges blocked and detection uplifts added.
    """

    def __init__(self, problem: Problem) -> None:
        self.problem = problem
        self._views = {
            p.key: WeightedView(problem.graph, p.weight()) for p in problem.personas.personas
        }
        any_view = next(iter(self._views.values()))
        self._pos = {e: i for i, e in enumerate(any_view.edge_ids)}
        self._sources = [any_view.index[s] for s in problem.starts]
        self._target = any_view.node_index(T0_ID)

    def best_responses(
        self, removed: Iterable[str], detected: Iterable[str]
    ) -> dict[str, tuple[float, tuple[str, ...]] | None]:
        """Each persona's cheapest route ``(cost, planning edge ids)``; ``None`` if contained."""
        blocked = {self._pos[e] for e in removed}
        det = [self._pos[e] for e in detected]
        out: dict[str, tuple[float, tuple[str, ...]] | None] = {}
        for p in self.problem.personas.personas:
            view = self._views[p.key]
            extra = {i: self.problem.detect_uplift(p.key, view.edge_ids[i]) for i in det}
            best = view.dijkstra(self._sources, self._target, blocked_edges=blocked, extra=extra)
            if best is None:
                out[p.key] = None
            else:
                out[p.key] = (best[0], tuple(view.edge_ids[i] for i in best[1]))
        return out


def persona_values(
    problem: Problem,
    removed: Iterable[str],
    detected: Iterable[str],
    oracle: AttackerOracle | None = None,
) -> dict[str, float | None]:
    """Each persona's cheapest route cost with planning edges ``removed`` / ``detected``.

    ``None`` means contained. O(P (V + E) log V) plus view construction if no ``oracle``.
    """
    responses = (oracle or AttackerOracle(problem)).best_responses(removed, detected)
    return {k: None if r is None else r[0] for k, r in responses.items()}


def objective_of(problem: Problem, values: Mapping[str, float | None]) -> float:
    """``Σ_p π_p · min(value_p, M_p)`` with contained personas scoring ``M_p``."""
    total = 0.0
    for p in problem.personas.personas:
        v = values[p.key]
        m = problem.big_m[p.key]
        total += p.prior * (m if v is None else min(v, m))
    return total


def evaluate(
    problem: Problem,
    decisions: Iterable[tuple[str, Action]],
    *,
    solver: str,
    optimal: bool = False,
    bound: float | None = None,
    runtime_s: float = 0.0,
    iterations: int = 0,
    oracle: AttackerOracle | None = None,
) -> Plan:
    """Turn planning-edge decisions into a :class:`Plan`, recomputing every value exactly.

    Raises :class:`SolverError` if the decisions overspend the budget or act twice on one edge.
    """
    decided = sorted(set(decisions))
    edges = [e for e, _ in decided]
    if len(edges) != len(set(edges)):
        raise SolverError("an edge can take at most one fix action")
    fixes = tuple(make_fix(problem, e, a) for e, a in decided)
    spend = sum(f.cost for f in fixes)
    if spend > problem.budget + _TOL * max(1.0, problem.budget):
        raise SolverError(f"plan spends {spend} > budget {problem.budget}")
    removed = [e for e, a in decided if a == "remove"]
    detected = [e for e, a in decided if a == "detect"]
    values = persona_values(problem, removed, detected, oracle)
    return Plan(
        solver=solver,
        fixes=fixes,
        spend=spend,
        budget=problem.budget,
        objective=objective_of(problem, values),
        outcomes=tuple(Outcome(k, values[k]) for k in problem.personas.keys),
        optimal=optimal,
        bound=bound,
        runtime_s=runtime_s,
        iterations=iterations,
    )
