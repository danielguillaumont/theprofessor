"""Prune a graph to the part that matters for attacks on Tier Zero (BUILD_PLAN §6.1 step 1)."""

from professor.errors import GraphError
from professor.graph import Graph, with_super_sink
from professor.kinds import T0_ID, TIER_ZERO_EDGE_KIND


def prune_to_tier_zero(graph: Graph) -> Graph:
    """Keep only nodes that can reach ``T0`` (reverse BFS from the sink), plus ``T0``.

    Adds the super-sink if missing. Also drops the out-edges of Tier Zero nodes other than their
    sink edge: once an attacker reaches any Tier Zero node they reach ``T0`` at zero cost through
    a non-removable edge, so later steps can never shorten a path or change a cut.
    Complexity O(V + E).
    """
    g = with_super_sink(graph)
    if not g.tier_zero_ids():
        raise GraphError("graph has no Tier Zero nodes; nothing to protect")
    keep = g.ancestors(T0_ID) | {T0_ID}
    pruned = g.subgraph(keep)
    drop = [
        e.id
        for e in pruned.edges()
        if pruned.node(e.src).tier_zero and e.kind != TIER_ZERO_EDGE_KIND and e.src != T0_ID
    ]
    for edge_id in drop:
        pruned.remove_edge(edge_id)
    return pruned


def nodes_reaching_tier_zero(graph: Graph) -> set[str]:
    """Ids of every node (excluding ``T0``) with a directed path to Tier Zero. O(V + E)."""
    g = with_super_sink(graph)
    return g.ancestors(T0_ID)
