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
