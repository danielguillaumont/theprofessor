"""Integer-indexed weighted adjacency view of a :class:`Graph` and a deterministic Dijkstra.

Path algorithms run many shortest-path queries with edges or nodes temporarily blocked
(Yen's spur paths, attacker best responses). This view is built once per weight function and
answers those queries without copying the graph.

Ties are broken by node insertion order and then edge insertion order, so results are
deterministic for a given graph.
"""

import heapq
import math
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass

from professor.errors import GraphError
from professor.graph import Edge, Graph

WeightFn = Callable[[Edge], float]


@dataclass(frozen=True, slots=True)
class Path:
    """A path as original edge ids, the node sequence it visits, and its total weight."""

    edges: tuple[str, ...]
    nodes: tuple[str, ...]
    cost: float

    @property
    def source(self) -> str:
        """First node of the path."""
        return self.nodes[0]


class WeightedView:
    """Adjacency lists ``node -> [(edge_pos, dst, weight)]`` over a fixed weight function.

    Building the view is O(V + E). Weights must be finite and non-negative.
    """

    __slots__ = ("edge_dst", "edge_ids", "edge_src", "edge_w", "index", "node_ids", "out")

    def __init__(self, graph: Graph, weight: WeightFn) -> None:
        self.node_ids: list[str] = graph.node_ids()
        self.index: dict[str, int] = {n: i for i, n in enumerate(self.node_ids)}
        self.edge_ids: list[str] = []
        self.edge_src: list[int] = []
        self.edge_dst: list[int] = []
        self.edge_w: list[float] = []
        self.out: list[list[tuple[int, int, float]]] = [[] for _ in self.node_ids]
        for edge in graph.edges():
            w = float(weight(edge))
            if not math.isfinite(w) or w < 0:
                raise GraphError(f"edge {edge.id} has invalid weight {w}")
            pos = len(self.edge_ids)
            self.edge_ids.append(edge.id)
            s = self.index[edge.src]
            d = self.index[edge.dst]
            self.edge_src.append(s)
            self.edge_dst.append(d)
            self.edge_w.append(w)
            self.out[s].append((pos, d, w))

    def node_index(self, node_id: str) -> int:
        """Integer index of ``node_id``."""
        try:
            return self.index[node_id]
        except KeyError as exc:
            raise GraphError(f"unknown node: {node_id}") from exc

    def dijkstra(
        self,
        sources: Iterable[int],
        target: int,
        *,
        blocked_edges: Collection[int] = (),
        blocked_nodes: Collection[int] = (),
        extra: dict[int, float] | None = None,
    ) -> tuple[float, list[int], int] | None:
        """Cheapest path from any of ``sources`` to ``target``.

        Returns ``(cost, edge positions, source index)`` or ``None`` when unreachable.
        ``extra`` adds a per-edge surcharge (partial interdiction). O((V + E) log V).
        """
        dist: dict[int, float] = {}
        pred: dict[int, int] = {}
        heap: list[tuple[float, int]] = []
        for s in sorted(set(sources)):
            if s not in blocked_nodes:
                dist[s] = 0.0
                heap.append((0.0, s))
        heapq.heapify(heap)
        done: set[int] = set()
        while heap:
            d, u = heapq.heappop(heap)
            if u in done:
                continue
            done.add(u)
            if u == target:
                edges: list[int] = []
                while u in pred:
                    pos = pred[u]
                    edges.append(pos)
                    u = self.edge_src[pos]
                edges.reverse()
                return d, edges, u
            for pos, v, w in self.out[u]:
                if v in done or v in blocked_nodes or pos in blocked_edges:
                    continue
                nd = d + w + (extra.get(pos, 0.0) if extra else 0.0)
                if nd < dist.get(v, math.inf):
                    dist[v] = nd
                    pred[v] = pos
                    heapq.heappush(heap, (nd, v))
        return None

    def to_path(self, edge_positions: list[int], source: int, cost: float) -> Path:
        """Convert edge positions into a :class:`Path`."""
        nodes = [self.node_ids[source]]
        nodes += [self.node_ids[self.edge_dst[pos]] for pos in edge_positions]
        return Path(tuple(self.edge_ids[p] for p in edge_positions), tuple(nodes), cost)

    def reachable_to(self, target: int) -> set[int]:
        """Indices of nodes with a path to ``target`` (including it). O(V + E)."""
        rev: list[list[int]] = [[] for _ in self.node_ids]
        for u, adj in enumerate(self.out):
            for _, v, _ in adj:
                rev[v].append(u)
        seen, stack = {target}, [target]
        while stack:
            for u in rev[stack.pop()]:
                if u not in seen:
                    seen.add(u)
                    stack.append(u)
        return seen
