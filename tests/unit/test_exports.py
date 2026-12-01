"""Denver exports: Markdown, Attack Flow 2.0 (STIX 2.1) and ATT&CK Navigator, with redaction."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from typer.testing import CliRunner

from professor.cli import app
from professor.denver.exports import AF_EXT, to_attack_flow, to_markdown, to_navigator
from professor.denver.sigma import load_rules
from professor.denver.view import PlanView, build_view
from professor.errors import ExportError
from professor.paths import default_detections_dir
from professor.workspace import Workspace

CREATED = "2026-12-01T00:00:00.000Z"
SCHEMA = Path(__file__).parents[1] / "fixtures" / "attack_flow" / "attack-flow-schema-2.0.0.json"
STIX = "raw.githubusercontent.com/oasis-open/cti-stix2-json-schemas"
ID_PATTERN = (
    r"^[a-z][a-z0-9-]+[a-z0-9]--[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)
TS_PATTERN = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$"


@pytest.fixture(scope="module")
def workspace() -> Workspace:
    ws = Workspace.create(budget=11.5, scenario="royal-mint", solver="exact")
    plan = ws.solve()
    target = next(f.edge_id for f in plan.fixes if f.edge_id.startswith("AllowedToDelegate"))
    ws.veto(target, "payroll job runs through svc_sql")
    return ws


@pytest.fixture(scope="module")
def view(workspace: Workspace) -> PlanView:
    return build_view(workspace)


def af_validator() -> Draft202012Validator:
    """Attack Flow's schema with the OASIS STIX common schemas stubbed (no network)."""
    common = [
        "type", "spec_version", "id", "created", "modified", "created_by_ref", "extensions",
        "external_references", "revoked", "labels", "confidence", "lang",
        "object_marking_refs", "granular_markings",
    ]  # fmt: skip
    stubs = {
        "core.json": {
            "type": "object",
            "properties": {p: {} for p in common},
            "required": ["type", "spec_version", "id", "created", "modified"],
        },
        "identifier.json": {"type": "string", "pattern": ID_PATTERN},
        "timestamp.json": {"type": "string", "pattern": TS_PATTERN},
    }
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))

    def retrieve(uri: str) -> Resource[Any]:
        assert STIX in uri, uri
        return Resource.from_contents(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                **stubs[uri.rsplit("/", 1)[1]],
            }
        )

    return Draft202012Validator(schema, registry=Registry(retrieve=retrieve))  # type: ignore[call-arg]


def test_view_contents(view: PlanView) -> None:
    assert view.exposure_before == 100.0 and view.principals == 244
    assert {f.action for f in view.fixes} == {"remove", "detect"}
    detect = next(f for f in view.fixes if f.action == "detect")
    assert detect.kql is not None and detect.kql.startswith("SecurityEvent")
    assert [v.reason for v in view.vetoes] == ["payroll job runs through svc_sql"]
    for r in view.routes:
        assert r.before_cost is not None and r.after_cost is not None
        assert r.after_cost >= r.before_cost
    tokyo = next(r for r in view.routes if r.persona_name == "Tokyo")
    assert [s.status for s in tokyo.before] == ["removed"]


def test_markdown(view: PlanView) -> None:
    md = to_markdown(view)
    for heading in ("# Remediation plan", "## Attacker routes", "## Fixes", "## Vetoed fixes"):
        assert heading in md
    assert "```kql" in md and "never connects to or changes a system" in md
    assert "100.0% before" in md and "payroll job runs through svc_sql" in md
    assert md == to_markdown(view)


def test_attack_flow_validates(view: PlanView) -> None:
    bundle = to_attack_flow(view, CREATED)
    assert bundle["type"] == "bundle" and re.match(ID_PATTERN, bundle["id"])
    objs = bundle["objects"]
    ids = [o["id"] for o in objs]
    assert len(ids) == len(set(ids))
    flows = [o for o in objs if o["type"] == "attack-flow"]
    assert len(flows) == 1 and flows[0]["start_refs"]
    validator = af_validator()
    for o in objs:
        if o["type"].startswith("attack-"):
            errors = sorted(validator.iter_errors(o), key=str)
            assert not errors, (o["id"], [e.message for e in errors[:3]])
            assert o["extensions"][AF_EXT] == {"extension_type": "new-sdo"}
        for key in ("start_refs", "effect_refs", "asset_refs"):
            for ref in o.get(key, []):
                assert ref in ids, (o["id"], key, ref)
    actions = [o for o in objs if o["type"] == "attack-action"]
    assert any(a.get("technique_id") == "T1003.006" for a in actions)
    assert to_attack_flow(view, CREATED) == bundle


def test_validator_rejects_broken_flow(view: PlanView) -> None:
    flow = next(o for o in to_attack_flow(view, CREATED)["objects"] if o["type"] == "attack-flow")
    broken = {k: v for k, v in flow.items() if k != "start_refs"}
    assert list(af_validator().iter_errors(broken))
    assert list(af_validator().iter_errors({**flow, "scope": "nonsense"}))


def test_navigator(view: PlanView) -> None:
    layer = to_navigator(view)
    assert layer["domain"] == "enterprise-attack" and layer["versions"]["layer"] == "4.5"
    known = {t for r in load_rules(default_detections_dir()) for t in r.techniques}
    by_id = {t["techniqueID"]: t for t in layer["techniques"]}
    assert set(by_id) <= known
    assert by_id["T1003.006"]["color"] == "#2e7d32"  # DCSync removed
    assert by_id["T1550.003"]["color"] == "#f9a825"  # delegation detected after the veto
    assert all(t["score"] >= 1 and t["comment"] for t in layer["techniques"])


def test_redaction_hides_names_ids_and_reasons(workspace: Workspace) -> None:
    view = build_view(workspace, redact=True)
    texts = [
        to_markdown(view),
        json.dumps(to_attack_flow(view, CREATED)),
        json.dumps(to_navigator(view)),
    ]
    secrets = {n.name for n in workspace.graph.nodes() if n.id != "T0"}
    secrets |= {n.id for n in workspace.graph.nodes() if n.id != "T0"}
    for text in texts:
        assert "royalmint" not in text.lower()
        assert "payroll" not in text and "svc_sql" not in text.lower()
        leaked = [s for s in secrets if s in text]
        assert not leaked, leaked[:5]
    assert "User-" in texts[0] and "[redacted]" in texts[0] and "Redacted report" in texts[0]
    assert build_view(workspace, redact=True) == view


def test_export_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    state = tmp_path / "plan.json"
    runner = CliRunner()
    r = runner.invoke(
        app, ["plan", "--scenario", "royal-mint", "--budget", "23", "--state", str(state)]
    )
    assert r.exit_code == 0, r.output
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1764547200")
    for fmt, name in (("markdown", "r.md"), ("attack-flow", "f.json"), ("navigator", "l.json")):
        out = tmp_path / name
        r = runner.invoke(
            app, ["export", fmt, "--state", str(state), "--out", str(out), "--redact"]
        )
        assert r.exit_code == 0, r.output
        assert out.read_text(encoding="utf-8")
    flow = json.loads((tmp_path / "f.json").read_text(encoding="utf-8"))
    assert all(o["created"] == "2025-12-01T00:00:00.000Z" for o in flow["objects"][2:])
    assert "0.0% after" in (tmp_path / "r.md").read_text(encoding="utf-8")
    assert runner.invoke(app, ["export", "pdf", "--state", str(state)]).exit_code == 2


def test_export_needs_a_plan(tmp_path: Path) -> None:
    ws = Workspace.create(budget=1, scenario="royal-mint")
    with pytest.raises(ExportError):
        build_view(ws)
