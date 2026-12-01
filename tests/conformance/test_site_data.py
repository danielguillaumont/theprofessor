"""Every number on the public site comes from a real run (CLAUDE.md hard rule 6).

The site's recorded files are re-derived here: the benchmark data must equal
bench/results/solvers.json, and sampled Endgame runs are re-solved through the API and must
match the recorded ones exactly.
"""

import json
from typing import Any

import pytest
from scripts.site_data import (
    BENCH,
    DEMO_BUDGET,
    ENDGAME,
    ROBUST_SAMPLES,
    _client,
    _solve,
    bench,
    dump,
    robust_budgets,
)


@pytest.fixture(scope="module")
def recorded() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(ENDGAME.read_text(encoding="utf-8"))
    return data


def test_bench_data_is_the_recorded_benchmark() -> None:
    assert BENCH.read_text(encoding="utf-8") == dump(bench())


def test_endgame_runs_reproduce(recorded: dict[str, Any]) -> None:
    client = _client()
    session = client.post("/api/sessions", json={"scenario": recorded["scenario"]}).json()
    assert session["card_set"] == recorded["card_set"] and session["seed"] == recorded["seed"]
    sid = session["id"]
    runs = {r["budget"]: r for r in recorded["runs"]}
    assert recorded["demo_budget"] == DEMO_BUDGET and recorded["robust_samples"] == ROBUST_SAMPLES
    assert runs[0.0]["nominal"]["fixes"] == []
    full = recorded["full_containment_cost"]
    assert runs[full]["nominal"]["exposure_after"] == 0.0
    with_robust = [b for b, r in runs.items() if r["robust"] is not None]
    assert with_robust == robust_budgets(list(runs), full)
    assert DEMO_BUDGET in with_robust and full in with_robust
    for budget in (0.0, 9.0, DEMO_BUDGET, full):
        got = json.loads(json.dumps(_solve(client, sid, {"budget": budget})))
        assert got == runs[budget]["nominal"], budget
    body = {"budget": DEMO_BUDGET, "robust": True, "samples": ROBUST_SAMPLES}
    robust = json.loads(json.dumps(_solve(client, sid, body)))
    assert robust == runs[DEMO_BUDGET]["robust"]
    assert robust["robust"]["swapped"]  # demo step 5 shows a real swap
    veto = recorded["vetoes"][0]
    body = {"budget": DEMO_BUDGET, "vetoes": [{"edge_id": veto["edge_id"], "reason": "demo"}]}
    assert json.loads(json.dumps(_solve(client, sid, body))) == veto["plan"]
