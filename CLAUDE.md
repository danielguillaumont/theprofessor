# CLAUDE.md — The Professor

You are building **The Professor**, an attack-path remediation planner for Active Directory and Entra ID. `BUILD_PLAN.md` is the source of truth for scope, phases and gates. Read it before starting any work, and re-read the current phase before each session.

## Hard rules (never break these)

1. **Plans, never executes.** Do not write any code that authenticates to, connects to, scans, or runs commands on a target system. No credential handling, no agents, no C2, no exploitation logic. Inputs are files only.
2. **No network calls in the core** (`src/professor/`). No telemetry. v1 makes no LLM or AI API calls anywhere.
3. **Deterministic decisions.** All plans come from the algorithms in BUILD_PLAN §6. Same input + seed = same output. Seed every random source.
4. **Synthetic data only.** Never commit real BloodHound exports, real domain names, real usernames or real tenant IDs. Scenarios are generated from seeds.
5. **No Money Heist IP.** No logos, masks, stills, music, fonts from the show, or actor likenesses in code, docs, UI or site. Character names as module names only.
6. **No invented numbers.** Every figure in README, site or demo must come from a real run recorded in `bench/` or a scenario output.
7. **Git attribution.** Do not add `Co-Authored-By: Claude`, "Generated with Claude Code", or any Claude/AI attribution to commits, PR descriptions, or files. Commits are authored by the repo owner only.
8. **Stay in phase.** Do not start work from a later phase or from the "out of scope for v1" list until the current gate passes.

## Stack

- Python 3.12, managed with `uv`. Typer CLI, FastAPI + Pydantic v2.
- Graphs: `rustworkx` (NetworkX allowed in tests and in the Pyodide demo path).
- Solver: Google OR-Tools.
- Storage: DuckDB + Parquet.
- Detections: Sigma YAML + `pysigma-backend-kusto`.
- Front end: React + TypeScript, Sigma.js, Framer Motion, Vite. Site on GitHub Pages; demo engine via Pyodide.
- Tests: pytest, Hypothesis, pytest-cov. Lint/type: ruff, mypy `--strict`.

## Commands

```bash
uv sync                          # install
uv run ruff check . && uv run ruff format --check .
uv run mypy src
uv run pytest -q                 # all tests
uv run pytest tests/property -q  # property tests
uv run python bench/run.py       # benchmarks -> bench/RESULTS.md, bench/results/solvers.json
uv run python bench/run.py --quick --check  # small-graph solver checks (CI)
uv run python bench/run.py --sizes 10000 --append --skip-royal-mint --robust-samples 0  # one size at a time
uv run python bench/run.py --append --skip-royal-mint --sizes "" --scenarios bank-of-spain --robust-cases bank-of-spain --robust-samples 200
uv run --with "pulp<3" --with heapdict --with gurobipy python bench/ijcai24_compare.py  # needs private/ijcai24
uv run professor scenario royal-mint --seed 7
uv run professor scenario bank-of-spain        # large hybrid AD + Entra (seed 11)
uv run professor plan --scenario royal-mint --budget 11.5   # or: professor plan FILES... --budget B
uv run professor veto <edge_id> --reason "..."             # lock, log, show Arturo impact, re-solve
uv run professor arturo <edge_id> [--set field=value]       # impact estimates / admin overrides
uv run professor detections [--kind DCSync] [--kql]        # Sigma rules (Denver) and their KQL
uv run professor export markdown|attack-flow|navigator [--redact] [--out F]  # plan exports
uv run professor tickets [--format text|markdown|csv] [--assign EDGE=OWNER] [--redact]  # Lisbon
docker compose up                # API + UI with Royal Mint loaded
uv run professor serve --ui web/dist  # API on 127.0.0.1:8000 (+ built UI)
cd web && npm ci && npm run dev  # front end (proxies /api to :8000)
cd web && npm run build          # typecheck + production build
uv run python scripts/site_data.py  # site data + conformance fixtures (--fast: skip Endgame; --max-seconds N: resumable)
cd web && npm run build:site     # public site -> web/dist-site (self-hosted Pyodide)
cd web && npm run conformance    # site engine vs server, under Pyodide
```

Keep this section accurate; update it when commands change.

## Code standards

- Type hints everywhere; mypy strict must pass.
- Pure functions in `moscow/` and `solver/`; no I/O there.
- Public functions get a docstring stating inputs, outputs, and complexity where relevant.
- Prefer small modules. No file over ~400 lines without a reason in its docstring.
- Errors: raise typed exceptions from `professor.errors`; never swallow exceptions.
- Logging: standard `logging`, no prints in library code.

## Testing rules

- Every new algorithm lands with: a golden-graph test, at least one Hypothesis property, and a benchmark entry if it affects solve time.
- The exact MIP is ground truth. Any change to the double-oracle or robust solver must keep `tests/property/test_exact_vs_oracle.py` green.
- Every Sigma rule in `detections/` needs positive and negative log samples and a test.
- Every cost card must validate against `cost_cards/_schema.json` and include `rationale` and at least one `source`.
- Do not mark a task done while tests fail. Do not skip or xfail tests to get green.

## How to work

1. Open `BUILD_PLAN.md`, find the current phase, pick the next unchecked task.
2. Write or update tests first where practical.
3. Implement, run lint, types and tests.
4. Tick the task in `BUILD_PLAN.md` and commit with a clear conventional message (`feat(moscow): add group-chain contraction`).
5. When all tasks in a phase are done, run the gate check and record the result in `bench/RESULTS.md` or `docs/`. Only then move on.
6. If a requirement is ambiguous or seems to conflict with the hard rules, stop and ask rather than guess.

## Research credits

The model is budgeted shortest-path interdiction (Israeli & Wood, 2002) and builds on the University of Adelaide AD-hardening work (AAAI 2022/2023, AsiaCCS 2023, IJCAI 2024, 2025). Keep `docs/research.md` accurate, and never describe the core math as novel.
