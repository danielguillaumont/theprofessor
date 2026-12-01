"""Robust mode (BUILD_PLAN §6.3): plans that hold up when the cost cards are wrong.

1. Draw ``N`` cost tables by Latin hypercube sampling. Each table gives every card in use an
   ``(effort, noise, reliability)`` drawn from the card's ``[low, high]`` ranges; every edge of
   that kind uses those values.
2. Solve each sample (double oracle, warm-started from a route pool shared by all samples). A
   fix's *stability* is the fraction of samples whose optimal plan includes it.
3. Offer two objectives over a candidate set: the nominal plan plus the most frequent
   sample-optimal plans. Each candidate is scored on every sample, and the one with the best
   *average* or best *worst-case* objective wins.
4. Report the chosen plan, per-fix stability, and for each nominal fix the robust plan dropped,
   the samples whose optimum left it out (the samples that "broke" it).

Objectives across samples use one big-M per persona, taken from every card at its worst (high)
values, so a contained persona scores the same in every sample. Same problem, cards, ``N`` and
seed give the same result.

Cost: ``N`` solves plus ``candidates x N x P`` Dijkstra runs.
"""

import random
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from professor.errors import SolverError
from professor.graph import ZERO_COST, CostVector, Edge
from professor.kinds import TIER_ZERO_EDGE_KIND
from professor.rio.cost_cards import CardSet, CostCard
from professor.solver.double_oracle import solve_double_oracle
from professor.solver.exact import solve_exact
from professor.solver.problem import (
    Action,
    AttackerOracle,
    Plan,
    Problem,
    evaluate,
    objective_of,
    persona_values,
)

RobustObjective = Literal["average", "worst"]
FixKey = tuple[str, Action]
CostTable = Mapping[str, CostVector]


@dataclass(frozen=True, slots=True)
class RobustResult:
    """Outcome of a robust solve. ``plan`` is evaluated on the nominal (typical) costs."""

    plan: Plan
    nominal: Plan
    objective: RobustObjective
    samples: int
    seed: int
    stability: Mapping[FixKey, float]
    mean_value: float
    worst_value: float
    nominal_mean_value: float
    nominal_worst_value: float
    candidates: int
    breaking_samples: Mapping[FixKey, tuple[int, ...]]

    def fix_stability(self, plan: Plan | None = None) -> dict[FixKey, float]:
        """Stability of each fix in ``plan`` (default: the robust plan)."""
        chosen = plan or self.plan
        return {
            (f.edge_id, f.action): self.stability.get((f.edge_id, f.action), 0.0)
            for f in chosen.fixes
        }

    @property
    def mean_stability(self) -> float:
        """BUILD_PLAN §6.6: mean stability of the plan's fixes (1.0 for an empty plan)."""
        values = list(self.fix_stability().values())
        return sum(values) / len(values) if values else 1.0


def latin_hypercube(n: int, dims: int, rng: random.Random) -> list[list[float]]:
    """``n`` points in ``[0, 1)^dims``, one per stratum in every dimension. O(n · dims)."""
    columns = []
    for _ in range(dims):
        strata = list(range(n))
        rng.shuffle(strata)
        columns.append([(s + rng.random()) / n for s in strata])
    return [[columns[d][i] for d in range(dims)] for i in range(n)]


def _at(card: CostCard, u: Sequence[float]) -> CostVector:
    def lerp(lo: float, hi: float, t: float) -> float:
        return lo + (hi - lo) * t

    return CostVector.from_reliability(
        lerp(card.effort.low, card.effort.high, u[0]),
        lerp(card.noise.low, card.noise.high, u[1]),
        lerp(card.reliability.low, card.reliability.high, u[2]),
    )


def _worst(card: CostCard) -> CostVector:
    return CostVector.from_reliability(card.effort.high, card.noise.high, card.reliability.low)


def _kinds(problem: Problem) -> list[str]:
    kinds = {
        problem.original.edge(m).kind
        for e in problem.graph.edges()
        for m in problem.contraction.originals(e.id)
    }
    kinds.discard(TIER_ZERO_EDGE_KIND)
    return sorted(kinds)


def sample_tables(
    kinds: Sequence[str], cards: CardSet, n: int, seed: int
) -> list[dict[str, CostVector]]:
    """``n`` Latin hypercube cost tables (kind -> cost vector), deterministic in ``seed``."""
    rng = random.Random(seed)
    points = latin_hypercube(n, 3 * len(kinds), rng)
    return [
        {k: _at(cards.card_for(k), pt[3 * i : 3 * i + 3]) for i, k in enumerate(kinds)}
        for pt in points
    ]


