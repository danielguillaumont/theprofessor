"""Rio ingest tests. All identifiers are synthetic (EXAMPLE.TEST domain, made-up SIDs)."""

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from professor.errors import IngestError
from professor.rio import apply_engagement_csv, detect_format, load_documents, load_files

DOM = "S-1-5-21-1000-2000-3000"


def _sh(kind: str, data: list[dict[str, Any]]) -> dict[str, Any]:
    return {"data": data, "meta": {"type": kind, "count": len(data), "version": 6}}


def _sharphound_docs() -> list[dict[str, Any]]:
    users = _sh(
        "users",
        [
            {
                "ObjectIdentifier": f"{DOM}-1101",
                "Properties": {"name": "ALICE@EXAMPLE.TEST", "enabled": True},
                "PrimaryGroupSID": f"{DOM}-513",
                "Aces": [],
                "SPNTargets": [{"ComputerSID": f"{DOM}-2001", "Port": 1433, "Service": "SQLAdmin"}],
            },
            {
                "ObjectIdentifier": f"{DOM}-500",
                "Properties": {"name": "ADMINISTRATOR@EXAMPLE.TEST", "enabled": True},
                "Aces": [],
            },
            {
                "ObjectIdentifier": f"{DOM}-1102",
                "Properties": {"name": "OLD@EXAMPLE.TEST", "enabled": False},
                "Aces": [
                    {
                        "PrincipalSID": f"{DOM}-1101",
                        "PrincipalType": "User",
                        "RightName": "ForceChangePassword",
                        "IsInherited": False,
                    }
                ],
            },
        ],
    )
    groups = _sh(
        "groups",
        [
            {
                "ObjectIdentifier": f"{DOM}-512",
                "Properties": {"name": "DOMAIN ADMINS@EXAMPLE.TEST"},
                "Members": [{"ObjectIdentifier": f"{DOM}-500", "ObjectType": "User"}],
                "Aces": [
                    {
                        "PrincipalSID": f"{DOM}-1201",
                        "PrincipalType": "Group",
                        "RightName": "GenericAll",
                        "IsInherited": False,
                    }
                ],
            },
            {
                "ObjectIdentifier": f"{DOM}-516",
                "Properties": {"name": "DOMAIN CONTROLLERS@EXAMPLE.TEST"},
                "Members": [{"ObjectIdentifier": f"{DOM}-1000", "ObjectType": "Computer"}],
                "Aces": [],
            },
            {
                "ObjectIdentifier": f"{DOM}-1201",
                "Properties": {"name": "HELPDESK@EXAMPLE.TEST"},
                "Members": [{"ObjectIdentifier": f"{DOM}-1101", "ObjectType": "User"}],
                "Aces": [],
            },
        ],
    )
    computers = _sh(
        "computers",
        [
            {
                "ObjectIdentifier": f"{DOM}-2001",
                "Properties": {"name": "WS01.EXAMPLE.TEST", "enabled": True},
                "Aces": [],
                "LocalGroups": [
                    {
                        "ObjectIdentifier": "S-1-5-21-9-9-9-544",
                        "Name": "ADMINISTRATORS@WS01",
                        "Results": [{"ObjectIdentifier": f"{DOM}-1201", "ObjectType": "Group"}],
                        "Collected": True,
                    },
                    {
                        "ObjectIdentifier": "S-1-5-21-9-9-9-555",
                        "Name": "RDP@WS01",
                        "Results": [{"ObjectIdentifier": f"{DOM}-1101", "ObjectType": "User"}],
                        "Collected": True,
                    },
                ],
                "Sessions": {
                    "Results": [{"UserSID": f"{DOM}-500", "ComputerSID": f"{DOM}-2001"}],
                    "Collected": True,
                },
                "AllowedToAct": [{"ObjectIdentifier": f"{DOM}-1101", "ObjectType": "User"}],
            },
            {
                "ObjectIdentifier": f"{DOM}-1000",
                "Properties": {"name": "DC01.EXAMPLE.TEST", "enabled": True},
                "Aces": [],
            },
        ],
    )
    domains = _sh(
        "domains",
        [
            {
                "ObjectIdentifier": DOM,
                "Properties": {"name": "EXAMPLE.TEST"},
                "Aces": [
                    {
                        "PrincipalSID": f"{DOM}-1201",
                        "PrincipalType": "Group",
                        "RightName": "GetChanges",
                        "IsInherited": False,
                    },
                    {
                        "PrincipalSID": f"{DOM}-1201",
                        "PrincipalType": "Group",
                        "RightName": "GetChangesAll",
                        "IsInherited": False,
                    },
                ],
                "ChildObjects": [{"ObjectIdentifier": "OU-GUID-1", "ObjectType": "OU"}],
                "Links": [{"GUID": "gpo-guid-1", "IsEnforced": False}],
            }
        ],
    )
    return [users, groups, computers, domains]


