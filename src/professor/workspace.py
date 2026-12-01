"""Planning state on disk, used by ``professor plan``, ``veto`` and ``arturo``.

The state file records everything needed to reproduce a plan: the inputs (scenario + seed, or
input files with their SHA-256), the budget and solver, every veto with its reason, Arturo
overrides, and the last plan. It holds no timestamps, so the same inputs always give the same
file. Re-solving refuses to run if an input file changed since the plan was made.
"""

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from professor.arturo import Impact, Value, estimate_impact
from professor.errors import ProfessorError
from professor.graph import Graph, with_super_sink
from professor.paths import default_cards_dir
from professor.rio.cost_cards import CardSet, apply_cards, load_card_set
from professor.rio.ingest import load_files
from professor.rio.personas import load_personas
from professor.rio.signins import load_signins_csv
from professor.scenario import generate, load_spec
from professor.solver.double_oracle import solve_double_oracle
from professor.solver.exact import solve_exact
from professor.solver.personas import PersonaSet
from professor.solver.problem import Plan, Problem
from professor.solver.veto import Veto, VetoResult, plan_with_vetoes, veto

SolverName = Literal["exact", "double-oracle"]
STATE_VERSION = 1


class InputFile(BaseModel):
    path: str
    sha256: str


class Source(BaseModel):
    scenario: str | None = None
    seed: int | None = None
    files: list[InputFile] = Field(default_factory=list)


class VetoRecord(BaseModel):
    edge_id: str
    reason: str


class FixRecord(BaseModel):
    edge_id: str
    action: str
    cost: float


class OutcomeRecord(BaseModel):
    persona: str
    cost: float | None


class PlanRecord(BaseModel):
    solver: str
    fixes: list[FixRecord]
    spend: float
    objective: float
    optimal: bool
    outcomes: list[OutcomeRecord]


class PlanState(BaseModel):
    """Everything ``professor plan`` decided, and how to redo it."""

    version: int = STATE_VERSION
    source: Source
    budget: float = Field(ge=0)
    solver: SolverName = "double-oracle"
    card_set_version: str
    card_set_hash: str
    personas_version: str
    signins: InputFile | None = None
    vetoes: list[VetoRecord] = Field(default_factory=list)
    overrides: dict[str, dict[str, int | float | bool | str]] = Field(default_factory=dict)
    owners: dict[str, str] = Field(default_factory=dict)
    plan: PlanRecord | None = None


