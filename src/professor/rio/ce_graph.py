"""Parse BloodHound CE graph JSON: the ``nodes``/``edges`` shape returned by the CE API
(``/api/v2/graphs/cypher``, shortest-path endpoints) and by the Explore view's JSON export.

Nodes are keyed by CE's internal id; we re-key them on ``objectId`` so that CE exports, raw
SharpHound files and OpenGraph files describing the same objects merge cleanly. Tier Zero comes
from CE's own ``isTierZero`` flag (or the ``admin_tier_0`` system tag).
"""

from collections.abc import Mapping
from typing import Any

from professor.errors import IngestError
from professor.graph import Source
from professor.rio.builder import GraphBuilder


def _payload(doc: object) -> Mapping[str, Any] | None:
    if not isinstance(doc, Mapping):
        return None
    inner = doc.get("data")
    if isinstance(inner, Mapping) and "nodes" in inner:
        doc = inner
    if isinstance(doc.get("nodes"), Mapping) and isinstance(doc.get("edges"), list):
        return doc
    return None


def is_ce_graph(doc: object) -> bool:
    """Whether ``doc`` looks like a BloodHound CE graph response or export."""
    return _payload(doc) is not None


def _source_for(kinds: list[str]) -> Source:
    return Source.ENTRA if any(k.startswith("AZ") for k in kinds) else Source.AD


def parse_ce_graph(doc: Mapping[str, Any], builder: GraphBuilder) -> None:
    """Add every node and edge in a CE graph document to ``builder``. O(V + E)."""
    payload = _payload(doc)
    if payload is None:
        raise IngestError("not a BloodHound CE graph document")
    key_to_id: dict[str, str] = {}
    for key, raw in payload["nodes"].items():
        if not isinstance(raw, Mapping):
            raise IngestError(f"CE node {key!r} is not an object")
        props: Mapping[str, Any] = raw.get("properties") or {}
        object_id = raw.get("objectId") or props.get("objectid")
        node_id = str(object_id).upper() if object_id else f"ce:{key}"
        key_to_id[str(key)] = node_id
        primary = str(raw.get("kind") or "Base")
        extra = [str(k) for k in raw.get("kinds") or [] if k not in ("Base", primary)]
        kinds = [primary, *extra]
        tags = props.get("system_tags") or ""
        tier_zero = bool(raw.get("isTierZero")) or (
            isinstance(tags, str) and "admin_tier_0" in tags
        )
        enabled = props.get("enabled")
        builder.add_node(
            node_id,
            kinds,
            str(raw.get("label") or props.get("name") or node_id),
            tier_zero=tier_zero,
            enabled=True if enabled is None else bool(enabled),
            source=_source_for(kinds),
        )
    for raw_edge in payload["edges"]:
        if not isinstance(raw_edge, Mapping):
            raise IngestError("CE edge is not an object")
        try:
            src = key_to_id[str(raw_edge["source"])]
            dst = key_to_id[str(raw_edge["target"])]
        except KeyError as exc:
            raise IngestError(f"CE edge references unknown node {exc.args[0]!r}") from exc
        kind = raw_edge.get("kind") or raw_edge.get("label")
        if not kind:
            raise IngestError(f"CE edge {src}->{dst} has no kind")
        builder.add_edge(str(kind), src, dst)
