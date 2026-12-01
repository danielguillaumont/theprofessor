import json
from dataclasses import replace
from pathlib import Path

import pytest
from typer.testing import CliRunner

from professor.arturo import affected_principals, estimate_impact, members_of
from professor.cli import app
from professor.errors import IngestError, ProfessorError, VetoError
from professor.graph import Graph, with_super_sink
from professor.paths import default_cards_dir
from professor.rio.cost_cards import apply_cards, load_card_set
from professor.rio.personas import load_personas
from professor.rio.signins import load_signins_csv
from professor.scenario import generate, generate_documents, load_spec, write_documents
from professor.solver.exact import solve_exact
from professor.solver.veto import Veto, apply_vetoes, plan_with_vetoes, veto
from tests.helpers import build

runner = CliRunner()


def org() -> Graph:
    """u1, u2 in g; u3 in g2, which is nested in g; g has GenericAll on da; c has u1's session."""
    return build(
        [
            ("u1", "MemberOf", "g", 0, 1),
            ("u2", "MemberOf", "g", 0, 1),
            ("u3", "MemberOf", "g2", 0, 1),
            ("g2", "MemberOf", "g", 0, 1),
            ("g", "GenericAll", "da", 1, 2),
            ("c", "HasSession", "u1", 1, 1),
        ],
        tier_zero=["da"],
        users=["u1", "u2", "u3", "off"],
    )


def test_members_and_affected_principals() -> None:
    g = org()
    assert members_of(g, "g") == {"u1", "u2", "u3", "g2"}
    assert affected_principals(g, "GenericAll:g->da") == ("u1", "u2", "u3")
    assert affected_principals(g, "HasSession:c->u1") == ("u1",)
    g.replace_node(replace(g.node("u2"), enabled=False))
    assert affected_principals(g, "GenericAll:g->da") == ("u1", "u3")


def test_estimates_are_labelled_and_overridable() -> None:
    g = org()
    imp = estimate_impact(g, "GenericAll:g->da")
    assert {e.name: (e.value, e.label) for e in imp.estimates} == {
        "affected_principals": (3, "estimate"),
        "tier_zero_touch": (True, "estimate"),
    }
    with_signins = estimate_impact(g, "GenericAll:g->da", {"u1": 4, "u3": 0, "zz": 9})
    assert with_signins.get("active_principals").value == 1  # type: ignore[union-attr]
    assert with_signins.get("sign_ins").value == 4  # type: ignore[union-attr]
    over = estimate_impact(g, "GenericAll:g->da", None, {"affected_principals": 40})
    est = over.get("affected_principals")
    assert est is not None and est.value == 40 and est.label == "override"
    with pytest.raises(ProfessorError):
        estimate_impact(g, "GenericAll:g->da", None, {"nonsense": 1})
    with pytest.raises(ProfessorError):
        estimate_impact(g, "Nope:a->b")


def test_signins_csv(tmp_path: Path) -> None:
    g = org()
    f = tmp_path / "s.csv"
    f.write_text("Principal,sign_ins,extra\nU1,3,x\nu1,2,\nghost,5,\nu3,0,\n", encoding="utf-8")
    s = load_signins_csv(f, g)
    assert s.counts == {"u1": 5, "u3": 0} and s.unmatched == 1
    f.write_text("principal,sign_ins\nu1,lots\n", encoding="utf-8")
    with pytest.raises(IngestError):
        load_signins_csv(f, g)
    f.write_text("principal,count\nu1,1\n", encoding="utf-8")
    with pytest.raises(IngestError):
        load_signins_csv(f, g)
    f.write_text("principal,sign_ins\nu1,-1\n", encoding="utf-8")
    with pytest.raises(IngestError):
        load_signins_csv(f, g)


def test_apply_vetoes_validation() -> None:
    g = org()
    locked = apply_vetoes(g, [Veto("GenericAll:g->da", "needed")])
    assert locked.edge("GenericAll:g->da").locked and not g.edge("GenericAll:g->da").locked
    for bad in (Veto("GenericAll:g->da", " "), Veto("X:a->b", "r"), Veto("TierZero:da->T0", "r")):
        with pytest.raises(VetoError):
            apply_vetoes(g, [bad])


def royal_mint() -> Graph:
    g, _ = apply_cards(
        with_super_sink(generate(load_spec("royal-mint"), 7)), load_card_set(default_cards_dir())
    )
    return g


def test_veto_offers_detection_on_royal_mint() -> None:
    g, cards = royal_mint(), load_card_set(default_cards_dir())
    starts, personas = g.principal_ids(), load_personas()
    before = plan_with_vetoes(g, starts, personas, 11.5, cards, [], solve_exact)
    target = next(f.edge_id for f in before.fixes if f.edge_id.startswith("AllowedToDelegate"))
    result = veto(g, starts, personas, 11.5, cards, [], Veto(target, "payroll job"), solve_exact)
    assert result.previous.key() == before.key()
    assert all(not (f.edge_id == target and f.action == "remove") for f in result.plan.fixes)
    assert result.offer is not None and result.offer.taken
    assert result.plan.objective <= result.previous.objective
    with pytest.raises(VetoError):
        veto(g, starts, personas, 11.5, cards, [Veto(target, "a")], Veto(target, "b"), solve_exact)


def test_cli_plan_veto_arturo_roundtrip(tmp_path: Path) -> None:
    state = tmp_path / "plan.json"
    r = runner.invoke(
        app,
        [
            "plan",
            "--scenario",
            "royal-mint",
            "--budget",
            "11.5",
            "--state",
            str(state),
            "--solver",
            "exact",
        ],
    )
    assert r.exit_code == 0, r.output
    assert "Plan (exact, optimal)" in r.output and state.exists()
    fixes = json.loads(state.read_text())["plan"]["fixes"]
    target = next(f["edge_id"] for f in fixes if f["edge_id"].startswith("AllowedToDelegate"))
    r = runner.invoke(app, ["veto", target, "--reason", "payroll job", "--state", str(state)])
    assert r.exit_code == 0, r.output
    assert "Detection offered instead" in r.output and "[estimate;" in r.output
    saved = json.loads(state.read_text())
    assert saved["vetoes"] == [{"edge_id": target, "reason": "payroll job"}]
    r = runner.invoke(
        app, ["arturo", target, "--set", "affected_principals=12", "--state", str(state)]
    )
    assert r.exit_code == 0, r.output
    assert "12" in r.output and "[override;" in r.output
    assert json.loads(state.read_text())["overrides"][target] == {"affected_principals": 12}
    r = runner.invoke(app, ["arturo", target, "--set", "bogus=1", "--state", str(state)])
    assert r.exit_code == 1
    r = runner.invoke(app, ["veto", target, "--reason", "again", "--state", str(state)])
    assert r.exit_code == 1 and "already vetoed" in r.output


def test_cli_files_mode_detects_changed_inputs(tmp_path: Path) -> None:
    spec = load_spec("royal-mint")
    paths = write_documents(generate_documents(spec, 7), tmp_path / "in", "rm")
    state = tmp_path / "plan.json"
    r = runner.invoke(app, ["plan", *map(str, paths), "--budget", "5", "--state", str(state)])
    assert r.exit_code == 0, r.output
    paths[0].write_text(paths[0].read_text(encoding="utf-8") + " ", encoding="utf-8")
    r = runner.invoke(app, ["arturo", "X:a->b", "--state", str(state)])
    assert r.exit_code == 1 and "changed since the plan was made" in r.output
    r = runner.invoke(app, ["plan", "--budget", "5", "--state", str(state)])
    assert r.exit_code == 1
