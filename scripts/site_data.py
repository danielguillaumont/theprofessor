"""Build the public site's data from real runs of this code (CLAUDE.md hard rule 6).

    uv run python scripts/site_data.py            # write every file
    uv run python scripts/site_data.py --fast     # skip the Endgame solves (minutes)
    uv run python scripts/site_data.py --max-seconds 420   # resumable: stop, rerun to continue

Writes:

* ``web/site-public/data/royal-mint.json``: the priced Royal Mint planning graph the Pyodide
  engine re-plans on (node and edge order as on the server, per-persona edge weights, layout).
* ``tests/conformance/expected_royal_mint.json``: the live API's answers for fix sequences on
  Royal Mint. The engine must reproduce them exactly, under CPython (pytest) and Pyodide
  (``web/scripts/conformance.mjs``).
* ``web/site-public/data/endgame.json``: Bank of Spain budget solves and vetoes at the demo
  budget, each one a real ``POST /api/sessions/{sid}/solve``. Nominal solves cover every
  1.5 h step. Robust solves are heavy (memory and minutes each), so they cover every 4.5 h
  step, the demo budget and full containment.

Endgame solves are independent of each other, so finished ones are kept in a cache in the
system temp dir. A run cut short (``--max-seconds``, or a kill) resumes where it stopped.
* ``web/site-public/data/bench.json``: the solver benchmark rows from bench/results/solvers.json.

Everything is deterministic: same code, same files.
"""

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from professor.api import create_app
from professor.api.layout import layered_layout
from professor.api.session import SessionStore
from professor.kinds import T0_ID
from professor.solver.counterplay import CONTAINED, FALLBACK_CODENAMES

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "web" / "site-public" / "data"
EXPECTED = ROOT / "tests" / "conformance" / "expected_royal_mint.json"
SNAPSHOT = DATA / "royal-mint.json"
ENDGAME = DATA / "endgame.json"
BENCH = DATA / "bench.json"
MAX_STEPS = 8
ENDGAME_STEP = 1.5
ROBUST_STEP = 4.5
CACHE = Path(tempfile.gettempdir()) / "professor-site-endgame-cache.json"
DEMO_BUDGET = 28.5
ROBUST_SAMPLES = 32


def snapshot(scenario: str = "royal-mint") -> dict[str, Any]:
    """The planning graph a server session re-plans on, ready for the Pyodide engine."""
    s = SessionStore().create(scenario)
    g = s.heist.graph
    pos = layered_layout(g)
    personas = s.personas.personas
    weights = {p.key: p.weight() for p in personas}
    return {
        "scenario": s.scenario,
        "seed": s.seed,
        "card_set": {"version": s.cards.version, "hash": s.cards.hash},
        "personas_version": s.personas.version,
        "personas": [{"key": p.key, "name": p.name, "summary": p.summary} for p in personas],
        "codenames": list(FALLBACK_CODENAMES),
        "contained": CONTAINED,
        "starts": list(s.heist.starts),
        "principals": list(s.principals),
        "nodes": [
            {
                "id": n.id,
                "name": n.name,
                "kind": n.kind,
                "tier_zero": n.tier_zero,
                "principal": n.is_principal and n.enabled and not n.tier_zero,
                "x": pos[n.id][0],
                "y": pos[n.id][1],
            }
            for n in g.nodes()
        ],
        "edges": [
            {
                "id": e.id,
                "kind": e.kind,
                "src": e.src,
                "dst": e.dst,
                "interdictable": e.interdictable,
                "removal_cost": e.removal_cost,
                "w": {k: w(e) for k, w in weights.items()},
            }
            for e in g.edges()
        ],
    }


def _client() -> TestClient:
    return TestClient(create_app(), base_url="http://127.0.0.1")


def _next_fix(plan: dict[str, Any], persona: str, edges: dict[str, Any]) -> str | None:
    route = next(r for r in plan["routes"] if r["persona"] == persona)
    if route["path"] is None:
        return None
    for edge_id in route["path"]["edges"]:
        if edges[edge_id]["interdictable"]:
            return str(edge_id)
    return None


def conformance(snap: dict[str, Any]) -> dict[str, Any]:
    """Server answers for deterministic fix sequences: chase each persona, then the min cut."""
    edges = {e["id"]: e for e in snap["edges"]}
    client = _client()
    cases = []
    for chase in [*[p["key"] for p in snap["personas"]], "containment"]:
        sid = client.post("/api/sessions", json={"scenario": snap["scenario"]}).json()["id"]
        plan = client.get(f"/api/sessions/{sid}/plan").json()
        steps: list[dict[str, Any]] = [{"fix": None, "events": [], "plan": plan}]
        cut = list(plan["containment"]["edges"])
        for _ in range(MAX_STEPS):
            nxt = cut.pop(0) if chase == "containment" and cut else None
            if chase != "containment":
                nxt = _next_fix(plan, chase, edges)
            if nxt is None:
                break
            out = client.post(f"/api/sessions/{sid}/fixes", json={"edge_id": nxt}).json()
            plan = out["plan"]
            steps.append({"fix": nxt, "events": out["events"], "plan": plan})
        cases.append({"chase": chase, "steps": steps})
    return {"scenario": snap["scenario"], "card_set": snap["card_set"], "cases": cases}


def _ticket(t: dict[str, Any]) -> dict[str, Any]:
    keep = ("key", "status", "action", "edge_id", "edge_kind", "src", "dst", "cost", "owner",
            "owner_label", "reason", "rule")  # fmt: skip
    return {k: t[k] for k in keep}


