# The Professor

Attack-path remediation planner for Active Directory and Entra ID. **Plans, never executes.**
It reads BloodHound / SharpHound exports (files only), prices every attack edge with an
auditable cost card, and plans the cheapest set of fixes that cuts attackers off from Tier Zero.

Work in progress. See [BUILD_PLAN.md](BUILD_PLAN.md) for scope and phases.

## The Heist Board

![Heist Board re-planning live on the Royal Mint scenario](docs/media/heist-board.gif)

A real run on the synthetic Royal Mint scenario (seed 7, cost cards v1.0.0). Each cut removes
one edge; the three attacker personas re-plan immediately and the board animates their new
route. In this run the defender cuts the first step of the active route each time:

- Before any fix, every principal reaches Tier Zero (exposure 100%), and Moscow's min cut says
  full containment needs 5 edge removals costing 23 admin-hours.
- Cut 1 (`DCSync` from a legacy service account): Tokyo falls back to Plan Paris.
- Cuts 2–4 (`AllowedToDelegate`, then two `HasSession` edges): all three personas re-route each time.
- Cut 5: Tokyo, Berlin and Palermo are all contained, and exposure drops to 0%.

These five cuts are exactly the min-cut plan. Every figure above comes from the run log in
[`bench/phase2/heist-run.json`](bench/phase2/heist-run.json), which `web/scripts/record.mjs`
wrote while recording the GIF.

```bash
uv sync
(cd web && npm ci && npm run build)
uv run professor serve --ui web/dist     # http://127.0.0.1:8000
```

## Research credits

The model is budgeted shortest-path interdiction (Israeli & Wood, 2002) and builds on the
University of Adelaide AD-hardening work. See [docs/research.md](docs/research.md).

## License

Apache-2.0.
