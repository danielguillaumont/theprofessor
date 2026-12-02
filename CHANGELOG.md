# Changelog

## Planned for v1.1

- A *Contain* objective that maximizes principals cut off from Tier Zero within the budget,
  next to today's *Harden* objective (maximize the attackers' cheapest route cost).

## v1.0.0

First release. The Professor plans attack-path remediation for Active Directory and Entra ID
from exported files. It never connects to, authenticates to or runs anything on a target.

### Rio: ingest and cost cards
- Reads BloodHound CE JSON, SharpHound collections (JSON and zip) and OpenGraph JSON, and merges
  them into one graph, so on-premises AD and Entra ID form a hybrid graph.
- Prices every edge with a versioned cost card: effort, noise and reliability ranges, a removal
  cost, a rationale and cited sources. Cards are checked against `cost_cards/_schema.json`.

### Moscow: graph reduction
- Prunes to principals that can reach Tier Zero, contracts group chains, finds the k cheapest
  paths (Yen) and the minimum cut.

### The Professor: solvers
- Budgeted shortest-path interdiction against three weighted attacker personas, solved by an
  exact MIP (OR-Tools) or a double oracle.
- Removal and detection fixes in one model.
- Robust mode over Latin-hypercube samples of the cost cards, with per-fix stability and
  `average` or `worst` objectives.
- Counterplay re-planning: when you cut a path, every persona re-plans.

### Lisbon: change management
- Veto loop: a vetoed edge is locked, its Arturo impact estimate is shown, and the plan is
  re-solved.
- Change tickets with owners and reasons, as text, Markdown or CSV, with a redaction mode.

### Denver: detections and exports
- Sigma detection rules, each with positive and negative log samples and a test.
- Rules compile to KQL.
- Exports to Attack Flow 2.0 (STIX 2.1), ATT&CK Navigator and Markdown, with a redaction mode.

### Interfaces
- Typer CLI.
- FastAPI service, loopback only, with Host-header checks.
- The Heist Board UI: live re-planning, the Endgame budget solve, robust mode, tickets and
  vetoes.
- `docker compose up` runs a hardened container with Royal Mint loaded.
- A public site with an in-browser Pyodide demo, checked step by step against the server.

### Scenarios
- Royal Mint (single domain, seed 7).
- Bank of Spain (hybrid AD and Entra ID, seed 11).
- Both are synthetic, seeded and deterministic.

### Evidence
- Benchmarks, the comparison with the published IJCAI 2024 code, and every phase gate are
  recorded in `bench/RESULTS.md`.
- `docs/threat-model.md` covers security.
- `docs/research.md` covers research credits.

Release assets: Python wheel and sdist, the built web UI and public site, CycloneDX 1.5 SBOMs
for the Python and web dependencies, and `SHA256SUMS`. Each asset has a Sigstore signature
bundle (`*.sigstore.json`).
