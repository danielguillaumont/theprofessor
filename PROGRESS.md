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
  tag `v1.0.0` (annotated, unsigned) is pushed to the private repo but still points at
  0b9e43b, before the launch commit (see step 2 below). 277 tests, ruff, mypy, both web builds and
  the Pyodide conformance check pass locally.

## Ready for review: go-public checklist

Phase 4 is code-complete, and the repo is ready to go public. The Phase 4 gate (site live,
signed release) waits on your steps below. The demo video is yours: `docs/demo-script.md` has
the script, with every number filled in from recorded runs.

Pre-launch checks done on 2026-12-01:
- gitleaks 8.30.1 over the full history (all commits): **no leaks found**.
- No `private/` files anywhere in history.
- Every commit uses your GitHub noreply address, and no commit has AI attribution.

**Tag `v1.0.0` still points at 0b9e43b, before the launch work.** I wasn't permitted to
force-push the tag. Step 2 below has the fix.

Do these in order.

### 1. Review
- [ ] **README.md**:
  - Pitch, badges, GIF, "Try it in your browser", quickstart, how it works (with the
    *Harden* explanation), benchmarks, safety, research credits, roadmap (*Contain*, v1.1).
  - The badges for license and latest release only render once the repo is public and the
    release exists.
- [ ] **The Endgame framing** (site and Heist Board):
  - Mid budgets lead with route cost. For example, at 28.5 h: Tokyo 1.60 → 2.60, Berlin
    6.50 → 9.00, Palermo 3.00 → 3.50.
  - At full budget (57 h) the headline is exposure, 95.6% → 0%.
  - (Earlier I wrote Tokyo 1.60 → 1.90 here. That was the post-veto plan; corrected in
    DECISIONS 31.)
- [ ] **`docs/demo-script.md`**: the 5-minute script. Closing line: "Exposure cut from 95.6% to
      0% with 57 admin-hours… and the tool never touched a single machine."
- [ ] **SECURITY.md, CONTRIBUTING.md, CITATION.cff, `.github/ISSUE_TEMPLATE/`**,
      `docs/releases/v1.0.0.md` (release notes) and CHANGELOG.md.
- [ ] **CITATION.cff authors.** You're listed by your GitHub alias only. Replace it with
      `given-names` / `family-names` if you want your name there.
- [ ] **Validate CITATION.cff.** My run of `uvx cffconvert --validate -i CITATION.cff` was
      blocked by a permission check. I only checked that it parses and has the required keys.
      Run it yourself, or check the "Cite this repository" box once public.
- [ ] **`docs/social-preview.png`** (1280×640).
- [ ] **CI** is green for the latest `main` push (Actions tab).

Run it locally:
```bash
uv sync && (cd web && npm ci)
docker compose up                              # Heist Board at http://127.0.0.1:8000
# or: (cd web && npm run build) && uv run professor serve --ui web/dist
cd web && npm run dev:site                     # public site at http://localhost:5174/site.html
cd web && npm run build:site                   # production build in web/dist-site/
cd web && npm run conformance                  # site engine vs server, under Pyodide
uv run pytest tests/conformance -q             # CPython conformance + recorded-data replay
```
To preview `web/dist-site/`, use a server that sends `.mjs` as JavaScript. Python's
`http.server` on Windows sends `text/plain`, which breaks Pyodide. GitHub Pages is fine.

### 2. Point `v1.0.0` at the launch commit
`v1.0.0` points at 0b9e43b. A release from that commit would still use the CHANGELOG as its
notes, and the old README and Endgame framing. Nothing has consumed the tag yet (private repo,
no release), so moving it is safe:
```bash
git fetch origin && git tag -f -a v1.0.0 -m "The Professor v1.0.0" origin/main
git push --force origin v1.0.0
git ls-remote origin "refs/tags/v1.0.0^{}"    # should match: git rev-parse origin/main
```
If you'd rather never move a pushed tag, leave `v1.0.0` alone. In that case, bump to 1.0.1
(`pyproject.toml`, `src/professor/__init__.py`, `web/package.json`, `CITATION.cff`, `uv lock`), rename
`docs/releases/v1.0.0.md` to `v1.0.1.md`, tag `v1.0.1`, and release that instead.

### 3. Make the repository public
Settings → General → Danger Zone → Change visibility → Public, or:
```bash
gh repo edit danielguillaumont/theprofessor --visibility public --accept-visibility-change-consequences
```

### 4. Description, homepage and topics (prepared, not run)
```bash
gh repo edit danielguillaumont/theprofessor   --description "Attack-path remediation planner for Active Directory and Entra ID. Plans, never executes."   --homepage "https://danielguillaumont.github.io/theprofessor/"   --add-topic bloodhound --add-topic active-directory --add-topic entra-id   --add-topic attack-path --add-topic purple-team --add-topic network-interdiction   --add-topic game-theory --add-topic detection-engineering --add-topic sigma   --add-topic kql --add-topic python --add-topic security-tools
```

### 5. Social preview
Settings → General → Social preview → Edit → Upload an image → `docs/social-preview.png`.
There's no API for this.

### 6. Private vulnerability reporting (SECURITY.md points to it)
Settings → Security → "Private vulnerability reporting" → Enable, or:
```bash
gh api -X PUT repos/danielguillaumont/theprofessor/private-vulnerability-reporting
```

### 7. GitHub Pages
Settings → Pages → Build and deployment → Source: **GitHub Actions**. Then run the workflow:
```bash
gh workflow run pages.yml --ref main
gh run watch "$(gh run list --workflow pages.yml --limit 1 --json databaseId --jq '.[0].databaseId')"
```
Then open https://danielguillaumont.github.io/theprofessor/. "Play it" starts Python in a
few seconds. The Endgame slider and Robust toggle work, and the CI badge renders.

### 8. Signed release
Actions → **Release** → Run workflow → "Use workflow from": **Tags → v1.0.0**, or:
```bash
gh workflow run release.yml --ref v1.0.0
```
- It re-runs the checks, builds the wheel, sdist, web UI and site tarballs, writes the
  CycloneDX SBOMs and `SHA256SUMS`, and signs every asset with Sigstore (a public
  transparency-log entry).
- It then creates release `v1.0.0` with `docs/releases/v1.0.0.md` as its notes.
- Verify one asset (see the release notes for the full commands):
  `python -m sigstore verify github --cert-identity https://github.com/danielguillaumont/theprofessor/.github/workflows/release.yml@refs/tags/v1.0.0 the_professor-1.0.0-py3-none-any.whl`

### 9. Final checks
- [ ] README badges all render: CI, license, latest release `v1.0.0`, Python 3.12.
- [ ] The "Try it in your browser" link works.
- [ ] The release page shows the notes and every asset has a `.sigstore.json`.

### 10. Tell me when it's live
I'll then:
- Tick "Signed release, SBOM".
- Record the Phase 4 gate in bench/RESULTS.md.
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

Decisions taken on your behalf, and the ones you made, are in DECISIONS.md (latest: 26–32).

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
