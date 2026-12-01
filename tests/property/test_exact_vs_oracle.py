"""Double oracle vs the exact MIP (ground truth) on graphs the exact MIP can solve.

BUILD_PLAN §8: double oracle never reports a better objective than exact. Since the double
oracle's loop is exact at convergence, it must also *match* exact whenever it claims optimality.
"""

from hypothesis import assume, given, settings
from hypothesis import strategies as st

from professor.graph import Graph
from professor.solver.double_oracle import solve_double_oracle
from professor.solver.exact import solve_exact
from professor.solver.problem import FixOption, evaluate, fix_options, prepare
from tests.helpers import effort_personas, random_graphs


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-6 * max(1.0, abs(a), abs(b))


@settings(max_examples=80, deadline=None)
@given(random_graphs(max_nodes=9), st.integers(0, 12))
def test_double_oracle_never_beats_exact_and_matches_when_optimal(g: Graph, budget: int) -> None:
    problem = prepare(g, g.principal_ids(), effort_personas(), float(budget))
    exact = solve_exact(problem)
    oracle = solve_double_oracle(problem)
    assert exact.optimal
    assert oracle.spend <= budget + 1e-9
    assert oracle.objective <= exact.objective + 1e-6 * max(1.0, exact.objective)
    if oracle.optimal:
        assert _close(oracle.objective, exact.objective)
        assert oracle.spend <= exact.spend + 1e-9 or _close(oracle.spend, exact.spend)


@settings(max_examples=50, deadline=None)
@given(random_graphs(max_nodes=7), st.integers(0, 10), st.data())
def test_double_oracle_with_detection(g: Graph, budget: int, data: st.DataObject) -> None:
    removal = fix_options(g)
    opts: dict[str, FixOption] = {}
    for e in g.edges():
        if e.kind == "TierZero":
            continue
        det = data.draw(st.one_of(st.none(), st.tuples(st.integers(1, 3), st.integers(1, 4))))
        rem = removal.get(e.id)
        if rem is None and det is None:
            continue
        opts[e.id] = FixOption(
            e.id,
            removal_cost=rem.removal_cost if rem else None,
            remove_target=e.id if rem else None,
            detection_cost=float(det[0]) if det else None,
            noise_uplift=float(det[1]) if det else 0.0,
            detect_target=e.id if det else None,
        )
    problem = prepare(g, g.principal_ids(), effort_personas(noise=1.0), float(budget), opts)
    assume(any(not o.contained for o in evaluate(problem, [], solver="t").outcomes))
    exact = solve_exact(problem)
    oracle = solve_double_oracle(problem)
    assert oracle.objective <= exact.objective + 1e-6 * max(1.0, exact.objective)
    if oracle.optimal:
        assert _close(oracle.objective, exact.objective)


@settings(max_examples=30, deadline=None)
@given(random_graphs(max_nodes=9), st.integers(0, 12))
def test_double_oracle_is_deterministic(g: Graph, budget: int) -> None:
    a = solve_double_oracle(prepare(g, g.principal_ids(), effort_personas(), float(budget)))
    b = solve_double_oracle(prepare(g.copy(), g.principal_ids(), effort_personas(), float(budget)))
    assert a.key() == b.key()
    assert a.objective == b.objective
