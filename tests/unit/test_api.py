from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from professor.api import create_app
from professor.api.layout import layered_layout
from professor.kinds import T0_ID
from tests.helpers import build


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


@pytest.fixture(scope="module")
def sid(client: TestClient) -> str:
    r = client.post("/api/sessions", json={"scenario": "royal-mint", "seed": 7})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["card_set"]["version"] == "1.1.0" and len(body["card_set"]["hash"]) == 64
    return str(body["id"])


def test_health_scenarios_personas(client: TestClient) -> None:
    assert client.get("/api/health").json()["status"] == "ok"
    names = [s["name"] for s in client.get("/api/scenarios").json()]
    assert "royal-mint" in names
    keys = [p["key"] for p in client.get("/api/personas").json()]
    assert keys == ["tokyo", "berlin", "palermo"]
    assert client.get("/api/nope").status_code == 404


def test_graph_and_paths(client: TestClient, sid: str) -> None:
    g = client.get(f"/api/sessions/{sid}/graph").json()
    ids = {n["id"] for n in g["nodes"]}
    assert T0_ID in ids and len(g["edges"]) > 100
    assert all(e["src"] in ids and e["dst"] in ids for e in g["edges"])
    paths = client.get(f"/api/sessions/{sid}/paths", params={"persona": "tokyo", "k": 3}).json()
    assert len(paths) == 3 and paths[0]["cost"] <= paths[1]["cost"] <= paths[2]["cost"]
    assert client.get(f"/api/sessions/{sid}/paths", params={"persona": "nobody"}).status_code == 400
    assert client.get("/api/sessions/zzz/graph").status_code == 404


def test_fix_reroute_and_undo(client: TestClient, sid: str) -> None:
    plan = client.get(f"/api/sessions/{sid}/plan").json()
    assert plan["fixes"] == [] and plan["exposure"] == plan["exposure_before"]
    tokyo = next(r for r in plan["routes"] if r["persona"] == "tokyo")
    assert tokyo["codename"] == "Plan A"
    first_step = tokyo["path"]["edges"][0]
    r = client.post(f"/api/sessions/{sid}/fixes", json={"edge_id": first_step})
    assert r.status_code == 200, r.text
    out = r.json()
    ev = next(e for e in out["events"] if e["persona"] == "tokyo")
    assert ev["rerouted"] and ev["current"] == "Plan Paris"
    assert out["plan"]["fixes"] == [first_step]
    assert out["plan"]["cheapest"]["tokyo"] >= tokyo["path"]["cost"]
    assert (
        client.post(f"/api/sessions/{sid}/fixes", json={"edge_id": first_step}).status_code == 400
    )
    back = client.delete(f"/api/sessions/{sid}/fixes/last").json()
    assert back["fixes"] == []
    assert client.delete(f"/api/sessions/{sid}/fixes/last").status_code == 400


def test_containment_plan_contains_everyone(client: TestClient) -> None:
    s = client.post("/api/sessions", json={}).json()["id"]
    plan = client.get(f"/api/sessions/{s}/plan").json()
    assert plan["containment"]["feasible"]
    for edge in plan["containment"]["edges"]:
        client.post(f"/api/sessions/{s}/fixes", json={"edge_id": edge}).raise_for_status()
    after = client.get(f"/api/sessions/{s}/plan").json()
    assert after["exposure"] == 0.0
    assert all(r["codename"] == "Contained" for r in after["routes"])


def test_cards(client: TestClient, sid: str) -> None:
    c = client.get(f"/api/sessions/{sid}/cards/DCSync").json()
    assert c["edge_kind"] == "DCSync" and not c["is_default"] and c["sources"]
    assert client.get(f"/api/sessions/{sid}/cards/Weird").json()["is_default"]


def test_static_ui_is_served(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<html>board</html>")
    c = TestClient(create_app(static_dir=tmp_path))
    assert "board" in c.get("/").text


def test_layout_is_layered_and_deterministic() -> None:
    g = build(
        [("u", "MemberOf", "g"), ("g", "GenericAll", "da"), ("x", "MemberOf", "y")],
        tier_zero=["da"],
        users=["u"],
    )
    a, b = layered_layout(g), layered_layout(g.copy())
    assert a == b
    assert a[T0_ID][0] > a["da"][0] > a["g"][0] > a["u"][0]
    assert a["x"][0] < a["u"][0]  # unreachable nodes sit in the far-left column
