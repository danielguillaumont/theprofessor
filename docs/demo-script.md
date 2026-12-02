# Demo script (5 minutes)

BUILD_PLAN §10, with every number filled in from a recorded run (CLAUDE.md hard rule 6).
Royal Mint numbers come from `tests/conformance/expected_royal_mint.json`. Bank of Spain numbers
come from `web/site-public/data/endgame.json`. Both are written by `scripts/site_data.py`
through the real API, with cost cards v1.2.0. The Heist Board shows the same numbers live.

Start the board with `docker compose up`, or `uv run professor serve --ui web/dist`, and open
http://127.0.0.1:8000.

1. **Setup (0:00).** Show the Heist Board on Royal Mint (seed 7). Inputs are files; nothing
   touches a machine. Every principal can reach Tier Zero (exposure 100%). Full containment
   needs 5 removals and 23 admin-hours.
2. **Plan A (0:30).** Tokyo, fast and loud, reaches Tier Zero at route cost 1.74. Click the
   `DCSync` step to open its cost card: effort, noise and reliability ranges, removal cost,
   rationale, sources.
3. **The obvious fix (1:10).** Cut `SVC_LEGACY —DCSync→ ROYALMINT.TEST`. The banner reads "Tokyo
   — Plan Paris activated" and the route cost becomes 3.60. Cutting the visible route is not
   enough.
4. **Endgame (1:40).** Switch the scenario to Bank of Spain (hybrid AD + Entra ID, seed 11) and
   open *Endgame · tickets*. The budget defaults to 28.5 admin-hours, half of full containment.
   The exact solver picks 6 fixes, spends 27 h and proves optimality. Lead with route cost:
   - Tokyo 1.60 → 2.60
   - Berlin 6.50 → 9.00
   - Palermo 3.00 → 3.50

   Say it plainly: today's objective, *Harden*, raises the attackers' cheapest route cost.
   That's why exposure barely moves at this budget (95.6% → 95.4%). A *Contain* objective that
   maximizes principals cut off is on the v1.1 roadmap.
5. **Robust mode (2:30).** Turn on Robust (32 cost samples). The DCSync fix is optimal in only 53%
   of samples; it turns amber and is swapped out for removing `AZMGGrantAppRoles` from the
   PAYMENTS-01 service principal. The mean attacker objective over samples rises from 4.711 to
   4.947; the worst sample rises from 3.066 to 3.221.
6. **Veto (3:15).** Turn Robust off. Veto `GALE.OAK —AZAddMembers→ CLOUD PLATFORM ADMINS` with a
   reason. The plan re-solves with the edge locked: it stays as *keep (vetoed)*, and a
   detection ticket covers it with the tested Sigma rule
   `detections/entra/group_member_added.yml`. Tokyo's cheapest route goes back to 1.90.
7. **Under the hood (3:55).** Show a cost card, then the public site's *Under the hood*
   section: the formula and the benchmark chart (10k nodes at half budget: exact 11.37 s,
   double oracle 4.21 s, both optimal; at 100k neither proves optimality within 60 s).
8. **Close (4:35).** Move the budget to 57 h, full containment: 13 fixes, every principal cut
   off. Closing line:

   > "Exposure cut from 95.6% to 0% with 57 admin-hours… and the tool never touched a single
   > machine."
