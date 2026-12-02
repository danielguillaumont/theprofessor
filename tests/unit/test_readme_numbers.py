"""Phase 4 gate: every number in the README is traceable to bench/ or a scenario run.

Each figure the README states is recomputed here from the file it cites, so editing either
side without the other fails CI (CLAUDE.md hard rule 6).
"""

import json
import re
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
README = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
SOLVERS: dict[str, Any] = json.loads((ROOT / "bench/results/solvers.json").read_text("utf-8"))
IJCAI: dict[str, Any] = json.loads((ROOT / "bench/results/ijcai24.json").read_text("utf-8"))
ENDGAME: dict[str, Any] = json.loads(
    (ROOT / "web/site-public/data/endgame.json").read_text("utf-8")
)


def r(x: float, places: int = 2) -> str:
    """Round half up, as a reader rounds (1.135 -> 1.14), not as binary floats do."""
    q = Decimal(1).scaleb(-places)
    return str(Decimal(str(x)).quantize(q, rounding=ROUND_HALF_UP))


def has(text: str) -> None:
    assert text in README, f"README is missing {text!r}"


def run_at(budget: float) -> dict[str, Any]:
    run: dict[str, Any] = next(x for x in ENDGAME["runs"] if x["budget"] == budget)["nominal"]
    return run


def test_endgame_full_budget_headline() -> None:
    full = ENDGAME["full_containment_cost"]
    plan = run_at(full)
    assert plan["exposure_after"] == 0.0 and plan["optimal"]
    has(f"Full budget, {r(full, 0)} admin-hours:** {len(plan['fixes'])} fixes")
    has(f"exposure from **{r(plan['exposure_before'], 1)}% to 0%**")


def test_endgame_half_budget_route_costs() -> None:
    plan = run_at(ENDGAME["demo_budget"])
    has(f"Half budget, {ENDGAME['demo_budget']} admin-hours:** {len(plan['fixes'])} fixes")
    for key, name in (("tokyo", "Tokyo"), ("berlin", "Berlin"), ("palermo", "Palermo")):
        before, after = plan["cheapest_before"][key], plan["cheapest_after"][key]
        has(f"{name} {r(before)} → {r(after)}")
    has(f"({r(plan['exposure_before'], 1)}% → {r(plan['exposure_after'], 1)}%)")


@pytest.mark.parametrize(
    ("case", "label"),
    [
        ("royal-mint", "Royal Mint"),
        ("bank-of-spain", "Bank of Spain (hybrid)"),
        ("scaled-1000", "scaled 1k"),
        ("scaled-10000", "scaled 10k"),
        ("scaled-100000", "scaled 100k"),
    ],
)
def test_benchmark_table_row(case: str, label: str) -> None:
    rows = {
        x["solver"]: x for x in SOLVERS["rows"] if x["case"] == case and x["budget_fraction"] == 0.5
    }
    exact, oracle = rows["exact"], rows["double-oracle"]

    def cell(x: dict[str, Any]) -> str:
        return f"{r(x['runtime_s'])} s, optimal" if x["optimal"] else "not proven in 60 s"

    nodes, edges = f"{exact['nodes']:,}", f"{exact['edges']:,}"
    has(f"| {label} | {nodes} / {edges} | {cell(exact)} | {cell(oracle)} |")


def test_benchmark_claims() -> None:
    env = SOLVERS["environment"]
    has(f"{env['cpus']} CPUs")
    has("OR-Tools " + ".".join(env["ortools"].split(".")[:2]))
    assert env["platform"].startswith("Windows-11")
    has("Windows 11")
    small = [x for x in SOLVERS["rows"] if x["nodes"] < 50_000]
    assert all(x["optimal"] for x in small)  # "up to 10k ... prove optimality ... and agree"
    for case in {x["case"] for x in small}:
        for frac in (0.25, 0.5, 1.0):
            objs = {
                x["objective"] for x in small if x["case"] == case and x["budget_fraction"] == frac
            }
            assert len(objs) == 1, (case, frac)
    big = [x for x in SOLVERS["rows"] if x["case"] == "scaled-100000"]
    exact_full = next(x for x in big if x["solver"] == "exact" and x["budget_fraction"] == 1.0)
    assert exact_full["optimal"]
    assert not any(x["optimal"] for x in big if x is not exact_full)
    has(f"exact proves optimality only at full budget ({r(exact_full['runtime_s'])} s)")


def test_robust_claims() -> None:
    rows = {x["objective"]: x for x in SOLVERS["robust"] if x["case"] == "bank-of-spain"}
    avg, worst = rows["average"], rows["worst"]
    assert avg["swapped"] and not worst["swapped"]
    has(f"Bank of Spain at {avg['budget']} h ({avg['samples']} samples)")
    has(f"appears in only {r(avg['min_nominal_stability'] * 100, 1)}% of the sample optima")
    has(f"from {r(avg['nominal_mean_value'], 3)} to {r(avg['mean_value'], 3)}")
    has(f"from {r(avg['nominal_worst_value'], 3)} to {r(avg['worst_value'], 3)}")


def test_ijcai_comparison_claims() -> None:
    spiral = [x for x in IJCAI["rows"] if x["tool"] == "ijcai24-spiral"]
    compared = {x["case"] for x in spiral if not str(x.get("note", "")).startswith("not compared")}
    refused = {x["case"] for x in spiral if str(x.get("note", "")).startswith("not compared")}
    assert compared == {"royal-mint", "scaled-400"}
    assert refused == {"scaled-1000"}
    has("Only Royal Mint and a 400-node graph fit that license")


def test_sigma_rule_count() -> None:
    rules = [
        p
        for p in (ROOT / "detections").rglob("*.yml")
        if not p.name.endswith(".samples.yml")
        and re.search(r"^detection:", p.read_text(encoding="utf-8"), re.M)
    ]
    has(f"{len(rules)} Sigma rules")
