"""In-memory planning sessions behind the API.

A session holds one loaded scenario: the priced graph, the planning graph (pruned to the part
that reaches Tier Zero) and a stack of :class:`Heist` states so fixes can be undone. Session ids
are sequential, so a fresh server always hands out the same ids in the same order.
"""

import threading
from dataclasses import dataclass, field

from professor.errors import ProfessorError, SolverError
from professor.graph import Graph, with_super_sink
from professor.moscow import prune_to_tier_zero
from professor.paths import default_cards_dir
from professor.rio.cost_cards import CardSet, apply_cards, load_card_set
from professor.rio.personas import load_personas
from professor.scenario import generate, load_spec
from professor.scenario.spec import scenario_path
from professor.solver.counterplay import CounterplayEvent, Heist, apply_fix, start_heist
from professor.solver.personas import PersonaSet


class SessionNotFoundError(ProfessorError):
    """No session with the requested id."""


@dataclass
class Session:
    """One loaded scenario and its fix history."""

    id: str
    scenario: str
    seed: int
    cards: CardSet
    personas: PersonaSet
    full: Graph
    principals: tuple[str, ...]
    history: list[Heist] = field(default_factory=list)

    @property
    def heist(self) -> Heist:
        """Current state."""
        return self.history[-1]

    def fix(self, edge_id: str) -> list[CounterplayEvent]:
        """Apply a removal fix and push the new state."""
        new, events = apply_fix(self.heist, edge_id)
        self.history.append(new)
        return events

    def undo(self) -> None:
        """Drop the last fix."""
        if len(self.history) == 1:
            raise SolverError("no fix to undo")
        self.history.pop()


MAX_SESSIONS = 16
"""Live sessions kept by default; creating one more evicts the oldest (threat model T5)."""


class SessionStore:
    """Thread-safe registry of at most ``max_sessions`` sessions, oldest evicted first."""

    def __init__(self, max_sessions: int = MAX_SESSIONS) -> None:
        if max_sessions < 1:
            raise ValueError("max_sessions must be at least 1")
        self.max_sessions = max_sessions
        self._sessions: dict[str, Session] = {}
        self._next = 1
        self._lock = threading.Lock()

    def create(self, scenario: str, seed: int | None = None) -> Session:
        """Generate and price a scenario, then compute every persona's Plan A."""
        spec = load_spec(scenario_path(scenario))
        used_seed = spec.seed if seed is None else seed
        cards = load_card_set(default_cards_dir())
        personas = load_personas()
        full, cards = apply_cards(with_super_sink(generate(spec, used_seed)), cards)
        principals = tuple(full.principal_ids())
        planning = prune_to_tier_zero(full)
        heist = start_heist(planning, principals, personas)
        with self._lock:
            sid = f"s{self._next}"
            self._next += 1
            session = Session(sid, spec.name, used_seed, cards, personas, full, principals, [heist])
            self._sessions[sid] = session
            while len(self._sessions) > self.max_sessions:
                del self._sessions[next(iter(self._sessions))]
        return session

    def get(self, sid: str) -> Session:
        """Session by id."""
        try:
            return self._sessions[sid]
        except KeyError as exc:
            raise SessionNotFoundError(f"unknown session {sid}") from exc
