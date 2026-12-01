"""Load and validate ``cost_cards/personas.yaml``."""

import math
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from professor.errors import CostCardError
from professor.paths import default_cards_dir
from professor.solver.personas import Persona, PersonaSet


class _Weights(BaseModel):
    model_config = ConfigDict(extra="forbid")
    effort: float = Field(ge=0)
    noise: float = Field(ge=0)
    risk: float = Field(ge=0)


class _Rationale(BaseModel):
    model_config = ConfigDict(extra="forbid")
    effort: str = Field(min_length=10)
    noise: str = Field(min_length=10)
    risk: str = Field(min_length=10)


class _Persona(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    summary: str
    prior: float = Field(gt=0, le=1)
    weights: _Weights
    rationale: _Rationale


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str
    personas: dict[str, _Persona] = Field(min_length=1)

    @model_validator(mode="after")
    def _priors_sum_to_one(self) -> "_File":
        total = sum(p.prior for p in self.personas.values())
        if not math.isclose(total, 1.0, abs_tol=1e-6):
            raise ValueError(f"persona priors must sum to 1, got {total}")
        return self


def load_personas(path: str | Path | None = None) -> PersonaSet:
    """Read personas (default: the shipped ``personas.yaml``)."""
    file = Path(path) if path is not None else default_cards_dir() / "personas.yaml"
    try:
        doc = yaml.safe_load(file.read_text(encoding="utf-8"))
        parsed = _File.model_validate(doc)
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise CostCardError(f"invalid personas file {file}: {exc}") from exc
    personas = tuple(
        Persona(
            key=key,
            name=p.name,
            summary=p.summary,
            prior=p.prior,
            effort=p.weights.effort,
            noise=p.weights.noise,
            risk=p.weights.risk,
            rationale=p.rationale.model_dump(),
        )
        for key, p in parsed.personas.items()
    )
    return PersonaSet(personas, parsed.version)
