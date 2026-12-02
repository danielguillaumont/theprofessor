# Benchmark and gate results

Every number in this file comes from a recorded run of code in this repository. Raw outputs
that could contain names from third-party datasets stay in `private/` (gitignored); only
aggregate counts are recorded here.

## Phase 1 gate: reachability and paths vs BloodHound CE — PASSED (2026-12-01)

**Gate (BUILD_PLAN §7):** paths and reachability match BloodHound CE on a lab export.

| Item | Value |
| --- | --- |
| BloodHound CE | v9.10.1 (`specterops/bloodhound@sha256:75c3b4c2c921…`), local Docker |
| Dataset | SpecterOps BloodHound CE AD sample data, `ad_sampledata.zip` (sha256 `d32eb854bfaa…`), 3 collected domains, 31 SharpHound v6 files |
| Script | `bench/bhce_compare.py` |
| Reference | CE's `/api/v2/graphs/shortest-path`, called for every (principal, Tier Zero node) pair with the `relationship_kinds` filter CE's UI uses for pathfinding |
| Principals compared | 76 enabled, non-Tier-Zero users and computers |
| Measure | whether each principal reaches Tier Zero, and its hop count to the nearest Tier Zero node |

### A. Moscow on CE's post-processed graph (pass/fail criterion)

CE's graph exported as JSON (1,520 nodes, 12,204 traversable edges, 280 Tier Zero), ingested
by Rio, then pruned and contracted by Moscow.

| | BloodHound CE | The Professor |
| --- | --- | --- |
| Principals reaching Tier Zero | 50 | 50 |
| Reachability mismatches | | **0** |
| Hop-length mismatches | | **0** |

**Result: exact match.**

### B. Rio raw SharpHound ingest (reported, not the criterion)

Rio parsing the raw SharpHound files directly (1,478 nodes, 12,059 traversable edges,
73 Tier Zero).

| | BloodHound CE | The Professor |
| --- | --- | --- |
| Principals reaching Tier Zero | 50 | 37 |
| Reachability mismatches | | 13 |
| Hop-length mismatches | | 24 |

Every difference comes from BloodHound CE post-processing, which derives edges and Tier Zero
tags from facts in the raw files:

- Edges only in CE: `ADCSESC1` 7, `ADCSESC3` 12, `ADCSESC4` 7, `ADCSESC6a` 5, `ADCSESC6b` 12,
  `ADCSESC9a` 14, `ADCSESC9b` 10, `ADCSESC10a` 7, `ADCSESC10b` 8, `GoldenCert` 4,
  `ClaimSpecialIdentity` 24, `MemberOf` 12, `DCSync` 4, `SameForestTrust` 4, `ManageCA` 4,
  `ManageCertificates` 4, `DCFor` 3, `AdminTo` 2, `SyncLAPSPassword` 2, `CoerceToTGT` 1.
- Edges only in Rio: `CanRDP` 1 (CE v9 derives `CanRDP` from user rights plus local groups).
- Tier Zero: CE tags 280 nodes, Rio's default selectors tag 73 (every Rio Tier Zero node is also
  Tier Zero in CE).

For full parity, export the graph from BloodHound CE and ingest that JSON (comparison A).
Reimplementing CE's post-processing in Rio is not in BUILD_PLAN; see DECISIONS.md #11.

### Fixes the gate drove

1. Rio reads SharpHound v6 `ContainedBy` (containment on the child) and top-level `IsDC`;
   before this, 1,416 `Contains` edges were missing.
2. Traversable edge kinds are copied from BloodHound CE v9.10.1's schema instead of a
   hand-written list.

### Reproduce

```bash
docker compose -p professor-bhce -f <BloodHound CE compose file> up -d
BHCE_SECRET=<local admin secret> uv run python bench/bhce_compare.py private/ce-sample/ad_sampledata.zip
```

## Phase 2 gate: live re-plan animates on Royal Mint — PASSED (2026-12-01)

**Gate (BUILD_PLAN §7):** live re-plan animates on Royal Mint in the UI; recorded GIF in README.

