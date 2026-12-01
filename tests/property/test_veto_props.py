"""BUILD_PLAN §8: a vetoed edge never appears in any plan."""

from hypothesis import given, settings
from hypothesis import strategies as st

from professor.graph import Graph
from professor.solver.double_oracle import solve_double_oracle
from professor.solver.exact import solve_exact
from professor.solver.veto import Veto, plan_with_vetoes
from tests.helpers import effort_personas, random_graphs


@settings(max_examples=60, deadline=None)
@given(random_graphs(max_nodes=8), st.integers(0, 12), st.data())
def test_vetoed_edges_are_never_removed(g: Graph, budget: int, data: st.DataObject) -> None:
    candidates = sorted(e.id for e in g.edges() if e.kind != "TierZero")
    if not candidates:
        return
    vetoed = data.draw(st.lists(st.sampled_from(candidates), max_size=3, unique=True))
    vetoes = [Veto(e, "test veto") for e in vetoed]
    for solve in (solve_exact, solve_double_oracle):
        plan = plan_with_vetoes(
            g, g.principal_ids(), effort_personas(), float(budget), None, vetoes, solve
        )
        removed = {f.edge_id for f in plan.fixes if f.action == "remove"}
        assert removed.isdisjoint(vetoed)
        assert plan.spend <= budget + 1e-9
