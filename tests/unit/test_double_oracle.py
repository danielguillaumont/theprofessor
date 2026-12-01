import pytest

from professor.graph import Graph, with_super_sink
from professor.moscow import min_cut, prune_to_tier_zero
from professor.paths import default_cards_dir
from professor.rio.cost_cards import CardSet, apply_cards, load_card_set
from professor.rio.personas import load_personas
from professor.scenario import generate, load_spec
from professor.solver.double_oracle import solve_double_oracle
from professor.solver.exact import solve_exact
from professor.solver.problem import FixOption, fix_options, prepare
from tests.helpers import build, effort_personas


def royal_mint() -> tuple[Graph, CardSet]:
    g, cards = apply_cards(
        with_super_sink(generate(load_spec("royal-mint"), 7)), load_card_set(default_cards_dir())
    )
    return g, cards


@pytest.mark.parametrize("fraction", [0.25, 0.5, 1.0])
def test_matches_exact_on_royal_mint(fraction: float) -> None:
    g, cards = royal_mint()
    starts = g.principal_ids()
    budget = min_cut(prune_to_tier_zero(g), starts).cost * fraction
    problem = prepare(g, starts, load_personas(), budget, fix_options(g, cards))
    exact = solve_exact(problem)
    oracle = solve_double_oracle(problem)
    assert oracle.optimal and oracle.iterations >= 1
    assert oracle.objective == pytest.approx(exact.objective, rel=1e-6)
    assert oracle.gap == pytest.approx(0.0, abs=1e-6)


def test_iteration_limit_reports_a_feasible_plan_and_a_bound() -> None:
    g = build(
        [
            ("u", "GenericAll", "a", 1, 1),
            ("a", "WriteDacl", "da", 1, 1),
            ("u", "AdminTo", "b", 2, 1),
            ("b", "HasSession", "da", 2, 1),
            ("u", "ForceChangePassword", "c", 3, 1),
            ("c", "AddMember", "da", 3, 1),
        ],
        tier_zero=["da"],
        users=["u"],
    )
    problem = prepare(g, ["u"], effort_personas(), 2.0)
    capped = solve_double_oracle(problem, max_iterations=1)
    assert not capped.optimal
    assert capped.bound is not None and capped.bound >= capped.objective
    full = solve_double_oracle(problem)
    assert full.optimal
    assert full.objective == pytest.approx(solve_exact(problem).objective)
    assert full.iterations > capped.iterations


def test_polish_drops_fixes_that_change_nothing() -> None:
    # Budget 1 affords AdminTo:u->b, which does not change the cheapest route: spend nothing.
    g = build(
        [
            ("u", "GenericAll", "a", 1, 4),
            ("a", "WriteDacl", "da", 1, 2),
            ("u", "AdminTo", "b", 2, 1),
            ("b", "HasSession", "da", 2, 3),
        ],
        tier_zero=["da"],
        users=["u"],
    )
    plan = solve_double_oracle(prepare(g, ["u"], effort_personas(), 1.0))
    assert plan.optimal and plan.fixes == () and plan.spend == 0


def test_detection_and_no_routes() -> None:
    g = build([("u", "GenericAll", "da", 2, 3)], tier_zero=["da"], users=["u"])
    e = "GenericAll:u->da"
    opts = {e: FixOption(e, detection_cost=1.0, noise_uplift=5.0, detect_target=e)}
    plan = solve_double_oracle(prepare(g, ["u"], effort_personas(noise=1.0), 1.0, opts))
    assert [f.action for f in plan.fixes] == ["detect"] and plan.optimal
    empty = solve_double_oracle(prepare(g, [], effort_personas(), 1.0))
    assert empty.optimal and empty.fixes == ()
