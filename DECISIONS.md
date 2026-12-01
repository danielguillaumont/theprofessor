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
