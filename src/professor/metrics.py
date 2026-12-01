"""Plan metrics (BUILD_PLAN §6.6): exposure, cheapest path cost per persona, stability."""

from collections.abc import Iterable, Mapping

from professor.graph import Graph
from professor.kinds import T0_ID
from professor.moscow.paths import shortest_path_in_view
from professor.moscow.view import WeightedView
from professor.solver.personas import PersonaSet


def exposure(graph: Graph, principals: Iterable[str]) -> float:
    """Percentage of ``principals`` with any path to ``T0`` in ``graph``.

    Principals missing from ``graph`` count as not exposed (pruning removed them because they
    cannot reach Tier Zero). Returns 0 for an empty principal set. O(V + E).
    """
    pool = list(dict.fromkeys(principals))
    if not pool:
        return 0.0
    reach = graph.ancestors(T0_ID) if graph.has_node(T0_ID) else set()
    return 100.0 * sum(1 for p in pool if p in reach) / len(pool)


def cheapest_costs(
    graph: Graph, starts: Iterable[str], personas: PersonaSet
) -> dict[str, float | None]:
    """Each persona's cheapest scalarized cost to ``T0`` (``None`` if contained)."""
    start_list = [s for s in starts if graph.has_node(s)]
    out: dict[str, float | None] = {}
    for p in personas.personas:
        if not start_list or not graph.has_node(T0_ID):
            out[p.key] = None
            continue
        view = WeightedView(graph, p.weight())
        path = shortest_path_in_view(
            view, sorted(view.node_index(s) for s in start_list), view.node_index(T0_ID)
        )
        out[p.key] = None if path is None else path.cost
    return out


def mean_stability(stability: Mapping[str, float], fixes: Iterable[str]) -> float | None:
    """Mean stability (inclusion frequency) of the fixes in a plan; ``None`` if no fixes."""
    values = [stability.get(f, 0.0) for f in fixes]
    return sum(values) / len(values) if values else None
