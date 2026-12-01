import random

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from professor.errors import SolverError
from professor.graph import with_super_sink
from professor.paths import default_cards_dir
from professor.rio.cost_cards import (
    CardSet,
    CardSource,
    CostCard,
    Range,
    apply_cards,
    load_card_set,
)
from professor.rio.personas import load_personas
from professor.scenario import generate, load_spec
from professor.solver.problem import Problem, fix_options, prepare
from professor.solver.robust import latin_hypercube, solve_robust
from tests.helpers import build, effort_personas

GA, AT = "GenericAll:u->da", "AdminTo:u->da"


def card(kind: str, low: float, typical: float, high: float) -> CostCard:
    return CostCard(
        edge_kind=kind,
        card_version=1,
        effort=Range(low, typical, high),
        noise=Range(0, 0, 0),
        reliability=Range(1, 1, 1),
        removal_cost=1.0,
        removable=True,
        detectable=False,
        detection_rule=None,
        noise_uplift=0.0,
        detection_cost=0.0,
        rationale="test card for the robust-mode worked example",
        sources=(CardSource("test", "https://example.invalid"),),
    )


def worked_example() -> tuple[Problem, CardSet]:
    """Two routes; GenericAll is cheap nominally but its effort range is wide.

    Worked by hand: nominal removes GenericAll (leaves cost 5, vs 3 for removing AdminTo).
    Per sample, removing GenericAll is optimal only when X < Y: P = (5-2)/18 ~ 0.17. Average:
    removing AdminTo leaves E[X] = 11 > E[Y] = 5, so the robust plan swaps. Worst case: removing
    GenericAll leaves min Y ~ 4 > min X ~ 2, so the worst-case plan keeps the nominal fix.
    """
    cards = CardSet(
        cards={"GenericAll": card("GenericAll", 2, 3, 20), "AdminTo": card("AdminTo", 4, 5, 6)},
        default=card("_default", 1, 1, 1),
        version="test",
        hash="0" * 64,
    )
    g = build([("u", "GenericAll", "da", 3, 1), ("u", "AdminTo", "da", 5, 1)], ["da"], ["u"])
    return prepare(g, ["u"], effort_personas(), 1.0, fix_options(g)), cards


def test_average_objective_swaps_the_unstable_fix() -> None:
    problem, cards = worked_example()
    r = solve_robust(problem, cards, samples=300, seed=3, objective="average")
    assert r.nominal.key() == ((GA, "remove"),)
    assert r.plan.key() == ((AT, "remove"),)
    assert 0.10 <= r.stability[(GA, "remove")] <= 0.25
    assert r.stability[(GA, "remove")] + r.stability[(AT, "remove")] == pytest.approx(1.0)
    assert r.mean_value > r.nominal_mean_value
    assert r.mean_value == pytest.approx(11.0, abs=0.5)
    assert r.nominal_mean_value == pytest.approx(5.0, abs=0.1)
    broke = r.breaking_samples[(GA, "remove")]
    assert len(broke) == round(300 * (1 - r.stability[(GA, "remove")]))
    assert r.mean_stability == pytest.approx(r.stability[(AT, "remove")])


def test_worst_case_objective_keeps_the_nominal_fix() -> None:
    problem, cards = worked_example()
    r = solve_robust(problem, cards, samples=300, seed=3, objective="worst")
    assert r.plan.key() == ((GA, "remove"),)
    assert r.worst_value == pytest.approx(4.0, abs=0.05)
    assert r.breaking_samples == {}


def test_same_seed_same_result_and_bad_arguments() -> None:
    problem, cards = worked_example()
    a = solve_robust(problem, cards, samples=50, seed=9)
    b = solve_robust(problem, cards, samples=50, seed=9)
    assert a.plan.key() == b.plan.key() and a.stability == b.stability
    assert a.breaking_samples == b.breaking_samples
    with pytest.raises(SolverError):
        solve_robust(problem, cards, samples=0)
    with pytest.raises(SolverError):
        solve_robust(problem, cards, objective="median")  # type: ignore[arg-type]


def test_exact_backend_agrees() -> None:
    problem, cards = worked_example()
    a = solve_robust(problem, cards, samples=40, seed=1, solver="exact")
    b = solve_robust(problem, cards, samples=40, seed=1, solver="double-oracle")
    assert a.plan.key() == b.plan.key() and a.stability == b.stability


def test_royal_mint_small_sample() -> None:
    cards = load_card_set(default_cards_dir())
    g, _ = apply_cards(with_super_sink(generate(load_spec("royal-mint"), 7)), cards)
    problem = prepare(g, g.principal_ids(), load_personas(), 11.5, fix_options(g, cards))
    r = solve_robust(problem, cards, samples=30, seed=0)
    assert r.samples == 30 and 1 <= r.candidates <= 20
    assert all(0.0 <= v <= 1.0 for v in r.stability.values())
    assert 0.0 <= r.mean_stability <= 1.0
    assert r.worst_value <= r.mean_value


@settings(max_examples=40, deadline=None)
@given(st.integers(1, 60), st.integers(1, 6), st.integers(0, 10_000))
def test_latin_hypercube_hits_every_stratum_once(n: int, dims: int, seed: int) -> None:
    points = latin_hypercube(n, dims, random.Random(seed))
    assert len(points) == n
    for d in range(dims):
        strata = sorted(int(p[d] * n) for p in points)
        assert strata == list(range(n))