def _solve(client: TestClient, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    out = client.post(f"/api/sessions/{sid}/solve", json=body)
    out.raise_for_status()
    d = out.json()
    d["tickets"] = [_ticket(t) for t in d["tickets"]]
    return dict(d)


def robust_budgets(budgets: list[float], full: float) -> list[float]:
    """Budgets that get a robust solve: every ROBUST_STEP, the demo budget, full containment."""
    on_step = [b for b in budgets if abs(b / ROBUST_STEP - round(b / ROBUST_STEP)) < 1e-9]
    return sorted({*on_step, DEMO_BUDGET, full})


def endgame(
    scenario: str = "bank-of-spain", deadline: float | None = None
) -> dict[str, Any] | None:
    """Recorded Endgame runs: nominal at each budget step, robust at fewer, vetoes at the demo
    budget. Returns None if ``deadline`` (a ``time.monotonic()`` value) passes first; finished
    solves stay in :data:`CACHE` for the next run."""
    client = _client()
    session = client.post("/api/sessions", json={"scenario": scenario}).json()
    sid = session["id"]
    full = client.get(f"/api/sessions/{sid}/plan").json()["containment"]["cost"]
    budgets = [round(i * ENDGAME_STEP, 3) for i in range(int(full // ENDGAME_STEP) + 1)]
    if budgets[-1] < full:
        budgets.append(full)
    robust_at = set(robust_budgets(budgets, full))
    demo_fixes_key = f"nominal@{DEMO_BUDGET}"
    key = {"scenario": scenario, "seed": session["seed"], "card_set": session["card_set"]}
    cache: dict[str, Any] = {}
    if CACHE.exists():
        old = json.loads(CACHE.read_text(encoding="utf-8"))
        if old.get("key") == key:
            cache = old["solves"]

    def cached(name: str, body: dict[str, Any]) -> dict[str, Any] | None:
        if name not in cache:
            if deadline is not None and time.monotonic() > deadline:
                return None
            print(f"  {scenario} {name}", file=sys.stderr, flush=True)
            cache[name] = _solve(client, sid, body)
            CACHE.write_text(json.dumps({"key": key, "solves": cache}), encoding="utf-8")
        out: dict[str, Any] = cache[name]
        return out

    jobs: list[tuple[str, dict[str, Any]]] = [(f"nominal@{b}", {"budget": b}) for b in budgets]
    jobs += [
        (f"robust@{b}", {"budget": b, "robust": True, "samples": ROBUST_SAMPLES})
        for b in sorted(robust_at)
    ]
    for name, body in jobs:
        if cached(name, body) is None:
            return None
    demo = cache[demo_fixes_key]
    vetoes = []
    for fix in demo["fixes"]:
        if fix["action"] != "remove":
            continue
        body = {"budget": DEMO_BUDGET, "vetoes": [{"edge_id": fix["edge_id"], "reason": "demo"}]}
        plan = cached(f"veto@{DEMO_BUDGET}:{fix['edge_id']}", body)
        if plan is None:
            return None
        vetoes.append({"edge_id": fix["edge_id"], "plan": plan})
    runs = [
        {
            "budget": b,
            "nominal": cache[f"nominal@{b}"],
            "robust": cache[f"robust@{b}"] if b in robust_at else None,
        }
        for b in budgets
    ]
    personas = client.get("/api/personas").json()
    return {
        "scenario": scenario,
        "title": next(
            s["title"] for s in client.get("/api/scenarios").json() if s["name"] == scenario
        ),
        "seed": session["seed"],
        "card_set": session["card_set"],
        "personas": [{"key": p["key"], "name": p["name"]} for p in personas],
        "full_containment_cost": full,
        "demo_budget": DEMO_BUDGET,
        "robust_samples": ROBUST_SAMPLES,
        "robust_step": ROBUST_STEP,
        "runs": runs,
        "vetoes": vetoes,
    }


def bench() -> dict[str, Any]:
    """The solver benchmark as recorded (no recomputation)."""
    data = json.loads((ROOT / "bench" / "results" / "solvers.json").read_text(encoding="utf-8"))
    return {"environment": data["environment"], "rows": data["rows"], "robust": data["robust"]}


def dump(doc: Any) -> str:
    """Stable JSON text (sorted keys, one trailing newline)."""
    return json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--fast", action="store_true", help="skip the Endgame solves")
    ap.add_argument(
        "--max-seconds", type=float, default=None, help="stop the Endgame solves after this long"
    )
    args = ap.parse_args()
    deadline = None if args.max_seconds is None else time.monotonic() + args.max_seconds
    DATA.mkdir(parents=True, exist_ok=True)
    EXPECTED.parent.mkdir(parents=True, exist_ok=True)
    snap = snapshot()
    assert any(n["id"] == T0_ID for n in snap["nodes"])
    SNAPSHOT.write_text(dump(snap), encoding="utf-8")
    EXPECTED.write_text(json.dumps(conformance(snap), indent=1, sort_keys=True) + "\n", "utf-8")
    BENCH.write_text(dump(bench()), encoding="utf-8")
    written = [SNAPSHOT, EXPECTED, BENCH]
    incomplete = False
    if not args.fast:
        doc = endgame(deadline=deadline)
        if doc is None:
            incomplete = True
        else:
            ENDGAME.write_text(dump(doc), encoding="utf-8")
            written.append(ENDGAME)
    for p in written:
        print(f"wrote {p.relative_to(ROOT)} ({p.stat().st_size:,} bytes)")
    if incomplete:
        print("Endgame incomplete: time limit reached; run again to continue.")
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
