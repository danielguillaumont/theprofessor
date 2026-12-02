# Contributing

Thanks for helping. Issues and pull requests are welcome. Please read the ground rules first,
because some of them are hard limits.

## Ground rules

1. **Plans, never executes.** No code that authenticates to, connects to, scans or runs commands
   on a target system. No credential handling, agents or exploitation logic. Inputs are files.
2. **No network calls** in `src/professor/`, no telemetry, no AI or LLM calls.
3. **Deterministic.** Same input and seed, same output. Seed every random source.
4. **Synthetic data only.** Never commit or attach real BloodHound or SharpHound exports, real
   domain names, usernames or tenant IDs. Build examples from the seeded scenarios on `.test`
   domains.
5. **No invented numbers.** Figures in the README, site or docs come from a run recorded in
   `bench/` or a scenario output.
6. **Original art only.** No logos, stills, music, fonts or likenesses from any TV show.
   Character names are module names, nothing more.

## Setup

Python 3.12 with [uv](https://docs.astral.sh/uv/), and Node 22+ for the web UI.

```bash
uv sync
(cd web && npm ci)
```

## Before you open a pull request

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy src                       # strict
uv run pytest -q
(cd web && npm run build && npm run build:site && npm run conformance)
```

CI runs the same checks. Don't skip or xfail tests to get green.

## What each kind of change needs

- **New algorithm or solver change.** A golden-graph test, at least one Hypothesis property,
  and a benchmark entry if it affects solve time. The exact MIP is ground truth:
  `tests/property/test_exact_vs_oracle.py` must stay green.
- **Cost card.** Must validate against `cost_cards/_schema.json` and include a `rationale` and
  at least one `source`.
- **Sigma rule** (`detections/`). Needs positive and negative log samples (`*.samples.yml`) and
  must pass the detection tests.
- **Re-planning code mirrored on the site.** If you change the server's paths, cuts, exposure or
  codenames, update `web/src/site/heist_engine.py` too. Then rerun
  `uv run python scripts/site_data.py` and the conformance checks.
- **Pure functions** in `moscow/` and `solver/`, with no I/O there. Errors are typed exceptions
  from `professor.errors`. Use `logging`, not `print`, in library code. Public functions get a
  docstring with inputs, outputs and complexity where relevant.

## Commits

Use conventional commit messages, for example `feat(moscow): add group-chain contraction` or
`fix(rio): reject oversize zip members`.

## Security issues

Don't open a public issue. See [SECURITY.md](SECURITY.md).
