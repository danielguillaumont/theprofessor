# Progress

## Done
- **Phase 1 — The Plan**: all tasks done; gate passed 2026-12-01 (see bench/RESULTS.md).
- **Phase 2 — The Heist**: personas, counterplay, FastAPI, Heist Board UI; gate passed 2026-12-01
  (GIF in README, run log in bench/phase2/).
- **Phase 3 — The Endgame**: exact MIP, double oracle, robust mode, veto loop + Arturo,
  Hypothesis properties, benchmarks (1k / 10k / 100k + IJCAI 2024); gate passed 2026-12-01
  (bench/RESULTS.md, "Phase 3 gate").

- **Phase 4 so far**: Denver (31 Sigma rules with samples, KQL), exports (Markdown, Attack
  Flow, Navigator, redaction), Lisbon change tickets (CLI, API, "Endgame · tickets" UI mode).

## Current
- Phase 4: public site + Pyodide demo + conformance tests (built, not yet committed).
  - Done: site (all §9 sections), in-browser engine, CPython and Pyodide conformance (both
    pass), CI steps, manual-only Pages workflow, README rewrite, CHANGELOG, release workflow
    (SBOMs + Sigstore, manual-only), threat model T9, demo-video recorder `web/scripts/demo.mjs`.
  - **Blocked on memory.** `uv run python scripts/site_data.py` (Bank of Spain Endgame data,
    robust at every 1.5 h step) was stopped by Claude Code at budget 30.0 of 57 because the
    machine was critically low on memory (1.6 GB free of 15.7 GB afterwards). Nothing was
    written; `web/site-public/data/endgame.json` is still missing, so the site's Endgame
    section and `tests/conformance/test_site_data.py` can't pass yet, and nothing has been
    committed. Not restarted, per the memory rule.
  - Still to do after that: run the demo-video recorder, bump to 1.0.0, tag, push.
- `docker compose up` works (tested once Docker was running again; DECISIONS 28).
- Demo step 5 (robust swap) uses Bank of Spain at 28.5 h: a real swap (DECISIONS 26).

## For you to decide when you're back
- **Site data run.** Free memory (close other apps), then tell me to rerun
  `scripts/site_data.py`, which takes about an hour. Or tell me to record robust mode at fewer budgets (for example every
  4.5 h plus 28.5), which would be much lighter.
- **Publishing.** Turning on GitHub Pages (needs the repo public, or a paid plan) and running the
  Release workflow from the v1.0.0 tag (its Sigstore signature goes to a public log that names
  the repo) are both yours to start. Both workflows run only on manual dispatch. No git
  signing key is configured here, so the tag itself will be unsigned.
- **Double oracle at 100k.** With a 60 s limit it does not converge at 100k, and at full budget
  it returns a much weaker plan than exact, which proves optimality in 39 s. At 10k and below
  both agree and the double oracle is often faster. All numbers are in bench/RESULTS.md. Making
  the double oracle scale (for example warm-starting from the min cut) is not a BUILD_PLAN task.
  Say if you want it.
- **IJCAI 2024 comparison covers only small graphs.** The pip Gurobi license limits their code
  to Royal Mint and a 400-node graph. 1k / 10k / 100k are recorded as not compared (DECISIONS
  20). Their `GUROBI_CMD` call is routed to PuLP's `GUROBI` interface, the same engine via
  `gurobipy`, because pip ships no `gurobi_cl` binary.
- **Raw SharpHound parity.** Ingesting raw SharpHound files misses edges that BloodHound CE
  derives in post-processing (AD CS ESC paths, ClaimSpecialIdentity, ...): 37 vs 50 principals
  reaching Tier Zero on the CE sample data. Exporting from CE and ingesting that JSON matches
  exactly. Reimplementing CE post-processing is not in BUILD_PLAN; tell me if you want it.

Decisions taken on your behalf, and the ones you made, are in DECISIONS.md (latest: 23–26).

## Environment notes
- The three `firedoor-*` containers were stopped (not removed) to free memory, at your request.
  Restart them with `docker start <name>` when you need them.
- The local BloodHound CE stack (`professor-bhce`, compose file in `private/bhce/`) is stopped;
  its volumes are kept so the Phase 1 gate can be rerun.
- `httpx` stays as the test client dependency (your decision); Starlette's `httpx2` deprecation
  warning is expected.
- IJCAI 2024 code lives only in gitignored `private/ijcai24` (no license).
