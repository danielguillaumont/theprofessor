"""Heist engine for the public demo site. Runs in the browser under Pyodide.

This is a stdlib-only port of the server's re-planning path, applied to a snapshot of the
priced Royal Mint planning graph (``site-public/data/royal-mint.json``):

* per-persona cheapest route to ``T0``: ``professor.moscow.view.WeightedView.dijkstra``, with
  the same tie-breaking (node order, then edge order);
* counterplay codenames: ``professor.solver.counterplay.apply_fix``;
* containment: ``professor.moscow.cut.min_cut`` (Dinic, canonical source-side cut);
* exposure: ``professor.metrics.exposure``.

It cannot use rustworkx or OR-Tools, so it only re-plans. Budget solves on the site are
recorded runs of the real solver. ``tests/conformance`` checks this module against the live
API under CPython, and ``web/scripts/conformance.mjs`` checks it again under Pyodide.
"""

from __future__ import annotations

import heapq
import json
import math
from collections import deque
from typing import Any

T0 = "T0"
_EPS = 1e-9


class Snapshot:
    """The planning graph: nodes and edges in server order, with per-persona edge weights."""

    def __init__(self, doc: dict[str, Any]) -> None:
        self.doc = doc
        self.persona_keys: list[str] = [p["key"] for p in doc["personas"]]
        self.codenames: list[str] = list(doc["codenames"])
        self.contained: str = doc["contained"]
        self.node_ids: list[str] = [n["id"] for n in doc["nodes"]]
        self.index = {n: i for i, n in enumerate(self.node_ids)}
        self.edges: list[dict[str, Any]] = doc["edges"]
        self.edge_pos = {e["id"]: i for i, e in enumerate(self.edges)}
        self.src = [self.index[e["src"]] for e in self.edges]
        self.dst = [self.index[e["dst"]] for e in self.edges]
        self.starts: list[str] = doc["starts"]
        self.principals: list[str] = doc["principals"]
        self.t0 = self.index[T0]

    def weight(self, persona: str, pos: int) -> float:
        return float(self.edges[pos]["w"][persona])


def codename(snap: Snapshot, index: int) -> str:
    if index == 0:
        return "Plan A"
    names = snap.codenames
    base = names[(index - 1) % len(names)]
    lap = (index - 1) // len(names)
    return f"Plan {base}" + (f" {lap + 1}" if lap else "")


def _dijkstra(snap: Snapshot, persona: str, removed: set[int]) -> dict[str, Any] | None:
    out: list[list[tuple[int, int, float]]] = [[] for _ in snap.node_ids]
    for pos in range(len(snap.edges)):
        if pos not in removed:
            out[snap.src[pos]].append((pos, snap.dst[pos], snap.weight(persona, pos)))
    sources = sorted({snap.index[s] for s in snap.starts if s in snap.index})
    if not sources:
        return None
    dist: dict[int, float] = {}
    pred: dict[int, int] = {}
    heap: list[tuple[float, int]] = []
    for s in sources:
        dist[s] = 0.0
        heap.append((0.0, s))
    heapq.heapify(heap)
    done: set[int] = set()
    while heap:
        d, u = heapq.heappop(heap)
        if u in done:
            continue
        done.add(u)
        if u == snap.t0:
            edges: list[int] = []
            while u in pred:
                pos = pred[u]
                edges.append(pos)
                u = snap.src[pos]
            edges.reverse()
            nodes = [snap.node_ids[u]] + [snap.node_ids[snap.dst[p]] for p in edges]
            cost = float(sum(snap.weight(persona, p) for p in edges))
            return {"edges": [snap.edges[p]["id"] for p in edges], "nodes": nodes, "cost": cost}
        for pos, v, w in out[u]:
            if v in done:
                continue
            nd = d + w
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                pred[v] = pos
                heapq.heappush(heap, (nd, v))
    return None


class _Dinic:
    def __init__(self, n: int) -> None:
        self.n = n
        self.to: list[int] = []
        self.cap: list[float] = []
        self.adj: list[list[int]] = [[] for _ in range(n)]

    def add(self, u: int, v: int, c: float) -> None:
        self.adj[u].append(len(self.to))
        self.to.append(v)
        self.cap.append(c)
        self.adj[v].append(len(self.to))
        self.to.append(u)
        self.cap.append(0.0)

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
        stack: list[int] = []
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
            level[u] = -1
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


