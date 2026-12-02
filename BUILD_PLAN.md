# BUILD_PLAN.md — The Professor

> Every move planned. Every counter anticipated. Never sets foot inside.

The Professor is an open, practitioner-grade **attack-path remediation planner** for Active Directory and Entra ID. It ingests BloodHound CE data, models the defender's choice of fixes as **budgeted shortest-path interdiction**, and returns the set of fixes (and detections) that holds up against multiple attacker personas, uncertain costs, and a change board that can veto fixes.

It **plans and never executes**. No credentials, no agents, no network calls to targets. Inputs are files; outputs are plans, rules, and reports.

This file is the source of truth for scope and order of work. Read `CLAUDE.md` for working rules.

---

## 1. Positioning (do not drift from this)

- The math is established research: Israeli & Wood (2002) shortest-path interdiction, and the University of Adelaide AD-hardening line (AAAI 2022, AAAI 2023, AsiaCCS 2023 double oracle, IJCAI 2024 with public code, 2025 adaptive path removal).
- The Professor's contribution is **not** new math. It is:
  1. **Robust mode**: fixes that stay optimal across thousands of sampled cost tables.
  2. **The veto loop**: an admin rejects a fix; the solver re-solves with that edge locked.
  3. **Fix or detect in one model**: removal = full interdiction; detection = partial interdiction (raises noise cost).
  4. **Hybrid identity**: AD + Entra through BloodHound CE and OpenGraph.
  5. **A real tool**: one-command install, UI, exports, honest benchmarks against the published research code.
- Cite the research in the README. Never claim to have invented interdiction or AD edge blocking.

## 2. Non-negotiables

- No execution capability of any kind. No code path may authenticate to, connect to, or run commands on a target.
- Core makes no network calls. v1 contains no LLM calls at all.
- Every decision is made by deterministic algorithms. Same input + same seed = same plan.
- Synthetic data only in the repo, tests, website, and demo video.
- No Money Heist logos, masks, stills, music, or actor likenesses. Character names are references only; all art is original and abstract.
- Every number shown in the README, site, or demo comes from a real run of this code.

## 3. v1 modules

| Module | Job |
| --- | --- |
| **Rio** | Ingest BloodHound CE JSON exports and OpenGraph JSON; load cost cards; import engagement results (edge confirmed / not reproduced). |
| **Moscow** | Prune to the subgraph that can reach Tier Zero; collapse group-membership chains with no decision point; k-best paths (Yen); min cuts. |
| **The Professor** | Interdiction solver (exact MIP + double oracle), three personas, Robust mode, counterplay re-planning. |
| **Lisbon** | Veto loop, change tickets with owners and reasons, Arturo impact estimates per fix. |
| **Denver** | Sigma detections compiled to KQL (pySigma Kusto backend), log-sample tests; exports to Attack Flow (STIX 2.1), ATT&CK Navigator layer, Markdown report. |

Out of scope for v1 (do not start): MCP server, AI narrator, drift watch, decoy placement, per-edge success probabilities, any live collection.