| Item | Value |
| --- | --- |
| Scenario | Royal Mint, seed 7 (synthetic, `ROYALMINT.TEST`) |
| Cost cards | v1.0.0, hash `ecb09eb073e2…` |
| Server | `uv run professor serve --ui web/dist` (API v0.1.0, 127.0.0.1) |
| Driver | `web/scripts/record.mjs` (Playwright, headless Chromium) clicks the UI's `cut` buttons |
| Evidence | `docs/media/heist-board.gif` (sha256 `e7b6302aaea7…`), run log `bench/phase2/heist-run.json` (API responses) |

Initial plan: exposure 100%; Plan A route costs Tokyo 1.74, Berlin 9.0, Palermo 3.5 (scalarized
persona units); min-cut containment = 5 edges, 23 admin-hours.

| Cut | Edge removed | Tokyo | Berlin | Palermo | Exposure |
| --- | --- | --- | --- | --- | --- |
| 1 | `DCSync` svc_legacy → domain | Plan Paris | Plan A | Plan A | 100% |
| 2 | `AllowedToDelegate` svc_sql → DC01 | Plan Chernobyl | Plan Paris | Plan Paris | 100% |
| 3 | `HasSession` SRV-SQL01 → adm | Plan Valencia | Plan Chernobyl | Plan Chernobyl | 100% |
| 4 | `HasSession` SRV-HR01 → adm | Plan Geneva | Plan Valencia | Plan Valencia | 100% |
| 5 | `HasSession` WS-0026 → adm | Contained | Contained | Contained | 0% |

The UI showed the matching codename and exposure after each cut (`shown` in the log), and the
re-route animation (old route ghosted, new route drawn edge by edge, codename banner) played for
each re-plan. The five edges cut are exactly the initial min-cut plan.

## Phase 3 gate: optimality gap and runtimes — PASSED (2026-12-01)

**Gate (BUILD_PLAN §7):** optimality gap and runtimes published in `bench/RESULTS.md` and
checked in CI on small graphs.

- **Published:** the solver table below, generated from the runs, with runtimes and gaps for
  exact and double oracle at three budgets on Royal Mint and on scaled graphs of 1k, 10k and
  100k nodes. Robust mode on Royal Mint is included, and so is the IJCAI 2024 comparison.
- **CI:** every push runs `uv run python bench/run.py --quick --check` (Royal Mint + 1k, both
  solvers, three budgets). It fails if exact is not proven optimal, if exact at full budget
  leaves a persona uncontained, or if the double oracle fails to converge, beats exact, or
  claims optimality with a different objective.

**Run protocol (owner decision, DECISIONS 21).** Sizes ran one at a time, merged into one table
with `--append`. The runs were `--sizes 1000` (with Royal Mint and robust mode), then
`--sizes 10000`, then `--sizes 100000`. Every size completed, with no out-of-memory failure.
Peak memory was measured with `bench/peakmem.py` and recorded in `bench/results/memory.json`.
The machine has 15.7 GB of RAM, of which about 2.7 GB was free before the runs.

| Size | Peak RSS (process tree) | Lowest free system memory during run |
| --- | --- | --- |
| scaled-10000 | 0.62 GB | 1.05 GB |
| scaled-100000 | 3.31 GB | 0.32 GB |

100k is the largest size that fits on this machine. Its run left 0.32 GB free, so a larger
graph was not attempted. The 1k run was not memory-profiled.

**Findings, read from the tables below.**

- **Royal Mint, 1k and 10k.** Exact and double oracle both prove optimality at every budget,
  with 0.00% gap and equal objectives.
  - At 25% and 50% budget on 10k, the double oracle is faster: 2.24 s and 4.21 s, against 17.43 s
    and 11.37 s for exact.
  - At full budget, exact is faster: 2.66 s against 6.09 s.
- **100k, 60 s limit per solve.**
  - Exact proves optimality at full budget in 38.78 s, containing all three personas. At 25% and
    50% it reaches the limit with an incumbent of 9.062 and gaps of 1546.06% and 194895.87%.
  - The double oracle does not converge within 60 s at any budget. At full budget it returns
    9.062, far below exact's containment plan (1,066,132.461).
  - So at this scale and limit, exact is the stronger solver, and the double oracle's advantage
    seen at 10k does not hold.
  - Gap is (bound − objective) / objective. An unconverged double oracle's bound is still near
    Σ π·M (every persona contained), which is why its gaps are so large.
- **Robust mode on Royal Mint** (2,000 samples, half budget). Neither objective swaps a fix.
  Mean stability is 99.08%, and the least stable nominal fix scores 98.15%. Royal Mint therefore
  cannot show demo step 5; see DECISIONS 22.
