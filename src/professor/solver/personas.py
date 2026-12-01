"""Attacker personas and scalarized edge costs (BUILD_PLAN §5.3).

A persona turns an edge's cost vector into one number::

    c_a^p = w_effort * effort + w_noise * noise + w_risk * risk      (risk = 1 - reliability)

Detection fixes are partial interdiction (§6.2): a detected edge costs
``noise_uplift * w_noise`` more for persona ``p``.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from professor.errors import ProfessorError
from professor.graph import CostVector, Edge
from professor.moscow.view import WeightFn


@dataclass(frozen=True, slots=True)
class Persona:
    """An attacker persona: weights over ``(effort, noise, risk)`` and a prior."""

    key: str
    name: str
    summary: str
    prior: float
    effort: float
    noise: float
    risk: float
    rationale: Mapping[str, str] = field(default_factory=dict)

    def cost(self, c: CostVector) -> float:
        """Scalarized cost of a cost vector. O(1)."""
        return self.effort * c.effort + self.noise * c.noise + self.risk * c.risk

    def weight(self, uplift: Mapping[str, float] | None = None) -> WeightFn:
        """Edge weight function for Moscow; ``uplift`` maps edge id -> extra noise."""
        extra = uplift or {}

        def w(edge: Edge) -> float:
            return self.cost(edge.cost) + self.noise * extra.get(edge.id, 0.0)

        return w


@dataclass(frozen=True, slots=True)
class PersonaSet:
    """All personas, in file order, plus the set version every plan records."""

    personas: tuple[Persona, ...]
    version: str

    def get(self, key: str) -> Persona:
        """Persona by key; raises :class:`ProfessorError` if unknown."""
        for p in self.personas:
            if p.key == key:
                return p
        raise ProfessorError(f"unknown persona {key!r}")

    @property
    def keys(self) -> tuple[str, ...]:
        """Persona keys in file order."""
        return tuple(p.key for p in self.personas)
