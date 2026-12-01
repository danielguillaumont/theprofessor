"""Shared test helpers: tiny graph builders and Hypothesis strategies for random graphs."""

from collections.abc import Iterable

import networkx as nx
from hypothesis import strategies as st

from professor.graph import CostVector, Edge, Graph, Node, with_super_sink
from professor.kinds import T0_ID
from professor.solver.personas import Persona, PersonaSet


def effort_personas(noise: float = 0.0) -> PersonaSet:
    """A single persona that scores edges by effort (plus ``noise`` x noise), prior 1."""
    return PersonaSet((Persona("effort", "Effort", "test persona", 1.0, 1.0, noise, 0.0),), "test")


def build(
    edges: Iterable[
        tuple[str, str, str] | tuple[str, str, str, float] | tuple[str, str, str, float, float]
    ],
    tier_zero: Iterable[str] = (),
    users: Iterable[str] = (),
    locked: Iterable[str] = (),
    unremovable: Iterable[str] = (),
) -> Graph:
    """Build a graph from ``(src, kind, dst[, effort[, removal_cost]])`` tuples.

    Nodes named in ``users`` are enabled ``User`` principals; everything else is a ``Group``.
    Edge ids are ``kind:src->dst``. The super-sink is added.
    """
    tz, us = set(tier_zero), set(users)
    locked_ids, fixed = set(locked), set(unremovable)
    g = Graph()
    rows = list(edges)
    seen: list[str] = []
    for row in rows:
        for n in (row[0], row[2]):
            if n not in seen:
                seen.append(n)
    for n in [*us, *tz]:
        if n not in seen:
            seen.append(n)
    for n in seen:
        kind = "User" if n in us else "Group"
        g.add_node(Node(n, (kind,), n, tier_zero=n in tz))
    for row in rows:
        src, kind, dst = row[0], row[1], row[2]
        effort = float(row[3]) if len(row) > 3 else 1.0  # type: ignore[misc]
        removal = float(row[4]) if len(row) > 4 else 1.0  # type: ignore[misc]
        eid = f"{kind}:{src}->{dst}"
        g.add_edge(
            Edge(
                eid,
                kind,
                src,
                dst,
                cost=CostVector(effort, 0.0, 0.0),
                removal_cost=removal,
                locked=eid in locked_ids,
                removable=eid not in fixed,
            )
        )
    return with_super_sink(g)


def effort(edge: Edge) -> float:
    """Weight function used throughout tests: the effort component."""
    return edge.cost.effort


@st.composite
def random_graphs(draw: st.DrawFn, max_nodes: int = 9, multi: bool = True) -> Graph:
    """Random attack graphs with users, Tier Zero targets, weights and removal costs."""
    n = draw(st.integers(3, max_nodes))
    names = [f"n{i}" for i in range(n)]
    n_users = draw(st.integers(1, max(1, n // 2)))
    users = names[:n_users]
    tz = draw(
        st.lists(
            st.sampled_from(names[n_users:] or names[-1:]), min_size=1, max_size=2, unique=True
        )
    )
    raw = draw(
        st.lists(
            st.tuples(
                st.sampled_from(names),
                st.sampled_from(["MemberOf", "GenericAll", "AdminTo"]),
                st.sampled_from(names),
                st.integers(0, 6),
                st.integers(1, 5),
                st.booleans(),
            ),
            max_size=n * 3,
        )
    )
    rows, keys, fixed = [], set(), []
    for src, kind, dst, w, r, removable in raw:
        key = (kind, src, dst) if multi else (src, dst)
        if src == dst or key in keys:
            continue
        keys.add(key)
        rows.append((src, kind, dst, float(w), float(r)))
        if not removable:
            fixed.append(f"{kind}:{src}->{dst}")
    return build(rows, tier_zero=tz, users=users, unremovable=fixed)


def to_networkx(g: Graph, weight: str = "effort") -> nx.MultiDiGraph:
    """Convert to NetworkX for cross-checking (``weight`` and ``capacity`` attributes)."""
    out = nx.MultiDiGraph()
    out.add_nodes_from(g.node_ids())
    for e in g.edges():
        cap = e.removal_cost if e.interdictable else float("inf")
        out.add_edge(e.src, e.dst, key=e.id, weight=e.cost.effort, capacity=cap)
    return out


__all__ = ["T0_ID", "build", "effort", "random_graphs", "to_networkx"]
