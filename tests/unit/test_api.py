from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from professor.api import create_app
from professor.api.layout import layered_layout
from professor.kinds import T0_ID
from tests.helpers import build


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app(), base_url="http://127.0.0.1")


@pytest.fixture(scope="module")
def sid(client: TestClient) -> str:
    r = client.post("/api/sessions", json={"scenario": "royal-mint", "seed": 7})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["card_set"]["version"] == "1.2.0" and len(body["card_set"]["hash"]) == 64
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
    c = TestClient(create_app(static_dir=tmp_path), base_url="http://127.0.0.1")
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


def test_host_header_and_scenario_names_are_checked(tmp_path: Path) -> None:
    """Threat model T4: DNS rebinding and file paths over the API are refused."""
    evil = TestClient(create_app(), base_url="http://attacker.example")
    assert evil.get("/api/health").status_code == 400
    ok = TestClient(create_app(allowed_hosts=["planner.lan"]), base_url="http://planner.lan")
    assert ok.get("/api/health").status_code == 200
    local = TestClient(create_app(), base_url="http://localhost:8000")
    assert local.get("/api/health").status_code == 200
    assert (
        "access-control-allow-origin"
        not in local.get("/api/health", headers={"Origin": "http://attacker.example"}).headers
    )
    secret = tmp_path / "secret.yaml"
    secret.write_text("name: x\n")
    for bad in (str(secret), "../scenarios/royal_mint.yaml", "Royal-Mint", "a" * 65):
        assert local.post("/api/sessions", json={"scenario": bad}).status_code == 422


def test_session_store_evicts_oldest() -> None:
    import pytest

    from professor.api.session import SessionNotFoundError, SessionStore

    store = SessionStore(max_sessions=2)
    a, b, c = (store.create("royal-mint") for _ in range(3))
    assert store.get(b.id) is b and store.get(c.id) is c
    with pytest.raises(SessionNotFoundError):
        store.get(a.id)
    with pytest.raises(ValueError, match="at least 1"):
        SessionStore(max_sessions=0)


def test_layout_of_a_large_graph_is_not_a_thin_band() -> None:
    from professor.api.layout import ASPECT, MAX_ROWS, _rows

    users = [f"u{i}" for i in range(3000)]
    g = build([(u, "MemberOf", "g") for u in users] + [("g", "GenericAll", "da")],
              tier_zero=["da"], users=users)  # fmt: skip
    pos = layered_layout(g)
    xs, ys = [p[0] for p in pos.values()], [p[1] for p in pos.values()]
    assert (max(xs) - min(xs)) <= ASPECT * (max(ys) - min(ys) + 1)
    assert _rows([10, 20, 5]) == MAX_ROWS  # small graphs keep the Royal Mint layout
