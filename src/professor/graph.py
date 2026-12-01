"""Core typed graph model (BUILD_PLAN §5.1), backed by a rustworkx directed multigraph.

Nodes and edges are frozen dataclasses keyed by stable string ids. All iteration orders are
insertion orders, so every algorithm that walks the graph is deterministic.
"""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from enum import StrEnum

import rustworkx as rx

from professor.errors import GraphError
from professor.kinds import PRINCIPAL_KINDS, T0_ID, TIER_ZERO_EDGE_KIND


class Source(StrEnum):
    """Where a node came from."""

    AD = "ad"
    ENTRA = "entra"
    OPENGRAPH = "opengraph"
    VIRTUAL = "virtual"


@dataclass(frozen=True, slots=True)
class CostVector:
    """Attacker-side cost of walking one edge (or a chain of edges).

    ``effort`` and ``noise`` are non-negative scores. ``risk`` is ``1 - reliability``: the chance
    a single step fails. The model scalarizes over ``(effort, noise, risk)`` (BUILD_PLAN §5.3),
    so all three components add along a path, which keeps chain contraction exact.
    """

    effort: float = 1.0
    noise: float = 1.0
    risk: float = 0.0

    def __post_init__(self) -> None:
        if self.effort < 0 or self.noise < 0 or self.risk < 0:
            raise GraphError(f"cost components must be non-negative: {self}")

    @classmethod
    def from_reliability(cls, effort: float, noise: float, reliability: float) -> "CostVector":
        """Build a single-step cost from a reliability in ``(0, 1]``."""
        if not 0.0 < reliability <= 1.0:
            raise GraphError(f"reliability must be in (0, 1], got {reliability}")
        return cls(effort, noise, 1.0 - reliability)

    @property
    def reliability(self) -> float:
        """``1 - risk``; only meaningful for single steps."""
        return 1.0 - self.risk

    def __add__(self, other: "CostVector") -> "CostVector":
        return CostVector(
            self.effort + other.effort, self.noise + other.noise, self.risk + other.risk
        )


ZERO_COST = CostVector(effort=0.0, noise=0.0, risk=0.0)


@dataclass(frozen=True, slots=True)
class Node:
    """A principal or object in the identity graph."""

    id: str
    kinds: tuple[str, ...]
    name: str
    tier_zero: bool = False
    enabled: bool = True
    source: Source = Source.AD

    @property
    def kind(self) -> str:
        """The primary kind (first entry of :attr:`kinds`)."""
        return self.kinds[0] if self.kinds else "Base"

    @property
    def is_principal(self) -> bool:
        """Whether the node is a user, computer or Entra identity."""
        return any(k in PRINCIPAL_KINDS for k in self.kinds)


@dataclass(frozen=True, slots=True)
class Edge:
    """A directed attack step ``src -> dst``.

    ``members`` lists the original edge ids folded into this edge by contraction; it is empty
    for edges that came straight from ingest.
    """

    id: str
    kind: str
    src: str
    dst: str
    removable: bool = True
    locked: bool = False
    cost: CostVector = field(default_factory=CostVector)
    removal_cost: float = 1.0
    detectable: bool = False
    confirmed: bool | None = None
    members: tuple[str, ...] = ()

    @property
    def interdictable(self) -> bool:
        """Whether the defender may remove this edge (removable and not vetoed)."""
        return self.removable and not self.locked


def make_edge_id(kind: str, src: str, dst: str) -> str:
    """Build the canonical edge id ``kind:src->dst``."""
    return f"{kind}:{src}->{dst}"


