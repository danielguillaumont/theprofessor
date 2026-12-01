"""Minimum-cost edge cut separating the attacker start set from Tier Zero (BUILD_PLAN §6.1 step 4).

Capacities are removal costs. Edges the defender may not touch (not removable, vetoed, or the
virtual ``TierZero`` sink edges) get infinite capacity. A super-source links to every start
node with infinite capacity. Max flow uses Dinic's algorithm; the returned cut is the set of
edges leaving the residual-reachable side, which is the canonical (source-minimal) min cut, so
the answer is deterministic.
"""

import math
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from professor.errors import GraphError
from professor.graph import Edge, Graph
from professor.kinds import T0_ID

_EPS = 1e-9


@dataclass(frozen=True, slots=True)
class CutResult:
    """Edges to remove, their total removal cost, and whether a finite cut exists."""

    edges: tuple[str, ...]
    cost: float
    feasible: bool


def removal_capacity(edge: Edge) -> float:
    """Default capacity: removal cost if the defender may remove the edge, else infinity."""
    return edge.removal_cost if edge.interdictable else math.inf


class _Dinic:
    def __init__(self, n: int) -> None:
        self.n = n
        self.to: list[int] = []
        self.cap: list[float] = []
        self.adj: list[list[int]] = [[] for _ in range(n)]

    def add(self, u: int, v: int, c: float) -> int:
        self.adj[u].append(len(self.to))
        self.to.append(v)
        self.cap.append(c)
        self.adj[v].append(len(self.to))
        self.to.append(u)
        self.cap.append(0.0)
        return len(self.to) - 2

    def _bfs(self, s: int, t: int) -> list[int] | None:
        level = [-1] * self.n
        level[s] = 0
        q = deque([s])
        while q:
            u = q.popleft()
            for a in self.adj[u]:
                if self.cap[a] > _EPS and level[self.to[a]] < 0:
                    level[self.to[a]] = level[u] + 1
                    q.append(self.to[a])
        return level if level[t] >= 0 else None

    def max_flow(self, s: int, t: int, limit: float) -> float:
        flow = 0.0
        while flow < limit:
            level = self._bfs(s, t)
            if level is None:
                break
            it = [0] * self.n
            while True:
                pushed = self._dfs(s, t, limit - flow, level, it)
                if pushed <= _EPS:
                    break
                flow += pushed
                if flow >= limit:
                    return flow
        return flow

    def _dfs(self, s: int, t: int, f: float, level: list[int], it: list[int]) -> float:
        # Iterative augmenting-path search on the level graph.
        stack: list[int] = []  # arc indices along the current path
        u = s
        while True:
            if u == t:
                push = min([f, *(self.cap[a] for a in stack)])
                for a in stack:
                    self.cap[a] -= push
                    self.cap[a ^ 1] += push
                return push
            advanced = False
            while it[u] < len(self.adj[u]):
                a = self.adj[u][it[u]]
                v = self.to[a]
                if self.cap[a] > _EPS and level[v] == level[u] + 1:
                    stack.append(a)
                    u = v
                    advanced = True
                    break
                it[u] += 1
            if advanced:
                continue
            if not stack:
                return 0.0
            level[u] = -1  # dead end: prune
            a = stack.pop()
            u = self.to[a ^ 1]
            it[u] += 1

    def reachable(self, s: int) -> set[int]:
        seen, q = {s}, deque([s])
        while q:
            u = q.popleft()
            for a in self.adj[u]:
                if self.cap[a] > _EPS and self.to[a] not in seen:
                    seen.add(self.to[a])
                    q.append(self.to[a])
        return seen


def min_cut(
    graph: Graph,
    sources: Iterable[str],
    target: str = T0_ID,
    capacity: Callable[[Edge], float] = removal_capacity,
) -> CutResult:
    """Minimum-capacity set of edges whose removal disconnects every source from ``target``.

    Returns ``feasible=False`` (and no edges) when some source reaches the target using only
    infinite-capacity edges. Complexity O(V² E) worst case (Dinic).
    """
    ids = graph.node_ids()
    index = {n: i for i, n in enumerate(ids)}
    src_idx = sorted({index[s] for s in sources if s in index})
    if not src_idx:
        raise GraphError("no attacker start nodes in graph")
    if target not in index:
        raise GraphError(f"unknown target {target}")
    edges = graph.edges()
    caps = [capacity(e) for e in edges]
    for e, c in zip(edges, caps, strict=True):
        if c < 0 or math.isnan(c):
            raise GraphError(f"edge {e.id} has invalid capacity {c}")
    big = float(sum(c for c in caps if math.isfinite(c))) + 1.0
    super_s = len(ids)
    net = _Dinic(len(ids) + 1)
    for e, c in zip(edges, caps, strict=True):
        net.add(index[e.src], index[e.dst], c if math.isfinite(c) else big)
    for s in src_idx:
        net.add(super_s, s, big)
    flow = net.max_flow(super_s, index[target], big)
    if flow >= big - _EPS:
        return CutResult((), math.inf, feasible=False)
    side = net.reachable(super_s)
    chosen = [
        (e, c)
        for e, c in zip(edges, caps, strict=True)
        if index[e.src] in side and index[e.dst] not in side
    ]
    return CutResult(tuple(e.id for e, _ in chosen), float(sum(c for _, c in chosen)), True)
