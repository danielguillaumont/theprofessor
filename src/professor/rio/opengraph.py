"""Parse BloodHound OpenGraph JSON.

Shape: ``{"metadata": {"source_kind": ...}, "graph": {"nodes": [...], "edges": [...]}}``.
Edges reference endpoints by ``id`` (default) or by ``name``. Nodes whose ids are AD SIDs or
Entra object ids merge with the same nodes from SharpHound or CE files, which is how hybrid
AD + Entra graphs are assembled.
"""

from collections.abc import Mapping
from typing import Any

from professor.errors import IngestError
from professor.graph import Source
from professor.rio.builder import GraphBuilder


def is_opengraph(doc: object) -> bool:
    """Whether ``doc`` looks like an OpenGraph document."""
    if not isinstance(doc, Mapping):
        return False
    graph = doc.get("graph")
    return isinstance(graph, Mapping) and isinstance(graph.get("nodes", []), list)


def _flag(props: Mapping[str, Any], *names: str) -> bool | None:
    for name in names:
        if name in props and props[name] is not None:
            return bool(props[name])
    return None


def parse_opengraph(doc: Mapping[str, Any], builder: GraphBuilder) -> None:
    """Add an OpenGraph document's nodes and edges to ``builder``. O(V + E)."""
    graph: Mapping[str, Any] = doc["graph"]
    by_name: dict[str, list[str]] = {}
    for raw in graph.get("nodes") or []:
        if not isinstance(raw, Mapping) or not raw.get("id"):
            raise IngestError("OpenGraph node without an id")
        node_id = str(raw["id"])
        kinds = [str(k) for k in raw.get("kinds") or []]
        if not kinds:
            raise IngestError(f"OpenGraph node {node_id!r} has no kinds")
        props: Mapping[str, Any] = raw.get("properties") or {}
        name = str(props.get("name") or props.get("displayname") or node_id)
        tags = props.get("system_tags") or ""
        tier_zero = bool(_flag(props, "isTierZero", "tier_zero")) or (
            isinstance(tags, str) and "admin_tier_0" in tags
        )
        enabled = _flag(props, "enabled")
        builder.add_node(
            node_id,
            kinds,
            name,
            tier_zero=tier_zero,
            enabled=True if enabled is None else enabled,
            source=Source.OPENGRAPH,
        )
        by_name.setdefault(name.upper(), []).append(node_id)

    def resolve(end: object, role: str) -> str:
        if not isinstance(end, Mapping) or "value" not in end:
            raise IngestError(f"OpenGraph edge has invalid {role}")
        value = str(end["value"])
        match_by = end.get("match_by", "id")
        if match_by == "id":
            return value
        if match_by == "name":
            hits = by_name.get(value.upper(), [])
            if len(hits) != 1:
                raise IngestError(f"OpenGraph {role} name {value!r} matches {len(hits)} nodes")
            return hits[0]
        raise IngestError(f"OpenGraph match_by {match_by!r} is not supported")

    for raw_edge in graph.get("edges") or []:
        if not isinstance(raw_edge, Mapping) or not raw_edge.get("kind"):
            raise IngestError("OpenGraph edge without a kind")
        src = resolve(raw_edge.get("start"), "start")
        dst = resolve(raw_edge.get("end"), "end")
        builder.add_edge(str(raw_edge["kind"]), src, dst, source=Source.OPENGRAPH)
