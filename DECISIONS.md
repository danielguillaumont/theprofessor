# Decisions

Choices made while building The Professor where BUILD_PLAN.md left room, with the reason for
each. Newest at the bottom.

## Phase 1

1. **Cost vectors store `risk = 1 − reliability`, not reliability.** BUILD_PLAN §5.3 scalarizes
   over `(effort, noise, 1 − reliability)`, so all three components add along a path. Storing
   the additive quantity keeps MemberOf-chain contraction exact (a contracted chain's cost is the
   sum of its parts). Cards still state reliability; it is converted on load.

2. **Cost-card schema adds three optional fields**: `removable` (default true), `noise_uplift`
   and `detection_cost` (both required when `detectable: true`). §6.2 needs a noise uplift for
   detection fixes and a budget cost for deploying them; §5.2's example card had no field for
   either. Every other field is as in §5.2.

3. **Default attacker start set = enabled, non-Tier-Zero users, computers, Entra users and
   service principals.** This matches §6.6's "enabled principals" for exposure. Groups are not
   start nodes.

4. **Members of Tier Zero groups are Tier Zero.** BloodHound CE's default Tier Zero selection
   expands to group members; without this, Domain Admins members showed up as zero-cost
   "attackers".

5. **Scenario domains must use a reserved TLD (`.test`, `.example`, `.invalid`).** Enforced in
   the scenario schema so no generated scenario can carry a real domain name (hard rule 4).

6. **Scenarios are generated as SharpHound v6 files**, then ingested through Rio. The demo data
   goes through the real ingest path and can also be loaded into BloodHound CE itself.

7. **Phase 1 gate dataset: the SpecterOps BloodHound CE AD sample data** (decided by the repo
   owner). No public GOAD or BadBlood export was found. The zip lives in `private/` (gitignored)
   and is never committed; the committed record has aggregate counts only.

8. **BloodHound CE reference answers come from a local CE v9.10.1 in Docker**, queried by
   `bench/bhce_compare.py` (decided by the repo owner). The script refuses non-local URLs, reads
   the CE admin secret from an environment variable and never stores it. It is a benchmark tool
   outside `src/` and never touches a directory or target system.

9. **Traversable edge kinds are copied from BloodHound CE v9.10.1 source**
   (`ad.PathfindingRelationshipsMatchFrontend`, `azure.PathfindingRelationships`) instead of a
   hand-written deny-list. The first gate run showed the hand-written list was out of date.
   Unknown kinds (custom OpenGraph) stay traversable.

10. **The gate queries CE with the same `relationship_kinds` filter its UI uses.** Without the
    filter, CE's shortest-path API walks every relationship (including `Enroll`), which is not
    attack-path semantics.

11. **Gate pass criterion: Moscow on CE's own post-processed graph must match CE exactly**
    (same principals reaching Tier Zero, same hop length to the nearest Tier Zero node). The raw
    SharpHound ingest is reported too, but it cannot match: CE post-processing derives edges
    (`ADCSESC*`, `ClaimSpecialIdentity`, `DCFor`, `CoerceToTGT`, ...) from facts in the raw files,
    and BUILD_PLAN does not ask Rio to reimplement CE's post-processing. Full-parity ingest is
    "export from CE, ingest the CE JSON", which Rio supports. The gap is documented, not hidden.

## Phase 2

12. **Persona priors.** §6.2's objective weights personas by π_p, but §5.3 gives no values. The
    shipped personas use near-equal priors (0.34 / 0.33 / 0.33) so no attacker dominates by
    default; they live in `personas.yaml` and can be changed there.

13. **Codenames after Plan Valencia.** §6.5 lists Plan Paris, Plan Chernobyl, Plan Valencia, "…".
    Further fallbacks use neutral city names (Geneva, Porto, Bruges, Seville, Krakow, Turin,
    Ghent), then repeat with a number. Show character names (Oslo, Helsinki, Nairobi, ...) are
    avoided because hard rule 5 limits character names to module names.

14. **The first route is "Plan A"; a persona with no route is "Contained".** Taken from the demo
    script (§10: "Plan A — Tokyo's route", "Plan Paris activated").

## Phase 3

