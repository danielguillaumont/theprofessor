"""The Professor vs the IJCAI 2024 published code, on the same graphs.

Reference: Y. Zhang, M. Ward, H. Nguyen, "Practical Anytime Algorithms for Judicious Partitioning
of Active Directory Attack Graphs", IJCAI 2024.
Code: github.com/YMZhang7/ijcai24_judicious_partition

**Their code has no license, so it is not vendored or committed.** Fetch it into the gitignored
``private/`` folder and run it from there::

    gh repo clone YMZhang7/ijcai24_judicious_partition private/ijcai24
    uv run --with "pulp<3" --with heapdict --with gurobipy python bench/ijcai24_compare.py

How the comparison is made fair:

* **Same graph.** Their model has one target (Domain Admins) and a simple digraph. Each benchmark
  graph is reduced the same way for both tools: every Tier Zero node merges into ``T0``, parallel
  edges merge into one, and every edge costs 1 to remove. Each merged edge keeps the
  component-wise cheapest attacker cost.
* **Same budget.** ``b`` edges, set as fractions of the graph's minimum edge cut.
* **Their algorithm.** Spiral, their anytime algorithm, run in a child process for the time
  limit, solving its cut model with Gurobi as published. Their files are not edited. At runtime
  ``random`` is seeded (our hard rule 3), ``PYTHONHASHSEED`` is fixed so their set iteration
  order is stable, and PuLP's ``GUROBI_CMD`` (the ``gurobi_cl`` binary, which pip ``gurobipy``
  does not ship) is routed to PuLP's ``GUROBI`` (the same engine through ``gurobipy``).
* **License limit.** pip ``gurobipy`` carries a size-limited license (2,000 variables and 2,000
  constraints). Their cut model has one constraint per edge, so only graphs under that limit
  can be compared. Larger cases are attempted once, and Gurobi's refusal is recorded instead of
  a result.
* **Both objectives.** The tools optimize different things. Theirs: the number of start nodes cut
  off from Tier Zero. Ours: the prior-weighted cheapest attacker route. Every plan is scored on
  both, so neither tool is judged only by the other's goal.
"""

import argparse
import json
import logging
import math
import multiprocessing as mp
import os
import queue
import random
import sys
import time
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bench.run import build_case  # noqa: E402
from professor.graph import CostVector, Edge, Graph, Node, Source, with_super_sink  # noqa: E402
from professor.kinds import T0_ID, TIER_ZERO_EDGE_KIND  # noqa: E402
from professor.moscow import min_cut  # noqa: E402
from professor.rio.personas import load_personas  # noqa: E402
from professor.solver.double_oracle import solve_double_oracle  # noqa: E402
from professor.solver.exact import solve_exact  # noqa: E402
from professor.solver.problem import Action, Plan, Problem, evaluate, prepare  # noqa: E402

RESULTS_JSON = ROOT / "bench" / "results" / "ijcai24.json"
RESULTS_MD = ROOT / "bench" / "RESULTS.md"
START, END = "<!-- bench:ijcai24:start -->", "<!-- bench:ijcai24:end -->"
SEED = 7
FRACTIONS = (0.25, 0.5, 1.0)
TZ = "TZ"  # the merged Tier Zero node: their single target
EXACT_MAX_EDGES = 60_000  # skip the exact MIP above this planning-graph size (memory)


