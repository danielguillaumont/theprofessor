"""Golden graphs: hand-built graphs whose answers were worked out by hand (BUILD_PLAN §8).

Each YAML file in ``graphs/`` lists edges as ``[src, kind, dst, effort, removal_cost]`` and the
expected reachability, shortest path, k-shortest path costs and min cut. Paths are computed on
the full Moscow pipeline (prune, then contract) and expanded back to original edges.
"""

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from professor.graph import Graph
from professor.kinds import T0_ID
from professor.moscow import (
    contract_memberof_chains,
    k_shortest_paths,
    min_cut,
    nodes_reaching_tier_zero,
    prune_to_tier_zero,
    shortest_path,
)
from professor.solver.double_oracle import solve_double_oracle
from professor.solver.exact import solve_exact
from professor.solver.problem import Plan, Problem, prepare
from tests.helpers import build, effort, effort_personas

GOLDEN = sorted((Path(__file__).parent / "graphs").glob("*.yaml"))


def load(path: Path) -> tuple[Graph, dict[str, Any]]:
    """Build the graph described by a golden file and return it with the file contents."""
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    rows = [tuple(r) for r in doc["edges"]]
    g = build(
        rows,
        tier_zero=doc["tier_zero"],
        users=doc["users"],
        locked=doc.get("locked", []),
        unremovable=doc.get("unremovable", []),
    )
    return g, doc


def test_there_are_at_least_ten_golden_graphs() -> None:
    assert len(GOLDEN) >= 10


@pytest.mark.parametrize("path", GOLDEN, ids=[p.stem for p in GOLDEN])
def test_golden(path: Path) -> None:
    g, doc = load(path)
    exp = doc["expected"]
    users = g.principal_ids()

    reach = nodes_reaching_tier_zero(g)
    assert sorted(u for u in users if u in reach) == sorted(exp["reachable"])

    if not exp["reachable"]:
        assert shortest_path(g, users, T0_ID, effort) is None
        assert exp["shortest"] is None and exp["k_paths"] == []
    else:
        pruned = prune_to_tier_zero(g)
        if "pruned_edges" in exp:
            assert sorted(set(g.edge_ids()) - set(pruned.edge_ids())) == sorted(exp["pruned_edges"])
        starts = [u for u in users if pruned.has_node(u)]
        con = contract_memberof_chains(pruned, protected=starts)
        if "contracted_nodes" in exp:
            assert list(con.removed_nodes) == exp["contracted_nodes"]
        best = shortest_path(con.graph, starts, T0_ID, effort)
        assert best is not None and math.isclose(best.cost, exp["shortest"]["cost"])
        if "edges" in exp["shortest"]:
            assert con.expand(best.edges) == exp["shortest"]["edges"]
        paths = k_shortest_paths(con.graph, starts, T0_ID, 10, effort)
        assert [p.cost for p in paths] == [float(c) for c in exp["k_paths"]]
        # The contracted pipeline's cut costs the same and maps back to a real cut.
        reduced = min_cut(con.graph, starts)
        full = min_cut(g, users)
        assert reduced.feasible == full.feasible
        if full.feasible:
            assert math.isclose(reduced.cost, full.cost)
            fixes = {con.resolve_fix(e, pruned) for e in reduced.edges}
            assert shortest_path(g.without_edges(fixes), users, T0_ID, effort) is None

    cut = min_cut(g, users)
    if exp["min_cut"].get("feasible", True) is False:
        assert not cut.feasible
    else:
        assert cut.feasible
        assert math.isclose(cut.cost, exp["min_cut"]["cost"])
        assert sorted(cut.edges) == sorted(exp["min_cut"]["edges"])


INTERDICTION = [p for p in GOLDEN if "interdiction" in yaml.safe_load(p.read_text())["expected"]]


def test_interdiction_goldens_cover_most_graphs() -> None:
    assert len(INTERDICTION) >= 10


@pytest.mark.parametrize("solver", [solve_exact, solve_double_oracle], ids=["exact", "oracle"])
@pytest.mark.parametrize("path", INTERDICTION, ids=[p.stem for p in INTERDICTION])
def test_golden_interdiction(path: Path, solver: Callable[[Problem], Plan]) -> None:
    g, doc = load(path)
    for case in doc["expected"]["interdiction"]:
        problem = prepare(g, g.principal_ids(), effort_personas(), case["budget"])
        plan = solver(problem)
        assert plan.optimal
        assert sorted(f.edge_id for f in plan.fixes) == sorted(case["fixes"]), case
        assert all(f.action == "remove" for f in plan.fixes)
        (outcome,) = plan.outcomes
        if case["cost"] is None:
            assert outcome.contained, case
        else:
            assert outcome.cost == pytest.approx(case["cost"]), case
