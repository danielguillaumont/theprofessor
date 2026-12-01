import math

import pytest

from professor.errors import GraphError
from professor.graph import Graph, Node
from professor.kinds import T0_ID
from professor.moscow import (
    contract_memberof_chains,
    k_shortest_paths,
    min_cut,
    nodes_reaching_tier_zero,
    prune_to_tier_zero,
    shortest_path,
)
from tests.helpers import build, effort


def test_prune_keeps_only_tier_zero_ancestors_and_drops_t0_out_edges() -> None:
    g = build(
        [
            ("u", "MemberOf", "g", 0),
            ("g", "GenericAll", "da", 2),
            ("x", "MemberOf", "y", 0),
            ("da", "GenericAll", "z", 1),
            ("z", "AdminTo", "u", 1),
        ],
        tier_zero=["da"],
        users=["u", "x"],
    )
    p = prune_to_tier_zero(g)
    assert set(p.node_ids()) == {"u", "g", "da", "z", T0_ID}
    assert not p.has_edge("GenericAll:da->z")  # out-edge of a Tier Zero node
    assert p.has_edge("AdminTo:z->u")
    assert nodes_reaching_tier_zero(g) == {"u", "g", "da", "z"}
    empty = Graph()
    empty.add_node(Node("a", ("User",), "a"))
    with pytest.raises(GraphError):
        prune_to_tier_zero(empty)


def test_contraction_merges_passthrough_chain() -> None:
    g = build(
        [
            ("u", "MemberOf", "g1", 0, 3),
            ("g1", "MemberOf", "g2", 1, 1),
            ("g2", "MemberOf", "g3", 2, 2),
            ("g3", "GenericAll", "da", 1, 5),
        ],
        tier_zero=["da"],
        users=["u"],
    )
    c = contract_memberof_chains(g, protected=["u"])
    assert c.removed_nodes == ("g1", "g2")
    composite = next(e for e in c.graph.edges() if e.members)
    assert (composite.src, composite.dst) == ("u", "g3")
    assert composite.cost.effort == 3.0 and composite.removal_cost == 1.0
    assert c.originals(composite.id) == ("MemberOf:u->g1", "MemberOf:g1->g2", "MemberOf:g2->g3")
    assert c.resolve_fix(composite.id, g) == "MemberOf:g1->g2"
    assert c.expand([composite.id, "GenericAll:g3->da"])[-1] == "GenericAll:g3->da"
    before = shortest_path(g, ["u"], T0_ID, effort)
    after = shortest_path(c.graph, ["u"], T0_ID, effort)
    assert before is not None and after is not None and before.cost == after.cost


def test_contraction_skips_protected_tier_zero_and_loops() -> None:
    g = build(
        [("a", "MemberOf", "b", 0), ("b", "MemberOf", "a", 0), ("a", "GenericAll", "da")],
        tier_zero=["da"],
        users=["a"],
    )
    c = contract_memberof_chains(g, protected=["a"])
    assert c.graph.num_edges == g.num_edges and not c.expansion
    g2 = build(
        [("u", "MemberOf", "da", 0), ("da", "MemberOf", "x", 0)], tier_zero=["da"], users=["u"]
    )
    assert not contract_memberof_chains(g2, protected=["u"]).expansion


def test_contraction_with_unremovable_members() -> None:
    g = build(
        [("u", "MemberOf", "g1", 0), ("g1", "MemberOf", "g2", 0), ("g2", "AdminTo", "da")],
        tier_zero=["da"],
        users=["u"],
        unremovable=["MemberOf:u->g1", "MemberOf:g1->g2"],
    )
    c = contract_memberof_chains(g, protected=["u"])
    composite = next(e for e in c.graph.edges() if e.members)
    assert not composite.interdictable
    with pytest.raises(GraphError):
        c.resolve_fix(composite.id, g)


def test_yen_orders_paths_and_handles_multiple_sources() -> None:
    g = build(
        [
            ("a", "GenericAll", "x", 1),
            ("x", "GenericAll", "da", 1),
            ("a", "AdminTo", "y", 1),
            ("y", "AdminTo", "da", 3),
            ("b", "GenericAll", "da", 5),
            ("a", "MemberOf", "x", 4),
        ],
        tier_zero=["da"],
        users=["a", "b"],
    )
    paths = k_shortest_paths(g, ["a", "b"], T0_ID, 10, effort)
    assert [p.cost for p in paths] == [2.0, 4.0, 5.0, 5.0]
    assert paths[0].edges == ("GenericAll:a->x", "GenericAll:x->da", f"TierZero:da->{T0_ID}")
    assert paths[0].nodes == ("a", "x", "da", T0_ID)
    assert {p.source for p in paths} == {"a", "b"}
    assert len({p.edges for p in paths}) == len(paths)
    assert k_shortest_paths(g, ["a"], T0_ID, 1, effort)[0].cost == 2.0
    with pytest.raises(GraphError):
        k_shortest_paths(g, ["a"], T0_ID, 0, effort)
    with pytest.raises(GraphError):
        shortest_path(g, [], T0_ID, effort)


def test_unreachable_target_gives_no_paths() -> None:
    g = build([("a", "GenericAll", "x")], tier_zero=["da"], users=["a"])
    assert shortest_path(g, ["a"], T0_ID, effort) is None
    assert k_shortest_paths(g, ["a"], T0_ID, 3, effort) == []


def test_invalid_weight_raises() -> None:
    g = build([("a", "GenericAll", "da")], tier_zero=["da"], users=["a"])
    with pytest.raises(GraphError):
        shortest_path(g, ["a"], T0_ID, lambda e: -1.0)
    with pytest.raises(GraphError):
        shortest_path(g, ["a"], T0_ID, lambda e: math.inf)


def test_min_cut_known_answer_and_respects_locks() -> None:
    rows = [
        ("a", "GenericAll", "x", 1, 5),
        ("b", "GenericAll", "x", 1, 5),
        ("x", "AdminTo", "da", 1, 3),
        ("a", "WriteDacl", "da", 1, 2),
    ]
    g = build(rows, tier_zero=["da"], users=["a", "b"])
    cut = min_cut(g, ["a", "b"])
    assert cut.feasible and cut.cost == 5.0
    assert set(cut.edges) == {"AdminTo:x->da", "WriteDacl:a->da"}
    locked = build(rows, tier_zero=["da"], users=["a", "b"], locked=["AdminTo:x->da"])
    cut2 = min_cut(locked, ["a", "b"])
    assert "AdminTo:x->da" not in cut2.edges
    assert set(cut2.edges) == {"GenericAll:a->x", "GenericAll:b->x", "WriteDacl:a->da"}
    assert cut2.cost == 12.0


def test_min_cut_infeasible_and_errors() -> None:
    g = build(
        [("a", "GenericAll", "da")], tier_zero=["da"], users=["a"], unremovable=["GenericAll:a->da"]
    )
    cut = min_cut(g, ["a"])
    assert not cut.feasible and cut.edges == () and math.isinf(cut.cost)
    with pytest.raises(GraphError):
        min_cut(g, [])
    with pytest.raises(GraphError):
        min_cut(g, ["a"], target="nope")
    with pytest.raises(GraphError):
        min_cut(g, ["a"], capacity=lambda e: -1.0)


def test_min_cut_when_already_disconnected_is_empty() -> None:
    g = build([("a", "GenericAll", "x")], tier_zero=["da"], users=["a"])
    cut = min_cut(g, ["a"])
    assert cut.feasible and cut.edges == () and cut.cost == 0.0