def collapse(graph: Graph) -> Graph:
    """Single-target simple digraph with unit removal costs (see module docstring). O(V + E).

    Every Tier Zero node merges into one node ``TZ`` (their target ``t``). For our solvers ``TZ``
    keeps the usual non-removable zero-cost edge to the virtual sink ``T0``.
    """
    tz = set(graph.tier_zero_ids()) | {T0_ID}
    out = Graph()
    for n in graph.nodes():
        if n.id not in tz:
            out.add_node(n)
    out.add_node(Node(TZ, ("Group",), "Tier Zero (merged)", tier_zero=True, source=Source.VIRTUAL))
    out = with_super_sink(out)
    merged: dict[tuple[str, str], tuple[str, CostVector]] = {}
    for e in graph.edges():
        src = TZ if e.src in tz else e.src
        dst = TZ if e.dst in tz else e.dst
        if src in (TZ, dst):
            continue
        key = (src, dst)
        if key in merged:
            kind, c = merged[key]
            cost = CostVector(
                min(c.effort, e.cost.effort), min(c.noise, e.cost.noise), min(c.risk, e.cost.risk)
            )
            merged[key] = ("Merged" if kind != e.kind else kind, cost)
        else:
            merged[key] = (e.kind, e.cost)
    for (src, dst), (kind, cost) in merged.items():
        out.add_edge(Edge(f"{kind}:{src}->{dst}", kind, src, dst, cost=cost, removal_cost=1.0))
    return out


def disconnected(graph: Graph, starts: list[str], removed: set[str]) -> int:
    """How many starts cannot reach ``T0`` once ``removed`` edges are gone. O(V + E)."""
    seen = {T0_ID}
    todo = deque([T0_ID])
    while todo:
        v = todo.popleft()
        for e in graph.in_edges(v):
            if e.id not in removed and e.src not in seen:
                seen.add(e.src)
                todo.append(e.src)
    return sum(1 for s in starts if s not in seen)


# --- their side (runs in a child process) ---------------------------------------------------


def _spiral_child(
    ijcai_dir: str, edges: list[tuple[str, str]], starts: list[str], budget: int, out: Any
) -> None:
    sys.path.insert(0, ijcai_dir)
    # Their modules (no package): imported from ijcai_dir, which is first on sys.path.
    import LP_cut  # type: ignore[import-not-found]
    import networkx as nx
    import pulp
    import spiral  # type: ignore[import-not-found]
    from general import assign_weights  # type: ignore[import-not-found]

    random.seed(SEED)
    LP_cut.GUROBI_CMD = lambda msg=False: pulp.GUROBI(msg=False)
    original = spiral.get_cut
    best = {"res": -1}

    def recording_get_cut(g: Any, s: Any, t: Any, b: Any, cands: Any) -> Any:
        res, chokepoints = original(g, s, t, b, cands)
        if res > best["res"]:
            best["res"] = res
            out.put(("cut", res, [list(c) for c in chokepoints], time.perf_counter()))
        return res, chokepoints

    spiral.get_cut = recording_get_cut
    g = nx.DiGraph()
    g.add_edges_from(edges)
    assign_weights(g, starts, TZ)
    out.put(("start", 0, [], time.perf_counter()))
    try:
        spiral.spiral_anytime(g, starts, TZ, budget, {})
    except Exception as exc:  # reported to the parent and recorded, not swallowed
        out.put(("error", 0, [str(exc).strip()[:200]], time.perf_counter()))
        return
    out.put(("done", best["res"], [], time.perf_counter()))


@dataclass
class TheirRun:
    chokepoints: list[tuple[str, str]]
    reported: int
    finished: bool
    runtime_s: float
    last_improvement_s: float | None
    error: str | None = None


def run_spiral(
    ijcai_dir: Path, comp: Graph, starts: list[str], budget: int, limit: float
) -> TheirRun:
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    edges = [(e.src, e.dst) for e in comp.edges() if e.kind != TIER_ZERO_EDGE_KIND]
    proc = ctx.Process(target=_spiral_child, args=(str(ijcai_dir), edges, starts, budget, q))
    previous = os.environ.get("PYTHONHASHSEED")
    os.environ["PYTHONHASHSEED"] = "0"  # read by the spawned interpreter at start-up
    try:
        proc.start()
    finally:
        if previous is None:
            del os.environ["PYTHONHASHSEED"]
        else:
            os.environ["PYTHONHASHSEED"] = previous
    error: str | None = None
    t_start: float | None = None
    best: tuple[int, list[tuple[str, str]], float] = (0, [], 0.0)
    finished = False
    deadline = time.perf_counter() + limit + 120  # generous allowance for child start-up
    while time.perf_counter() < deadline:
        try:
            kind, res, chokes, stamp = q.get(timeout=1.0)
        except queue.Empty:
            if not proc.is_alive():
                error = f"their process exited with code {proc.exitcode} before finishing"
                break
            continue
        if kind == "start":
            t_start = stamp
            deadline = time.perf_counter() + limit
        elif kind == "cut":
            best = (res, [tuple(c) for c in chokes], stamp)  # type: ignore[misc]
        elif kind == "done":
            finished = True
            end = stamp
            break
        elif kind == "error":
            error = chokes[0]
            break
    if proc.is_alive():
        proc.terminate()
    proc.join()
    t0 = t_start or 0.0
    runtime = (end - t0) if finished else limit
    return TheirRun(
        chokepoints=best[1],
        reported=best[0],
        finished=finished,
        runtime_s=round(runtime, 2),
        last_improvement_s=round(best[2] - t0, 2) if best[1] else None,
        error=error,
    )


