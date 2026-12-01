"""Shortest and k-shortest simple attack paths (BUILD_PLAN §6.1 step 3).

``k_shortest_paths`` is Yen's algorithm (Yen, 1971) generalised to a set of attacker start
nodes by treating the choice of start node as a virtual first edge from a super-source.
Candidates are ordered by ``(cost, edge sequence)`` so output is deterministic.
"""

import heapq
from collections.abc import Iterable

from professor.errors import GraphError
from professor.graph import Graph
from professor.moscow.view import Path, WeightedView, WeightFn


def _sources(view: WeightedView, sources: Iterable[str]) -> list[int]:
    idx = sorted({view.node_index(s) for s in sources})
    if not idx:
        raise GraphError("no attacker start nodes given")
    return idx


def shortest_path(
    graph: Graph, sources: Iterable[str], target: str, weight: WeightFn
) -> Path | None:
    """Cheapest path from any start node to ``target``, or ``None``. O((V + E) log V)."""
    view = WeightedView(graph, weight)
    return shortest_path_in_view(view, _sources(view, sources), view.node_index(target))


def shortest_path_in_view(view: WeightedView, sources: list[int], target: int) -> Path | None:
    """:func:`shortest_path` on a prebuilt view."""
    found = view.dijkstra(sources, target)
    if found is None:
        return None
    _, edges, src = found
    return view.to_path(edges, src, _cost(view, edges))


def _cost(view: WeightedView, edges: Iterable[int]) -> float:
    return float(sum(view.edge_w[p] for p in edges))


def k_shortest_paths(
    graph: Graph, sources: Iterable[str], target: str, k: int, weight: WeightFn
) -> list[Path]:
    """Up to ``k`` cheapest loopless paths from any start node to ``target``.

    Complexity O(k · L · (V + E) log V) for path length L.
    """
    if k < 1:
        raise GraphError("k must be at least 1")
    view = WeightedView(graph, weight)
    return k_shortest_paths_in_view(view, _sources(view, sources), view.node_index(target), k)


def k_shortest_paths_in_view(
    view: WeightedView, sources: list[int], target: int, k: int
) -> list[Path]:
    """:func:`k_shortest_paths` on a prebuilt view with integer start nodes."""
    first = view.dijkstra(sources, target)
    if first is None:
        return []
    accepted: list[tuple[int, tuple[int, ...]]] = [(first[2], tuple(first[1]))]
    seen = {accepted[0]}
    candidates: list[tuple[float, tuple[int, ...], int]] = []
    source_set = set(sources)

    while len(accepted) < k:
        prev_src, prev_edges = accepted[-1]
        prev_nodes = [prev_src] + [view.edge_dst[p] for p in prev_edges]
        # Spur at the virtual super-source: a different start node.
        used = {src for src, _ in accepted}
        _push(view, candidates, seen, (), None, source_set - used, target, set())
        # Spur at each real node of the previous path except the target.
        for i in range(len(prev_edges)):
            root = prev_edges[:i]
            spur = prev_nodes[i]
            blocked_edges = {
                edges[i]
                for src, edges in accepted
                if src == prev_src and len(edges) > i and edges[:i] == root
            }
            blocked_nodes = set(prev_nodes[:i])
            _push(
                view, candidates, seen, root, prev_src, {spur}, target, blocked_nodes, blocked_edges
            )
        if not candidates:
            break
        _, edges, src = heapq.heappop(candidates)
        accepted.append((src, edges))
    return [view.to_path(list(e), s, _cost(view, e)) for s, e in accepted]


def _push(
    view: WeightedView,
    candidates: list[tuple[float, tuple[int, ...], int]],
    seen: set[tuple[int, tuple[int, ...]]],
    root: tuple[int, ...],
    root_src: int | None,
    spur_sources: set[int],
    target: int,
    blocked_nodes: set[int],
    blocked_edges: set[int] | None = None,
) -> None:
    if not spur_sources:
        return
    found = view.dijkstra(
        sorted(spur_sources),
        target,
        blocked_edges=blocked_edges or (),
        blocked_nodes=blocked_nodes,
    )
    if found is None:
        return
    _, spur_edges, spur_src = found
    src = root_src if root_src is not None else spur_src
    edges = root + tuple(spur_edges)
    key = (src, edges)
    if key in seen:
        return
    seen.add(key)
    heapq.heappush(candidates, (_cost(view, edges), edges, src))
