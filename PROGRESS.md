# Progress

## Done
- **Phase 1 — The Plan**: all tasks done; gate passed 2026-12-01 (see bench/RESULTS.md).
- **Phase 2 — The Heist**: personas, counterplay, FastAPI, Heist Board UI; gate passed 2026-12-01
  (GIF in README, run log in bench/phase2/).

## Current
- Phase 3 — The Endgame. Done: exact MIP, double oracle, robust mode. Next: veto loop + Arturo,
  Hypothesis properties, benchmarks (1k/10k/100k, IJCAI 2024 comparison), gate.

## For you to decide when you're back
- **Raw SharpHound parity.** Ingesting raw SharpHound files misses edges that BloodHound CE
  derives in post-processing (AD CS ESC paths, ClaimSpecialIdentity, ...): 37 vs 50 principals
  reaching Tier Zero on the CE sample data. Exporting from CE and ingesting that JSON matches
  exactly. Reimplementing CE post-processing is not in BUILD_PLAN; tell me if you want it.

- **Robust-mode demo step.** The demo script (§10 step 5) wants "one fix turns amber and is
  swapped". On Royal Mint no fix is unstable at any budget (DECISIONS 18), so that step can't be
  shown honestly there. I'll check whether Bank of Spain (Phase 4) produces it naturally. If it
  doesn't, the options are to drop the step or to add a scenario with a genuinely uncertain card.

Decisions taken on your behalf are in DECISIONS.md.

## Environment notes
- The three `firedoor-*` containers were stopped (not removed) to free memory, at your request.
  Restart them with `docker start <name>` when you need them.
- The local BloodHound CE stack (`professor-bhce`, compose file in `private/bhce/`) is stopped;
  its volumes are kept so the Phase 1 gate can be rerun.
- Dev-dependency note: Starlette now warns that its TestClient prefers `httpx2`. Swapping the
  dependency was blocked by the session's permission check, so `httpx` stays for now (only a
  deprecation warning). Swap it if you agree.