def test_sharphound_edges_and_tier_zero() -> None:
    res = load_documents(_sharphound_docs())
    g = res.graph
    kinds = {(e.kind, e.src, e.dst) for e in g.edges()}
    assert ("MemberOf", f"{DOM}-1101", f"{DOM}-1201") in kinds
    assert ("MemberOf", f"{DOM}-1101", f"{DOM}-513") in kinds  # primary group
    assert ("GenericAll", f"{DOM}-1201", f"{DOM}-512") in kinds
    assert ("ForceChangePassword", f"{DOM}-1101", f"{DOM}-1102") in kinds
    assert ("AdminTo", f"{DOM}-1201", f"{DOM}-2001") in kinds
    assert ("CanRDP", f"{DOM}-1101", f"{DOM}-2001") in kinds
    assert ("HasSession", f"{DOM}-2001", f"{DOM}-500") in kinds
    assert ("AllowedToAct", f"{DOM}-1101", f"{DOM}-2001") in kinds
    assert ("SQLAdmin", f"{DOM}-1101", f"{DOM}-2001") in kinds
    assert ("Contains", DOM, "OU-GUID-1") in kinds
    assert ("GPLink", "GPO-GUID-1", DOM) in kinds
    # GetChanges + GetChangesAll -> DCSync; the raw rights are not traversable.
    assert ("DCSync", f"{DOM}-1201", DOM) in kinds
    assert not any(k == "GetChanges" for k, _, _ in kinds)
    assert res.stats.derived_dcsync == 1
    tz = set(g.tier_zero_ids())
    assert {f"{DOM}-512", f"{DOM}-516", f"{DOM}-500", DOM, f"{DOM}-1000"} <= tz
    assert f"{DOM}-1201" not in tz
    assert not g.node(f"{DOM}-1102").enabled
    assert res.formats == {"sharphound": 4}


def test_sharphound_is_order_independent() -> None:
    docs = _sharphound_docs()
    a = load_documents(docs).graph
    b = load_documents(list(reversed(docs))).graph
    assert sorted(a.edge_ids()) == sorted(b.edge_ids())
    assert sorted(a.tier_zero_ids()) == sorted(b.tier_zero_ids())


def test_include_non_traversable_keeps_raw_rights() -> None:
    g = load_documents(_sharphound_docs(), include_non_traversable=True).graph
    assert any(e.kind == "GetChanges" for e in g.edges())


def test_ce_graph_format_with_entra() -> None:
    doc = {
        "data": {
            "nodes": {
                "1": {
                    "label": "ALICE@EXAMPLE.TEST",
                    "kind": "User",
                    "objectId": "s-1-5-21-1-1101",
                    "isTierZero": False,
                    "properties": {"enabled": True},
                },
                "2": {
                    "label": "ALICE@EXAMPLE.TEST",
                    "kind": "AZUser",
                    "objectId": "00000000-0000-0000-0000-000000000001",
                    "isTierZero": False,
                },
                "3": {
                    "label": "GLOBAL ADMINISTRATOR",
                    "kind": "AZRole",
                    "objectId": "00000000-0000-0000-0000-0000000000ff",
                    "isTierZero": True,
                },
            },
            "edges": [
                {"source": "1", "target": "2", "kind": "SyncedToEntraUser"},
                {"source": "2", "target": "3", "label": "AZHasRole"},
            ],
        }
    }
    assert detect_format(doc) == "ce_graph"
    g = load_documents([doc]).graph
    assert g.has_node("S-1-5-21-1-1101")
    assert g.node("00000000-0000-0000-0000-000000000001").source.value == "entra"
    assert g.tier_zero_ids() == ["00000000-0000-0000-0000-0000000000FF"]
    assert {e.kind for e in g.edges()} == {"SyncedToEntraUser", "AZHasRole"}


def test_opengraph_match_by_name_and_merge_with_ad() -> None:
    og = {
        "metadata": {"source_kind": "ExampleSaaS"},
        "graph": {
            "nodes": [
                {
                    "id": "saas-admin",
                    "kinds": ["SaaSAdmin"],
                    "properties": {"name": "SaaS Admin", "isTierZero": True},
                },
            ],
            "edges": [
                {
                    "kind": "SaaSOwns",
                    "start": {"value": f"{DOM}-1101"},
                    "end": {"value": "SaaS Admin", "match_by": "name"},
                },
            ],
        },
    }
    g = load_documents([*_sharphound_docs(), og]).graph
    assert g.has_edge(f"SaaSOwns:{DOM}-1101->saas-admin")
    assert "saas-admin" in g.tier_zero_ids()
    assert g.node(f"{DOM}-1101").kind == "User"  # not downgraded by the placeholder


def test_bad_inputs_raise() -> None:
    with pytest.raises(IngestError):
        detect_format({"foo": 1})
    with pytest.raises(IngestError):
        load_documents([{"graph": {"nodes": [{"kinds": ["X"]}]}}])
    with pytest.raises(IngestError):
        load_documents(
            [{"nodes": {"1": {"kind": "User"}}, "edges": [{"source": "1", "target": "9"}]}]
        )
    with pytest.raises(IngestError):
        load_files([])