Planned for v1.1 (owner's decision, 2026-12-01; do not start in v1): a *Contain* objective that maximizes the number of principals cut off from Tier Zero within the budget, offered next to today's objective, renamed *Harden* (maximize the attackers' cheapest route cost).

## 4. Repository layout

```
professor/
  pyproject.toml            # uv-managed, Python 3.12
  README.md
  BUILD_PLAN.md
  CLAUDE.md
  LICENSE                   # Apache-2.0
  docker-compose.yml
  cost_cards/               # versioned YAML, one file per edge kind
    _schema.json
    personas.yaml
    adcs/ ... ad/ ... entra/ ...
  scenarios/
    royal_mint.yaml         # small seeded domain (~300 nodes)
    bank_of_spain.yaml      # large hybrid AD + Entra domain
  src/professor/
    rio/                    # ingest, normalize, cost cards, engagement import
    moscow/                 # pruning, contraction, paths, cuts
    solver/                 # model, exact MIP, double oracle, robust, counterplay
    lisbon/                 # veto log, tickets, arturo impact
    denver/                 # sigma rules, kql compile, exports
    metrics.py              # exposure, cheapest cost per persona, stability
    graph.py                # core typed graph model (rustworkx-backed)
    api/                    # FastAPI app
    cli.py                  # `professor ...` commands (Typer)
  detections/               # Sigma rules + positive/negative log samples
  web/                      # React app (Heist Board) + public site
  tests/
    golden/                 # hand-built graphs with known answers
    property/               # Hypothesis tests
    detections/
    conformance/            # Pyodide vs server answers
  bench/                    # benchmark harness + results
  docs/
    threat-model.md
    cost-cards.md
    research.md             # citations and how we differ
```

## 5. Data model

### 5.1 Graph
- Directed multigraph. Node: `id`, `kinds`, `name`, `tier_zero: bool`, `enabled: bool`, `source` (ad|entra|opengraph).
- Edge: `id`, `kind`, `src`, `dst`, `removable: bool`, `locked: bool` (veto), `cost: CostVector`, `confirmed: bool | None` (from engagement import).
- All Tier Zero nodes connect to one virtual super-sink `T0` with zero-cost edges.

### 5.2 Cost cards (`cost_cards/**/<EdgeKind>.yaml`)
```yaml
edge_kind: GenericAll
card_version: 1
effort:      {low: 1, typical: 2, high: 4}
noise:       {low: 2, typical: 5, high: 8}     # likelihood of leaving default logs
reliability: {low: 0.7, typical: 0.9, high: 1.0}
removal_cost: {typical: 2, unit: admin_hours}
detectable: true
detection_rule: detections/ad/generic_all_change.yml
rationale: >
  Why these numbers, in plain words.
sources:
  - title: ...
    url: ...
```
- `_schema.json` validates every card in CI. A card without `rationale` and at least one `source` fails CI.
- Every plan records the card set hash and version it used.

### 5.3 Personas (`cost_cards/personas.yaml`)
Weight vectors over (effort, noise, 1−reliability):
- **Tokyo**: fast and loud (low weight on noise).
- **Berlin**: patient and stealthy (high weight on noise).
- **Palermo**: tolerates long chains, low weight on effort.
Document the rationale for each weight on the card.

## 6. Algorithms

### 6.1 Moscow
1. Reverse BFS from `T0`; drop nodes that cannot reach it.
2. Contract MemberOf chains where intermediate nodes have no other in/out edges.
3. Yen's k-shortest simple paths per persona (scalarized cost).
4. Min s–T0 cut using removal cost as capacity (multi-source via super-source over attacker start set).

### 6.2 Interdiction model
```
max_{x ∈ X}  Σ_p π_p · min_{y ∈ Y} Σ_a (c_a^p + d_a x_a) y_a
X = { x ∈ {0,1}^A : Σ_a r_a x_a ≤ B,  x_a = 0 if locked or not removable }
```
- Removal fix: `d_a = BIG` (effectively removes the edge).
- Detection fix: `d_a = noise uplift × persona noise weight` (partial interdiction).
- Exact: dualize the inner shortest path (node potentials) into a single MIP; solve with OR-Tools (CP-SAT or SCIP). Used as ground truth on graphs up to the size where it solves in < 60 s.
- Scale: double-oracle solver (defender best response = MIP over restricted path set; attacker best response = shortest path). Warm starts between iterations.

### 6.3 Robust mode
- Latin hypercube sample N cost tables (default 2,000) within each card's [low, high].
- Solve each (warm-started). Record per-fix inclusion frequency = stability.
- Two objectives offered: best average, best worst-case over samples.
- Output: plan + stability per fix + the samples that broke any rejected fix.

### 6.4 Veto loop
- `professor veto <edge_id> --reason "..."` sets `locked=true`, logs reason, re-solves from last state.
- If the vetoed edge was detectable, offer the detection as a partial interdiction automatically.

### 6.5 Counterplay
- After any applied fix, recompute each persona's best response; label successive fallback routes with codenames (Plan Paris, Plan Chernobyl, Plan Valencia, …) in order.

### 6.6 Metrics
- **Exposure**: % of enabled principals with any path to `T0`.
- **Cheapest path cost** per persona.
- **Stability**: mean stability of fixes in the plan.

### 6.7 Arturo
Estimates only from collected data: principals that lose the right (direct + inherited), Tier Zero touch, optional imported sign-in activity CSV. Every value labelled `estimate`; admins may override.

## 7. Phases and gates

Do not start a phase until the previous gate passes. Each gate is checked by CI or a script in `bench/`.

### Phase 1 — The Plan (weeks 1–2)
- [x] Repo scaffold, uv, ruff, mypy strict, pytest, CI.
- [x] Graph model, Rio ingest for BloodHound CE JSON and OpenGraph.
- [x] Cost card schema, loader, 15+ cards for common AD/Entra edge kinds.
- [x] Seeded scenario generator; Royal Mint scenario.
- [x] Moscow: pruning, contraction, Yen, min cut.
- [x] Golden-graph tests.
- **Gate:** paths and reachability match BloodHound CE on a GOAD or BadBlood lab export (script + documented comparison). ✅ Passed 2026-12-01 on the SpecterOps CE sample data (bench/RESULTS.md; dataset choice in DECISIONS.md).

### Phase 2 — The Heist (weeks 3–4)
- [x] Personas, scalarized costs.
- [x] Counterplay re-planning with codenames.
- [x] FastAPI endpoints: load scenario, paths, apply fix, re-plan.
- [x] Heist Board UI: Sigma.js graph, persona switcher, plan cards, animated re-route.
- **Gate:** live re-plan animates on Royal Mint in the UI; recorded GIF in README. ✅ Passed 2026-12-01 (bench/RESULTS.md).

### Phase 3 — The Endgame (weeks 5–6)
- [x] Exact MIP solver.
- [x] Double-oracle solver.
- [x] Robust mode with stability scores.
- [x] Veto loop + Arturo estimates.
- [x] Hypothesis property tests (see §8).
- [x] Benchmarks at 1k / 10k / 100k nodes vs exact and vs the IJCAI 2024 published code on the same graphs.
- **Gate:** optimality gap and runtimes published in `bench/RESULTS.md` and checked in CI on small graphs. ✅ Passed 2026-12-01 (bench/RESULTS.md).

### Phase 4 — The Getaway (weeks 7–8)
- [x] Denver: Sigma rules with positive/negative samples; compile to KQL; tests.
- [x] Exports: Attack Flow (STIX 2.1), ATT&CK Navigator layer, Markdown report, redaction mode.
- [x] Change tickets view (Lisbon).
- [x] Bank of Spain scenario.
- [x] Public site with Pyodide demo + conformance tests.
- [ ] Threat model, README, 5-minute demo video. (Threat model and README done; the video is being recorded by the owner from `docs/demo-script.md`.)
- [x] Signed release, SBOM.
- **Gate:** site live, v1.0.0 tagged, every README number traceable to `bench/` or a scenario run. ✅ Passed 2026-12-01 (bench/RESULTS.md, "Phase 4 gate").

## 8. Test plan

- **Golden graphs**: ≥ 10 hand-built graphs with known optimal plans.
- **Property tests** (Hypothesis, random graphs):
  - removing a min cut leaves no path to T0;
  - adding a fix never lowers any persona's cheapest path cost;
  - a vetoed edge never appears in any plan;
  - same seed → identical plan;
  - double oracle never reports a better objective than exact (on graphs exact can solve).
- **Detections**: each Sigma rule fires on all positive samples and none of the negative ones.
- **Conformance**: Pyodide path/cut results equal server results on Royal Mint.
- **Cost cards**: schema validation; every card has rationale + source.
- Coverage target: ≥ 85% on `src/professor/solver` and `src/professor/moscow`.

## 9. Website

Single page, deployed to GitHub Pages. Blueprint-at-night look: deep navy, thin cyan grid, red as the only accent for attacker routes, typewriter font for plan cards.

1. Hero: tagline + looping mini-graph re-route.
2. Play it: Royal Mint, click edges to cut, watch re-plan (Pyodide).
3. Meet the crew: 5 module cards, abstract icons, 5-second loops.
4. Three attackers: same graph, three routes.
5. The Endgame: budget slider → exposure falls; Robust toggle → unstable fixes turn amber; veto one → plan adapts.
6. Under the hood: formula, architecture diagram, benchmark chart, CI badges.
7. Safety: "Plans. Never executes." + threat model link.
8. Footer: GitHub, demo video, links to Jackal, Daredevil, Adjudicator.

## 10. Demo script (5 minutes)

1. Setup — Heist Board on Royal Mint.
2. Plan A — Tokyo's route, cost card one click away.
3. Obvious fix — attacker re-routes, "Plan Paris activated."
4. Endgame — budget solve, exposure before → after.
5. Robust mode — one fix turns amber and is swapped.
6. Veto — reject a fix, Arturo shows impact, re-solve, kept edge becomes a tested detection.
7. Under the hood — cost card, formula, benchmarks.
8. Close — "Exposure cut from [before] to [after]… and the tool never touched a single machine." Fill numbers from a real run only.

## 11. Definition of done for v1.0

- All four gates passed.
- `docker compose up` loads Royal Mint and the UI in one command.
- README: pitch, GIF, quickstart, research credits, honest benchmarks, safety section.
- No TODOs in `src/`; CI green; signed release with SBOM.
