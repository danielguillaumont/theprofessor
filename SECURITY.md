# Security policy

The Professor plans remediation from exported files. It never connects to, authenticates to,
scans or runs anything on a directory, tenant or host. [docs/threat-model.md](docs/threat-model.md)
lists the threats we design against, the control for each, and the test that enforces it.

## Supported versions

| Version | Supported |
| --- | --- |
| 1.0.x | yes |
| < 1.0 | no |

## Reporting a vulnerability

Please report privately through GitHub: **Security → Report a vulnerability** on this
repository ([direct link](https://github.com/danielguillaumont/theprofessor/security/advisories/new)).
Do not open a public issue.

Include the version (`professor version`), what you ran, and what happened. If a file is
needed to reproduce, build it from a synthetic scenario (`professor scenario ...`) or strip it
to the minimum. **Never send real BloodHound, SharpHound or tenant exports.**

This is a single-maintainer project, so responses are best effort. You will get an
acknowledgement and a decision on the report, and credit in the advisory if you want it.

## In scope

- Code execution, path traversal or resource exhaustion from a crafted input file (ingest,
  scenario specs, cost cards, Sigma rules).
- The local API answering anything but loopback clients, or reading files outside its data.
- Redacted exports leaking names, ids, paths or veto reasons.
- Any code path that makes a network call from `src/professor/`, or that could touch a target
  system.
- Release artifacts whose Sigstore signatures or SBOMs do not match the source.

## Out of scope

- Attack paths found *in* a graph. Finding them is the tool's job, and the shipped scenarios
  are synthetic.
- Plans revealing sensitive structure about your own environment. Treat plans as you treat
  the BloodHound data they came from, and use `--redact` when sharing.
- Exposing the API beyond loopback on purpose (`serve --host 0.0.0.0` or `--allow-host`).
