"""Solver benchmarks -> bench/results/solvers.json and the solver section of bench/RESULTS.md.

Usage::

    uv run python bench/run.py                 # Royal Mint + 1k + 10k
    uv run python bench/run.py --sizes 1000,10000,100000
    uv run python bench/run.py --quick --check # CI: small graphs, fail on regressions

    # one size at a time (memory), merged into one table:
    uv run python bench/run.py --sizes 1000
    uv run python bench/run.py --sizes 10000 --append --skip-royal-mint --robust-samples 0

Each case is a synthetic graph (Royal Mint or Royal Mint scaled, see ``bench/scale.py``) solved at
budgets that are fractions of its min-cut cost, with the three personas and the card-driven fix
options (removal and detection). Every number written comes from the run itself.
"""

import argparse
import json
import logging
import os
import platform
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import ortools  # noqa: E402

from bench.scale import priced_graph, scaled_spec  # noqa: E402
from professor.graph import Graph  # noqa: E402
from professor.moscow import min_cut, prune_to_tier_zero  # noqa: E402
from professor.paths import default_cards_dir  # noqa: E402
from professor.rio.cost_cards import load_card_set  # noqa: E402
from professor.rio.personas import load_personas  # noqa: E402
from professor.scenario import load_spec  # noqa: E402
from professor.solver.double_oracle import solve_double_oracle  # noqa: E402
from professor.solver.exact import solve_exact  # noqa: E402
from professor.solver.problem import Plan, Problem, fix_options, prepare  # noqa: E402
from professor.solver.robust import solve_robust  # noqa: E402

RESULTS_JSON = ROOT / "bench" / "results" / "solvers.json"
RESULTS_MD = ROOT / "bench" / "RESULTS.md"
START, END = "<!-- bench:solvers:start -->", "<!-- bench:solvers:end -->"
FRACTIONS = (0.25, 0.5, 1.0)
SEED = 7

Solver = Callable[[Problem, float], Plan]


def _exact(problem: Problem, limit: float) -> Plan:
    return solve_exact(problem, time_limit_s=limit)


def _double_oracle(problem: Problem, limit: float) -> Plan:
    return solve_double_oracle(problem, time_limit_s=limit)


SOLVERS: dict[str, Solver] = {"exact": _exact, "double-oracle": _double_oracle}


@dataclass
class Row:
    case: str
    nodes: int
    edges: int
    planning_nodes: int
    planning_edges: int
    options: int
    budget_fraction: float
    budget: float
    solver: str
    objective: float
    bound: float | None
    gap: float | None
    optimal: bool
    contained: int
    fixes: int
    spend: float
    runtime_s: float
    prepare_s: float
    iterations: int


def build_case(name: str) -> Graph:
    """A shipped scenario at its own seed, or ``scaled-N`` at :data:`SEED`."""
    if name.startswith("scaled-"):
        return priced_graph(scaled_spec(int(name.removeprefix("scaled-"))), SEED)
    spec = load_spec(name)
    return priced_graph(spec, spec.seed)


def run_case(name: str, solvers: list[str], limit: float) -> list[Row]:
    logging.info("building %s", name)
    graph = build_case(name)
    cards = load_card_set(default_cards_dir())
    personas = load_personas()
    starts = graph.principal_ids()
    opts = fix_options(graph, cards)
    cut = min_cut(prune_to_tier_zero(graph), starts)
    full = cut.cost if cut.feasible else sum(o.removal_cost or 0.0 for o in opts.values())
    rows: list[Row] = []
    for frac in FRACTIONS:
        budget = round(full * frac, 3)
        t0 = time.perf_counter()
        problem = prepare(graph, starts, personas, budget, opts)
        prep = time.perf_counter() - t0
        for solver in solvers:
            logging.info("%s budget=%s solver=%s", name, budget, solver)
            plan = SOLVERS[solver](problem, limit)
            rows.append(
                Row(
                    case=name,
                    nodes=graph.num_nodes,
                    edges=graph.num_edges,
                    planning_nodes=problem.graph.num_nodes,
                    planning_edges=problem.graph.num_edges,
                    options=len(problem.options),
                    budget_fraction=frac,
                    budget=budget,
                    solver=solver,
                    objective=round(plan.objective, 6),
                    bound=None if plan.bound is None else round(plan.bound, 6),
                    gap=None if plan.gap is None else round(plan.gap, 6),
                    optimal=plan.optimal,
                    contained=sum(o.contained for o in plan.outcomes),
                    fixes=len(plan.fixes),
                    spend=round(plan.spend, 3),
                    runtime_s=round(plan.runtime_s, 3),
                    prepare_s=round(prep, 3),
                    iterations=plan.iterations,
                )
            )
    return rows


@dataclass
class RobustRow:
    case: str
    budget: float
    objective: str
    samples: int
    seed: int
    candidates: int
    nominal_fixes: int
    robust_fixes: int
    swapped: bool
    mean_stability: float
    min_nominal_stability: float
    mean_value: float
    worst_value: float
    nominal_mean_value: float
    nominal_worst_value: float
    runtime_s: float


