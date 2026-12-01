"""Veto loop (BUILD_PLAN §6.4).

An admin rejects a fix: the edge becomes ``locked`` (removal no longer allowed), the reason is
kept, and the plan is re-solved. Detection stays allowed on locked edges, so if the vetoed edge
is detectable its detection is offered automatically, and the re-solve takes it whenever it is
worth the budget.
"""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from professor.errors import VetoError
from professor.graph import Graph, lock_edge
from professor.kinds import TIER_ZERO_EDGE_KIND
from professor.rio.cost_cards import CardSet
from professor.solver.personas import PersonaSet
from professor.solver.problem import Plan, Problem, fix_options, prepare

Solve = Callable[[Problem], Plan]


@dataclass(frozen=True, slots=True)
class Veto:
    """A rejected fix and the admin's reason."""

    edge_id: str
    reason: str


@dataclass(frozen=True, slots=True)
class DetectionOffer:
    """Detection offered on a vetoed edge, and whether the new plan uses it."""

    edge_id: str
    detection_cost: float
    noise_uplift: float
    rule: str | None
    taken: bool


@dataclass(frozen=True, slots=True)
class VetoResult:
    """The plan before and after a veto."""

    veto: Veto
    previous: Plan
    plan: Plan
    offer: DetectionOffer | None


def apply_vetoes(graph: Graph, vetoes: Iterable[Veto]) -> Graph:
    """Copy of ``graph`` with every vetoed edge locked. O(V + E).

    Raises :class:`VetoError` for an unknown edge, a Tier Zero membership edge, or an empty reason.
    """
    out = graph.copy()
    for v in vetoes:
        if not v.reason.strip():
            raise VetoError(f"veto of {v.edge_id} needs a reason")
        if not out.has_edge(v.edge_id):
            raise VetoError(f"cannot veto unknown edge {v.edge_id}")
        if out.edge(v.edge_id).kind == TIER_ZERO_EDGE_KIND:
            raise VetoError(f"{v.edge_id} is a Tier Zero marker, not a fix")
        lock_edge(out, v.edge_id)
    return out


def plan_with_vetoes(
    graph: Graph,
    starts: Iterable[str],
    personas: PersonaSet,
    budget: float,
    cards: CardSet | None,
    vetoes: Sequence[Veto],
    solve: Solve,
) -> Plan:
    """Solve with every veto applied. Same inputs, same plan."""
    locked = apply_vetoes(graph, vetoes)
    return solve(prepare(locked, starts, personas, budget, fix_options(locked, cards)))


def veto(
    graph: Graph,
    starts: Sequence[str],
    personas: PersonaSet,
    budget: float,
    cards: CardSet | None,
    vetoes: Sequence[Veto],
    new: Veto,
    solve: Solve,
) -> VetoResult:
    """Add ``new`` to ``vetoes`` and re-solve; report the detection offer on the vetoed edge."""
    if any(v.edge_id == new.edge_id for v in vetoes):
        raise VetoError(f"{new.edge_id} is already vetoed")
    previous = plan_with_vetoes(graph, starts, personas, budget, cards, vetoes, solve)
    plan = plan_with_vetoes(graph, starts, personas, budget, cards, [*vetoes, new], solve)
    offer = None
    edge = graph.edge(new.edge_id)
    card = cards.card_for(edge.kind) if cards is not None else None
    if card is not None and edge.detectable and card.detectable and card.noise_uplift > 0:
        offer = DetectionOffer(
            new.edge_id,
            card.detection_cost,
            card.noise_uplift,
            card.detection_rule,
            taken=any(f.edge_id == new.edge_id and f.action == "detect" for f in plan.fixes),
        )
    return VetoResult(new, previous, plan, offer)
