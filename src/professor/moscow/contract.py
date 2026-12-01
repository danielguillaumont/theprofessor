"""Contract MemberOf chains that contain no decision point (BUILD_PLAN §6.1 step 2).

A group ``g`` is a pass-through when its only in-edge and only out-edge are both membership
edges, it is not Tier Zero and it is not protected (attacker start nodes, ``T0``). Every path
that enters ``g`` must leave it the same way, so a chain ``u -> g1 -> ... -> gk -> w`` can be
replaced by one edge ``u -> w`` without changing any path cost or any cut value:

* cost: the component-wise sum of the chain's cost vectors (all components are additive);
* removal: cutting the chain anywhere breaks it, so the composite is interdictable when any
  member is, at the cheapest interdictable member's removal cost.

The mapping back to original edges is kept so plans always name real edges.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from professor.errors import GraphError
from professor.graph import ZERO_COST, Edge, Graph
from professor.kinds import T0_ID

MEMBERSHIP_KINDS = frozenset({"MemberOf", "AZMemberOf"})


@dataclass(frozen=True, slots=True)
class Contraction:
    """A contracted graph plus the map from composite edge ids to original edge ids."""

    graph: Graph
    expansion: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    removed_nodes: tuple[str, ...] = ()

    def originals(self, edge_id: str) -> tuple[str, ...]:
        """Original edge ids behind ``edge_id`` (itself if it was not contracted)."""
        return self.expansion.get(edge_id, (edge_id,))

    def expand(self, edge_ids: Iterable[str]) -> list[str]:
        """Flatten a sequence of (possibly composite) edge ids into original ids, in order."""
        return [orig for e in edge_ids for orig in self.originals(e)]

    def resolve_fix(self, edge_id: str, original: Graph) -> str:
        """The original edge to remove when a plan cuts ``edge_id``: the cheapest
        interdictable member (ties broken by chain order)."""
        members = [original.edge(e) for e in self.originals(edge_id)]
        options = [e for e in members if e.interdictable]
        if not options:
            raise GraphError(f"edge {edge_id} has no interdictable member")
        return min(options, key=lambda e: e.removal_cost).id


def _passthrough(graph: Graph, protected: set[str]) -> set[str]:
    out: set[str] = set()
    for node in graph.nodes():
        if node.id in protected or node.tier_zero:
            continue
        ins, outs = graph.in_edges(node.id), graph.out_edges(node.id)
        if len(ins) != 1 or len(outs) != 1:
            continue
        if ins[0].kind in MEMBERSHIP_KINDS and outs[0].kind in MEMBERSHIP_KINDS:
            out.add(node.id)
    return out


def _merge(chain: list[Edge], members: tuple[str, ...]) -> Edge:
    cost = ZERO_COST
    for e in chain:
        cost = cost + e.cost
    live = [e for e in chain if e.interdictable]
    confirmed = [e.confirmed for e in chain]
    return Edge(
        id=f"{chain[0].kind}:{chain[0].src}->{chain[-1].dst}~via:{chain[0].dst}",
        kind=chain[0].kind,
        src=chain[0].src,
        dst=chain[-1].dst,
        removable=bool(live),
        locked=False,
        cost=cost,
        removal_cost=min((e.removal_cost for e in live), default=0.0),
        detectable=any(e.detectable for e in chain),
        confirmed=(
            False if False in confirmed else True if all(c is True for c in confirmed) else None
        ),
        members=members,
    )


def contract_memberof_chains(graph: Graph, protected: Iterable[str] = ()) -> Contraction:
    """Contract every maximal pass-through MemberOf chain. O(V + E).

    ``protected`` nodes (typically the attacker start set) are never removed. Chains that would
    close into a self-loop are left alone.
    """
    guard = {T0_ID, *protected}
    through = _passthrough(graph, guard)
    if not through:
        return Contraction(graph.copy())
    expansion: dict[str, tuple[str, ...]] = {}
    new_edges: list[Edge] = []
    consumed_edges: set[str] = set()
    removed: set[str] = set()
    for edge in graph.edges():
        if edge.src in through or edge.dst not in through:
            continue
        chain, seen = [edge], {edge.src}
        while chain[-1].dst in through and chain[-1].dst not in seen:
            seen.add(chain[-1].dst)
            chain.append(graph.out_edges(chain[-1].dst)[0])
        if chain[-1].dst in through or chain[-1].dst == edge.src:
            continue  # cycle of pass-through groups, or a chain that loops back to its start
        members = tuple(m for e in chain for m in (e.members or (e.id,)))
        merged = _merge(chain, members)
        expansion[merged.id] = members
        new_edges.append(merged)
        consumed_edges.update(e.id for e in chain)
        removed.update(e.dst for e in chain[:-1])

    out = Graph()
    for node in graph.nodes():
        if node.id not in removed:
            out.add_node(node)
    for edge in graph.edges():
        if edge.id not in consumed_edges and edge.src not in removed and edge.dst not in removed:
            out.add_edge(edge)
    for edge in new_edges:
        out.add_edge(edge)
    return Contraction(out, expansion, tuple(n for n in graph.node_ids() if n in removed))
