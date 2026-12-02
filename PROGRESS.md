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
  README, CHANGELOG, release workflow. Version 1.0.0; tag `v1.0.0` (annotated, unsigned) is
  pushed to the private repo together with `main`. 277 tests, ruff, mypy, both web builds and
  the Pyodide conformance check pass locally.

## Ready for review

Phase 4 is code-complete. The gate (site live, signed release) is waiting on the publishing
steps below, which are yours. The demo video is yours too (DECISIONS 30).

### What to look at
- [ ] **README.md**: pitch, quickstart, benchmarks and safety. Every figure comes from
      `bench/RESULTS.md` or `bench/results/solvers.json`.
- [ ] **The site** (`web/src/site/`): all eight §9 sections. Things to try:
  - Play it: cut steps and watch the re-plans.
  - Endgame: move the budget slider, turn on Robust at 28.5 h (amber swapped-out DCSync fix),
    and veto a fix to see the detection ticket with its Sigma rule.
  - The small note under the Endgame lists the robust budgets.
- [ ] **One thing to judge.** At 28.5 h the Bank of Spain plan moves exposure only from 95.6%
      to 95.4%. The plan makes the cheapest routes costlier (Tokyo 1.60 → 1.90, Berlin 6.50
      → 9.00, Palermo 3.00 → 3.50) more than it cuts principals off. At 57 h exposure drops
      to 0%. The site shows the real numbers. Check you're happy with how the Endgame copy
      frames this.
- [ ] **CHANGELOG.md** (the release notes).
- [ ] **`.github/workflows/release.yml`** and **`pages.yml`**: both run only on manual dispatch.
- [ ] **docs/threat-model.md** T9 (supply chain) now describes the release.
- [ ] **DECISIONS.md** 29–30: site design, robust mode at fewer budgets, the demo video.
- [ ] **CI** for `v1.0.0` / `main` (Actions tab).

### Run it locally
```bash
uv sync && (cd web && npm ci)
docker compose up                                  # Heist Board at http://127.0.0.1:8000
# or: (cd web && npm run build) && uv run professor serve --ui web/dist
cd web && npm run dev:site                         # public site at http://localhost:5174/site.html
cd web && npm run build:site                       # production build in web/dist-site/
cd web && npm run conformance                      # site engine vs server, under Pyodide
uv run pytest tests/conformance -q                 # same check under CPython + recorded-data replay
```
To preview the production site, serve `web/dist-site/` over HTTP. Use a server that sends
`.mjs` as JavaScript; Python's `http.server` on Windows sends `text/plain`, which breaks
Pyodide. GitHub Pages is fine.

### Publishing (your steps, in this order)
Before going public: history has no `private/` files, every commit uses your GitHub noreply
address, and no commit has AI attribution (checked 2026-12-01).
1. **Make the repo public.** Settings → General → Danger Zone → Change visibility → Public.
   Or: `gh repo edit danielguillaumont/theprofessor --visibility public --accept-visibility-change-consequences`
2. **Turn on Pages.** Settings → Pages → Build and deployment → Source: **GitHub Actions**.
   Then Actions → **Pages** → Run workflow (branch `main`). The site will be at
   https://danielguillaumont.github.io/theprofessor/ and the CI badge on it will start
   rendering.
3. **Signed release.** Actions → **Release** → Run workflow → "Use workflow from": **Tags →
   v1.0.0**.
   - It re-runs the checks, builds the wheel, sdist, web UI and site tarballs, writes the
     CycloneDX SBOMs and `SHA256SUMS`, and signs every asset with Sigstore (a public
     transparency-log entry).
   - It then creates the GitHub release `v1.0.0`.
   - To verify an asset:
     `python -m sigstore verify github --cert-identity https://github.com/danielguillaumont/theprofessor/.github/workflows/release.yml@refs/tags/v1.0.0 <file>`
4. **Tell me when these are done.** I'll then:
   - Tick "Signed release, SBOM".
   - Record the Phase 4 gate in bench/RESULTS.md.
   - Add the site link to the README.
   - Once the video exists, add its link to the README and the site footer, and tick
     "Threat model, README, 5-minute demo video".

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

Decisions taken on your behalf, and the ones you made, are in DECISIONS.md (latest: 26–30).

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
