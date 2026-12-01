"""Benchmark harness helpers that decide what gets compared and recorded."""

from dataclasses import asdict

from bench.ijcai24_compare import TZ, collapse, disconnected
from bench.run import RobustRow, Row, merge, parse_robust_case
from professor.kinds import T0_ID, TIER_ZERO_EDGE_KIND
from tests.helpers import build


def test_collapse_merges_tier_zero_and_parallel_edges() -> None:
    g = build(
        [
            ("u1", "MemberOf", "g", 0, 1),
            ("g", "GenericAll", "da", 3, 2),
            ("g", "AdminTo", "da", 1, 5),
            ("g", "GenericWrite", "dc", 4, 2),
            ("u2", "AdminTo", "dc", 2, 2),
            ("da", "MemberOf", "dc", 0, 1),
        ],
        tier_zero=["da", "dc"],
        users=["u1", "u2"],
    )
    c = collapse(g)
    assert {n.id for n in c.nodes()} == {"u1", "u2", "g", TZ, T0_ID}
    plain = [e for e in c.edges() if e.kind != TIER_ZERO_EDGE_KIND]
    assert sorted((e.src, e.dst) for e in plain) == [("g", TZ), ("u1", "g"), ("u2", TZ)]
    merged = next(e for e in plain if e.src == "g")
    assert merged.kind == "Merged" and merged.cost.effort == 1
    assert all(e.removal_cost == 1.0 and e.removable for e in plain)
    sink = next(e for e in c.edges() if e.kind == TIER_ZERO_EDGE_KIND)
    assert (sink.src, sink.dst, sink.removable) == (TZ, T0_ID, False)


def test_disconnected_counts_starts_cut_off() -> None:
    g = build(
        [("u1", "MemberOf", "g"), ("g", "GenericAll", "da"), ("u2", "AdminTo", "da")],
        tier_zero=["da"],
        users=["u1", "u2"],
    )
    c = collapse(g)
    ids = {(e.src, e.dst): e.id for e in c.edges()}
    assert disconnected(c, ["u1", "u2"], set()) == 0
    assert disconnected(c, ["u1", "u2"], {ids[("g", TZ)]}) == 1
    assert disconnected(c, ["u1", "u2"], {ids[("g", TZ)], ids[("u2", TZ)]}) == 2


def _row(case: str, frac: float, objective: float) -> Row:
    return Row(
        case, 1, 1, 1, 1, 1, frac, 1.0, "exact", objective, None, None, True, 0, 0, 0.0, 0.0, 0.0, 0
    )


def test_merge_replaces_rerun_cases_and_keeps_order() -> None:
    old = {
        "rows": [asdict(_row("royal-mint", 0.5, 1)), asdict(_row("scaled-1000", 0.5, 2))],
        "robust": [],
    }
    rows, robust = merge(old, [_row("scaled-10000", 0.5, 4), _row("scaled-1000", 0.25, 3)], [])
    assert [(r.case, r.objective) for r in rows] == [
        ("royal-mint", 1),
        ("scaled-1000", 3),
        ("scaled-10000", 4),
    ]
    assert robust == []


def _robust(case: str, budget: float, value: float) -> RobustRow:
    return RobustRow(case, budget, "average", 8, 7, 2, 1, 1, False, 1.0, 1.0, value, value,
                     value, value, 0.0)  # fmt: skip


def test_robust_rows_merge_by_case_and_budget() -> None:
    old = {
        "rows": [asdict(_row("scaled-1000", 0.5, 2))],
        "robust": [asdict(_robust("royal-mint", 5.75, 1)), asdict(_robust("bank-of-spain", 6, 2))],
    }
    new = [_robust("bank-of-spain", 6, 3), _robust("bank-of-spain", 28.5, 4)]
    rows, robust = merge(old, [_row("bank-of-spain", 0.5, 5)], new)
    assert [r.case for r in rows] == ["bank-of-spain", "scaled-1000"]
    assert [(r.case, r.budget, r.mean_value) for r in robust] == [
        ("royal-mint", 5.75, 1),
        ("bank-of-spain", 6, 3),
        ("bank-of-spain", 28.5, 4),
    ]


def test_parse_robust_case() -> None:
    assert parse_robust_case("royal-mint") == ("royal-mint", None)
    assert parse_robust_case("bank-of-spain@6") == ("bank-of-spain", 6.0)