# --- comparison -------------------------------------------------------------------------------


@dataclass
class Row:
    case: str
    nodes: int
    edges: int
    starts: int
    budget: int
    tool: str
    disconnected: int
    exposure_pct: float
    our_objective: float
    optimal_for_own_goal: bool | None
    runtime_s: float
    note: str


def score(
    problem: Problem, comp: Graph, starts: list[str], removed: list[str]
) -> tuple[int, float]:
    decisions: list[tuple[str, Action]] = [(e, "remove") for e in removed if e in problem.options]
    plan = evaluate(problem, decisions, solver="score")
    return disconnected(comp, starts, set(removed)), plan.objective


def compare_case(name: str, ijcai_dir: Path, limit: float) -> list[Row]:
    logging.info("building %s", name)
    comp = collapse(build_case(name))
    personas = load_personas()
    base = prepare(comp, comp.principal_ids(), personas, 0.0, contract=False)
    starts = list(base.starts)
    cut = min_cut(comp, starts)
    k = len(cut.edges)
    rows: list[Row] = []
    ids = {(e.src, e.dst): e.id for e in comp.edges()}
    for frac in FRACTIONS:
        b = max(1, math.ceil(k * frac))
        logging.info("%s b=%d running Spiral for %ss", name, b, limit)
        theirs = run_spiral(ijcai_dir, comp, starts, b, limit)
        if theirs.error is not None:
            note = f"not compared: Gurobi refused ({theirs.error})"
            rows.append(
                Row(
                    name,
                    comp.num_nodes - 1,  # not counting the virtual sink T0
                    comp.num_edges - 1,
                    len(starts),
                    b,
                    "ijcai24-spiral",
                    -1,
                    -1.0,
                    -1.0,
                    None,
                    0.0,
                    note,
                )
            )
            logging.info("%s: %s; skipping the remaining budgets", name, note)
            break
        problem = prepare(comp, starts, personas, float(b), contract=False)
        plans: list[tuple[str, Plan | None, str]] = []
        if problem.graph.num_edges <= EXACT_MAX_EDGES:
            plans.append(("professor-exact", solve_exact(problem, time_limit_s=limit), ""))
        else:
            plans.append(("professor-exact", None, f"skipped: > {EXACT_MAX_EDGES:,} edges"))
        plans.append(
            ("professor-double-oracle", solve_double_oracle(problem, time_limit_s=limit), "")
        )
        for tool, plan, note in plans:
            if plan is None:
                rows.append(
                    Row(
                        name,
                        comp.num_nodes - 1,  # not counting the virtual sink T0
                        comp.num_edges - 1,
                        len(starts),
                        b,
                        tool,
                        -1,
                        -1.0,
                        -1.0,
                        None,
                        0.0,
                        note,
                    )
                )
                continue
            removed = [f.edge_id for f in plan.fixes]
            dis, obj = score(problem, comp, starts, removed)
            rows.append(
                Row(
                    name,
                    comp.num_nodes - 1,  # not counting the virtual sink T0
                    comp.num_edges - 1,
                    len(starts),
                    b,
                    tool,
                    dis,
                    round(100 * (len(starts) - dis) / max(1, len(starts)), 2),
                    round(obj, 4),
                    plan.optimal,
                    round(plan.runtime_s, 2),
                    note,
                )
            )
        removed = [ids[c] for c in theirs.chokepoints if c in ids]
        dis, obj = score(problem, comp, starts, removed)
        note = "explored all candidates" if theirs.finished else f"time limit {limit:g}s"
        if theirs.last_improvement_s is not None:
            note += f"; last improvement at {theirs.last_improvement_s:g}s"
        if dis != theirs.reported:
            note += f"; their own count {theirs.reported}"
        rows.append(
            Row(
                name,
                comp.num_nodes - 1,  # not counting the virtual sink T0
                comp.num_edges - 1,
                len(starts),
                b,
                "ijcai24-spiral",
                dis,
                round(100 * (len(starts) - dis) / max(1, len(starts)), 2),
                round(obj, 4),
                theirs.finished,
                theirs.runtime_s,
                note,
            )
        )
    return rows


