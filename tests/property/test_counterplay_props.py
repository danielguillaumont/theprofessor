"""BUILD_PLAN §8: adding a fix never lowers any persona's cheapest path cost."""

from hypothesis import given, settings
from hypothesis import strategies as st

from professor.graph import Graph
from professor.rio.personas import load_personas
from professor.solver.counterplay import apply_fix, start_heist
from tests.helpers import random_graphs

PERSONAS = load_personas()


@settings(max_examples=120, deadline=None, derandomize=True)
@given(random_graphs(), st.data())
def test_fixes_never_lower_cheapest_cost(g: Graph, data: st.DataObject) -> None:
    h = start_heist(g, g.principal_ids(), PERSONAS)
    candidates = [e.id for e in g.edges() if e.interdictable]
    order = data.draw(st.permutations(candidates)) if candidates else []
    for edge_id in order[:4]:
        before = {k: (r.path.cost if r.path else float("inf")) for k, r in h.routes.items()}
        h, events = apply_fix(h, edge_id)
        for e in events:
            after = e.current.path.cost if e.current.path else float("inf")
            assert after >= before[e.persona] - 1e-9
            if not e.rerouted:
                assert e.current.path == e.previous.path or e.current.contained