def sha256_of(path: Path) -> str:
    """Hex SHA-256 of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def plan_record(plan: Plan) -> PlanRecord:
    """Serializable copy of a plan."""
    return PlanRecord(
        solver=plan.solver,
        fixes=[FixRecord(edge_id=f.edge_id, action=f.action, cost=f.cost) for f in plan.fixes],
        spend=plan.spend,
        objective=plan.objective,
        optimal=plan.optimal,
        outcomes=[OutcomeRecord(persona=o.persona, cost=o.cost) for o in plan.outcomes],
    )


class Workspace:
    """A loaded state: priced graph, cards, personas, and the state model."""

    def __init__(self, state: PlanState, graph: Graph, cards: CardSet, personas: PersonaSet):
        self.state = state
        self.graph = graph
        self.cards = cards
        self.personas = personas

    @classmethod
    def create(
        cls,
        *,
        budget: float,
        scenario: str | None = None,
        seed: int | None = None,
        files: list[Path] | None = None,
        solver: SolverName = "double-oracle",
        signins: Path | None = None,
    ) -> "Workspace":
        """Start a new state from a scenario or from input files."""
        if (scenario is None) == (not files):
            raise ProfessorError("give either a scenario or input files, not both or neither")
        if scenario is not None:
            spec = load_spec(scenario)
            source = Source(scenario=scenario, seed=spec.seed if seed is None else seed)
        else:
            source = Source(
                files=[InputFile(path=str(p), sha256=sha256_of(p)) for p in sorted(files or [])]
            )
        cards = load_card_set(default_cards_dir())
        personas = load_personas()
        state = PlanState(
            source=source,
            budget=budget,
            solver=solver,
            card_set_version=cards.version,
            card_set_hash=cards.hash,
            personas_version=personas.version,
            signins=None
            if signins is None
            else InputFile(path=str(signins), sha256=sha256_of(signins)),
        )
        return cls(state, _load_graph(source, cards), cards, personas)

    @classmethod
    def load(cls, path: Path) -> "Workspace":
        """Load a state file and rebuild its graph, checking that inputs did not change."""
        try:
            state = PlanState.model_validate_json(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ProfessorError(f"cannot read state {path}: {exc}") from exc
        if state.version != STATE_VERSION:
            raise ProfessorError(f"unsupported state version {state.version}")
        for f in [*state.source.files, *([state.signins] if state.signins else [])]:
            if sha256_of(Path(f.path)) != f.sha256:
                raise ProfessorError(f"input {f.path} changed since the plan was made")
        cards = load_card_set(default_cards_dir())
        if cards.hash != state.card_set_hash:
            raise ProfessorError(
                f"cost cards changed (state {state.card_set_hash[:8]}, now {cards.hash[:8]}); "
                "make a new plan"
            )
        return cls(state, _load_graph(state.source, cards), cards, load_personas())

    def save(self, path: Path) -> None:
        """Write the state as stable, indented JSON."""
        path.parent.mkdir(parents=True, exist_ok=True)
        data = json.loads(self.state.model_dump_json())
        path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    @property
    def starts(self) -> list[str]:
        """Attacker start set: every enabled, non-Tier-Zero principal."""
        return self.graph.principal_ids()

    @property
    def vetoes(self) -> list[Veto]:
        """Recorded vetoes, in order."""
        return [Veto(v.edge_id, v.reason) for v in self.state.vetoes]

    def solve_fn(self) -> Callable[[Problem], Plan]:
        """The configured solver."""
        if self.state.solver == "exact":
            return lambda p: solve_exact(p)
        return lambda p: solve_double_oracle(p)

    def solve(self) -> Plan:
        """Solve with every recorded veto and store the plan."""
        plan = plan_with_vetoes(
            self.graph,
            self.starts,
            self.personas,
            self.state.budget,
            self.cards,
            self.vetoes,
            self.solve_fn(),
        )
        self.state.plan = plan_record(plan)
        return plan

    def veto(self, edge_id: str, reason: str) -> VetoResult:
        """Record a veto and re-solve."""
        result = veto(
            self.graph,
            self.starts,
            self.personas,
            self.state.budget,
            self.cards,
            self.vetoes,
            Veto(edge_id, reason),
            self.solve_fn(),
        )
        self.state.vetoes.append(VetoRecord(edge_id=edge_id, reason=reason))
        self.state.plan = plan_record(result.plan)
        return result

    def impact(self, edge_id: str) -> Impact:
        """Arturo's estimates for ``edge_id`` with any recorded overrides."""
        counts = None
        if self.state.signins is not None:
            counts = load_signins_csv(Path(self.state.signins.path), self.graph).counts
        overrides: dict[str, Value] = dict(self.state.overrides.get(edge_id, {}))
        return estimate_impact(self.graph, edge_id, counts, overrides or None)

    def assign(self, edge_id: str, owner: str) -> None:
        """Record who owns the change to ``edge_id`` (Lisbon tickets)."""
        if not self.graph.has_edge(edge_id):
            raise ProfessorError(f"unknown edge {edge_id}")
        if not owner.strip():
            raise ProfessorError("owner must not be empty")
        self.state.owners[edge_id] = owner.strip()

    def override(self, edge_id: str, field: str, value: Value) -> Impact:
        """Record an admin override for one Arturo field and return the updated impact."""
        previous = dict(self.state.overrides.get(edge_id, {}))
        self.state.overrides[edge_id] = {**previous, field: value}
        try:
            return self.impact(edge_id)
        except ProfessorError:
            self.state.overrides[edge_id] = previous
            if not previous:
                del self.state.overrides[edge_id]
            raise


def _load_graph(source: Source, cards: CardSet) -> Graph:
    if source.scenario is not None:
        raw = generate(load_spec(source.scenario), source.seed)
    else:
        raw = load_files([Path(f.path) for f in source.files]).graph
    graph, _ = apply_cards(with_super_sink(raw), cards)
    return graph
