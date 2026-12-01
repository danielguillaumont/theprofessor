import pytest

from professor.errors import SolverError
from professor.graph import Graph, Node
from professor.rio.personas import load_personas
from professor.solver.counterplay import (
    CONTAINED,
    apply_fix,
    apply_fixes,
    codename,
    containment_plan,
    start_heist,
)
from tests.helpers import build

PERSONAS = load_personas()


def test_codenames_in_order() -> None:
    assert [codename(i) for i in range(4)] == [
        "Plan A",
        "Plan Paris",
        "Plan Chernobyl",
        "Plan Valencia",
    ]
    assert codename(11) == "Plan Paris 2"
    with pytest.raises(SolverError):
        codename(-1)


def _diamond() -> Graph:
    return build(
        [
            ("u", "GenericAll", "a", 1, 4),
            ("a", "WriteDacl", "da", 1, 2),
            ("u", "AdminTo", "b", 2, 1),
            ("b", "HasSession", "da", 2, 3),
            ("u", "Owns", "c", 5, 1),
            ("c", "AddMember", "da", 5, 1),
        ],
        tier_zero=["da"],
        users=["u"],
    )


def test_reroute_labels_and_containment() -> None:
    h = start_heist(_diamond(), ["u"], PERSONAS)
    assert {r.codename for r in h.routes.values()} == {"Plan A"}
    h, events = apply_fix(h, "WriteDacl:a->da")
    assert all(e.rerouted for e in events)
    assert {r.codename for r in h.routes.values()} == {"Plan Paris"}
    # A fix off every persona's route keeps the codename.
    h2, events2 = apply_fix(h, "AddMember:c->da")
    assert not any(e.rerouted for e in events2)
    assert {r.codename for r in h2.routes.values()} == {"Plan Paris"}
    h3, _ = apply_fix(h2, "AdminTo:u->b")
    assert all(r.contained and r.codename == CONTAINED for r in h3.routes.values())
    assert containment_plan(h3).edges == ()


def test_fix_validation() -> None:
    g = build(
        [("u", "GenericAll", "da")], tier_zero=["da"], users=["u"], locked=["GenericAll:u->da"]
    )
    h = start_heist(g, ["u"], PERSONAS)
    with pytest.raises(SolverError, match="cannot be removed"):
        apply_fix(h, "GenericAll:u->da")
    with pytest.raises(SolverError, match="unknown"):
        apply_fix(h, "nope")
    with pytest.raises(SolverError, match="cannot be removed"):
        apply_fix(h, "TierZero:da->T0")
    h2 = start_heist(_diamond(), ["u"], PERSONAS)
    h2, _ = apply_fix(h2, "WriteDacl:a->da")
    with pytest.raises(SolverError, match="already"):
        apply_fix(h2, "WriteDacl:a->da")


def test_containment_plan_and_missing_sink() -> None:
    h = start_heist(_diamond(), ["u"], PERSONAS)
    plan = containment_plan(h)
    assert plan.feasible and plan.cost == 4.0
    assert apply_fixes(h, plan.edges).routes["tokyo"].contained
    g = Graph()
    g.add_node(Node("u", ("User",), "u"))
    with pytest.raises(SolverError):
        start_heist(g, ["u"], PERSONAS)


def test_no_starts_is_contained() -> None:
    h = start_heist(_diamond(), [], PERSONAS)
    assert all(r.contained for r in h.routes.values())
    assert containment_plan(h).cost == 0.0