15. **Exact MIP modelling choices (§6.2).**
    - *Detection is its own action.* §6.2 gives one `x_a` per edge but two kinds of fix. Each
      edge gets a removal variable (priced by `removal_cost`) and, if its card is detectable, a
      detection variable (priced by the card's `detection_cost`, uplift `noise_uplift × w_noise`).
      At most one action per edge, and both count against the same budget B.
    - *Detection stays available on vetoed edges*, so §6.4's "offer the detection" falls out of
      the model.
    - *Removal big-M and containment cap.* `BIG` is `M_p = Σ_a (c_a^p + max uplift) + 1`, which
      exceeds any simple path. The persona's potential at T0 is bounded by `M_p`, so a contained
      persona scores exactly `M_p`. Without the cap, cutting one route twice would look better
      than cutting two routes once.
    - *Ties.* A second pass holds the optimum and minimizes spend, so the plan never pays for
      fixes that change nothing.
    - *Backend.* SCIP via OR-Tools `pywraplp`, single-threaded for determinism. CP-SAT is not
      used because the potentials are continuous.
    - *Problem size.* The MIP runs on the Moscow planning graph: nodes that reach T0 and are
      reachable from the start set, with MemberOf chains contracted. Fixes on contracted edges
      resolve to the cheapest original member.

16. **Benchmark graphs are Royal Mint scaled up** (`bench/scale.py`). §7 asks for 1k / 10k / 100k
    nodes but not which graphs. Royal Mint's spec is multiplied by a factor fitted from two
    probes, giving about 1k / 10k / 100k nodes with the same shape. All of it is synthetic
    (`.TEST` domains, seed 7). To make 100k possible, the name generator now falls back to a
    counter suffix after 100 collisions. Royal Mint itself is unchanged (same node and edge hash).

17. **Double-oracle warm start.** §6.2 asks for warm starts between iterations. The master MIP
    persists across iterations (route sets only grow), and each solve gets the incumbent's true
    value as an objective floor. That floor is valid because the restricted master overestimates
    any fixed plan. SCIP solution hints were tried first, but OR-Tools 9.15's SCIP fails the
    re-solve with `INVALIDCALL` (-8) on a 1k-node graph, so hints are not used. `bench/run.py
    --check` now fails if the double oracle does not converge on the small CI graphs.

18. **Robust mode details (§6.3).**
    - *What gets sampled:* "N cost tables" means one draw per card (edge kind), applied to every
      edge of that kind, because the uncertainty is in the card's estimate. Each of effort, noise
      and reliability is Latin hypercube sampled uniformly over the card's [low, high].
    - *How the two objectives choose:* they pick among the nominal plan plus the 19 most frequent
      sample-optimal plans, each scored on every sample. This is not a full sample-average MIP,
      whose size grows with N and would not scale to 2,000 samples on large graphs.
    - *Comparable scores:* all samples share one big-M per persona, computed from every card's
      worst case.
    - *Breaking samples:* "the samples that broke any rejected fix" means, for each nominal fix
      the robust plan drops, the indices of the samples whose optimum left it out. Those samples
      can be regenerated from the seed.
    - *Royal Mint shows no unstable fix:* at every whole budget from 1 to 22 admin-hours, with 100
      samples, every nominal fix has stability ≥ 0.6. Its chokepoints (DCSync, the delegation
      edge) stay optimal across the card ranges. Demo step 5 ("one fix turns amber and is
      swapped") therefore cannot be shown honestly on Royal Mint. It needs a scenario where it
      actually happens; see PROGRESS.md.

19. **Veto loop state and Arturo semantics (§6.4, §6.7).**
    - *State file:* `professor plan` writes `professor-plan.json` (gitignored), which `veto` and
      `arturo` re-read. "Re-solves from last state" means re-solving with every recorded veto.
      The state stores input SHA-256 hashes and the card-set hash. A re-solve refuses to run if
      either changed, because silently planning on different data would make plans
      irreproducible.
    - *"Principals that lose the right":* the edge's source principal plus every enabled
      principal that inherits from it through MemberOf/AZMemberOf, transitively. The exception
      is `HasSession`, where the affected principal is the signed-in user (the edge's target).
      "Tier Zero touch" means the source or target is Tier Zero.
    - *Sign-in CSV:* columns `principal,sign_ins`. Activity fields appear only when a CSV was
      imported; absent is never reported as zero.

20. **IJCAI 2024 comparison: how "vs the published code on the same graphs" is done.**
    - *Different problem:* their code maximizes the number of start nodes cut off from Domain
      Admins with b unit-cost edge removals. We maximize the prior-weighted cheapest attacker
      route under an admin-hour budget. Rather than force one objective on both, both tools run
      on the same reduced graph (Tier Zero merged into one target, parallel edges merged, unit
      removal costs) with the same b, and every plan is scored on both objectives.
      `bench/ijcai24_compare.py` documents the reduction.
    - *No license:* their repository has none, so nothing from it is vendored or committed. The
      script runs it from gitignored `private/ijcai24`, and their graph files are not used.
    - *Gurobi (owner decision, 2026-12-01):* no commercial license. Use the size-limited license
      bundled with pip `gurobipy` (2,000 variables / 2,000 constraints), compare only on graphs
      small enough for it, and record which sizes were and weren't compared. Their code must not
      be changed to use another solver.
    - *`GUROBI_CMD` -> `GUROBI`:* their cut LP calls PuLP's `GUROBI_CMD`, which shells out to the
      `gurobi_cl` binary. pip `gurobipy` doesn't ship that binary (checked:
      `GUROBI_CMD().available()` is False, `GUROBI().available()` is True). The harness reroutes
      the call at runtime to PuLP's `GUROBI`, the same Gurobi engine and license reached through
      `gurobipy`. Their files are not edited and no other solver is used. This is the only way to
      run their code with the license the owner chose.
    - *Extra graph:* the plan's sizes (1k / 10k / 100k) are all above the license limit (scaled-1000
      reduces to 3,689 edges, so their cut model has 3,690 constraints). The harness also runs a
      `scaled-400` graph (1,415 edges), so their code is compared on two graphs, not only Royal
      Mint. scaled-1000 is attempted once, and Gurobi's refusal is recorded.
    - *Seeding:* Spiral's `random` calls are seeded and `PYTHONHASHSEED` is fixed in their child
      process, so set iteration order (and so their LP) is the same on every run (hard rule 3).

21. **Benchmark sizes run one at a time (owner decision, 2026-12-01).** The earlier combined
    1k + 10k run was killed by Claude Code when free memory got critically low. Sizes now run
    separately (1k, then 10k, then 100k), each recorded as it completes. If one runs out of memory,
    RESULTS.md records the largest completed size and the memory limit, and work moves on with no
    repeated retries. `bench/run.py` gained `--append`, which merges rows into
    `bench/results/solvers.json` instead of replacing them, so the separate runs build one table.

22. **Demo step 5 (robust swap) (owner decision, 2026-12-01).** Check Bank of Spain in Phase 4. If
    no fix is unstable there, add a small seeded scenario where robust mode really swaps a fix,
    and say in the README that the scenario was built to illustrate it.

23. **Denver detections: KQL target and toolchain.**
    - *Pins:* `pysigma-backend-kusto` 0.4.5 (the latest) imports names that pySigma 1.x/2.x
      removed, and pySigma 0.11 mis-parses conditions with pyparsing >= 3.2. The project pins
      `pysigma>=0.11,<1` and `pyparsing>=3.1,<3.2`, the newest combination that compiles
      correctly. Checked: `selection and not filter` rules convert, and no network call happens
      (socket-guarded test).
    - *KQL dialect:* Microsoft Sentinel / Log Analytics tables through pySigma's Azure Monitor
      pipeline. The table comes from the rule's log source: Windows Security -> `SecurityEvent`,
      Entra audit -> `AuditLogs`, Azure activity -> `AzureActivity`. The pipeline validates field
      names against the real table schema. Directory-change (5136) and Kerberos-delegation (4769)
      details exist only inside `SecurityEvent.EventData`, so those rules match on `EventData`.
    - *Coverage:* all 42 detectable cost cards link to one of 31 rules. Edge kinds abused the same
      way share a rule (for example, WriteDacl/WriteOwner/Owns/GenericAll all end in a
      security-descriptor change). Linking the cards bumped the card set to 1.1.0. No cost numbers
      changed, so benchmarks and earlier gate results stay valid.
    - *Honest limits, written into the rule descriptions:*
      - The LAPS rule needs the forest-specific legacy LAPS attribute GUID to be precise.
      - The ESC1 rule sees only SANs supplied as request attributes.
      - Several rules should be scoped to the accounts or groups named in the plan.
      - All rules are `status: experimental`.
    - *Sample evaluation:* samples are matched by walking pySigma's own parsed condition tree
      (`professor.denver.sigma.matches`), so the tests read each rule exactly as the KQL compiler
      does.

24. **Exports: what each format contains and how redaction works.**
    - *One view, three renderers.* `professor.denver.view.build_view` builds a single view from
      the saved planning state: each persona's cheapest route before and after the plan, fixes
      with rule, KQL and Arturo estimates, vetoes, and exposure. Markdown, Attack Flow and
      Navigator all render that view, so they cannot disagree.
    - *Attack Flow* models each persona's cheapest route **before** the plan, which is the
      attack the plan defends against. Each action's description says whether the plan removes,
      detects or leaves that step open. Scope is `attack-tree`. The CTID extension-definition
      and identity objects are included verbatim (Apache-2.0). Bundles validate against the
      official Attack Flow 2.0 schema, kept in `tests/fixtures/attack_flow/` with the OASIS
      common schemas stubbed so the test runs offline.
    - *Determinism.* Markdown has no timestamp. STIX ids are UUIDv5 of their content. STIX
      `created` uses `SOURCE_DATE_EPOCH` when set, otherwise the current time, because STIX
      requires real timestamps.
    - *Navigator* uses layer format 4.5 with ATT&CK 16. Techniques come from the detection
      rule linked to each edge kind's card. Edge kinds with no rule (MemberOf, Contains, ...)
      have no technique and do not appear.
    - *Redaction* replaces every node name and id with a stable pseudonym by kind, every edge id
      with `E-NNNN`, and input paths with `input-N`. It drops veto reasons and string-valued
      overrides entirely, because free text can hold names that no mapping would catch. A test
      checks that no node name or id from the graph survives in any format.

25. **Lisbon change tickets: owners and the UI view.**
    - *No ownership data in the inputs.* BloodHound exports do not say which team owns an
      object. Each ticket therefore shows an admin-assigned owner (`professor tickets --assign
      EDGE=OWNER`, saved in the planning state) or, failing that, a suggested team derived from
      the target object's kind. The suggestion is labelled `estimate`, the same convention
      Arturo uses.
    - *Reasons* are generated from the plan: which personas' cheapest routes cross the edge,
      and the plan's effect on every persona's cheapest route. For a vetoed fix the reason is
      the admin's own.
    - *View.* `POST /api/sessions/{sid}/solve` takes a budget, vetoes and owners, and returns the
      plan and its tickets. It is stateless: the same request gives the same answer. The Heist
      Board gained an "Endgame · tickets" mode: a budget slider, exposure and route costs before
      and after, ticket cards, and a veto box that re-solves. This also gives the UI demo steps 4
      and 6 (budget solve; veto with Arturo, after which the kept edge becomes a detection).
      Checked in a real browser with Playwright.

26. **Bank of Spain and the robust-mode demo (step 5).**
    - *Shape.* The AD domain comes from the same generator as Royal Mint, at about 10x the
      size. An Entra ID tenant is attached as one OpenGraph document. It has synced users with
      both sync edges (password writeback on), cloud users, directory roles, app registrations
      with service principals, and VMs with managed identities. On top of that sit planted
      hybrid misconfigurations. The tenant uses its own seeded RNG, so adding it never changes
      the AD half (tested).
    - *New cards.* The tenant uses two edge kinds that had no cost card: `AZRunsAs` (structural,
      not removable) and `AZManagedIdentity`. I added both, with BloodHound documentation and
      ATT&CK sources (checked that the pages exist), and bumped the card set to 1.2.0.
    - *Tier Zero role holders.* The Global Administrators, the role-assignable group that holds
      Privileged Role Administrator, and the managed identity that holds Privileged
      Authentication Administrator are tagged Tier Zero in the tenant document, the way a CE
      export tags them. My first version did not tag them. Its plans then "fixed" Global
      Administrator role assignments and every persona started at route cost 0. Ingest is
      unchanged: it still closes Tier Zero over group membership only.
    - *Your decision 3.* I checked Bank of Spain first. At half the min-cut budget (28.5 h, the
      standard benchmark budget) robust mode swaps one fix: the nominal plan removes the legacy
      service account's DCSync rights, and the robust plan removes AZMGGrantAppRoles from the
      privileged service principal instead. The swap is the same at 16, 32, 64 and 200
      samples. The DCSync fix is chosen by 52–81% of sample optima, depending on the sample
      count. With 200 samples the swap raises the mean objective (4.767 to 4.914) but lowers the
      worst sample (3.187 to 3.091), and the `worst` objective keeps the nominal plan.
      bench/RESULTS.md says this and the UI shows both numbers. So Bank of Spain at 28.5 h is
      the demo, and no illustrative scenario was added.
    - *Samples.* bench/RESULTS.md records 200 samples for Bank of Spain, not 2000. A 200-sample
      run peaks at about 1.7 GB RSS, free memory on this 15.7 GB machine drops close to zero,
      and memory grows with the sample count. This follows your decision 2: record what fits,
      don't retry. The UI uses 32 samples (about 12 s), which gives the same swap; the API
      allows 1–500.
    - *UI.* The header has a scenario picker. The Endgame panel has a Robust toggle: fixes
      stable in under 50% of samples turn amber, swapped-out nominal fixes are listed with
      their stability (always amber), and robust-only picks are tagged.

27. **Threat model and the hardening it found** (docs/threat-model.md).
    - The API now refuses non-loopback `Host` headers (DNS rebinding). `serve --allow-host`
      adds names for LAN use.
    - The API accepted a file path as a scenario name, which made it parse arbitrary local YAML
      and echo validation errors. Scenario names over the API must now match the shipped-name
      pattern.
    - Live sessions are capped at 16, oldest evicted.
    - Ingest raises typed `IngestError` for over-deep JSON, invalid zips, and zip members over
      4 GiB uncompressed (zip bombs).

28. **Container.** A multi-stage Dockerfile: the web build on node 22, then the app on
    python 3.12-slim with uv 0.13.7 and the locked dependencies. It runs as a non-root user.
    compose.yaml publishes port 8000 on the host's loopback only, with a read-only root
    filesystem, no capabilities and no-new-privileges. Tested on 2026-12-01 once Docker was
    running again: `docker compose up` built the image and passed the health check. It served
    the Heist Board with Royal Mint (seed 7, cards 1.2.0) at http://127.0.0.1:8000, answered
    the API, and refused a foreign `Host` header with 400.

29. **Public site** (BUILD_PLAN §9). A second Vite entry (`web/site.html`,
    `web/vite.site.config.ts`) builds a static site into `web/dist-site/`. It reuses the Heist
    Board's graph view and has the §9 sections: hero, Play it, crew, three attackers, the
    Endgame, under the hood, safety, footer.
    - *Play it runs real code.* `web/src/site/heist_engine.py` is a stdlib-only port of the
      server's re-planning: the same Dijkstra tie-breaking, the same Dinic min cut, the same
      exposure and codenames. It runs in Pyodide in a web worker. Pyodide 314.0.8 is
      self-hosted from the npm package, so the page loads nothing from a CDN.
    - *Conformance (§8).* `scripts/site_data.py` records four cut sequences through the real
      API into `tests/conformance/expected_royal_mint.json`. The engine must match every step
      under CPython (`tests/conformance/`) and under Pyodide (`npm run conformance`, run in
      CI).
    - *The Endgame is recorded, not computed in the browser.* The MIP and robust mode need
      OR-Tools, which Pyodide doesn't have. `scripts/site_data.py` solves Bank of Spain
      nominally at every 1.5 h budget step, plus each single veto at 28.5 h, and writes
      `data/endgame.json`.
    - *Robust mode at fewer budgets* (your decision). A robust solve at every 1.5 h step ran
      the machine out of memory, and Claude Code stopped the run. Robust solves (32 samples) are
      now recorded every 4.5 h, at the 28.5 h demo budget and at full containment (57 h): 15
      budgets. While Robust mode is on, the site's slider snaps to those budgets, and a small
      note under the Endgame lists them. Finished solves are cached in the system temp dir,
      and `--max-seconds` stops a run early so a later run resumes. The full run then took
      under 7 minutes. `tests/conformance/test_site_data.py` re-solves a sample
      of those runs and the robust swap, and they must match exactly. That enforces hard rule 6.
    - *Benchmarks* on the site come from `bench/results/solvers.json`, copied unchanged
      (tested). The 100k rows are drawn hollow and labelled not proven optimal.
    - *Deploy.* `.github/workflows/pages.yml` runs only on manual dispatch. The repository is
      private, and turning on Pages or making the repo public is your call, so nothing was
      published.

30. **Demo video.** You will record the 5-minute demo yourself (your decision). The site footer
    has no video link until it exists. BUILD_PLAN keeps "Threat model, README, 5-minute demo
    video" unticked until then. The threat model and README are done.

31. **Endgame framing matches the objective** (your decision). Today's objective, now called
    *Harden*, maximizes the attackers' cheapest route cost. So below full containment it
    raises route costs more than it cuts principals off. On Bank of Spain at 28.5 h, Berlin
    goes 6.50 → 9.00 while exposure only moves 95.6% → 95.4%.
    - The site and the Heist Board now lead with the cheapest route per persona, with
      exposure second. They lead with exposure only when it reaches 0% (57 h: 95.6% → 0%).
    - That full-budget figure is the headline in the README, the release notes and the
      closing line of `docs/demo-script.md`.
    - A *Contain* objective (maximize principals cut off within the budget) is on the v1.1
      roadmap: in the README, the CHANGELOG, and BUILD_PLAN under "Planned for v1.1". It is
      not started.
    - Correction: PROGRESS.md earlier quoted Tokyo 1.60 → 1.90 at 28.5 h. That was the plan
      after vetoing the AZAddMembers fix. The nominal plan gives 1.60 → 2.60.

32. **Launch preparation.**
    - Added SECURITY.md (GitHub private vulnerability reporting, no email), CONTRIBUTING.md,
      CITATION.cff, issue templates (bug, feature, cost card or rule; blank issues off), and
      release notes in `docs/releases/v1.0.0.md`, which the release workflow now uses.
    - CITATION.cff first listed the author by GitHub alias only, because no full name was
      recorded in the repo. At your request it now names Daniel Guillaumont, keeping the alias. Its references are the papers in docs/research.md; the IJCAI 2025 authors,
      pages and DOI were taken from the IJCAI proceedings page.
    - `docs/social-preview.png` (1280×640) was rendered from HTML in the site's style with
      Courier Prime. It uses abstract art only.
    - Tag `v1.0.0` still points at 0b9e43b, which predates the launch docs, the release
      notes and the Endgame reframing. Moving it needs a force-push of a published tag, which
      I was not permitted to do, so it's your call (PROGRESS, step 2).
    - gitleaks 8.30.1 over the full history found no leaks.

33. **Go-public, done on your instruction (2026-12-01).** Steps, in order:
    1. CI was green on `be266a8`.
    2. Tag `v1.0.0` was deleted and recreated at `be266a8`, locally and on the remote. It
       previously pointed at 0b9e43b (tag object e7bbd25).
    3. The repo was made public.
    4. The description, homepage and topics were set.
    5. Private vulnerability reporting was enabled.
    6. Pages was enabled with source GitHub Actions, and the Pages workflow ran.
    7. The Release workflow ran from the tag.
    8. All four badges were checked.
    9. The Phase 4 gate was recorded.

    Two notes:
    - The license badge is green and the CI badge reads "passing". The release (v1.0.0) and
      Python (3.12) badges are value-only badges, which shields.io draws in blue. They have
      no pass/fail state, so I left their colours alone.
    - "5-minute demo video" stays unticked in BUILD_PLAN until your video exists. The Phase 4
      gate doesn't depend on it.
