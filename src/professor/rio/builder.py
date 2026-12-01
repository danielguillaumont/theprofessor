"""Accumulate nodes and edges from one or more input files, then build a :class:`Graph`.

The builder deduplicates nodes by id (merging kinds and flags) and edges by
``(kind, src, dst)``. References to unknown nodes create placeholder ``Base`` nodes, the same
way BloodHound CE does for unresolved SIDs.
"""

import logging
from dataclasses import dataclass, field

from professor.graph import Edge, Graph, Node, Source, make_edge_id
from professor.kinds import is_traversable

log = logging.getLogger(__name__)

_DCSYNC_PAIR = ("GetChanges", "GetChangesAll")
_MEMBERSHIP = ("MemberOf", "AZMemberOf")


@dataclass(slots=True)
class _NodeRec:
    id: str
    kinds: list[str]
    name: str
    tier_zero: bool
    enabled: bool
    source: Source
    placeholder: bool


@dataclass(slots=True)
class BuildStats:
    """Counts reported after a build."""

    nodes: int = 0
    edges: int = 0
    placeholders: int = 0
    dropped_non_traversable: int = 0
    dropped_self_loops: int = 0
    derived_dcsync: int = 0
    tier_zero_by_membership: int = 0


@dataclass(slots=True)
class GraphBuilder:
    """Mutable accumulator used by every Rio parser."""

    _nodes: dict[str, _NodeRec] = field(default_factory=dict)
    _edges: dict[tuple[str, str, str], None] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def add_node(
        self,
        node_id: str,
        kinds: list[str] | tuple[str, ...],
        name: str | None = None,
        *,
        tier_zero: bool = False,
        enabled: bool = True,
        source: Source = Source.AD,
    ) -> None:
        """Add or merge a fully described node. O(len(kinds))."""
        clean = [k for k in kinds if k and k != "Base"] or ["Base"]
        rec = self._nodes.get(node_id)
        if rec is None or rec.placeholder:
            self._nodes[node_id] = _NodeRec(
                node_id, clean, name or node_id, tier_zero, enabled, source, placeholder=False
            )
            if rec is not None:
                self._nodes[node_id].tier_zero |= rec.tier_zero
            return
        for k in clean:
            if k not in rec.kinds and k != "Base":
                rec.kinds.append(k)
        if "Base" in rec.kinds and len(rec.kinds) > 1:
            rec.kinds.remove("Base")
        rec.tier_zero |= tier_zero
        if name and rec.name == rec.id:
            rec.name = name

    def ensure_node(self, node_id: str, kind: str = "Base", source: Source = Source.AD) -> None:
        """Create a placeholder node if ``node_id`` is not known yet."""
        if node_id not in self._nodes:
            kinds = [kind] if kind and kind not in ("Base", "Unknown") else ["Base"]
            self._nodes[node_id] = _NodeRec(
                node_id, kinds, node_id, False, True, source, placeholder=True
            )

    def mark_tier_zero(self, node_id: str) -> None:
        """Flag an existing node as Tier Zero."""
        if node_id in self._nodes:
            self._nodes[node_id].tier_zero = True

    def add_edge(
        self,
        kind: str,
        src: str,
        dst: str,
        *,
        src_kind: str = "Base",
        dst_kind: str = "Base",
        source: Source = Source.AD,
    ) -> None:
        """Record an edge, creating placeholder endpoints when needed. O(1)."""
        self.ensure_node(src, src_kind, source)
        self.ensure_node(dst, dst_kind, source)
        self._edges[(kind, src, dst)] = None

    def has_node(self, node_id: str) -> bool:
        """Whether the node has been seen (as a full node or placeholder)."""
        return node_id in self._nodes

    def node_kinds(self, node_id: str) -> list[str]:
        """Kinds recorded so far for ``node_id`` (empty if unknown)."""
        rec = self._nodes.get(node_id)
        return list(rec.kinds) if rec else []

    def edge_keys(self) -> list[tuple[str, str, str]]:
        """Recorded ``(kind, src, dst)`` triples in insertion order."""
        return list(self._edges)

    def build(self, *, include_non_traversable: bool = False) -> tuple[Graph, BuildStats]:
        """Materialise the graph. Derives ``DCSync`` from ``GetChanges`` + ``GetChangesAll``.

        Non-traversable kinds are dropped unless ``include_non_traversable`` is set.
        Complexity O(V + E).
        """
        stats = BuildStats()
        keys = list(self._edges)
        present = set(keys)
        for kind, src, dst in list(keys):
            pair = kind == _DCSYNC_PAIR[0] and (_DCSYNC_PAIR[1], src, dst) in present
            if pair and ("DCSync", src, dst) not in present:
                keys.append(("DCSync", src, dst))
                present.add(("DCSync", src, dst))
                stats.derived_dcsync += 1

        stats.tier_zero_by_membership = self._close_tier_zero_membership()
        graph = Graph()
        for rec in self._nodes.values():
            stats.placeholders += rec.placeholder
            graph.add_node(
                Node(
                    id=rec.id,
                    kinds=tuple(rec.kinds),
                    name=rec.name,
                    tier_zero=rec.tier_zero,
                    enabled=rec.enabled,
                    source=rec.source,
                )
            )
        for kind, src, dst in keys:
            if src == dst:
                stats.dropped_self_loops += 1
                continue
            if not include_non_traversable and not is_traversable(kind):
                stats.dropped_non_traversable += 1
                continue
            graph.add_edge(Edge(id=make_edge_id(kind, src, dst), kind=kind, src=src, dst=dst))
        stats.nodes, stats.edges = graph.num_nodes, graph.num_edges
        if stats.placeholders:
            log.info("created %d placeholder nodes for unresolved ids", stats.placeholders)
        return graph, stats

    def _close_tier_zero_membership(self) -> int:
        """Members (direct or nested) of Tier Zero groups are Tier Zero, as in BloodHound CE's
        default Tier Zero selectors. Returns how many nodes were newly flagged. O(V + E)."""
        members_of: dict[str, list[str]] = {}
        for kind, src, dst in self._edges:
            if kind in _MEMBERSHIP:
                members_of.setdefault(dst, []).append(src)
        stack = [n for n, rec in self._nodes.items() if rec.tier_zero]
        added = 0
        while stack:
            for member in members_of.get(stack.pop(), []):
                rec = self._nodes[member]
                if not rec.tier_zero:
                    rec.tier_zero = True
                    added += 1
                    stack.append(member)
        return added
