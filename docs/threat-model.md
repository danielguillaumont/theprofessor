# Threat model

The Professor reads identity-graph exports, prices attack paths with cost cards, and returns a
remediation plan. **It plans. It never executes.** This page covers what it protects, who
might attack it or misuse it, and the controls that exist in the code today. Each control
names the file or test that enforces it.

## What the tool does and does not do

| Does | Does not |
| --- | --- |
| Reads local files: SharpHound and BloodHound CE JSON, OpenGraph JSON, cost cards, personas, sign-in CSVs, planning state | Authenticate to, connect to, scan, or run commands on any directory, tenant or host |
| Builds a graph and solves an optimisation problem in memory | Handle credentials, tickets, tokens or hashes |
| Serves a local API and UI on `127.0.0.1` | Make network calls from `src/professor/` (no telemetry, no update checks, no AI APIs) |
| Writes plans, tickets, Sigma rules, KQL and exports to files the user names | Contain exploitation logic, agents or C2 |

The hard rules in `CLAUDE.md` hold this boundary. `tests/detections/test_rules.py` compiles
every rule with sockets disabled, which also shows that KQL compilation is offline.

## Assets

1. **Identity-graph exports.** A BloodHound export maps who can take over what. It is
   reconnaissance data and is as sensitive as the directory itself.
2. **Plans, tickets and exports.** These list the weakest edges and say which ones will stay
   open (vetoed fixes). Before the fixes land, a plan is a target list.
3. **Planning state** (`professor-plan.json`): vetoes with free-text reasons, owners, and Arturo
   overrides. Reasons can carry internal context ("payroll job needs this delegation").
4. **Integrity of the plan.** A tampered cost card, persona file or graph can steer the
   plan away from a real path while still looking optimal.

## Trust boundaries

```
 user's files ──► Rio parsers ──► graph ──► Moscow / solver ──► plan ──► exports, tickets
                      ▲                                           │
 cost cards, personas ┘                     local API (127.0.0.1) ┴──► Heist Board (same origin)
```

* **Input files.** These come from the user but are not trusted to be well formed.
* **Local API.** Any process on the machine, and any web page in the user's browser, can try
  to reach `127.0.0.1:8000`.
* **Public demo site.** It runs Pyodide in the visitor's browser on the synthetic Royal Mint
  scenario. It has no server side and accepts no uploads.

## Threats and controls

| # | Threat | Control | Where |
| --- | --- | --- | --- |
| T1 | **Misuse as an attack planner.** Someone uses the cheapest-route view to choose a path. | The graph comes from files the user already holds, and BloodHound shows the same paths. The tool adds costs and fixes, never execution. No code touches a target, so the plan has to be carried out by hand. | `CLAUDE.md` hard rule 1; `src/professor/` contains no network clients |
| T2 | **Malformed or hostile input file** (deep nesting, wrong types, unknown kinds, a node with no id) | Parsers check structure and raise typed `IngestError`. Unknown edge kinds are kept, priced by the default card and reported. Files are parsed with `json`, never evaluated. | `src/professor/rio/`; `tests/unit/test_rio.py` |
| T3 | **Oversized input** exhausts memory | Ingest and solve are O(V + E) in memory. The 100k-node benchmark peaks at 3.31 GB (`bench/results/memory.json`). Inputs are local files the user chose, so no remote party can send one. | `bench/RESULTS.md` |
| T4 | **DNS rebinding or a cross-site page** calls the local API, or passes a file path as a scenario name | The API binds to `127.0.0.1` by default and rejects requests whose `Host` header is not a loopback name, unless the host was allowed with `--allow-host`. It sends no CORS headers, so other origins cannot read responses, and JSON bodies need a preflight that is never granted. Scenario names must match the shipped-name pattern, so no path reaches the loader. | `src/professor/api/app.py`; `tests/unit/test_api.py` |
| T5 | **Local API resource exhaustion** (many sessions, huge robust sample counts) | At most 16 sessions stay live and the oldest is evicted. Robust samples are limited to 1–500 per request, and budgets are validated. | `src/professor/api/session.py`, `schemas.py`; `tests/unit/test_api.py` |
| T6 | **Leaking names in shared reports** | `--redact` swaps names, SIDs, object ids, input paths and free-text reasons for stable pseudonyms in every export and in tickets. A test searches the redacted output for the original names. | `src/professor/denver/view.py`; `tests/unit/test_exports.py`, `test_tickets.py` |
| T7 | **Tampered cost cards or personas** steer the plan | Cards are validated against `cost_cards/_schema.json`. The card set's version and SHA-256 are recorded in every plan state and export, and so is the persona file version. Overrides are labelled `override` and logged. | `src/professor/rio/cost_cards.py`; `tests/unit/test_cost_cards.py` |
| T8 | **Silent non-determinism** makes a plan unreproducible | Every random source is seeded. The same input and seed give the same plan, which a property test checks. | `tests/property/test_plan_props.py` |
| T9 | **Supply chain** (dependencies, release artefacts) | Dependencies are pinned in `uv.lock` and `web/package-lock.json`, and the container builds from them with `--frozen` / `npm ci`. The release workflow builds from a tag after lint, types, tests and the Pyodide conformance check. It publishes CycloneDX 1.5 SBOMs (Python and web), `SHA256SUMS`, and a Sigstore keyless signature bundle for every asset. Check one with `sigstore verify github --cert-identity https://github.com/<owner>/theprofessor/.github/workflows/release.yml@refs/tags/<tag> <file>`. The workflow runs only when the owner starts it, because signing writes to Sigstore's public log. | `Dockerfile`; `uv.lock`; `.github/workflows/release.yml` |
| T10 | **Real customer data committed by mistake** | Scenarios are generated from seeds on reserved TLDs (`.test`), and the spec rejects any other domain. Real exports belong in the gitignored `private/`. | `src/professor/scenario/spec.py` |

## Residual risks

* **Plans are only as good as the export.** If an edge is missing from the input (for
  example one that BloodHound CE derives in post-processing but raw SharpHound does not
  contain), the plan cannot cut it. Ingest a CE export where possible
  (`docs/research.md`).
* **Cost cards are judgement.** Every card cites sources and a rationale, and robust mode
  measures how much a plan depends on them. They are still estimates.
* **Plan files are sensitive.** The tool does not encrypt state or exports. Store them like
  the BloodHound data they came from.
* **Binding to another interface** with `--host 0.0.0.0` exposes an unauthenticated API to
  the network. Do it only on a trusted network and add `--allow-host` for the name clients
  use.

## Reporting a vulnerability

Open a private security advisory on the GitHub repository. Do not include real directory data.

## Container

`docker compose up` runs the API and UI as a non-root user, with a read-only root
filesystem, all capabilities dropped and `no-new-privileges` set. Port 8000 is published on
the host's loopback only. Inside the container the API binds all interfaces so the port
mapping works. It still refuses any `Host` header that is not a loopback name.
