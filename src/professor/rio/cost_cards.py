"""Load, validate and apply cost cards (BUILD_PLAN §5.2).

Layout of a card directory::

    _schema.json      JSON Schema every card must satisfy
    _cardset.yaml     {version: "x.y.z"} for the whole set
    _default.yaml     fallback card for edge kinds without their own card
    <group>/<Kind>.yaml  one card per edge kind (ad/, adcs/, entra/, ...)

The card-set hash is computed over the parsed cards in canonical JSON, so it does not change
with line endings or file layout, only with card content.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from professor.errors import CostCardError
from professor.graph import CostVector, Graph
from professor.kinds import TIER_ZERO_EDGE_KIND

DEFAULT_CARD_KIND = "_default"


@dataclass(frozen=True, slots=True)
class Range:
    """A ``low <= typical <= high`` interval used for sampling and point estimates."""

    low: float
    typical: float
    high: float


@dataclass(frozen=True, slots=True)
class CardSource:
    """A citation backing a card's numbers."""

    title: str
    url: str


@dataclass(frozen=True, slots=True)
class CostCard:
    """Validated cost card for one edge kind."""

    edge_kind: str
    card_version: int
    effort: Range
    noise: Range
    reliability: Range
    removal_cost: float
    removable: bool
    detectable: bool
    detection_rule: str | None
    noise_uplift: float
    detection_cost: float
    rationale: str
    sources: tuple[CardSource, ...]

    def typical_cost(self) -> CostVector:
        """Point estimate of the attacker cost vector."""
        return CostVector.from_reliability(
            self.effort.typical, self.noise.typical, self.reliability.typical
        )


@dataclass(frozen=True, slots=True)
class CardSet:
    """All cards in a directory plus the identifiers every plan must record."""

    cards: Mapping[str, CostCard]
    default: CostCard
    version: str
    hash: str
    fallback_kinds: frozenset[str] = field(default_factory=frozenset)

    def card_for(self, kind: str) -> CostCard:
        """Card for ``kind``, or the default card. O(1)."""
        return self.cards.get(kind, self.default)


def _range(doc: Mapping[str, Any], name: str, kind: str) -> Range:
    r = Range(float(doc["low"]), float(doc["typical"]), float(doc["high"]))
    if not r.low <= r.typical <= r.high:
        raise CostCardError(f"{kind}: {name} must satisfy low <= typical <= high, got {r}")
    return r


def load_schema(directory: Path) -> dict[str, Any]:
    """Read ``_schema.json`` from ``directory``."""
    path = directory / "_schema.json"
    try:
        schema: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CostCardError(f"cannot read card schema {path}: {exc}") from exc
    return schema


def parse_card(doc: object, schema: Mapping[str, Any], label: str = "card") -> CostCard:
    """Validate one decoded card against ``schema`` and semantic rules; return it."""
    try:
        jsonschema.validate(doc, schema)
    except jsonschema.ValidationError as exc:
        raise CostCardError(f"{label}: {exc.json_path}: {exc.message}") from exc
    if not isinstance(doc, Mapping):  # unreachable: the schema requires an object
        raise CostCardError(f"{label}: card must be a mapping")
    kind = str(doc["edge_kind"])
    detection_cost = doc.get("detection_cost") or {}
    return CostCard(
        edge_kind=kind,
        card_version=int(doc["card_version"]),
        effort=_range(doc["effort"], "effort", kind),
        noise=_range(doc["noise"], "noise", kind),
        reliability=_range(doc["reliability"], "reliability", kind),
        removal_cost=float(doc["removal_cost"]["typical"]),
        removable=bool(doc.get("removable", True)),
        detectable=bool(doc["detectable"]),
        detection_rule=doc.get("detection_rule"),
        noise_uplift=float(doc.get("noise_uplift", 0.0)),
        detection_cost=float(detection_cost.get("typical", 0.0)),
        rationale=str(doc["rationale"]).strip(),
        sources=tuple(CardSource(s["title"], s["url"]) for s in doc["sources"]),
    )


def _read_yaml(path: Path) -> Any:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise CostCardError(f"cannot read {path}: {exc}") from exc


def load_card_set(directory: str | Path) -> CardSet:
    """Load and validate every card under ``directory``. O(number of cards)."""
    root = Path(directory)
    schema = load_schema(root)
    meta = _read_yaml(root / "_cardset.yaml")
    if not isinstance(meta, Mapping) or not isinstance(meta.get("version"), str):
        raise CostCardError(f"{root / '_cardset.yaml'} must define a string 'version'")
    default = parse_card(_read_yaml(root / "_default.yaml"), schema, "_default.yaml")
    if default.edge_kind != DEFAULT_CARD_KIND:
        raise CostCardError(f"_default.yaml must have edge_kind {DEFAULT_CARD_KIND!r}")
    cards: dict[str, CostCard] = {}
    for path in sorted(p for p in root.glob("*/**/*.yaml")):
        rel = path.relative_to(root).as_posix()
        card = parse_card(_read_yaml(path), schema, rel)
        if card.edge_kind != path.stem:
            raise CostCardError(f"{rel}: file name must match edge_kind {card.edge_kind!r}")
        if card.edge_kind in cards:
            raise CostCardError(f"{rel}: duplicate card for {card.edge_kind}")
        cards[card.edge_kind] = card
    return CardSet(cards, default, str(meta["version"]), _hash(cards, default, meta["version"]))


def _hash(cards: Mapping[str, CostCard], default: CostCard, version: str) -> str:
    def as_dict(c: CostCard) -> dict[str, Any]:
        return {
            "edge_kind": c.edge_kind,
            "card_version": c.card_version,
            "effort": [c.effort.low, c.effort.typical, c.effort.high],
            "noise": [c.noise.low, c.noise.typical, c.noise.high],
            "reliability": [c.reliability.low, c.reliability.typical, c.reliability.high],
            "removal_cost": c.removal_cost,
            "removable": c.removable,
            "detectable": c.detectable,
            "detection_rule": c.detection_rule,
            "noise_uplift": c.noise_uplift,
            "detection_cost": c.detection_cost,
        }

    payload = {
        "version": version,
        "default": as_dict(default),
        "cards": [as_dict(cards[k]) for k in sorted(cards)],
    }
    blob = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()


def apply_cards(graph: Graph, cards: CardSet) -> tuple[Graph, CardSet]:
    """Return a copy of ``graph`` whose edges carry typical costs from ``cards``.

    Virtual ``TierZero`` edges are left untouched. The returned card set records which edge
    kinds fell back to the default card. Vetoes (``locked``) are preserved. O(V + E).
    """
    out = graph.copy()
    fallback: set[str] = set()
    for edge in out.edges():
        if edge.kind == TIER_ZERO_EDGE_KIND:
            continue
        card = cards.cards.get(edge.kind)
        if card is None:
            fallback.add(edge.kind)
            card = cards.default
        out.replace_edge(
            replace(
                edge,
                cost=card.typical_cost(),
                removal_cost=card.removal_cost,
                removable=card.removable,
                detectable=card.detectable,
            )
        )
    return out, replace(cards, fallback_kinds=frozenset(fallback))
