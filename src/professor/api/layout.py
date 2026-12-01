"""Deterministic layered layout for the Heist Board.

Tier Zero sits on the right. Every other node is placed in the column given by its hop
distance to ``T0`` (reverse BFS), so attack routes read left to right towards the vault. Within
a column nodes are ordered by kind and then name. The same graph always gets the same layout.
"""

from collections import deque

from professor.graph import Graph
from professor.kinds import T0_ID

COLUMN_GAP = 10.0
ROW_GAP = 1.0


def layered_layout(graph: Graph) -> dict[str, tuple[float, float]]:
    """Map node id -> ``(x, y)``. Nodes that cannot reach ``T0`` go in a far-left column.

    Complexity O(V log V + E).
    """
    level: dict[str, int] = {}
    if graph.has_node(T0_ID):
        level[T0_ID] = 0
        queue = deque([T0_ID])
        while queue:
            n = queue.popleft()
            for e in graph.in_edges(n):
                if e.src not in level:
                    level[e.src] = level[n] + 1
                    queue.append(e.src)
    far = max(level.values(), default=0) + 1
    columns: dict[int, list[str]] = {}
    for node in graph.nodes():
        columns.setdefault(level.get(node.id, far), []).append(node.id)
    pos: dict[str, tuple[float, float]] = {}
    for col, ids in columns.items():
        ids.sort(key=lambda i: (graph.node(i).kind, graph.node(i).name, i))
        half = (len(ids) - 1) / 2
        for row, node_id in enumerate(ids):
            pos[node_id] = (-col * COLUMN_GAP, (row - half) * ROW_GAP)
    return pos
