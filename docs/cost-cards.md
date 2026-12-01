# Cost cards

A cost card prices one BloodHound edge kind: what it costs an attacker to walk it, and what it
costs a defender to remove or detect it. Cards live in `cost_cards/<group>/<EdgeKind>.yaml` and
are validated against `cost_cards/_schema.json` by the test suite.

## Fields

| Field | Meaning |
| --- | --- |
| `effort` | Attacker effort, 0 (free) to 10 (days of work). `low` / `typical` / `high`. |
| `noise` | Likelihood of leaving default logs, 0 (silent) to 10 (certain alert). |
| `reliability` | Probability the step works when attempted, in (0, 1]. |
| `removal_cost` | Admin hours to remove the edge (budget unit for plans). |
| `removable` | `false` when no configuration change removes the edge (default `true`). |
| `detectable` | Whether a detection rule can raise the attacker's noise on this edge. |
| `noise_uplift` | Extra noise once the detection is deployed (required if detectable). |
| `detection_cost` | Admin hours to deploy and tune the detection (required if detectable). |
| `detection_rule` | Repo path of the Sigma rule for the detection. |
| `rationale` | Why these numbers, in plain words. Required. |
| `sources` | At least one citation with an `https://` URL. Required. |

Point estimates use `typical`. Robust mode samples within `[low, high]`.

## Where the numbers come from

The numbers are judgement calls, not measurements. Each card says why it chose its values and
cites the documentation describing the technique and its logging. They are meant to be argued
with: change a card, bump `card_version`, and bump the set version in `_cardset.yaml`.

Every plan records the card-set `version` and a SHA-256 `hash` of the parsed cards. The hash
ignores formatting and line endings and changes only when values change.

Edge kinds without a card fall back to `_default.yaml`, a deliberately wide mid-scale card, and
every plan lists those kinds so they can be priced properly.

## Checking sources

`uv run python scripts/check_card_sources.py` fetches every cited URL and reports anything that
does not return HTTP 200. It needs network access, so it is not part of the offline tests.
