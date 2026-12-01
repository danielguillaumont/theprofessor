# The Professor

> Every move planned. Every counter anticipated. Never sets foot inside.

An attack-path remediation planner for Active Directory and Entra ID. It reads a BloodHound
export, prices every attack edge with a cost card that cites its sources, and works out which
few changes cut attackers off from Tier Zero. It does this for three attacker personas at
once, within a budget of admin-hours, and keeps the plan valid when your change board vetoes
a fix.

**Plans. Never executes.** Inputs are files. Nothing here authenticates to, connects to, scans
or runs anything on a directory, tenant or host. See [Safety](#safety).

![Heist Board re-planning live on the Royal Mint scenario](docs/media/heist-board.gif)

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
uv run professor scenario royal-mint                     # generate a synthetic domain
uv run professor plan --scenario royal-mint --budget 11.5 # or: professor plan FILES... --budget B
uv run professor veto <edge_id> --reason "payroll needs it"   # lock it, show impact, re-solve
uv run professor tickets --format markdown                # change tickets with owners and reasons
uv run professor detections --kql                         # Sigma rules for kept edges, as KQL
uv run professor export attack-flow --redact              # or markdown | navigator
```

`professor plan FILES...` takes BloodHound CE JSON exports, SharpHound collections (JSON or
zip) and OpenGraph JSON, and merges them, so AD and Entra ID come out as one hybrid graph.

## What it does

| Module | Job |
| --- | --- |
| **Rio** | Ingests BloodHound CE, SharpHound and OpenGraph files. Prices each edge with a versioned [cost card](docs/cost-cards.md): effort, noise and reliability ranges, removal cost, rationale and sources. |
| **Moscow** | Prunes to what can reach Tier Zero, contracts group chains, finds the k cheapest paths (Yen) and the minimum cut. |
| **The Professor** | Budgeted shortest-path interdiction: exact MIP (OR-Tools) as ground truth, a double oracle for scale, three weighted personas, robust mode over sampled cost tables, and counterplay re-planning. |
| **Lisbon** | The veto loop, change tickets with owners and reasons, and Arturo's impact estimates (each labelled `estimate`). |
| **Denver** | 31 Sigma rules with positive and negative log samples, compiled to KQL. Exports to Attack Flow 2.0 (STIX 2.1), ATT&CK Navigator and Markdown, with a redaction mode. |

A fix is either a **removal** (the edge is gone) or a **detection** (the edge stays, but
using it becomes noisy). Both live in one model. A vetoed removal becomes a detection
automatically when the edge kind has a tested rule.

## Benchmarks

All figures are from [`bench/RESULTS.md`](bench/RESULTS.md) and
[`bench/results/solvers.json`](bench/results/solvers.json) (Windows 11, 8 CPUs, OR-Tools
9.15, 60 s limit). Budget is half the min-cut cost.

| Graph | Nodes / edges | Exact MIP | Double oracle |
| --- | --- | --- | --- |
| Royal Mint | 300 / 1,175 | 0.06 s, optimal | 0.01 s, optimal |
| Bank of Spain (hybrid) | 3,510 / 12,070 | 1.14 s, optimal | 0.20 s, optimal |
| scaled 1k | 1,001 / 4,184 | 1.14 s, optimal | 0.08 s, optimal |
| scaled 10k | 9,932 / 50,540 | 11.37 s, optimal | 4.21 s, optimal |
| scaled 100k | 99,238 / 1,311,320 | not proven in 60 s | not proven in 60 s |

What to take from it, including the weak spots:

- Up to 10k nodes both solvers prove optimality at every recorded budget and agree exactly.
- At 100k, exact proves optimality only at full budget (38.78 s). The double oracle does not
  converge within 60 s at any budget, and at full budget its plan is far weaker than exact's.
  Use exact at that size.
- Against the [IJCAI 2024 published code](docs/research.md#comparison-with-the-ijcai-2024-code)
  (Gurobi, pip size-limited license), both tools were run on the same reduced graphs. Only
  Royal Mint and a 400-node graph fit the license; 1k and up were not compared.
- Robust mode on Bank of Spain at 28.5 h (200 samples) swaps the nominal plan's DCSync fix,
  which appears in 59.5% of sample optima, for removing an app-role grant. That raises the
  mean objective over samples from 4.767 to 4.914 but lowers the worst sample from 3.187 to
  3.091. The `worst` objective keeps the nominal plan.

## Scenarios

Everything in the repo is synthetic and seeded, on reserved `.test` domains:

- **Royal Mint**: a small single domain (~300 nodes) for the demo and the docs.
- **Bank of Spain**: a large hybrid AD domain synced to an Entra ID tenant, with password
  writeback, app registrations, managed identities and planted hybrid misconfigurations.

Same input and seed, same plan, byte for byte.

## Safety

- No code path authenticates to, connects to, scans or runs commands on a target, and none
  handles credentials. `src/professor/` makes no network calls and has no telemetry or AI
  calls.
- The API binds to `127.0.0.1`, refuses non-loopback `Host` headers, and accepts scenario
  names only, never paths.
- `--redact` replaces names, ids and input paths with stable pseudonyms in every export, and
  drops free-text veto reasons.
- Plans are as sensitive as the BloodHound data they came from. Store them that way.

The [threat model](docs/threat-model.md) lists each threat with the control and the test that
enforces it.

## Research credits

The model is budgeted shortest-path interdiction (Israeli & Wood, 2002). It builds on the
University of Adelaide's Active Directory hardening work (AAAI 2022, AAAI 2023, AsiaCCS 2023,
IJCAI 2024, 2025). The math is theirs: The Professor adds robust mode, the veto loop,
detection as partial interdiction, hybrid identity, and the tooling. See
[docs/research.md](docs/research.md) for citations and how it differs.

## Development

See [CLAUDE.md](CLAUDE.md) for commands and [BUILD_PLAN.md](BUILD_PLAN.md) for scope. CI runs
ruff, `mypy --strict`, the tests (including the server-vs-Pyodide conformance check),
small-graph solver checks, and both web builds.

## License

Apache-2.0. No affiliation with any TV production. Character names are module names only, and
all art is original and abstract.
