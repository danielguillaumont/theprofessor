import pytest

from professor.errors import GraphError
from professor.graph import CostVector, Edge, Graph, Node, make_edge_id, with_super_sink
from professor.kinds import T0_ID, TIER_ZERO_EDGE_KIND


def _graph() -> Graph:
    g = Graph()
    g.add_node(Node("u1", ("User",), "alice"))
    g.add_node(Node("u2", ("User",), "bob", enabled=False))
    g.add_node(Node("g1", ("Group",), "helpdesk"))
    g.add_node(Node("da", ("Group",), "domain admins", tier_zero=True))
    g.add_edge(Edge(make_edge_id("MemberOf", "u1", "g1"), "MemberOf", "u1", "g1"))
    g.add_edge(Edge(make_edge_id("GenericAll", "g1", "da"), "GenericAll", "g1", "da"))
    return g


def test_lookups_and_order() -> None:
    g = _graph()
    assert g.node_ids() == ["u1", "u2", "g1", "da"]
    assert [e.kind for e in g.edges()] == ["MemberOf", "GenericAll"]
    assert g.node("g1").name == "helpdesk"
    assert g.edge("GenericAll:g1->da").dst == "da"
    assert [e.dst for e in g.out_edges("u1")] == ["g1"]
    assert [e.src for e in g.in_edges("da")] == ["g1"]
    assert g.num_nodes == 4 and g.num_edges == 2 and len(g) == 4
    assert "u1" in g and "zz" not in g


def test_principals_and_tier_zero() -> None:
    g = _graph()
    assert g.tier_zero_ids() == ["da"]
    assert g.principal_ids() == ["u1"]  # u2 disabled, groups are not principals


def test_duplicate_and_unknown_raise() -> None:
    g = _graph()
    with pytest.raises(GraphError):
        g.add_node(Node("u1", ("User",), "dup"))
    with pytest.raises(GraphError):
        g.add_edge(Edge("x", "MemberOf", "u1", "nope"))
    with pytest.raises(GraphError):
        g.add_edge(Edge("MemberOf:u1->g1", "MemberOf", "u1", "g1"))
    with pytest.raises(GraphError):
        g.node("nope")
    with pytest.raises(GraphError):
        g.edge("nope")


def test_super_sink_is_idempotent_and_zero_cost() -> None:
    g = with_super_sink(_graph())
    assert g.has_node(T0_ID)
    sink = g.edge(make_edge_id(TIER_ZERO_EDGE_KIND, "da", T0_ID))
    assert not sink.removable and sink.cost.effort == 0 and sink.cost.noise == 0
    assert with_super_sink(g).num_edges == g.num_edges


def test_ancestors_descendants_subgraph_and_copy() -> None:
    g = _graph()
    assert g.ancestors("da") == {"u1", "g1"}
    assert g.descendants("u1") == {"g1", "da"}
    sub = g.subgraph(["u1", "g1"])
    assert sub.node_ids() == ["u1", "g1"] and sub.num_edges == 1
    c = g.without_edges(["MemberOf:u1->g1"])
    assert c.num_edges == 1 and g.num_edges == 2


def test_replace_and_remove_edge() -> None:
    g = _graph()
    e = g.edge("MemberOf:u1->g1")
    g.replace_edge(Edge(e.id, e.kind, e.src, e.dst, locked=True))
    assert g.edge(e.id).locked and not g.edge(e.id).interdictable
    with pytest.raises(GraphError):
        g.replace_edge(Edge(e.id, e.kind, "u2", e.dst))
    g.remove_edge(e.id)
    assert not g.has_edge(e.id)


def test_cost_vector_validation() -> None:
    with pytest.raises(GraphError):
        CostVector(effort=-1)
    with pytest.raises(GraphError):
        CostVector(risk=-0.1)
    with pytest.raises(GraphError):
        CostVector.from_reliability(1, 1, 0)
    c = CostVector.from_reliability(1, 2, 0.75) + CostVector.from_reliability(2, 1, 0.5)
    assert c == CostVector(3, 3, 0.75)
    assert CostVector(1, 1, 0.25).reliability == 0.75