def parse_robust_case(text: str) -> tuple[str, float | None]:
    """``"name"`` or ``"name@budget"`` -> (name, budget or None for half the min cut)."""
    name, _, budget = text.partition("@")
    return name, float(budget) if budget else None


def run_robust(
    name: str, samples: int, limit: float, budget: float | None = None
) -> list[RobustRow]:
    """Robust mode, both objectives, at ``budget`` (default: half the min-cut budget)."""
    graph = build_case(name)
    cards = load_card_set(default_cards_dir())
    starts = graph.principal_ids()
    if budget is None:
        budget = round(min_cut(prune_to_tier_zero(graph), starts).cost * 0.5, 3)
    problem = prepare(graph, starts, load_personas(), budget, fix_options(graph, cards))
    rows = []
    for objective in ("average", "worst"):
        logging.info(
            "robust %s budget=%s objective=%s samples=%d", name, budget, objective, samples
        )
        t0 = time.perf_counter()
        r = solve_robust(
            problem, cards, samples=samples, seed=SEED, objective=objective, time_limit_s=limit
        )
        nominal_stab = list(r.fix_stability(r.nominal).values())
        rows.append(
            RobustRow(
                case=name,
                budget=budget,
                objective=objective,
                samples=samples,
                seed=SEED,
                candidates=r.candidates,
                nominal_fixes=len(r.nominal.fixes),
                robust_fixes=len(r.plan.fixes),
                swapped=r.plan.key() != r.nominal.key(),
                mean_stability=round(r.mean_stability, 4),
                min_nominal_stability=round(min(nominal_stab, default=1.0), 4),
                mean_value=round(r.mean_value, 4),
                worst_value=round(r.worst_value, 4),
                nominal_mean_value=round(r.nominal_mean_value, 4),
                nominal_worst_value=round(r.nominal_worst_value, 4),
                runtime_s=round(time.perf_counter() - t0, 2),
            )
        )
    return rows


def environment() -> dict[str, Any]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unknown"
    return {
        "date": time.strftime("%Y-%m-%d"),
        "commit": commit,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpus": os.cpu_count(),
        "ortools": ortools.__version__,
        "seed": SEED,
    }