def test_load_files_json_and_zip(tmp_path: Path) -> None:
    docs = _sharphound_docs()
    for i, d in enumerate(docs):
        (tmp_path / f"{i}.json").write_text(json.dumps(d), encoding="utf-8-sig")
    archive = tmp_path / "collection.zip"
    with zipfile.ZipFile(archive, "w") as z:
        for i, d in enumerate(docs):
            z.writestr(f"{i}_x.json", json.dumps(d))
    a = load_files(sorted(tmp_path.glob("*.json"))).graph
    b = load_files([archive]).graph
    assert a.edge_ids() == b.edge_ids()
    with pytest.raises(IngestError):
        load_files([tmp_path / "missing.json"])
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    with pytest.raises(IngestError):
        load_files([bad])


def test_hostile_files_raise_typed_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    deep = tmp_path / "deep.json"
    deep.write_text("[" * 200_000 + "]" * 200_000)
    with pytest.raises(IngestError, match="nested too deeply"):
        load_files([deep])
    fake = tmp_path / "fake.zip"
    fake.write_bytes(b"not a zip at all")
    with pytest.raises(IngestError, match="not a valid zip"):
        load_files([fake])
    big = tmp_path / "big.zip"
    with zipfile.ZipFile(big, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("a.json", "[" + "0," * 5000 + "0]")
    monkeypatch.setattr("professor.rio.ingest.MAX_ZIP_MEMBER_BYTES", 1000)
    with pytest.raises(IngestError, match="over the 1,000-byte limit"):
        load_files([big])


def test_engagement_import() -> None:
    g = load_documents(_sharphound_docs()).graph
    csv_text = (
        "kind,src,dst,status\n"
        f"AdminTo,{DOM}-1201,{DOM}-2001,confirmed\n"
        f"canrdp_is_wrong_kind,{DOM}-1101,{DOM}-2001,confirmed\n"
    )
    with pytest.raises(IngestError):
        apply_engagement_csv(g, csv_text)
    out = apply_engagement_csv(
        g,
        f"edge_id,status,note\nAdminTo:{DOM}-1201->{DOM}-2001,not_reproduced,patched\n",
    )
    assert out.edge(f"AdminTo:{DOM}-1201->{DOM}-2001").confirmed is False
    assert g.edge(f"AdminTo:{DOM}-1201->{DOM}-2001").confirmed is None
    with pytest.raises(IngestError):
        apply_engagement_csv(g, "edge_id,status\nx,maybe\n")
    with pytest.raises(IngestError):
        apply_engagement_csv(g, "foo\n1\n")


def test_members_of_tier_zero_groups_become_tier_zero() -> None:
    groups = _sh(
        "groups",
        [
            {
                "ObjectIdentifier": f"{DOM}-512",
                "Properties": {"name": "DA@EXAMPLE.TEST"},
                "Members": [{"ObjectIdentifier": f"{DOM}-1300", "ObjectType": "Group"}],
                "Aces": [],
            },
            {
                "ObjectIdentifier": f"{DOM}-1300",
                "Properties": {"name": "NESTED@EXAMPLE.TEST"},
                "Members": [{"ObjectIdentifier": f"{DOM}-1301", "ObjectType": "User"}],
                "Aces": [],
            },
        ],
    )
    res = load_documents([groups])
    assert {f"{DOM}-1300", f"{DOM}-1301"} <= set(res.graph.tier_zero_ids())
    assert res.stats.tier_zero_by_membership == 2


def test_sharphound_v6_contained_by_and_is_dc() -> None:
    """SharpHound v6 (CE) records containment on the child and flags DCs with IsDC."""
    ous = _sh(
        "ous",
        [
            {
                "ObjectIdentifier": "OU-1",
                "Properties": {"name": "SERVERS"},
                "ChildObjects": [],
                "ContainedBy": {"ObjectIdentifier": DOM, "ObjectType": "Domain"},
            }
        ],
    )
    computers = _sh(
        "computers",
        [
            {
                "ObjectIdentifier": f"{DOM}-3001",
                "Properties": {"name": "DC9.EXAMPLE.TEST"},
                "IsDC": True,
                "ContainedBy": {"ObjectIdentifier": "OU-1", "ObjectType": "OU"},
            },
            {
                "ObjectIdentifier": f"{DOM}-3002",
                "Properties": {"name": "WS9.EXAMPLE.TEST"},
                "IsDC": False,
                "ContainedBy": None,
            },
        ],
    )
    g = load_documents([ous, computers]).graph
    assert g.has_edge(f"Contains:{DOM}->OU-1")
    assert g.has_edge(f"Contains:OU-1->{DOM}-3001")
    assert f"{DOM}-3001" in g.tier_zero_ids()
    assert f"{DOM}-3002" not in g.tier_zero_ids()
