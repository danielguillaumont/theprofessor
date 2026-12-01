"""Arturo: what a fix would break, estimated only from collected data (BUILD_PLAN §6.7).

For removing edge ``src -> dst`` Arturo reports:

* **affected principals**: enabled users and computers that hold the right directly (``src``) or
  inherit it through group membership (members of ``src``, transitively). For ``HasSession`` the
  affected principal is the signed-in user (``dst``).
* **Tier Zero touch**: whether the change edits a Tier Zero object (``src`` or ``dst``), which
  usually means Tier Zero change control.
* **active principals / sign-ins**: only when a sign-in activity CSV was imported; how many
  affected principals signed in during the export window, and how many sign-ins that is.

Every value is labelled ``estimate``. An admin override replaces the value and relabels it
``override``. Arturo never guesses beyond the data: with no sign-in CSV, the activity fields are
absent rather than zero. Pure functions; O(V + E) per edge.
"""

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from professor.errors import ProfessorError
from professor.graph import Graph
from professor.kinds import T0_ID

MEMBERSHIP_KINDS = frozenset({"MemberOf", "AZMemberOf"})
SESSION_KINDS = frozenset({"HasSession"})

Label = Literal["estimate", "override"]
Value = int | float | bool | str


@dataclass(frozen=True, slots=True)
class Estimate:
    """One labelled value. ``basis`` says which collected data it came from."""

    name: str
    value: Value
    label: Label
    basis: str


@dataclass(frozen=True, slots=True)
class Impact:
    """Arturo's estimates for one edge."""

    edge_id: str
    kind: str
    affected: tuple[str, ...]
    estimates: tuple[Estimate, ...]

    def get(self, name: str) -> Estimate | None:
        """Estimate by name, if present."""
        return next((e for e in self.estimates if e.name == name), None)


def members_of(graph: Graph, group: str) -> set[str]:
    """Every node that is a (transitive) member of ``group``, excluding ``group``. O(V + E)."""
    seen: set[str] = set()
    queue = deque([group])
    while queue:
        g = queue.popleft()
        for e in graph.in_edges(g):
            if e.kind in MEMBERSHIP_KINDS and e.src not in seen and e.src != group:
                seen.add(e.src)
                queue.append(e.src)
    return seen


def affected_principals(graph: Graph, edge_id: str) -> tuple[str, ...]:
    """Enabled principals that lose the right if ``edge_id`` is removed, sorted."""
    edge = graph.edge(edge_id)
    holders = {edge.dst} if edge.kind in SESSION_KINDS else {edge.src, *members_of(graph, edge.src)}
    out = []
    for n in holders:
        if n == T0_ID or not graph.has_node(n):
            continue
        node = graph.node(n)
        if node.is_principal and node.enabled:
            out.append(n)
    return tuple(sorted(out))


def estimate_impact(
    graph: Graph,
    edge_id: str,
    signins: Mapping[str, int] | None = None,
    overrides: Mapping[str, Value] | None = None,
) -> Impact:
    """Arturo's estimates for removing ``edge_id``. ``signins`` maps node id -> sign-in count.

    Raises :class:`ProfessorError` for an unknown edge or an override of an unknown field.
    """
    if not graph.has_edge(edge_id):
        raise ProfessorError(f"unknown edge {edge_id}")
    edge = graph.edge(edge_id)
    affected = affected_principals(graph, edge_id)
    tz = {n for n in (edge.src, edge.dst) if graph.has_node(n) and graph.node(n).tier_zero}
    estimates = [
        Estimate("affected_principals", len(affected), "estimate", "graph: holder + group members"),
        Estimate("tier_zero_touch", bool(tz), "estimate", "graph: tier zero flags"),
    ]
    if signins is not None:
        active = [n for n in affected if signins.get(n, 0) > 0]
        estimates += [
            Estimate("active_principals", len(active), "estimate", "sign-in activity CSV"),
            Estimate(
                "sign_ins", sum(signins.get(n, 0) for n in affected), "estimate", "sign-in CSV"
            ),
        ]
    if overrides:
        known = {e.name for e in estimates}
        unknown = sorted(set(overrides) - known)
        if unknown:
            raise ProfessorError(f"cannot override unknown Arturo field(s): {', '.join(unknown)}")
        estimates = [
            Estimate(e.name, overrides[e.name], "override", "admin override")
            if e.name in overrides
            else e
            for e in estimates
        ]
    return Impact(edge_id, edge.kind, affected, tuple(estimates))