class Graph:
    """Directed multigraph of :class:`Node` and :class:`Edge` objects.

    Lookups by id are O(1). Iteration follows insertion order.
    """

    __slots__ = ("_edge_index", "_g", "_node_index")

    def __init__(self) -> None:
        self._g: rx.PyDiGraph[Node, Edge] = rx.PyDiGraph(multigraph=True)
        self._node_index: dict[str, int] = {}
        self._edge_index: dict[str, int] = {}

    # ----------------------------------------------------------------- construction
    def add_node(self, node: Node) -> None:
        """Add ``node``. Raises :class:`GraphError` if the id already exists."""
        if node.id in self._node_index:
            raise GraphError(f"duplicate node id: {node.id}")
        self._node_index[node.id] = self._g.add_node(node)

    def add_edge(self, edge: Edge) -> None:
        """Add ``edge``. Raises :class:`GraphError` on unknown endpoints or a duplicate id."""
        if edge.id in self._edge_index:
            raise GraphError(f"duplicate edge id: {edge.id}")
        try:
            s, d = self._node_index[edge.src], self._node_index[edge.dst]
        except KeyError as exc:
            raise GraphError(f"edge {edge.id} references unknown node {exc.args[0]}") from exc
        self._edge_index[edge.id] = self._g.add_edge(s, d, edge)

    def replace_edge(self, edge: Edge) -> None:
        """Swap the payload of an existing edge with the same id, src and dst."""
        idx = self._edge_idx(edge.id)
        old = self._g.get_edge_data_by_index(idx)
        if (old.src, old.dst) != (edge.src, edge.dst):
            raise GraphError(f"replace_edge cannot move edge {edge.id}")
        self._g.update_edge_by_index(idx, edge)

    def replace_node(self, node: Node) -> None:
        """Swap the payload of an existing node with the same id."""
        self._g[self._node_idx(node.id)] = node

    def remove_edge(self, edge_id: str) -> None:
        """Remove one edge by id."""
        self._g.remove_edge_from_index(self._edge_idx(edge_id))
        del self._edge_index[edge_id]

    def copy(self) -> "Graph":
        """Return an independent copy. O(V + E)."""
        return self.subgraph(self._node_index.keys())

    def subgraph(self, node_ids: Iterable[str]) -> "Graph":
        """Return the induced subgraph on ``node_ids``, keeping insertion order. O(V + E)."""
        keep = set(node_ids)
        out = Graph()
        for node in self.nodes():
            if node.id in keep:
                out.add_node(node)
        for edge in self.edges():
            if edge.src in keep and edge.dst in keep:
                out.add_edge(edge)
        return out

    def without_edges(self, edge_ids: Iterable[str]) -> "Graph":
        """Return a copy with the given edges removed. O(V + E)."""
        drop = set(edge_ids)
        out = Graph()
        for node in self.nodes():
            out.add_node(node)
        for edge in self.edges():
            if edge.id not in drop:
                out.add_edge(edge)
        return out

    # ----------------------------------------------------------------------- queries
    def _node_idx(self, node_id: str) -> int:
        try:
            return self._node_index[node_id]
        except KeyError as exc:
            raise GraphError(f"unknown node: {node_id}") from exc

    def _edge_idx(self, edge_id: str) -> int:
        try:
            return self._edge_index[edge_id]
        except KeyError as exc:
            raise GraphError(f"unknown edge: {edge_id}") from exc

    def has_node(self, node_id: str) -> bool:
        """Whether a node with this id exists."""
        return node_id in self._node_index

    def has_edge(self, edge_id: str) -> bool:
        """Whether an edge with this id exists."""
        return edge_id in self._edge_index

    def node(self, node_id: str) -> Node:
        """Return the node with this id."""
        return self._g[self._node_idx(node_id)]

    def edge(self, edge_id: str) -> Edge:
        """Return the edge with this id."""
        return self._g.get_edge_data_by_index(self._edge_idx(edge_id))

    def nodes(self) -> list[Node]:
        """All nodes in insertion order."""
        return [self._g[i] for i in self._node_index.values()]

    def edges(self) -> list[Edge]:
        """All edges in insertion order."""
        return [self._g.get_edge_data_by_index(i) for i in self._edge_index.values()]

    def node_ids(self) -> list[str]:
        """All node ids in insertion order."""
        return list(self._node_index)

    def edge_ids(self) -> list[str]:
        """All edge ids in insertion order."""
        return list(self._edge_index)

    def out_edges(self, node_id: str) -> list[Edge]:
        """Edges leaving ``node_id``, in insertion order."""
        idx = self._node_idx(node_id)
        edges = [(e, self._g.get_edge_data_by_index(e)) for e in self._g.out_edge_indices(idx)]
        return [data for _, data in sorted(edges, key=lambda t: t[0])]

    def in_edges(self, node_id: str) -> list[Edge]:
        """Edges entering ``node_id``, in insertion order."""
        idx = self._node_idx(node_id)
        edges = [(e, self._g.get_edge_data_by_index(e)) for e in self._g.in_edge_indices(idx)]
        return [data for _, data in sorted(edges, key=lambda t: t[0])]

    @property
    def num_nodes(self) -> int:
        """Number of nodes."""
        return len(self._node_index)

    @property
    def num_edges(self) -> int:
        """Number of edges."""
        return len(self._edge_index)

    def __contains__(self, node_id: object) -> bool:
        return node_id in self._node_index

    def __iter__(self) -> Iterator[Node]:
        return iter(self.nodes())

    def __len__(self) -> int:
        return self.num_nodes

    def tier_zero_ids(self) -> list[str]:
        """Ids of Tier Zero nodes, excluding the virtual sink."""
        return [n.id for n in self.nodes() if n.tier_zero and n.id != T0_ID]

    def principal_ids(self) -> list[str]:
        """Ids of enabled, non-Tier-Zero principals: the default attacker start set."""
        return [n.id for n in self.nodes() if n.is_principal and n.enabled and not n.tier_zero]

    def ancestors(self, node_id: str) -> set[str]:
        """Ids of every node with a directed path to ``node_id`` (excluding itself). O(V + E)."""
        idx = self._node_idx(node_id)
        return {self._g[i].id for i in rx.ancestors(self._g, idx)}

    def descendants(self, node_id: str) -> set[str]:
        """Ids of every node reachable from ``node_id`` (excluding itself). O(V + E)."""
        idx = self._node_idx(node_id)
        return {self._g[i].id for i in rx.descendants(self._g, idx)}

    @property
    def rx(self) -> "rx.PyDiGraph[Node, Edge]":
        """The underlying rustworkx graph (read-only use only)."""
        return self._g

    def index_of(self, node_id: str) -> int:
        """The rustworkx index of ``node_id``."""
        return self._node_idx(node_id)


def with_super_sink(graph: Graph) -> Graph:
    """Return a copy of ``graph`` with virtual node ``T0`` and a zero-cost, non-removable
    ``TierZero`` edge from every Tier Zero node to it (BUILD_PLAN §5.1). Idempotent. O(V + E).
    """
    out = graph.copy()
    if out.has_node(T0_ID):
        return out
    out.add_node(Node(T0_ID, ("TierZero",), "Tier Zero", tier_zero=True, source=Source.VIRTUAL))
    for tz in graph.tier_zero_ids():
        out.add_edge(
            Edge(
                id=make_edge_id(TIER_ZERO_EDGE_KIND, tz, T0_ID),
                kind=TIER_ZERO_EDGE_KIND,
                src=tz,
                dst=T0_ID,
                removable=False,
                cost=ZERO_COST,
                removal_cost=0.0,
            )
        )
    return out


def lock_edge(graph: Graph, edge_id: str) -> None:
    """Mark ``edge_id`` as vetoed (``locked=True``) in place."""
    graph.replace_edge(replace(graph.edge(edge_id), locked=True))
