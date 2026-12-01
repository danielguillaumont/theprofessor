"""Lisbon change tickets: CLI, API and redaction."""

import csv
import io
import json
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from professor.api import create_app
from professor.lisbon.tickets import suggested_owner, tickets_for, to_csv, to_markdown
from professor.workspace import Workspace

runner = CliRunner()


def vetoed_workspace() -> tuple[Workspace, str]:
    ws = Workspace.create(budget=11.5, scenario="royal-mint", solver="exact")
    plan = ws.solve()
    target = next(f.edge_id for f in plan.fixes if f.edge_id.startswith("AllowedToDelegate"))
    ws.veto(target, "payroll job")
    return ws, target


def test_tickets_cover_fixes_then_vetoes() -> None:
    ws, target = vetoed_workspace()
    ts = tickets_for(ws)
    assert [t.key for t in ts] == [f"LIS-{i:03d}" for i in range(1, len(ts) + 1)]
    planned = [t for t in ts if t.status == "planned"]
    assert len(planned) == len(ws.state.plan.fixes)  # type: ignore[union-attr]
    vetoed = ts[-1]
    assert vetoed.status == "vetoed" and vetoed.action == "keep"
    assert vetoed.reason == "Vetoed: payroll job" and vetoed.edge.key == target
    detect = next(t for t in planned if t.action == "detect")
    assert (
        detect.edge.key == target and detect.rule == "detections/ad/s4u2proxy_delegation_ticket.yml"
    )
    assert all(t.owner == "Tier Zero administrators" and t.owner_label == "estimate" for t in ts)
    assert "cheapest route of" in detect.reason and "->" in detect.reason
    assert tickets_for(ws) == ts


def test_assigned_owner_and_formats() -> None:
    ws, target = vetoed_workspace()
    ws.assign(target, "Identity team")
    ts = tickets_for(ws)
    assert {(t.owner, t.owner_label) for t in ts if t.edge.key == target} == {
        ("Identity team", "assigned")
    }
    rows = list(csv.reader(io.StringIO(to_csv(ts))))
    assert rows[0][:3] == ["key", "status", "action"] and len(rows) == len(ts) + 1
    md = to_markdown(ts)
    assert md.startswith("# Change tickets") and "Owner: Identity team (assigned)" in md


def test_redacted_tickets_hide_names() -> None:
    ws, _ = vetoed_workspace()
    text = to_csv(tickets_for(ws, redact=True)) + to_markdown(tickets_for(ws, redact=True))
    assert "royalmint" not in text.lower() and "payroll" not in text
    assert "[redacted]" in text


def test_suggested_owner_by_target() -> None:
    from professor.denver.view import EdgeView, NodeView

    def owner(kind: str, tz: bool = False) -> str:
        return suggested_owner(
            EdgeView(
                "e", "X", NodeView("a", "a", "User", False), NodeView("b", "b", kind, tz), (), None
            )
        )

    assert owner("Group", tz=True) == "Tier Zero administrators"
    assert owner("CertTemplate") == "PKI administrators"
    assert owner("AZServicePrincipal") == "Entra ID administrators"
    assert owner("AZVM") == "Azure subscription owners"
    assert owner("Computer") == "Server and endpoint owners"
    assert owner("GPO") == "Group Policy administrators"
    assert owner("User") == "Directory administrators"


def test_cli_tickets(tmp_path: Path) -> None:
    from professor.cli import app

    state = tmp_path / "plan.json"
    r = runner.invoke(
        app, ["plan", "--scenario", "royal-mint", "--budget", "11.5", "--state", str(state)]
    )
    assert r.exit_code == 0, r.output
    edge = json.loads(state.read_text())["plan"]["fixes"][0]["edge_id"]
    r = runner.invoke(app, ["tickets", "--assign", f"{edge}=AD team", "--state", str(state)])
    assert r.exit_code == 0, r.output
    assert "LIS-001" in r.output and "owner: AD team (assigned)" in r.output
    assert json.loads(state.read_text())["owners"] == {edge: "AD team"}
    out = tmp_path / "t.csv"
    r = runner.invoke(app, ["tickets", "--format", "csv", "--out", str(out), "--state", str(state)])
    assert r.exit_code == 0 and out.read_text(encoding="utf-8").startswith("key,status")
    assert runner.invoke(app, ["tickets", "--assign", "nope", "--state", str(state)]).exit_code == 1
    assert (
        runner.invoke(app, ["tickets", "--assign", "X:a->b=me", "--state", str(state)]).exit_code
        == 1
    )
    assert runner.invoke(app, ["tickets", "--format", "pdf", "--state", str(state)]).exit_code == 2


def test_api_solve_with_veto() -> None:
    client = TestClient(create_app(), base_url="http://127.0.0.1")
    sid = client.post("/api/sessions", json={"scenario": "royal-mint"}).json()["id"]
    first = client.post(f"/api/sessions/{sid}/solve", json={"budget": 11.5}).json()
    assert first["optimal"] and first["exposure_before"] == 100.0
    target = next(
        f["edge_id"] for f in first["fixes"] if f["edge_id"].startswith("AllowedToDelegate")
    )
    body = {"budget": 11.5, "vetoes": [{"edge_id": target, "reason": "payroll job"}],
            "owners": {target: "Identity team"}}  # fmt: skip
    out = client.post(f"/api/sessions/{sid}/solve", json=body).json()
    assert out["objective"] <= first["objective"]
    assert any(f["edge_id"] == target and f["action"] == "detect" for f in out["fixes"])
    last = out["tickets"][-1]
    assert last["status"] == "vetoed" and last["edge_id"] == target
    assert last["owner"] == "Identity team" and last["owner_label"] == "assigned"
    full = client.post(f"/api/sessions/{sid}/solve", json={"budget": 23}).json()
    assert full["exposure_after"] == 0.0 and all(v is None for v in full["cheapest_after"].values())
    bad = client.post(
        f"/api/sessions/{sid}/solve",
        json={"budget": 5, "vetoes": [{"edge_id": "X", "reason": "r"}]},
    )
    assert bad.status_code == 400
    assert client.post(f"/api/sessions/{sid}/solve", json={"budget": -1}).status_code == 422
