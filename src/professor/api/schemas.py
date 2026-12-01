"""Pydantic models for the API's requests and responses."""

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

    scenario: str = "royal-mint"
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
