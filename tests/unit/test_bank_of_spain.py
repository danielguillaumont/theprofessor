"""Bank of Spain: the large hybrid AD + Entra scenario."""

import json
from pathlib import Path

from professor.moscow import min_cut, prune_to_tier_zero
from professor.rio import load_files
from professor.scenario import generate, generate_documents, load_spec, write_documents
from professor.scenario.entra import AdUser, EntraSpec, generate_tenant


def test_shape_is_large_and_hybrid() -> None:
    spec = load_spec("bank-of-spain")
    assert spec.entra is not None and spec.domain.endswith(".TEST")
    g = generate(spec)
    assert 3000 <= g.num_nodes <= 4000
    kinds = {e.kind for e in g.edges()}
    hybrid = {"SyncedToEntraUser", "SyncedToADUser", "AZResetPassword", "AZAddSecret", "AZRunsAs"}
    assert hybrid | {"AZMGGrantAppRoles", "AZManagedIdentity", "AZHasRole", "DCSync"} <= kinds
    tz = {g.node(n).kind for n in g.tier_zero_ids()}
    assert {"AZTenant", "AZRole", "Domain"} <= tz


def test_routes_cross_the_hybrid_boundary() -> None:
    g = generate(load_spec("bank-of-spain"))
    cut = min_cut(prune_to_tier_zero(g), g.principal_ids())
    assert cut.feasible
    cut_kinds = {g.edge(e).kind for e in cut.edges}
    # Both directions of sync matter: the full cut has AD-side and Entra-side edges.
    assert "SyncedToADUser" in cut_kinds and any(k.startswith("AZ") for k in cut_kinds)
    assert any(not k.startswith(("AZ", "Synced")) for k in cut_kinds)


def test_deterministic_and_round_trips(tmp_path: Path) -> None:
    spec = load_spec("bank-of-spain")
    a = json.dumps(generate_documents(spec), sort_keys=True)
    assert a == json.dumps(generate_documents(spec), sort_keys=True)
    paths = write_documents(generate_documents(spec), tmp_path, "bos")
    assert sorted(p.name for p in paths)[0] == "bos_computers.json"
    assert (tmp_path / "bos_entra.json").exists() and len(paths) == 7
    assert sorted(load_files(paths).graph.edge_ids()) == sorted(generate(spec).edge_ids())


def test_tenant_never_changes_the_ad_half() -> None:
    spec = load_spec("bank-of-spain")
    ad_only = spec.model_copy(update={"entra": None})
    hybrid = generate_documents(spec)
    assert hybrid[:-1] == generate_documents(ad_only)
    assert "graph" in hybrid[-1] and "meta" not in hybrid[-1]


def test_tenant_generator_knobs() -> None:
    users = [AdUser(f"S-1-5-21-1-2-3-{1000 + i}", f"U{i}@X.TEST", True, i < 2) for i in range(20)]
    full = generate_tenant(EntraSpec(synced_fraction=1.0, cloud_users=0), 3, "X.TEST", users)
    edges = full["graph"]["edges"]
    assert sum(e["kind"] == "SyncedToEntraUser" for e in edges) == 20
    assert sum(e["kind"] == "SyncedToADUser" for e in edges) == 20
    no_wb = EntraSpec.model_validate(
        {
            "synced_fraction": 1.0,
            "misconfig": {"password_writeback": False, "privileged_app": False},
        }
    )
    edges = generate_tenant(no_wb, 3, "X.TEST", users)["graph"]["edges"]
    assert not any(e["kind"] in ("SyncedToADUser", "AZMGGrantAppRoles") for e in edges)
    assert generate_tenant(no_wb, 3, "X.TEST", users) == generate_tenant(no_wb, 3, "X.TEST", users)
    assert generate_tenant(no_wb, 3, "X.TEST", users) != generate_tenant(no_wb, 4, "X.TEST", users)
    nodes = full["graph"]["nodes"]
    names = [n["properties"]["name"] for n in nodes if n["kinds"] != ["AZVM"]]
    assert all("X.TEST" in n.upper() for n in names)


def test_robust_mode_swaps_an_unstable_fix_via_api() -> None:
    """Demo step 5: at half the min-cut budget (28.5 h) robust mode swaps the nominal plan's
    DCSync fix for AZMGGrantAppRoles on the privileged service principal (BUILD_PLAN §10)."""
    from fastapi.testclient import TestClient

    from professor.api import create_app

    client = TestClient(create_app(), base_url="http://127.0.0.1")
    sid = client.post("/api/sessions", json={"scenario": "bank-of-spain"}).json()["id"]
    body = {"budget": 28.5, "robust": True, "samples": 16}
    out = client.post(f"/api/sessions/{sid}/solve", json=body).json()
    r = out["robust"]
    assert r["swapped"] and r["samples"] == 16 and r["seed"] == 7
    nominal = {f["edge_id"] for f in r["nominal_fixes"]}
    robust = {f["edge_id"] for f in out["fixes"]}
    (dropped,) = nominal - robust
    (added,) = robust - nominal
    assert dropped.startswith("DCSync:") and r["nominal_stability"][dropped] < 1
    assert added.startswith("AZMGGrantAppRoles:")
    assert r["mean_value"] >= r["nominal_mean_value"]
    assert set(r["stability"]) == robust
    assert client.post(f"/api/sessions/{sid}/solve", json=body).json() == out
    plain = client.post(f"/api/sessions/{sid}/solve", json={"budget": 28.5}).json()
    assert plain["robust"] is None and {f["edge_id"] for f in plain["fixes"]} == nominal


def test_tier_zero_role_holders_are_protected_not_cut() -> None:
    """Holders of Tier Zero roles are Tier Zero, so no plan strips an admin of its role."""
    g = generate(load_spec("bank-of-spain"))
    tz = set(g.tier_zero_ids())
    names = {g.node(n).name for n in tz}
    assert {"GA.ADMIN1@BANKOFSPAIN.TEST", "CLOUD PLATFORM ADMINS@BANKOFSPAIN.TEST"} <= names
    assert "MI-VM-001@BANKOFSPAIN.TEST" in names and "MI-VM-002@BANKOFSPAIN.TEST" not in names
    cut = min_cut(prune_to_tier_zero(g), g.principal_ids())
    assert all(g.edge(e).src not in tz for e in cut.edges)