def to_markdown(env: dict[str, Any], rows: list[Row]) -> str:
    lines = [
        START,
        "## The Professor vs IJCAI 2024 published code",
        "",
        f"Generated by `bench/ijcai24_compare.py` on {env['date']} at commit `{env['commit']}`. "
        "Both tools see the same reduced graph (Tier Zero merged into one target, parallel "
        "edges merged, "
        "unit removal cost; sizes are the graph their code receives) and the same budget of b "
        "edges, set at 25%, 50% and 100% of the unit-cost minimum cut. IJCAI 2024 Spiral runs "
        f"with Gurobi {env['gurobi']} (pip size-limited license) and a {env['time_limit']:g}s "
        "limit; graphs whose cut model exceeds the license are listed as not compared (see the "
        "script's docstring). *Disconnected* is their objective (start nodes cut off from "
        "Tier Zero); "
        "*our objective* is the prior-weighted cheapest route (a contained persona scores its "
        "big-M). Higher is better for both. Raw rows: `bench/results/ijcai24.json`.",
        "",
        "| Case | Graph (nodes / edges / starts) | b | Tool | Disconnected | Exposure | Our "
        "objective | Own goal optimal | Time (s) | Note |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        if r.disconnected < 0:
            lines.append(
                f"| {r.case} | {r.nodes:,} / {r.edges:,} / {r.starts:,} | {r.budget} | "
                f"{r.tool} | — | — | — | — | — | {r.note} |"
            )
            continue
        opt = "—" if r.optimal_for_own_goal is None else ("yes" if r.optimal_for_own_goal else "no")
        lines.append(
            f"| {r.case} | {r.nodes:,} / {r.edges:,} / {r.starts:,} | {r.budget} | {r.tool} | "
            f"{r.disconnected:,} | {r.exposure_pct:.1f}% | {r.our_objective:,.3f} | {opt} | "
            f"{r.runtime_s:.2f} | {r.note} |"
        )
    lines.append(END)
    return "\n".join(lines)


def main() -> int:
    from bench.run import environment, write_markdown

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ijcai-dir", type=Path, default=ROOT / "private" / "ijcai24")
    ap.add_argument("--cases", default="royal-mint,scaled-1000")
    ap.add_argument("--time-limit", type=float, default=60.0)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if not (args.ijcai_dir / "spiral.py").exists():
        print(f"IJCAI 2024 code not found in {args.ijcai_dir}; see this script's docstring.")
        return 2
    rows = [
        r
        for c in args.cases.split(",")
        if c
        for r in compare_case(c, args.ijcai_dir, args.time_limit)
    ]
    import gurobipy  # type: ignore[import-not-found]  # bench-only, see docstring

    version = ".".join(map(str, gurobipy.gurobi.version()))
    env = environment() | {"time_limit": args.time_limit, "gurobi": version}
    for r in rows:
        print(asdict(r))
    RESULTS_JSON.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_JSON.write_text(
        json.dumps({"environment": env, "rows": [asdict(r) for r in rows]}, indent=2) + "\n",
        encoding="utf-8",
    )
    write_markdown(to_markdown(env, rows), START, END)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