- **IJCAI 2024 Spiral.** It was compared on Royal Mint and scaled-400, the only graphs whose cut
  model fits the size-limited Gurobi license (2,000 constraints). Gurobi refused scaled-1000
  ("Model too large for size-limited license"), so 1k, 10k and 100k were **not compared**.
  - At full min-cut budget, all three plans disconnect every start.
  - At partial budgets, each tool wins its own objective. On Royal Mint at b = 3, Spiral cuts
    off 242 of 244 starts and leaves our objective at 4.717. The Professor cuts off none and
    raises our objective to 9.062.

<!-- bench:ijcai24:start -->
## Phase 4 gate: site live, v1.0.0 tagged, README numbers traceable — PASSED (2026-12-01)

**Site live.** https://danielguillaumont.github.io/theprofessor/ was deployed by the Pages
workflow (run 46780249969: build and deploy both succeeded) from `main` at `be266a8`.
- The page, `data/endgame.json`, `data/royal-mint.json`, `pyodide/pyodide.mjs`
  (`text/javascript`) and `pyodide/pyodide.asm.wasm` (`application/wasm`) all return 200.
- A Playwright check against the live URL:
  - Pyodide engine ready in 11.3 s.
  - Cutting Tokyo's first step activates Plan Paris.
  - The Endgame headline at 28.5 h reads Tokyo 1.60 → 2.60, Berlin 6.50 → 9.00, Palermo
    3.00 → 3.50.
  - The benchmark chart draws all 10 marks, and the CI badge loads.
  - No console or page errors.

**v1.0.0 tagged and released.** Annotated tag `v1.0.0` points at `be266a8`, the head of
`main`. CI was green on that commit (run 46779331027). The Release workflow (run 46780481119),
dispatched from the tag, re-ran lint, mypy, the tests, both web builds and the Pyodide
conformance check, then published
https://github.com/danielguillaumont/theprofessor/releases/tag/v1.0.0. The release has:
- The wheel and sdist, the web UI and site tarballs.
- CycloneDX 1.5 SBOMs: Python with 46 components, web with 15.
- `SHA256SUMS`.
- A `.sigstore.json` bundle for each of the 7 assets.

Checked from a fresh download:
- `sha256sum -c SHA256SUMS`: all 6 files OK.
- `sigstore verify github --cert-identity
  https://github.com/danielguillaumont/theprofessor/.github/workflows/release.yml@refs/tags/v1.0.0`
  on the wheel: OK.
- The tag is unsigned (no git signing key; DECISIONS 32). Integrity comes from the Sigstore
  signatures on the assets.

**Every README number traceable.** `tests/unit/test_readme_numbers.py` (11 tests, run in CI)
recomputes each figure the README states from the file it cites:
- `bench/results/solvers.json`: the benchmark table, the environment, the 100k claims and the
  robust-mode swap.
- `bench/results/ijcai24.json`: which graphs were compared.
- `web/site-public/data/endgame.json`: the Bank of Spain Endgame at 28.5 h and 57 h.
- `detections/`: the Sigma rule count.

The Heist Board GIF has its run log in `bench/phase2/heist-run.json` (Phase 2 gate).

**Definition of done (BUILD_PLAN §11).**
- All four gates passed.
- `docker compose up` loads Royal Mint and the UI (DECISIONS 28).
- The README has the pitch, GIF, quickstart, research credits, honest benchmarks and safety
  section.
- There are no TODOs in `src/`, CI is green, and the release is signed with SBOMs.
- Still open: the 5-minute demo video, which the owner is recording from
  `docs/demo-script.md` (DECISIONS 30).

## The Professor vs IJCAI 2024 published code