def _edge_cost(problem: Problem, edge: Edge, table: CostTable) -> CostVector:
    if edge.kind == TIER_ZERO_EDGE_KIND:
        return edge.cost
    total = ZERO_COST
    for m in problem.contraction.originals(edge.id):
        total = total + table[problem.original.edge(m).kind]
    return total


def _with_costs(problem: Problem, table: CostTable, big_m: Mapping[str, float]) -> Problem:
    graph = problem.graph.copy()
    for e in problem.graph.edges():
        graph.replace_edge(replace(e, cost=_edge_cost(problem, e, table)))
    return replace(problem, graph=graph, big_m=dict(big_m))


def _robust_big_m(problem: Problem, kinds: Sequence[str], cards: CardSet) -> dict[str, float]:
    worst = {k: _worst(cards.card_for(k)) for k in kinds}
    out = {}
    for p in problem.personas.personas:
        total = sum(p.cost(_edge_cost(problem, e, worst)) for e in problem.graph.edges())
        total += sum(o.noise_uplift * p.noise for o in problem.options.values())
        out[p.key] = total + 1.0
    return out


def _decisions(plan: Plan) -> list[tuple[str, Action]]:
    return sorted((f.planning_edge, f.action) for f in plan.fixes)


def solve_robust(
    problem: Problem,
    cards: CardSet,
    *,
    samples: int = 2000,
    seed: int = 0,
    objective: RobustObjective = "average",
    solver: Literal["double-oracle", "exact"] = "double-oracle",
    candidates: int = 20,
    time_limit_s: float = 60.0,
) -> RobustResult:
    """Robust plan for ``problem`` under card uncertainty. See the module docstring."""
    if samples < 1:
        raise SolverError("robust mode needs at least one sample")
    if objective not in ("average", "worst"):
        raise SolverError(f"unknown robust objective {objective!r}")
    kinds = _kinds(problem)
    big_m = _robust_big_m(problem, kinds, cards)
    nominal_problem = replace(problem, big_m=big_m)
    pool: dict[str, set[tuple[str, ...]]] = {}

    def solve(p: Problem) -> Plan:
        if solver == "exact":
            return solve_exact(p, time_limit_s=time_limit_s)
        return solve_double_oracle(p, time_limit_s=time_limit_s, route_pool=pool)

    nominal = solve(nominal_problem)
    tables = sample_tables(kinds, cards, samples, seed)
    sampled = [_with_costs(problem, t, big_m) for t in tables]
    sample_plans = [solve(p) for p in sampled]

    counts: Counter[FixKey] = Counter()
    plan_counts: Counter[tuple[tuple[str, Action], ...]] = Counter()
    for sp in sample_plans:
        counts.update({(f.edge_id, f.action) for f in sp.fixes})
        plan_counts[tuple(_decisions(sp))] += 1
    stability = {k: v / samples for k, v in sorted(counts.items())}

    pool_plans = [tuple(_decisions(nominal))]
    ranked = sorted(plan_counts.items(), key=lambda kv: (-kv[1], kv[0]))
    pool_plans += [d for d, _ in ranked if d not in pool_plans][: max(0, candidates - 1)]
    oracles = [AttackerOracle(p) for p in sampled]

    def scores(decisions: Sequence[tuple[str, Action]]) -> list[float]:
        removed = [e for e, a in decisions if a == "remove"]
        detected = [e for e, a in decisions if a == "detect"]
        return [
            objective_of(p, persona_values(p, removed, detected, o))
            for p, o in zip(sampled, oracles, strict=True)
        ]

    scored = [(d, scores(d)) for d in pool_plans]

    def rank(item: tuple[tuple[tuple[str, Action], ...], list[float]]) -> tuple[float, float]:
        vals = item[1]
        mean, worst = sum(vals) / len(vals), min(vals)
        return (mean, worst) if objective == "average" else (worst, mean)

    best_decisions, best_scores = max(scored, key=rank)  # ties keep the earlier (nominal first)
    nominal_scores = scored[0][1]
    plan = evaluate(nominal_problem, best_decisions, solver=f"robust-{objective}")

    chosen = {(f.edge_id, f.action) for f in plan.fixes}
    breaking: dict[FixKey, tuple[int, ...]] = {}
    for f in nominal.fixes:
        key = (f.edge_id, f.action)
        if key not in chosen:
            breaking[key] = tuple(
                i
                for i, sp in enumerate(sample_plans)
                if key not in {(g.edge_id, g.action) for g in sp.fixes}
            )
    return RobustResult(
        plan=plan,
        nominal=nominal,
        objective=objective,
        samples=samples,
        seed=seed,
        stability=stability,
        mean_value=sum(best_scores) / samples,
        worst_value=min(best_scores),
        nominal_mean_value=sum(nominal_scores) / samples,
        nominal_worst_value=min(nominal_scores),
        candidates=len(pool_plans),
        breaking_samples=breaking,
    )
