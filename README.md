# The Professor

**Attack-path remediation planner for Active Directory and Entra ID. Plans, never executes.**

[![CI](https://github.com/danielguillaumont/theprofessor/actions/workflows/ci.yml/badge.svg)](https://github.com/danielguillaumont/theprofessor/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/github/license/danielguillaumont/theprofessor)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/danielguillaumont/theprofessor)](https://github.com/danielguillaumont/theprofessor/releases/latest)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue)](pyproject.toml)

![The Heist Board re-planning live on the Royal Mint scenario](docs/media/heist-board.gif)

*The Heist Board on the synthetic Royal Mint scenario (seed 7). Each cut removes one edge, and
three attacker personas re-plan at once. Run log:
[`bench/phase2/heist-run.json`](bench/phase2/heist-run.json).*

**[Try it in your browser →](https://danielguillaumont.github.io/theprofessor/)**
(live site: https://danielguillaumont.github.io/theprofessor/). The demo runs the planner's
re-planning code locally with Pyodide. Nothing is uploaded.

The Professor reads a BloodHound export and prices every attack edge with a cost card that
cites its sources. It then picks the few changes that make the attackers' routes to Tier Zero
as costly as your admin-hours allow, against three attacker personas at once. With enough
hours it cuts every route off. When your change board vetoes a fix, it re-plans around the
veto.

## Quickstart

```bash
docker compose up                        # http://127.0.0.1:8000, Royal Mint loaded
```

or, from source (Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 22+):

```bash
uv sync
(cd web && npm ci && npm run build)
uv run professor serve --ui web/dist     # http://127.0.0.1:8000
```

The command line does the same work without the UI:

```bash
uv run professor scenario royal-mint                       # generate a synthetic domain
uv run professor plan --scenario royal-mint --budget 11.5  # or: professor plan FILES... --budget B
uv run professor veto <edge_id> --reason "payroll needs it"  # lock it, show impact, re-solve
uv run professor tickets --format markdown                 # change tickets with owners and reasons
uv run professor detections --kql                          # Sigma rules for kept edges, as KQL
uv run professor export attack-flow --redact               # or markdown | navigator
```

`professor plan FILES...` takes BloodHound CE JSON exports, SharpHound collections (JSON or
zip) and OpenGraph JSON. It merges them, so AD and Entra ID become one hybrid graph.

## How it works

| Module | Job |
| --- | --- |
| **Rio** | Ingests BloodHound CE, SharpHound and OpenGraph files. Prices each edge with a versioned [cost card](docs/cost-cards.md): effort, noise and reliability ranges, removal cost, rationale and sources. |
| **Moscow** | Prunes to what can reach Tier Zero, contracts group chains, finds the k cheapest paths (Yen) and the minimum cut. |
| **The Professor** | Budgeted shortest-path interdiction: an exact MIP (OR-Tools) as ground truth, a double oracle for scale, three weighted personas, robust mode over sampled cost tables, and counterplay re-planning. |
| **Lisbon** | The veto loop, change tickets with owners and reasons, and Arturo's impact estimates (each labelled `estimate`). |
| **Denver** | 31 Sigma rules with positive and negative log samples, compiled to KQL. Exports to Attack Flow 2.0 (STIX 2.1), ATT&CK Navigator and Markdown, with a redaction mode. |

A fix is either a **removal** (the edge is gone) or a **detection** (the edge stays, but using
it becomes noisy). Both are in one model. A vetoed removal can still be covered by a detection
when the edge kind has a tested rule.

**What the objective does.** Today's objective, *Harden*, maximizes the attackers' cheapest
route cost to Tier Zero. Below the full-containment budget it makes routes costlier rather
than counting principals cut off. On the hybrid Bank of Spain scenario (seed 11, exact solver,
recorded in [`web/site-public/data/endgame.json`](web/site-public/data/endgame.json)):

- **Full budget, 57 admin-hours:** 13 fixes take exposure from **95.6% to 0%**. No principal
  has a path to Tier Zero.
- **Half budget, 28.5 admin-hours:** 6 fixes raise every persona's cheapest route: Tokyo 1.60 →
  2.60, Berlin 6.50 → 9.00, Palermo 3.00 → 3.50. Exposure barely moves (95.6% → 95.4%).

A *Contain* objective, which maximizes principals cut off within the budget, is on the
[roadmap](#roadmap).

## Benchmarks

All figures come from [`bench/RESULTS.md`](bench/RESULTS.md) and
[`bench/results/solvers.json`](bench/results/solvers.json). Setup: Windows 11, 8 CPUs,
OR-Tools 9.15, a 60 s limit, and a budget of half the min-cut cost.

| Graph | Nodes / edges | Exact MIP | Double oracle |
| --- | --- | --- | --- |
| Royal Mint | 300 / 1,175 | 0.06 s, optimal | 0.01 s, optimal |
| Bank of Spain (hybrid) | 3,510 / 12,070 | 1.14 s, optimal | 0.20 s, optimal |
| scaled 1k | 1,001 / 4,184 | 1.14 s, optimal | 0.08 s, optimal |
| scaled 10k | 9,932 / 50,540 | 11.37 s, optimal | 4.21 s, optimal |
| scaled 100k | 99,238 / 1,311,320 | not proven in 60 s | not proven in 60 s |

What to take from it, including the weak spots:

- Up to 10k nodes, both solvers prove optimality at every recorded budget and agree exactly.
- At 100k, exact proves optimality only at full budget (38.78 s). The double oracle does not
  converge within 60 s at any budget, and at full budget its plan is far weaker than exact's.
  Use exact at that size.
- Both tools were run on the same reduced graphs as the
  [IJCAI 2024 published code](docs/research.md#comparison-with-the-ijcai-2024-code), which used
  Gurobi under the pip size-limited license. Only Royal Mint and a 400-node graph fit that
  license. Graphs of 1k nodes and up were not compared.
- Robust mode on Bank of Spain at 28.5 h (200 samples) swaps out the nominal plan's DCSync fix,
  which appears in only 59.5% of the sample optima, for removing an app-role grant. That raises
  the mean objective over samples from 4.767 to 4.914 but lowers the worst sample from 3.187 to
  3.091. The `worst` objective keeps the nominal plan.

## Safety: Plans. Never executes.

- No code path authenticates to, connects to, scans or runs commands on a target, and none
  handles credentials. `src/professor/` makes no network calls and has no telemetry or AI
  calls.
- The API binds to `127.0.0.1`, refuses non-loopback `Host` headers, and accepts only scenario
  names, never paths.
- `--redact` replaces names, ids and input paths with stable pseudonyms in every export, and
  drops free-text veto reasons.
- Everything in the repository is synthetic and seeded, on reserved `.test` domains. Same input
  and seed, same plan.
- Plans are as sensitive as the BloodHound data they came from. Store them that way.

The [threat model](docs/threat-model.md) lists each threat with its control and the test that
enforces it. To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Research credits

The model is budgeted shortest-path interdiction (Israeli & Wood, 2002). It builds on the
University of Adelaide's Active Directory hardening work (AAAI 2022, AAAI 2023, AsiaCCS 2023,
IJCAI 2024, IJCAI 2025). The math is theirs. The Professor adds robust mode, the veto loop,
detection as partial interdiction, hybrid identity, and the tooling. See
[docs/research.md](docs/research.md) for the papers and how this tool differs, and
[CITATION.cff](CITATION.cff) to cite it.

## Roadmap

- **v1.1: a *Contain* objective**, next to today's *Harden*. *Harden* maximizes the attackers'
  cheapest route cost. *Contain* will maximize the number of principals cut off from Tier Zero
  within the budget. You pick the one that fits the question you're asked.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Please never attach real BloodHound data to an issue
or pull request.

## License

Apache-2.0. No affiliation with any TV production. Character names are module names only, and
all art is original and abstract.
