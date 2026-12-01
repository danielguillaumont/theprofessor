import pytest

from professor.errors import SolverError
from professor.graph import Graph, lock_edge, with_super_sink
from professor.moscow import min_cut, prune_to_tier_zero
from professor.paths import default_cards_dir
from professor.rio.cost_cards import apply_cards, load_card_set
from professor.rio.personas import load_personas
from professor.scenario import generate, load_spec
from professor.solver.exact import solve_exact
from professor.solver.problem import FixOption, evaluate, fix_options, prepare
from tests.helpers import build, effort_personas

EDGE = "GenericAll:u->da"


def one_edge() -> Graph:
    return build([("u", "GenericAll", "da", 2, 3)], tier_zero=["da"], users=["u"])


def both_actions() -> FixOption:
    return FixOption(
        EDGE,
        removal_cost=3.0,
        remove_target=EDGE,
        detection_cost=1.0,
        noise_uplift=5.0,
        detect_target=EDGE,
    )


def test_detection_is_partial_interdiction() -> None:
    g = one_edge()
    opts = {EDGE: both_actions()}
    personas = effort_personas(noise=1.0)
    # Budget 1 only affords the detection: cost 2 + uplift 5 x noise weight 1.
    plan = solve_exact(prepare(g, ["u"], personas, 1.0, opts))
    assert [(f.edge_id, f.action) for f in plan.fixes] == [(EDGE, "detect")]
    assert plan.outcomes[0].cost == pytest.approx(7.0)
    # Budget 3 affords removal, which contains the attacker and beats detection.
    plan = solve_exact(prepare(g, ["u"], personas, 3.0, opts))
    assert [(f.edge_id, f.action) for f in plan.fixes] == [(EDGE, "remove")]
    assert plan.outcomes[0].contained


def test_detection_is_worthless_against_a_noise_blind_persona() -> None:
    plan = solve_exact(prepare(one_edge(), ["u"], effort_personas(), 1.0, {EDGE: both_actions()}))
    assert plan.fixes == ()
    assert plan.outcomes[0].cost == pytest.approx(2.0)


def test_locked_edges_cannot_be_removed_but_can_be_detected() -> None:
    g = one_edge()
    lock_edge(g, EDGE)
    assert fix_options(g) == {}
    opts = {EDGE: FixOption(EDGE, detection_cost=1.0, noise_uplift=5.0, detect_target=EDGE)}
    plan = solve_exact(prepare(g, ["u"], effort_personas(noise=1.0), 10.0, opts))
    assert [f.action for f in plan.fixes] == ["detect"]


def test_no_starts_and_bad_budget() -> None:
    g = one_edge()
    plan = solve_exact(prepare(g, [], effort_personas(), 5.0))
    assert plan.fixes == () and plan.outcomes[0].contained and plan.optimal
    with pytest.raises(SolverError):
        prepare(g, ["u"], effort_personas(), -1.0)


def test_evaluate_rejects_overspend_and_double_action() -> None:
    problem = prepare(one_edge(), ["u"], effort_personas(), 1.0, {EDGE: both_actions()})
    with pytest.raises(SolverError):
        evaluate(problem, [(EDGE, "remove")], solver="t")
    with pytest.raises(SolverError):
        evaluate(problem, [(EDGE, "remove"), (EDGE, "detect")], solver="t")


def test_unreachable_starts_and_dead_ends_are_dropped() -> None:
    g = build(
        [("u", "GenericAll", "da", 1, 1), ("v", "AdminTo", "w", 1, 1)],
        tier_zero=["da"],
        users=["u", "v"],
    )
    problem = prepare(g, ["u", "v"], effort_personas(), 1.0)
    assert problem.starts == ("u",)
    assert not problem.graph.has_node("w")


def test_cards_supply_detection_options() -> None:
    g, cards = apply_cards(
        with_super_sink(generate(load_spec("royal-mint"), 7)), load_card_set(default_cards_dir())
    )
    opts = fix_options(g, cards)
    detectable = [o for o in opts.values() if o.can_detect]
    assert detectable, "Royal Mint should have at least one detectable edge"
    for o in detectable:
        card = cards.card_for(g.edge(o.edge_id).kind)
        assert card.detectable and o.detection_cost == card.detection_cost


def test_royal_mint_budget_equal_to_min_cut_contains_everyone() -> None:
    g, _ = apply_cards(
        with_super_sink(generate(load_spec("royal-mint"), 7)), load_card_set(default_cards_dir())
    )
    starts = g.principal_ids()
    cut = min_cut(prune_to_tier_zero(g), starts)
    assert cut.feasible
    personas = load_personas()
    plan = solve_exact(prepare(g, starts, personas, cut.cost))
    assert plan.optimal and all(o.contained for o in plan.outcomes)
    assert plan.spend == pytest.approx(cut.cost)
    again = solve_exact(prepare(g, starts, personas, cut.cost))
    assert again.key() == plan.key()
    # One hour short of the cut, someone must still get through.
    short = solve_exact(prepare(g, starts, personas, cut.cost - 1))
    assert any(not o.contained for o in short.outcomes)
    assert short.objective < plan.objective
