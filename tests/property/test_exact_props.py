"""The exact MIP against brute-force enumeration on small random graphs."""

from itertools import product

from hypothesis import assume, given, settings
from hypothesis import strategies as st

from professor.graph import Graph
from professor.solver.exact import solve_exact
from professor.solver.problem import Action, FixOption, Problem, evaluate, fix_options, prepare
from tests.helpers import effort_personas, random_graphs


def brute_force(problem: Problem) -> float:
    """Best objective over every combination of {none, remove, detect} per fix option."""
    ids = sorted(problem.options)
    choices: list[list[Action | None]] = []
    for e in ids:
        o = problem.options[e]
        row: list[Action | None] = [None]
        if o.can_remove:
            row.append("remove")
        if o.can_detect:
            row.append("detect")
        choices.append(row)
    best = -1.0
    for combo in product(*choices):
        decisions = [(e, a) for e, a in zip(ids, combo, strict=True) if a is not None]
        spend = 0.0
        for e, a in decisions:
            o = problem.options[e]
            spend += (o.removal_cost if a == "remove" else o.detection_cost) or 0.0
        if spend <= problem.budget + 1e-9:
            best = max(best, evaluate(problem, decisions, solver="bf").objective)
    return best


def reachable(problem: Problem) -> bool:
    return any(not o.contained for o in evaluate(problem, [], solver="bf").outcomes)


@settings(max_examples=80, deadline=None)
@given(random_graphs(max_nodes=7), st.integers(0, 12))
def test_exact_matches_brute_force(g: Graph, budget: int) -> None:
    problem = prepare(g, g.principal_ids(), effort_personas(), float(budget))
    assume(reachable(problem))
    assume(len(problem.options) <= 11)
    plan = solve_exact(problem)
    assert plan.optimal
    assert plan.spend <= budget + 1e-9
    assert abs(plan.objective - brute_force(problem)) <= 1e-6 * max(1.0, plan.objective)


@settings(max_examples=60, deadline=None)
@given(random_graphs(max_nodes=6), st.integers(0, 10), st.data())
def test_exact_with_detection_matches_brute_force(
    g: Graph, budget: int, data: st.DataObject
) -> None:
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
    assume(reachable(problem))
    assume(len(problem.options) <= 7)
    plan = solve_exact(problem)
    assert plan.optimal
    assert abs(plan.objective - brute_force(problem)) <= 1e-6 * max(1.0, plan.objective)


@settings(max_examples=30, deadline=None)
@given(random_graphs(max_nodes=8), st.integers(0, 12))
def test_same_input_same_plan(g: Graph, budget: int) -> None:
    a = solve_exact(prepare(g, g.principal_ids(), effort_personas(), float(budget)))
    b = solve_exact(prepare(g.copy(), g.principal_ids(), effort_personas(), float(budget)))
    assert a.key() == b.key()
    assert a.objective == b.objective