Generated by `bench/ijcai24_compare.py` on 2026-12-01 at commit `ded2d97`. Both tools see the same reduced graph (Tier Zero merged into one target, parallel edges merged, unit removal cost; sizes are the graph their code receives) and the same budget of b edges, set at 25%, 50% and 100% of the unit-cost minimum cut. IJCAI 2024 Spiral runs with Gurobi 14.0.0 (pip size-limited license) and a 60s limit; graphs whose cut model exceeds the license are listed as not compared (see the script's docstring). *Disconnected* is their objective (start nodes cut off from Tier Zero); *our objective* is the prior-weighted cheapest route (a contained persona scores its big-M). Higher is better for both. Raw rows: `bench/results/ijcai24.json`.

| Case | Graph (nodes / edges / starts) | b | Tool | Disconnected | Exposure | Our objective | Own goal optimal | Time (s) | Note |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| royal-mint | 287 / 1,031 / 244 | 2 | professor-exact | 0 | 100.0% | 9.062 | yes | 0.03 |  |
| royal-mint | 287 / 1,031 / 244 | 2 | professor-double-oracle | 0 | 100.0% | 9.062 | yes | 0.03 |  |
| royal-mint | 287 / 1,031 / 244 | 2 | ijcai24-spiral | 5 | 98.0% | 4.717 | yes | 2.25 | explored all candidates; last improvement at 0.09s |
| royal-mint | 287 / 1,031 / 244 | 3 | professor-exact | 0 | 100.0% | 9.062 | yes | 0.16 |  |
| royal-mint | 287 / 1,031 / 244 | 3 | professor-double-oracle | 0 | 100.0% | 9.062 | yes | 0.01 |  |
| royal-mint | 287 / 1,031 / 244 | 3 | ijcai24-spiral | 242 | 0.8% | 4.717 | yes | 9.87 | explored all candidates; last improvement at 0.08s |
| royal-mint | 287 / 1,031 / 244 | 5 | professor-exact | 244 | 0.0% | 1,999.741 | yes | 0.04 |  |
| royal-mint | 287 / 1,031 / 244 | 5 | professor-double-oracle | 244 | 0.0% | 1,999.741 | yes | 0.02 |  |
| royal-mint | 287 / 1,031 / 244 | 5 | ijcai24-spiral | 244 | 0.0% | 1,999.741 | yes | 1.12 | explored all candidates; last improvement at 0.09s |
| scaled-400 | 387 / 1,415 / 339 | 2 | professor-exact | 0 | 100.0% | 9.062 | yes | 0.09 |  |
| scaled-400 | 387 / 1,415 / 339 | 2 | professor-double-oracle | 0 | 100.0% | 9.062 | yes | 0.03 |  |
| scaled-400 | 387 / 1,415 / 339 | 2 | ijcai24-spiral | 2 | 99.4% | 4.717 | yes | 3.70 | explored all candidates; last improvement at 0.09s |
| scaled-400 | 387 / 1,415 / 339 | 3 | professor-exact | 0 | 100.0% | 9.062 | yes | 0.27 |  |
| scaled-400 | 387 / 1,415 / 339 | 3 | professor-double-oracle | 0 | 100.0% | 9.062 | yes | 0.02 |  |
| scaled-400 | 387 / 1,415 / 339 | 3 | ijcai24-spiral | 8 | 97.6% | 4.717 | yes | 6.63 | explored all candidates; last improvement at 2.42s |
| scaled-400 | 387 / 1,415 / 339 | 6 | professor-exact | 339 | 0.0% | 2,769.818 | yes | 0.05 |  |
| scaled-400 | 387 / 1,415 / 339 | 6 | professor-double-oracle | 339 | 0.0% | 2,769.818 | yes | 0.02 |  |
| scaled-400 | 387 / 1,415 / 339 | 6 | ijcai24-spiral | 339 | 0.0% | 2,769.818 | yes | 1.89 | explored all candidates; last improvement at 0.07s |
| scaled-1000 | 975 / 3,689 / 902 | 4 | ijcai24-spiral | — | — | — | — | — | not compared: Gurobi refused (Model too large for size-limited license; visit https://gurobi.com/unrestricted for more information) |
<!-- bench:ijcai24:end -->

<!-- bench:solvers:start -->
## Solver benchmarks

Generated by `uv run python bench/run.py` on 2026-12-01 at commit `cb633d3` (Windows-11-10.0.26300-SP0, 8 CPUs, Python 3.12.16, OR-Tools 9.15.6755). Graphs are synthetic, seed 7; budgets are fractions of each graph's min-cut cost. Objective = Σ persona prior x cheapest route cost, with a contained persona scoring its big-M. Raw rows: `bench/results/solvers.json`.

| Case | Nodes / edges | Planning graph | Budget | Solver | Objective | Gap | Optimal | Contained | Fixes | Iter. | Time (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| royal-mint | 300 / 1,175 | 265 / 661 | 5.75 (25%) | exact | 9.062 | 0.00% | yes | 0/3 | 2 | — | 0.05 |
| royal-mint | 300 / 1,175 | 265 / 661 | 5.75 (25%) | double-oracle | 9.062 | 0.00% | yes | 0/3 | 2 | 2 | 0.02 |
| royal-mint | 300 / 1,175 | 265 / 661 | 11.5 (50%) | exact | 9.062 | 0.00% | yes | 0/3 | 2 | — | 0.06 |
| royal-mint | 300 / 1,175 | 265 / 661 | 11.5 (50%) | double-oracle | 9.062 | 0.00% | yes | 0/3 | 2 | 3 | 0.01 |
| royal-mint | 300 / 1,175 | 265 / 661 | 23 (100%) | exact | 2,798.016 | 0.00% | yes | 3/3 | 5 | — | 0.06 |
| royal-mint | 300 / 1,175 | 265 / 661 | 23 (100%) | double-oracle | 2,798.016 | 0.00% | yes | 3/3 | 5 | 4 | 0.02 |
| bank-of-spain | 3,510 / 12,070 | 3,193 / 7,354 | 14.25 (25%) | exact | 3.713 | 0.00% | yes | 0/3 | 1 | — | 1.07 |
| bank-of-spain | 3,510 / 12,070 | 3,193 / 7,354 | 14.25 (25%) | double-oracle | 3.713 | 0.00% | yes | 0/3 | 1 | 4 | 0.14 |
| bank-of-spain | 3,510 / 12,070 | 3,193 / 7,354 | 28.5 (50%) | exact | 5.009 | 0.00% | yes | 0/3 | 6 | — | 1.14 |
| bank-of-spain | 3,510 / 12,070 | 3,193 / 7,354 | 28.5 (50%) | double-oracle | 5.009 | 0.00% | yes | 0/3 | 6 | 8 | 0.20 |
| bank-of-spain | 3,510 / 12,070 | 3,193 / 7,354 | 57 (100%) | exact | 24,171.833 | 0.00% | yes | 3/3 | 13 | — | 0.53 |
| bank-of-spain | 3,510 / 12,070 | 3,193 / 7,354 | 57 (100%) | double-oracle | 24,171.833 | 0.00% | yes | 3/3 | 13 | 11 | 0.23 |
| scaled-1000 | 1,001 / 4,184 | 929 / 2,421 | 20 (25%) | exact | 9.062 | 0.00% | yes | 0/3 | 5 | — | 0.45 |
| scaled-1000 | 1,001 / 4,184 | 929 / 2,421 | 20 (25%) | double-oracle | 9.062 | 0.00% | yes | 0/3 | 5 | 6 | 0.06 |
| scaled-1000 | 1,001 / 4,184 | 929 / 2,421 | 40 (50%) | exact | 9.062 | 0.00% | yes | 0/3 | 5 | — | 1.14 |
| scaled-1000 | 1,001 / 4,184 | 929 / 2,421 | 40 (50%) | double-oracle | 9.062 | 0.00% | yes | 0/3 | 5 | 9 | 0.08 |
| scaled-1000 | 1,001 / 4,184 | 929 / 2,421 | 80 (100%) | exact | 10,278.852 | 0.00% | yes | 3/3 | 16 | — | 0.16 |
| scaled-1000 | 1,001 / 4,184 | 929 / 2,421 | 80 (100%) | double-oracle | 10,278.852 | 0.00% | yes | 3/3 | 16 | 15 | 0.08 |
| scaled-10000 | 9,932 / 50,540 | 9,383 / 24,943 | 177.5 (25%) | exact | 9.062 | 0.00% | yes | 0/3 | 13 | — | 17.43 |
| scaled-10000 | 9,932 / 50,540 | 9,383 / 24,943 | 177.5 (25%) | double-oracle | 9.062 | 0.00% | yes | 0/3 | 13 | 36 | 2.24 |
| scaled-10000 | 9,932 / 50,540 | 9,383 / 24,943 | 355 (50%) | exact | 9.062 | 0.00% | yes | 0/3 | 13 | — | 11.37 |
| scaled-10000 | 9,932 / 50,540 | 9,383 / 24,943 | 355 (50%) | double-oracle | 9.062 | 0.00% | yes | 0/3 | 13 | 67 | 4.21 |
| scaled-10000 | 9,932 / 50,540 | 9,383 / 24,943 | 710 (100%) | exact | 106,344.576 | 0.00% | yes | 3/3 | 125 | — | 2.66 |
| scaled-10000 | 9,932 / 50,540 | 9,383 / 24,943 | 710 (100%) | double-oracle | 106,344.576 | 0.00% | yes | 3/3 | 125 | 124 | 6.09 |
| scaled-100000 | 99,238 / 1,311,320 | 93,827 / 249,868 | 1599.5 (25%) | exact | 9.062 | 1546.06% | no | 0/3 | 273 | — | 68.91 |
| scaled-100000 | 99,238 / 1,311,320 | 93,827 / 249,868 | 1599.5 (25%) | double-oracle | 9.062 | 11764769.36% | no | 0/3 | 13 | 105 | 60.27 |
| scaled-100000 | 99,238 / 1,311,320 | 93,827 / 249,868 | 3199 (50%) | exact | 9.062 | 194895.87% | no | 0/3 | 539 | — | 67.83 |
| scaled-100000 | 99,238 / 1,311,320 | 93,827 / 249,868 | 3199 (50%) | double-oracle | 9.062 | 11764769.36% | no | 0/3 | 13 | 103 | 60.13 |
| scaled-100000 | 99,238 / 1,311,320 | 93,827 / 249,868 | 6398 (100%) | exact | 1,066,132.461 | 0.00% | yes | 3/3 | 1073 | — | 38.78 |
| scaled-100000 | 99,238 / 1,311,320 | 93,827 / 249,868 | 6398 (100%) | double-oracle | 9.062 | 11764769.36% | no | 0/3 | 13 | 98 | 59.09 |

### Robust mode

Latin-hypercube samples of every cost card's range, at half the min-cut budget unless the run named one. Candidates are the nominal plan and the most frequent sample-optimal plans, each scored on every sample. *Stability* = share of samples whose optimal plan includes the fix.

| Case | Budget | Objective | Samples | Candidates | Swapped vs nominal | Mean stability | Min nominal stability | Mean value | Worst value | Time (s) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| royal-mint | 11.5 | average | 2,000 | 2 | no | 99.08% | 98.15% | 8.716 | 5.221 | 54.38 |
| royal-mint | 11.5 | worst | 2,000 | 2 | no | 99.08% | 98.15% | 8.716 | 5.221 | 54.64 |
| bank-of-spain | 28.5 | average | 200 | 18 | yes | 70.83% | 59.50% | 4.914 | 3.091 | 114.81 |
| bank-of-spain | 28.5 | worst | 200 | 18 | no | 71.50% | 59.50% | 4.767 | 3.187 | 122.69 |
<!-- bench:solvers:end -->

### Bank of Spain (Phase 4)

Bank of Spain is the large hybrid scenario: an AD domain synced to an Entra ID tenant,
3,510 nodes and 12,070 edges, seed 11. Its solver and robust rows above come from one run:

```bash
uv run --with psutil python bench/peakmem.py uv run python bench/run.py --append   --skip-royal-mint --sizes "" --scenarios bank-of-spain   --robust-cases bank-of-spain --robust-samples 200
```

- **Solvers.** Exact and the double oracle agree (0% gap) at 25%, 50% and 100% of the min-cut
  budget. Both prove optimality in under 1.2 s.
- **Robust mode at 200 samples, not 2,000.** Robust mode holds one solved problem per sample.
  The 200-sample run peaked at 1.72 GB RSS and free memory fell to 0.06 GB. 2,000 samples would
  not fit on this 15.7 GB machine, so 200 is recorded, per the owner's memory decision
  (DECISIONS 21, 26). Royal Mint keeps 2,000.
- **Robust swap at the standard budget (28.5 h).** The nominal plan removes the legacy
  service account's DCSync rights. That fix appears in 59.5% of sample optima. Under the
  `average` objective, robust mode swaps it for removing AZMGGrantAppRoles from the
  privileged service principal. The mean objective over samples rises from 4.767 to 4.914, but
  the worst sample falls from 3.187 to 3.091. Under the `worst` objective the nominal plan is
  kept. This is the trade-off robust mode exists to show. It is demo step 5 (BUILD_PLAN §10).
