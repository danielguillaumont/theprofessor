# Test plan coverage

How each item of BUILD_PLAN §8 is checked. Everything here runs in CI (`.github/workflows/ci.yml`).

| §8 item | Where |
| --- | --- |
| ≥ 10 golden graphs with known optimal plans | `tests/golden/graphs/*.yaml` (12 graphs; 10 carry hand-worked interdiction answers), `tests/golden/test_golden.py` runs them through Moscow, the exact MIP and the double oracle |
| Removing a min cut leaves no path to T0 | `tests/property/test_moscow_props.py::test_min_cut_value_matches_networkx_and_disconnects` |
| Adding a fix never lowers any persona's cheapest path cost | `tests/property/test_counterplay_props.py::test_fixes_never_lower_cheapest_cost`; for solver plans, `tests/property/test_plan_props.py::test_more_budget_never_hurts` |
| A vetoed edge never appears in any plan | `tests/property/test_veto_props.py::test_vetoed_edges_are_never_removed` (exact and double oracle) |
| Same seed → identical plan | `tests/property/test_exact_props.py::test_same_input_same_plan`, `tests/property/test_exact_vs_oracle.py::test_double_oracle_is_deterministic`, `tests/property/test_plan_props.py::test_robust_same_seed_same_plan`, `tests/property/test_moscow_props.py::test_same_input_same_output`, `tests/unit/test_scenario.py::test_same_seed_is_byte_identical_and_seed_matters` |
| Double oracle never reports a better objective than exact | `tests/property/test_exact_vs_oracle.py` (also: equal to exact whenever it claims optimality) |
| The exact MIP itself | `tests/property/test_exact_props.py`: equals brute-force enumeration on small random graphs, with and without detection fixes |
| Detections | Phase 4 (Denver) |
| Conformance (Pyodide vs server) | Phase 4 (site) |
| Cost cards: schema; rationale + source | `tests/unit/test_cost_cards.py` |
| Coverage ≥ 85% on `solver` and `moscow` | CI `Tests` step, `--cov-fail-under=85` |
| Solver regressions on small graphs | CI `bench/run.py --quick --check` |

Hypothesis runs derandomized (`tests/conftest.py`), so CI failures reproduce locally.