def _min_cut(snap: Snapshot, removed: set[int]) -> dict[str, Any]:
    live = [p for p in range(len(snap.edges)) if p not in removed]
    caps = [
        float(snap.edges[p]["removal_cost"]) if snap.edges[p]["interdictable"] else math.inf
        for p in live
    ]
    sources = sorted({snap.index[s] for s in snap.starts if s in snap.index})
    if not sources:
        return {"feasible": True, "edges": [], "cost": 0.0}
    big = float(sum(c for c in caps if math.isfinite(c))) + 1.0
    n = len(snap.node_ids)
    net = _Dinic(n + 1)
    for p, c in zip(live, caps, strict=True):
        net.add(snap.src[p], snap.dst[p], c if math.isfinite(c) else big)
    for s in sources:
        net.add(n, s, big)
    flow = net.max_flow(n, snap.t0, big)
    if flow >= big - _EPS:
        return {"feasible": False, "edges": [], "cost": None}
    side = net.reachable(n)
    chosen = [
        (p, c)
        for p, c in zip(live, caps, strict=True)
        if snap.src[p] in side and snap.dst[p] not in side
    ]
    return {
        "feasible": True,
        "edges": [snap.edges[p]["id"] for p, _ in chosen],
        "cost": float(sum(c for _, c in chosen)),
    }


def _exposure(snap: Snapshot, removed: set[int]) -> float:
    pool = list(dict.fromkeys(snap.principals))
    if not pool:
        return 0.0
    rev: list[list[int]] = [[] for _ in snap.node_ids]
    for p in range(len(snap.edges)):
        if p not in removed:
            rev[snap.dst[p]].append(snap.src[p])
    seen, stack = {snap.t0}, [snap.t0]
    while stack:
        for u in rev[stack.pop()]:
            if u not in seen:
                seen.add(u)
                stack.append(u)
    seen.discard(snap.t0)
    reach = {snap.node_ids[i] for i in seen}
    return 100.0 * sum(1 for p in pool if p in reach) / len(pool)


class Heist:
    """Fix history with per-persona routes, like the server's session."""

    def __init__(self, snap: Snapshot) -> None:
        self.snap = snap
        self.fixes: list[str] = []
        routes = {}
        for key in snap.persona_keys:
            path = _dijkstra(snap, key, set())
            routes[key] = {
                "codename": "Plan A" if path else snap.contained,
                "path": path,
                "index": 0,
            }
        self.history: list[dict[str, Any]] = [routes]

    def _removed(self) -> set[int]:
        return {self.snap.edge_pos[e] for e in self.fixes}

    def fix(self, edge_id: str) -> list[dict[str, Any]]:
        """Remove ``edge_id`` and re-plan every persona; return the counterplay events."""
        snap = self.snap
        if edge_id not in snap.edge_pos:
            raise ValueError(f"unknown edge {edge_id}")
        if edge_id in self.fixes:
            raise ValueError(f"edge {edge_id} is already fixed")
        if not snap.edges[snap.edge_pos[edge_id]]["interdictable"]:
            raise ValueError(f"edge {edge_id} cannot be removed (vetoed or not removable)")
        self.fixes.append(edge_id)
        removed = self._removed()
        prev_routes = self.history[-1]
        routes: dict[str, Any] = {}
        events = []
        for key in snap.persona_keys:
            prev = prev_routes[key]
            path = _dijkstra(snap, key, removed)
            if path is None:
                cur = {"codename": snap.contained, "path": None, "index": prev["index"]}
            elif prev["path"] is not None and path["edges"] == prev["path"]["edges"]:
                cur = {"codename": prev["codename"], "path": path, "index": prev["index"]}
            else:
                nxt = prev["index"] + 1
                cur = {"codename": codename(snap, nxt), "path": path, "index": nxt}
            routes[key] = cur
            events.append(
                {
                    "persona": key,
                    "rerouted": prev["codename"] != cur["codename"],
                    "previous": prev["codename"],
                    "current": cur["codename"],
                }
            )
        self.history.append(routes)
        return events

    def undo(self) -> None:
        if not self.fixes:
            raise ValueError("no fix to undo")
        self.fixes.pop()
        self.history.pop()

    def plan(self) -> dict[str, Any]:
        """The same shape as the server's ``PlanOut``."""
        snap = self.snap
        removed = self._removed()
        routes = self.history[-1]
        return {
            "fixes": list(self.fixes),
            "routes": [
                {
                    "persona": k,
                    "codename": routes[k]["codename"],
                    "contained": routes[k]["path"] is None,
                    "path": routes[k]["path"],
                }
                for k in snap.persona_keys
            ],
            "containment": _min_cut(snap, removed),
            "exposure": _exposure(snap, removed),
            "exposure_before": _exposure(snap, set()),
            "cheapest": {
                k: (None if routes[k]["path"] is None else routes[k]["path"]["cost"])
                for k in snap.persona_keys
            },
        }


def load(text: str) -> Heist:
    """Start a heist from the snapshot JSON text."""
    return Heist(Snapshot(json.loads(text)))


def run_sequences(text: str, sequences: list[list[str]]) -> list[list[dict[str, Any]]]:
    """For each fix sequence: the plan after every step (step 0 = no fixes) plus events."""
    out = []
    for seq in sequences:
        heist = load(text)
        steps = [{"events": [], "plan": heist.plan()}]
        for edge_id in seq:
            events = heist.fix(edge_id)
            steps.append({"events": events, "plan": heist.plan()})
        out.append(steps)
    return out
