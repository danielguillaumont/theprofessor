from pathlib import Path

import pytest

from professor.errors import CostCardError, ProfessorError
from professor.graph import CostVector, Edge
from professor.kinds import T0_ID
from professor.moscow import shortest_path
from professor.rio.personas import load_personas
from tests.helpers import build


def test_shipped_personas() -> None:
    ps = load_personas()
    assert ps.keys == ("tokyo", "berlin", "palermo")
    assert abs(sum(p.prior for p in ps.personas) - 1) < 1e-9
    tokyo, berlin, palermo = ps.personas
    assert tokyo.noise < berlin.noise  # Tokyo is loud, Berlin stealthy
    assert palermo.effort < tokyo.effort and palermo.effort < berlin.effort
    for p in ps.personas:
        assert set(p.rationale) == {"effort", "noise", "risk"}
    with pytest.raises(ProfessorError):
        ps.get("nairobi")


def test_scalarization_and_uplift() -> None:
    p = load_personas().get("berlin")
    c = CostVector(effort=2, noise=3, risk=0.5)
    assert p.cost(c) == pytest.approx(0.3 * 2 + 2.0 * 3 + 1.0 * 0.5)
    e = Edge("x", "GenericAll", "a", "b", cost=c)
    assert p.weight()(e) == pytest.approx(p.cost(c))
    assert p.weight({"x": 4.0})(e) == pytest.approx(p.cost(c) + 2.0 * 4.0)


def test_personas_choose_different_routes() -> None:
    g = build(
        [("u", "GenericAll", "da"), ("u", "AdminTo", "m"), ("m", "HasSession", "da")],
        tier_zero=["da"],
        users=["u"],
    )
    loud = g.edge("GenericAll:u->da")
    g.replace_edge(Edge(loud.id, loud.kind, loud.src, loud.dst, cost=CostVector(1, 9, 0)))
    for eid in ("AdminTo:u->m", "HasSession:m->da"):
        e = g.edge(eid)
        g.replace_edge(Edge(e.id, e.kind, e.src, e.dst, cost=CostVector(3, 1, 0)))
    ps = load_personas()
    tokyo = shortest_path(g, ["u"], T0_ID, ps.get("tokyo").weight())
    berlin = shortest_path(g, ["u"], T0_ID, ps.get("berlin").weight())
    assert tokyo is not None and berlin is not None
    assert tokyo.edges[0] == "GenericAll:u->da"
    assert berlin.edges[0] == "AdminTo:u->m"


def test_invalid_personas_file(tmp_path: Path) -> None:
    bad = tmp_path / "p.yaml"
    bad.write_text(
        "version: '1'\npersonas:\n  x:\n    name: X\n    summary: s\n    prior: 0.5\n"
        "    weights: {effort: 1, noise: 1, risk: 1}\n"
        "    rationale: {effort: aaaaaaaaaaaa, noise: bbbbbbbbbbbb, risk: cccccccccccc}\n"
    )
    with pytest.raises(CostCardError, match="sum to 1"):
        load_personas(bad)
    with pytest.raises(CostCardError):
        load_personas(tmp_path / "missing.yaml")
