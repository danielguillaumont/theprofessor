"""Plan-level properties (BUILD_PLAN §8) not covered by the solver-specific files.

* same seed -> identical plan, for robust mode (the only solver that draws random numbers);
* more budget never makes the optimal plan worse;
* containment is reported only when no route to Tier Zero remains.
"""

from hypothesis import given, settings
from hypothesis import strategies as st

from professor.graph import Graph
from professor.kinds import T0_ID
from professor.moscow import shortest_path
from professor.rio.cost_cards import CardSet, CardSource, CostCard, Range
from professor.solver.exact import solve_exact
from professor.solver.problem import fix_options, prepare
from professor.solver.robust import solve_robust
from tests.helpers import effort, effort_personas, random_graphs


def wide_cards() -> CardSet:
    def card(kind: str, lo: float, hi: float) -> CostCard:
        return CostCard(
            edge_kind=kind,
            card_version=1,
            effort=Range(lo, (lo + hi) / 2, hi),
            noise=Range(0, 0, 0),
            reliability=Range(1, 1, 1),
            removal_cost=1.0,
            removable=True,
            detectable=False,
            detection_rule=None,
            noise_uplift=0.0,
            detection_cost=0.0,
            rationale="property-test card with a wide effort range",
            sources=(CardSource("test", "https://example.invalid"),),
        )

    kinds = {"MemberOf": (0, 1), "GenericAll": (0, 8), "AdminTo": (1, 4)}
    return CardSet(
        cards={k: card(k, lo, hi) for k, (lo, hi) in kinds.items()},
        default=card("_default", 1, 1),
        version="test",
        hash="0" * 64,
    )


@settings(max_examples=25, deadline=None)
@given(random_graphs(max_nodes=7), st.integers(0, 8), st.integers(0, 2**16))
def test_robust_same_seed_same_plan(g: Graph, budget: int, seed: int) -> None:
    problem = prepare(g, g.principal_ids(), effort_personas(), float(budget), fix_options(g))
    a = solve_robust(problem, wide_cards(), samples=12, seed=seed)
    b = solve_robust(problem, wide_cards(), samples=12, seed=seed)
    assert a.plan.key() == b.plan.key()
    assert a.stability == b.stability
    assert a.breaking_samples == b.breaking_samples
    assert a.mean_value == b.mean_value


@settings(max_examples=40, deadline=None)
@given(random_graphs(max_nodes=8), st.integers(0, 10), st.integers(0, 4))
def test_more_budget_never_hurts(g: Graph, budget: int, extra: int) -> None:
    starts = g.principal_ids()
    low = solve_exact(prepare(g, starts, effort_personas(), float(budget)))
    high = solve_exact(prepare(g, starts, effort_personas(), float(budget + extra)))
    assert high.objective >= low.objective - 1e-6 * max(1.0, low.objective)


@settings(max_examples=40, deadline=None)
@given(random_graphs(max_nodes=8), st.integers(0, 10))
def test_contained_means_no_route_left(g: Graph, budget: int) -> None:
    starts = g.principal_ids()
    plan = solve_exact(prepare(g, starts, effort_personas(), float(budget)))
    removed = [f.edge_id for f in plan.fixes if f.action == "remove"]
    left = shortest_path(g.without_edges(removed), starts, T0_ID, effort)
    assert plan.outcomes[0].contained == (left is None)
    if left is not None:
        assert abs(left.cost - (plan.outcomes[0].cost or 0.0)) <= 1e-6 * max(1.0, left.cost)
