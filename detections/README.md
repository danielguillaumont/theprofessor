# Detections (Denver)

Sigma rules for the attack-graph edges The Professor can offer to *detect* instead of remove.
Each detectable cost card links to one rule through `detection_rule`. Several edge kinds can
share a rule when they are abused the same way: for example, WriteDacl, WriteOwner, Owns and
GenericAll all end in a security-descriptor change.

- `ad/`, `adcs/`: Windows Security events (Log Analytics table `SecurityEvent`).
- `entra/`: Entra ID audit logs (`AuditLogs`) and Azure activity logs (`AzureActivity`).

Every `<name>.yml` rule has a `<name>.samples.yml` file with synthetic `positive` and `negative`
events. `tests/detections` checks that each rule fires on every positive sample and on no
negative sample, and that it compiles to KQL. Compilation uses pySigma's Kusto backend with the
Azure Monitor pipeline, offline:

```bash
uv run professor detections                      # list rules and the edge kinds they cover
uv run professor detections --kind DCSync --kql  # one rule and its KQL
```

Rules are `status: experimental`. Before relying on one in production, tune its filters to the
environment and enable the audit policy and SACLs named in its description.
