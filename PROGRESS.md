# Progress

## Done
- **Phase 1 — The Plan**: all tasks done; gate passed 2026-12-01 (see bench/RESULTS.md).
- **Phase 2 — The Heist**: personas, counterplay, FastAPI, Heist Board UI; gate passed 2026-12-01
  (GIF in README, run log in bench/phase2/).
- **Phase 3 — The Endgame**: exact MIP, double oracle, robust mode, veto loop + Arturo,
  Hypothesis properties, benchmarks (1k / 10k / 100k + IJCAI 2024); gate passed 2026-12-01
  (bench/RESULTS.md, "Phase 3 gate").
- **Phase 4**: Denver (31 Sigma rules with samples, KQL), exports, Lisbon change tickets, Bank of
  Spain, threat model, hardened container, public site with Pyodide demo and conformance tests,
  README, CHANGELOG, release workflow, and launch files (SECURITY.md, CONTRIBUTING.md,
  CITATION.cff, issue templates, release notes, social preview, demo script). Version 1.0.0;
  tag `v1.0.0` (annotated, unsigned) points at `be266a8`, and the repo is public. 277 tests, ruff, mypy, both web builds and
  the Pyodide conformance check pass locally.

## Launched (2026-12-01)

All four gates passed, and the Phase 4 gate is recorded in bench/RESULTS.md.

- Repo (public): https://github.com/danielguillaumont/theprofessor
  - Description, homepage and 12 topics are set.
  - Private vulnerability reporting is on.
- Site: https://danielguillaumont.github.io/theprofessor/ (Pages source: GitHub Actions).
- Release: https://github.com/danielguillaumont/theprofessor/releases/tag/v1.0.0
  - Built from tag `v1.0.0` = `be266a8`.
  - Signed with Sigstore (verified), with CycloneDX SBOMs and `SHA256SUMS`.
- README badges all resolve: CI passing, license Apache-2.0, release v1.0.0, Python 3.12.
- `tests/unit/test_readme_numbers.py` keeps every README figure tied to its source in CI.

### Still yours
- [ ] **Upload the social preview**: Settings → General → Social preview → Edit → Upload an
      image → `docs/social-preview.png`. There's no API for this.
- [ ] **Record the 5-minute demo video** from `docs/demo-script.md`. Once it exists, tell me
      and I'll link it in the README and the site footer, and tick the last BUILD_PLAN item.
- [ ] Optional: put your name in `CITATION.cff` instead of the GitHub alias.

## Open questions (from earlier, still yours)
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

Decisions taken on your behalf, and the ones you made, are in DECISIONS.md (latest: 26–33).

## Environment notes
- Docker Desktop is running again (its WSL VM holds about 1.6 GB). Quit it if you need the
  memory; nothing here needs it now.
- The three `firedoor-*` containers were stopped (not removed) to free memory, at your request.
  Restart them with `docker start <name>` when you need them.
- The local BloodHound CE stack (`professor-bhce`, compose file in `private/bhce/`) is stopped;
  its volumes are kept so the Phase 1 gate can be rerun.
- `httpx` stays as the test client dependency (your decision); Starlette's `httpx2` deprecation
  warning is expected.
- IJCAI 2024 code lives only in gitignored `private/ijcai24` (no license).
- `scripts/site_data.py` caches finished Endgame solves in the system temp dir
  (`professor-site-endgame-cache.json`). It's safe to delete.
