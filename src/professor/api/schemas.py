"""Pydantic models for the API's requests and responses."""

from typing import Literal

from pydantic import BaseModel, Field


class ScenarioOut(BaseModel):
    """A shipped scenario."""

    name: str
    title: str
    description: str
    seed: int


class PersonaOut(BaseModel):
    """An attacker persona."""

    key: str
    name: str
    summary: str
    prior: float
    weights: dict[str, float]
    rationale: dict[str, str]


class SessionIn(BaseModel):
    """Request to load a scenario."""

    scenario: str = Field("royal-mint", pattern=r"^[a-z0-9][a-z0-9-]{0,63}$")
    """A shipped scenario name. Paths are not accepted over the API."""
    seed: int | None = None


class CardSetOut(BaseModel):
    """Identifiers of the cost-card set a session uses."""

    version: str
    hash: str
    fallback_kinds: list[str]


class SessionOut(BaseModel):
    """A loaded scenario."""

    id: str
    scenario: str
    seed: int
    card_set: CardSetOut
    personas_version: str


class NodeOut(BaseModel):
    """A node for the graph view."""

    id: str
    name: str
    kind: str
    tier_zero: bool
    principal: bool
    x: float
    y: float


class CostOut(BaseModel):
    """An edge's attacker cost vector."""

    effort: float
    noise: float
    risk: float


class EdgeOut(BaseModel):
    """An edge for the graph view."""

    id: str
    kind: str
    src: str
    dst: str
    removable: bool
    locked: bool
    detectable: bool
    removal_cost: float
    cost: CostOut


class GraphOut(BaseModel):
    """The planning graph with layout."""

    nodes: list[NodeOut]
    edges: list[EdgeOut]


class PathOut(BaseModel):
    """An attack path."""

    edges: list[str]
    nodes: list[str]
    cost: float


class RouteOut(BaseModel):
    """A persona's current best response."""

    persona: str
    codename: str
    contained: bool
    path: PathOut | None


class EventOut(BaseModel):
    """How one persona reacted to a fix."""

    persona: str
    rerouted: bool
    previous: str
    current: str


class ContainmentOut(BaseModel):
    """Cheapest further removals that contain every persona."""

    feasible: bool
    edges: list[str]
    cost: float | None


class PlanOut(BaseModel):
    """Current plan: applied fixes, persona routes, containment and metrics."""

    fixes: list[str]
    routes: list[RouteOut]
    containment: ContainmentOut
    exposure: float
    exposure_before: float
    cheapest: dict[str, float | None]


class FixIn(BaseModel):
    """Request to apply a removal fix."""

    edge_id: str = Field(min_length=1)


class FixOut(BaseModel):
    """Result of applying a fix."""

    events: list[EventOut]
    plan: PlanOut


class CardOut(BaseModel):
    """A cost card, for the 'one click away' view."""

    edge_kind: str
    card_version: int
    effort: list[float]
    noise: list[float]
    reliability: list[float]
    removal_cost: float
    removable: bool
    detectable: bool
    rationale: str
    sources: list[dict[str, str]]
    is_default: bool


class VetoIn(BaseModel):
    """A rejected fix and the admin's reason."""

    edge_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class SolveIn(BaseModel):
    """Budget solve with vetoes and assigned owners (the Endgame and Lisbon views)."""

    budget: float = Field(ge=0)
    solver: Literal["exact", "double-oracle"] = "exact"
    vetoes: list[VetoIn] = Field(default_factory=list)
    owners: dict[str, str] = Field(default_factory=dict)
    robust: bool = False
    samples: int = Field(32, ge=1, le=500)
    """Latin-hypercube cost samples for robust mode (BUILD_PLAN §6.6)."""


class PlannedFixOut(BaseModel):
    edge_id: str
    action: str
    cost: float


class TicketOut(BaseModel):
    """A Lisbon change ticket."""

    key: str
    status: str
    action: str
    title: str
    edge_id: str
    edge_kind: str
    src: str
    dst: str
    cost: float | None
    owner: str
    owner_label: str
    reason: str
    rule: str | None
    arturo: str


class RobustOut(BaseModel):
    """Robust mode: how stable each fix is, and what the nominal plan would have done."""

    samples: int
    seed: int
    swapped: bool
    stability: dict[str, float]
    """Robust plan's fixes: edge id -> share of cost samples whose own optimum also picks it."""
    nominal_fixes: list[PlannedFixOut]
    nominal_stability: dict[str, float]
    mean_value: float
    worst_value: float
    nominal_mean_value: float
    nominal_worst_value: float


class SolveOut(BaseModel):
    """The budget plan, its effect, and the change tickets."""

    budget: float
    spend: float
    solver: str
    optimal: bool
    objective: float
    fixes: list[PlannedFixOut]
    exposure_before: float
    exposure_after: float
    cheapest_before: dict[str, float | None]
    cheapest_after: dict[str, float | None]
    tickets: list[TicketOut]
    robust: RobustOut | None = None
