"""Counterplay: re-plan each persona's best response after every applied fix (BUILD_PLAN §6.5).

Each persona starts on **Plan A**, its cheapest route to Tier Zero. Whenever an applied fix
changes a persona's cheapest route, the new route gets the next codename (Plan Paris, Plan
Chernobyl, Plan Valencia, ...). A persona with no route left is **Contained**.

All functions are pure: a :class:`Heist` is immutable and every operation returns a new one.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from professor.errors import SolverError
from professor.graph import Graph
from professor.kinds import T0_ID
from professor.moscow import CutResult, min_cut
from professor.moscow.paths import shortest_path_in_view
from professor.moscow.view import Path, WeightedView
from professor.solver.personas import Persona, PersonaSet

# BUILD_PLAN §6.5 names the first three; the rest are neutral city names (DECISIONS.md).
FALLBACK_CODENAMES = (
    "Paris",
    "Chernobyl",
    "Valencia",
    "Geneva",
    "Porto",
    "Bruges",
    "Seville",
    "Krakow",
    "Turin",
    "Ghent",
)
CONTAINED = "Contained"


def codename(index: int) -> str:
    """Codename of the ``index``-th route of a persona: 0 -> Plan A, 1 -> Plan Paris, ..."""
    if index < 0:
        raise SolverError("codename index must be non-negative")
    if index == 0:
        return "Plan A"
    base = FALLBACK_CODENAMES[(index - 1) % len(FALLBACK_CODENAMES)]
    lap = (index - 1) // len(FALLBACK_CODENAMES)
    return f"Plan {base}" + (f" {lap + 1}" if lap else "")


@dataclass(frozen=True, slots=True)
class Route:
    """A persona's current best response. ``path`` is ``None`` when contained."""

    persona: str
    codename: str
    path: Path | None
    route_index: int

    @property
    def contained(self) -> bool:
        """Whether the persona has no route to Tier Zero."""
        return self.path is None


@dataclass(frozen=True, slots=True)
class CounterplayEvent:
    """What one persona did in response to a fix."""

    fix: str
    persona: str
    previous: Route
    current: Route

    @property
    def rerouted(self) -> bool:
        """Whether the persona's route changed."""
        return self.previous.codename != self.current.codename


@dataclass(frozen=True, slots=True)
class Heist:
    """Immutable planning state: graph, attacker start set, personas, fixes and routes."""

    graph: Graph
    starts: tuple[str, ...]
    personas: PersonaSet
    fixes: tuple[str, ...] = ()
    routes: Mapping[str, Route] = field(default_factory=dict)

    def remaining_graph(self) -> Graph:
        """The graph with every applied fix removed."""
        return self.graph.without_edges(self.fixes)


def _best(graph: Graph, starts: Iterable[str], persona: Persona) -> Path | None:
    view = WeightedView(graph, persona.weight())
    idx = [view.node_index(s) for s in starts if s in view.index]
    if not idx:
        return None
    return shortest_path_in_view(view, sorted(idx), view.node_index(T0_ID))


def start_heist(graph: Graph, starts: Iterable[str], personas: PersonaSet) -> Heist:
    """Compute every persona's Plan A. ``graph`` must contain ``T0``. O(P (V+E) log V)."""
    if not graph.has_node(T0_ID):
        raise SolverError("graph has no T0 super-sink; call with_super_sink first")
    start_tuple = tuple(dict.fromkeys(s for s in starts if graph.has_node(s)))
    routes = {}
    for p in personas.personas:
        path = _best(graph, start_tuple, p)
        routes[p.key] = Route(p.key, "Plan A" if path else CONTAINED, path, 0)
    return Heist(graph, start_tuple, personas, (), routes)


def apply_fix(heist: Heist, edge_id: str) -> tuple[Heist, list[CounterplayEvent]]:
    """Remove ``edge_id`` and recompute each persona's best response.

    Raises :class:`SolverError` if the edge is unknown, already fixed, or not interdictable
    (vetoed, not removable, or a virtual Tier Zero edge).
    """
    if not heist.graph.has_edge(edge_id):
        raise SolverError(f"unknown edge {edge_id}")
    if edge_id in heist.fixes:
        raise SolverError(f"edge {edge_id} is already fixed")
    if not heist.graph.edge(edge_id).interdictable:
        raise SolverError(f"edge {edge_id} cannot be removed (vetoed or not removable)")
    fixes = (*heist.fixes, edge_id)
    remaining = heist.graph.without_edges(fixes)
    routes: dict[str, Route] = {}
    events: list[CounterplayEvent] = []
    for p in heist.personas.personas:
        prev = heist.routes[p.key]
        path = _best(remaining, heist.starts, p)
        if path is None:
            cur = Route(p.key, CONTAINED, None, prev.route_index)
        elif prev.path is not None and path.edges == prev.path.edges:
            cur = Route(p.key, prev.codename, path, prev.route_index)
        else:
            nxt = prev.route_index + 1
            cur = Route(p.key, codename(nxt), path, nxt)
        routes[p.key] = cur
        events.append(CounterplayEvent(edge_id, p.key, prev, cur))
    return Heist(heist.graph, heist.starts, heist.personas, fixes, routes), events


def apply_fixes(heist: Heist, edge_ids: Iterable[str]) -> Heist:
    """Apply several fixes in order."""
    for e in edge_ids:
        heist, _ = apply_fix(heist, e)
    return heist


def containment_plan(heist: Heist) -> CutResult:
    """Cheapest set of further removals that contains every persona (Moscow min cut)."""
    remaining = heist.remaining_graph()
    starts = [s for s in heist.starts if remaining.has_node(s)]
    if not starts:
        return CutResult((), 0.0, True)
    return min_cut(remaining, starts)
