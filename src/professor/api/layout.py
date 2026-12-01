"""Deterministic layered layout for the Heist Board.

Tier Zero sits on the right. Every other node is placed in the column given by its hop
distance to ``T0`` (reverse BFS), so attack routes read left to right towards the vault. Within
a column nodes are ordered by kind and then name; tall columns wrap into blocks of rows so the
board stays wider than it is tall. The row count starts at ``MAX_ROWS`` and grows for large
graphs until the board is at most ``ASPECT`` times as wide as it is tall, so Bank of Spain does
not collapse into a thin band. The same graph always gets the same layout.
"""

from collections import deque

from professor.graph import Graph
from professor.kinds import T0_ID

MAX_ROWS = 28
ROW_GAP = 1.0
SUB_GAP = 1.6
LEVEL_GAP = 4.0
ASPECT = 1.8


def _width(sizes: list[int], rows: int) -> float:
    blocks = [-(-n // rows) for n in sizes]
    return sum((b - 1) * SUB_GAP for b in blocks) + (len(sizes) - 1) * LEVEL_GAP


def _rows(sizes: list[int]) -> int:
    rows = MAX_ROWS
    while rows < max(sizes, default=0) and _width(sizes, rows) > ASPECT * rows * ROW_GAP:
        rows += max(1, rows // 8)
    return rows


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
    max_rows = _rows([len(columns[c]) for c in sorted(columns)])
    for col in sorted(columns):
        ids = sorted(columns[col], key=lambda i: (graph.node(i).kind, graph.node(i).name, i))
        rows = min(len(ids), max_rows)
        blocks = -(-len(ids) // max_rows)
        half = (rows - 1) / 2
        for k, node_id in enumerate(ids):
            block, row = divmod(k, max_rows)
            pos[node_id] = (x - block * SUB_GAP, (row - half) * ROW_GAP)
        x -= (blocks - 1) * SUB_GAP + LEVEL_GAP
    return pos
