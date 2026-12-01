"""Property tests for Moscow, cross-checked against NetworkX on random graphs."""

import itertools
import math

import networkx as nx
from hypothesis import given, settings

from professor.graph import Graph
from professor.kinds import T0_ID
from professor.moscow import (
    contract_memberof_chains,
    k_shortest_paths,
    min_cut,
    prune_to_tier_zero,
    shortest_path,
)
from tests.helpers import effort, random_graphs

SETTINGS = settings(max_examples=150, deadline=None, derandomize=True)


def _users(g: Graph) -> list[str]:
    return g.principal_ids()


def _nx_simple(g: Graph, sources: list[str]) -> nx.DiGraph:
    out = nx.DiGraph()
    out.add_nodes_from([*g.node_ids(), "__S__"])
    for e in g.edges():
        out.add_edge(e.src, e.dst, weight=e.cost.effort)
    for s in sources:
        out.add_edge("__S__", s, weight=0.0)
    return out


@SETTINGS
@given(random_graphs(multi=False))
def test_yen_matches_networkx_path_costs(g: Graph) -> None:
    sources = _users(g)
    ours = [p.cost for p in k_shortest_paths(g, sources, T0_ID, 6, effort)]
    ref_graph = _nx_simple(g, sources)
    if not nx.has_path(ref_graph, "__S__", T0_ID):
        assert ours == []
        return
    ref = [
        nx.path_weight(ref_graph, p, "weight")
        for p in itertools.islice(nx.shortest_simple_paths(ref_graph, "__S__", T0_ID, "weight"), 6)
    ]
    assert ours == ref


@SETTINGS
@given(random_graphs())
def test_yen_paths_are_simple_distinct_sorted_and_valid(g: Graph) -> None:
    sources = set(_users(g))
    paths = k_shortest_paths(g, sorted(sources), T0_ID, 8, effort)
    assert [p.cost for p in paths] == sorted(p.cost for p in paths)
    assert len({p.edges for p in paths}) == len(paths)
    for p in paths:
        assert p.source in sources and p.nodes[-1] == T0_ID
        assert len(set(p.nodes)) == len(p.nodes)
        for eid, (a, b) in zip(p.edges, itertools.pairwise(p.nodes), strict=True):
            e = g.edge(eid)
            assert (e.src, e.dst) == (a, b)
        assert math.isclose(p.cost, sum(g.edge(e).cost.effort for e in p.edges))


def _nx_cut_value(g: Graph, sources: list[str]) -> float:
    big = sum(e.removal_cost for e in g.edges() if e.interdictable) + 1.0
    net = nx.DiGraph()
    net.add_nodes_from([*g.node_ids(), "__S__"])
    for e in g.edges():
        cap = e.removal_cost if e.interdictable else big
        prev = net.get_edge_data(e.src, e.dst, {"capacity": 0.0})["capacity"]
        net.add_edge(e.src, e.dst, capacity=prev + cap)
    for s in sources:
        net.add_edge("__S__", s, capacity=big)
    value = float(nx.maximum_flow_value(net, "__S__", T0_ID))
    return math.inf if value >= big else value


@SETTINGS
@given(random_graphs())
def test_min_cut_value_matches_networkx_and_disconnects(g: Graph) -> None:
    sources = _users(g)
    cut = min_cut(g, sources)
    ref = _nx_cut_value(g, sources)
    if math.isinf(ref):
        assert not cut.feasible
        return
    assert cut.feasible and math.isclose(cut.cost, ref, abs_tol=1e-9)
    assert all(g.edge(e).interdictable for e in cut.edges)
    # BUILD_PLAN §8: removing a min cut leaves no path to T0.
    assert shortest_path(g.without_edges(cut.edges), sources, T0_ID, effort) is None


@SETTINGS
@given(random_graphs())
def test_prune_and_contraction_preserve_costs_and_cuts(g: Graph) -> None:
    sources = _users(g)
    reduced = prune_to_tier_zero(g)
    kept = [s for s in sources if reduced.has_node(s)]
    contraction = contract_memberof_chains(reduced, protected=kept)
    small = contraction.graph
    for s in sources:
        full = shortest_path(g, [s], T0_ID, effort)
        if not small.has_node(s):
            assert full is None
            continue
        red = shortest_path(small, [s], T0_ID, effort)
        assert (full is None) == (red is None)
        if full is not None and red is not None:
            assert math.isclose(full.cost, red.cost)
            # Expanded path is a real path in the original graph with the same cost.
            expanded = contraction.expand(red.edges)
            assert math.isclose(sum(g.edge(e).cost.effort for e in expanded), red.cost)
    if kept:
        a, b = min_cut(g, sources), min_cut(small, kept)
        assert a.feasible == b.feasible
        if a.feasible:
            assert math.isclose(a.cost, b.cost)
            fixes = {contraction.resolve_fix(e, reduced) for e in b.edges}
            assert shortest_path(g.without_edges(fixes), sources, T0_ID, effort) is None


@SETTINGS
@given(random_graphs())
def test_same_input_same_output(g: Graph) -> None:
    sources = _users(g)
    assert k_shortest_paths(g, sources, T0_ID, 5, effort) == k_shortest_paths(
        g.copy(), sources, T0_ID, 5, effort
    )
    assert min_cut(g, sources) == min_cut(g.copy(), sources)