def to_markdown(env: dict[str, Any], rows: list[Row], robust: list[RobustRow]) -> str:
    lines = [
        START,
        "## Solver benchmarks",
        "",
        f"Generated by `uv run python bench/run.py` on {env['date']} at commit `{env['commit']}` "
        f"({env['platform']}, {env['cpus']} CPUs, Python {env['python']}, "
        f"OR-Tools {env['ortools']}). Graphs are synthetic, seed {env['seed']}; budgets are "
        "fractions of each graph's min-cut cost. Objective = Σ persona prior x cheapest route "
        "cost, with a contained persona scoring its big-M. Raw rows: `bench/results/solvers.json`.",
        "",
        "| Case | Nodes / edges | Planning graph | Budget | Solver | Objective | Gap | "
        "Optimal | Contained | Fixes | Iter. | Time (s) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        gap = "—" if r.gap is None else f"{r.gap:.2%}"
        lines.append(
            f"| {r.case} | {r.nodes:,} / {r.edges:,} | {r.planning_nodes:,} / "
            f"{r.planning_edges:,} | {r.budget:g} ({r.budget_fraction:.0%}) | {r.solver} | "
            f"{r.objective:,.3f} | {gap} | {'yes' if r.optimal else 'no'} | {r.contained}/3 | "
            f"{r.fixes} | {r.iterations or '—'} | {r.runtime_s:.2f} |"
        )
    if robust:
        lines += [
            "",
            "### Robust mode",
            "",
            "Latin-hypercube samples of every cost card's range, at half the min-cut budget "
            "unless the run named one. "
            "Candidates are the nominal plan and the most frequent sample-optimal plans, each "
            "scored on every sample. *Stability* = share of samples whose optimal plan includes "
            "the fix.",
            "",
            "| Case | Budget | Objective | Samples | Candidates | Swapped vs nominal | Mean "
            "stability | Min nominal stability | Mean value | Worst value | Time (s) |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for rr in robust:
            lines.append(
                f"| {rr.case} | {rr.budget:g} | {rr.objective} | {rr.samples:,} | "
                f"{rr.candidates} | {'yes' if rr.swapped else 'no'} | {rr.mean_stability:.2%} | "
                f"{rr.min_nominal_stability:.2%} | {rr.mean_value:,.3f} | {rr.worst_value:,.3f} | "
                f"{rr.runtime_s:.2f} |"
            )
    lines.append(END)
    return "\n".join(lines)


def _case_order(case: str) -> tuple[int, int]:
    if case.startswith("scaled-"):
        return (1, int(case.removeprefix("scaled-")))
    return (0, 0) if case == "royal-mint" else (0, 1)


def merge(
    old: dict[str, Any], rows: list[Row], robust: list[RobustRow]
) -> tuple[list[Row], list[RobustRow]]:
    """Merge a previous solvers.json with this run: rows of cases run now replace older ones.

    Robust rows are merged the same way, keyed by (case, budget).
    """
    ran = {r.case for r in rows}
    kept = [Row(**r) for r in old.get("rows", []) if r["case"] not in ran]
    merged = sorted([*kept, *rows], key=lambda r: (_case_order(r.case), r.budget_fraction))
    ran_robust = {(r.case, r.budget) for r in robust}
    old_robust = [RobustRow(**r) for r in old.get("robust", [])]
    kept_robust = [r for r in old_robust if (r.case, r.budget) not in ran_robust]
    merged_robust = sorted([*kept_robust, *robust], key=lambda r: (_case_order(r.case), r.budget))
    return merged, merged_robust


def write_markdown(section: str, start: str = START, end: str = END) -> None:
    """Replace the marked section of RESULTS.md (or append it)."""
    text = RESULTS_MD.read_text(encoding="utf-8")
    if start in text and end in text:
        head, rest = text.split(start, 1)
        _, tail = rest.split(end, 1)
        text = head + section + tail
    else:
        text = text.rstrip("\n") + "\n\n" + section + "\n"
    RESULTS_MD.write_text(text, encoding="utf-8")


def check(rows: list[Row]) -> list[str]:
    """Regression checks for CI on small graphs.

    Exact must prove optimality and contain every persona at the full min-cut budget. The double
    oracle must converge, never beat exact, and match it whenever it claims optimality.
    """
    problems = []
    exact = {(r.case, r.budget): r for r in rows if r.solver == "exact"}
    for r in rows:
        if r.solver == "exact":
            if not r.optimal:
                problems.append(f"{r.case} budget {r.budget}: exact did not prove optimality")
            if r.budget_fraction == 1.0 and r.contained != 3:
                problems.append(f"{r.case}: exact at full min-cut budget left a persona free")
            continue
        if not r.optimal:
            problems.append(f"{r.case} budget {r.budget}: {r.solver} did not converge")
        ref = exact.get((r.case, r.budget))
        if ref is None or not ref.optimal:
            continue
        tol = 1e-6 * max(1.0, abs(ref.objective))
        if r.objective > ref.objective + tol:
            problems.append(f"{r.case} budget {r.budget}: {r.solver} beat exact")
        if r.optimal and abs(r.objective - ref.objective) > tol:
            problems.append(f"{r.case} budget {r.budget}: {r.solver} claims optimal but differs")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--sizes", default="1000,10000", help="scaled graph sizes (nodes)")
    ap.add_argument("--solvers", default=",".join(SOLVERS))
    ap.add_argument("--time-limit", type=float, default=60.0)
    ap.add_argument("--quick", action="store_true", help="Royal Mint and 1k only, no file output")
    ap.add_argument("--check", action="store_true", help="exit 1 on regressions")
    ap.add_argument("--robust-samples", type=int, default=2000, help="0 skips robust mode")
    ap.add_argument("--append", action="store_true", help="merge into solvers.json by case")
    ap.add_argument("--skip-royal-mint", action="store_true")
    ap.add_argument("--scenarios", default="royal-mint", help="shipped scenarios to solve")
    ap.add_argument(
        "--robust-cases", default="royal-mint", help="robust cases: name or name@budget, comma list"
    )
    ap.add_argument(
        "--render-only", action="store_true", help="rewrite RESULTS.md from solvers.json, no runs"
    )
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if args.render_only:
        saved = json.loads(RESULTS_JSON.read_text(encoding="utf-8"))
        rows, robust = merge(saved, [], [])
        write_markdown(to_markdown(saved["environment"], rows, robust))
        return 0

    sizes = ["1000"] if args.quick else [s for s in args.sizes.split(",") if s]
    scenarios = [s for s in args.scenarios.split(",") if s]
    if args.skip_royal_mint:
        scenarios = [s for s in scenarios if s != "royal-mint"]
    cases = [*scenarios, *(f"scaled-{s}" for s in sizes)]
    solvers = [s for s in args.solvers.split(",") if s]
    rows = [row for case in cases for row in run_case(case, solvers, args.time_limit)]
    robust = (
        [
            row
            for name, budget in (parse_robust_case(t) for t in args.robust_cases.split(",") if t)
            for row in run_robust(name, args.robust_samples, args.time_limit, budget)
        ]
        if not args.quick and args.robust_samples > 0
        else []
    )
    env = environment()
    for r in rows:
        print(
            f"{r.case:>14} b={r.budget:<8g} {r.solver:<14} obj={r.objective:<12.3f} "
            f"gap={r.gap} opt={r.optimal} contained={r.contained}/3 it={r.iterations} "
            f"t={r.runtime_s}s"
        )
    if not args.quick:
        if args.append and RESULTS_JSON.exists():
            rows, robust = merge(json.loads(RESULTS_JSON.read_text(encoding="utf-8")), rows, robust)
        RESULTS_JSON.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "environment": env,
            "rows": [asdict(r) for r in rows],
            "robust": [asdict(r) for r in robust],
        }
        RESULTS_JSON.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        write_markdown(to_markdown(env, rows, robust))
    if args.check:
        failures = check(rows)
        for f in failures:
            print("CHECK FAILED:", f)
        return 1 if failures else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
