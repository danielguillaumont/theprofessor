"""Deterministic layered layout for the Heist Board.

Tier Zero sits on the right. Every other node is placed in the column given by its hop
distance to ``T0`` (reverse BFS), so attack routes read left to right towards the vault. Within
a column nodes are ordered by kind and then name; tall columns wrap into blocks of at most
``MAX_ROWS`` rows so the board stays wider than it is tall. The same graph always gets the same
layout.
"""

from collections import deque

from professor.graph import Graph
from professor.kinds import T0_ID

MAX_ROWS = 28
ROW_GAP = 1.0
SUB_GAP = 1.6
LEVEL_GAP = 4.0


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
    x = 0.0
    for col in sorted(columns):
        ids = sorted(columns[col], key=lambda i: (graph.node(i).kind, graph.node(i).name, i))
        rows = min(len(ids), MAX_ROWS)
        blocks = -(-len(ids) // MAX_ROWS)
        half = (rows - 1) / 2
        for k, node_id in enumerate(ids):
            block, row = divmod(k, MAX_ROWS)
            pos[node_id] = (x - block * SUB_GAP, (row - half) * ROW_GAP)
        x -= (blocks - 1) * SUB_GAP + LEVEL_GAP
    return pos
