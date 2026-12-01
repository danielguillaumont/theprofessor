"""Parse SharpHound collection files (the JSON BloodHound CE ingests), format versions 4 to 6.

Each file is ``{"data": [...], "meta": {"type": "users", ...}}``. We turn ACEs, group
membership, local group rights, sessions, delegation, containment and GPO links into edges.
AD CS ``ADCSESC*`` edges are computed by BloodHound CE post-processing and are not derived
here; ingest a CE graph export to get them.

Default Tier Zero follows BloodHound CE's built-in selectors for well-known SIDs, plus any
object already flagged ``isTierZero`` / ``highvalue`` / ``admin_tier_0``.
"""

from collections.abc import Mapping
from typing import Any

from professor.errors import IngestError
from professor.graph import Source
from professor.rio.builder import GraphBuilder

META_TYPE_TO_KIND: dict[str, str] = {
    "users": "User",
    "groups": "Group",
    "computers": "Computer",
    "domains": "Domain",
    "gpos": "GPO",
    "ous": "OU",
    "containers": "Container",
    "certtemplates": "CertTemplate",
    "enterprisecas": "EnterpriseCA",
    "aiacas": "AIACA",
    "rootcas": "RootCA",
    "ntauthstores": "NTAuthStore",
    "issuancepolicies": "IssuancePolicy",
}

# Domain-relative RIDs of Tier Zero groups and users.
_T0_GROUP_RIDS = ("-512", "-516", "-518", "-519", "-526", "-527")
_T0_BUILTIN_GROUPS = (
    "S-1-5-32-544",
    "S-1-5-32-548",
    "S-1-5-32-549",
    "S-1-5-32-550",
    "S-1-5-32-551",
)
_T0_USER_RIDS = ("-500", "-502")
_DC_GROUP_RIDS = ("-516", "-S-1-5-9")  # Domain Controllers, Enterprise DCs

# Local group RID -> edge kind (SharpHound v5+ "LocalGroups").
_LOCAL_GROUP_RIGHTS = {
    "-544": "AdminTo",
    "-555": "CanRDP",
    "-562": "ExecuteDCOM",
    "-580": "CanPSRemote",
}
# Legacy v4 per-right properties -> edge kind.
_LEGACY_LOCAL_RIGHTS = {
    "LocalAdmins": "AdminTo",
    "RemoteDesktopUsers": "CanRDP",
    "DcomUsers": "ExecuteDCOM",
    "PSRemoteUsers": "CanPSRemote",
}


def is_sharphound(doc: object) -> bool:
    """Whether ``doc`` looks like a SharpHound collection file."""
    return (
        isinstance(doc, Mapping)
        and isinstance(doc.get("data"), list)
        and isinstance(doc.get("meta"), Mapping)
        and "type" in doc["meta"]
    )


def _norm(object_id: object) -> str:
    if not isinstance(object_id, str) or not object_id:
        raise IngestError(f"invalid object identifier: {object_id!r}")
    return object_id.upper()


def _results(value: object) -> list[Mapping[str, Any]]:
    """Normalise ``{"Results": [...]}`` / ``[...]`` shapes to a list of mappings."""
    if isinstance(value, Mapping):
        value = value.get("Results", [])
    if not isinstance(value, list):
        return []
    return [v for v in value if isinstance(v, Mapping)]


def _ref(item: Mapping[str, Any]) -> tuple[str, str]:
    return _norm(item.get("ObjectIdentifier")), str(item.get("ObjectType", "Base"))


def default_tier_zero(object_id: str, kind: str, props: Mapping[str, Any]) -> bool:
    """BloodHound CE's default Tier Zero selectors, applied to one object. O(1)."""
    if props.get("isTierZero") or props.get("highvalue"):
        return True
    tags = props.get("system_tags") or ""
    if isinstance(tags, str) and "admin_tier_0" in tags:
        return True
    if kind == "Domain":
        return True
    if kind == "Group":
        return object_id.endswith(_T0_GROUP_RIDS) or object_id.endswith(_T0_BUILTIN_GROUPS)
    if kind == "User":
        return object_id.endswith(_T0_USER_RIDS)
    if kind == "Computer":
        return bool(props.get("isdc"))
    return False


def parse_sharphound(doc: Mapping[str, Any], builder: GraphBuilder) -> None:
    """Add every object and relationship in one SharpHound file to ``builder``.

    Complexity O(total ACEs + members + results) in the file.
    """
    meta_type = str(doc["meta"]["type"]).lower()
    kind = META_TYPE_TO_KIND.get(meta_type)
    if kind is None:
        builder.warnings.append(f"skipped SharpHound file with unknown type {meta_type!r}")
        return
    for obj in doc["data"]:
        if not isinstance(obj, Mapping):
            raise IngestError(f"non-object entry in SharpHound {meta_type} data")
        _parse_object(obj, kind, builder)
    _mark_domain_controllers(builder)


def _parse_object(obj: Mapping[str, Any], kind: str, b: GraphBuilder) -> None:
    oid = _norm(obj.get("ObjectIdentifier"))
    props: Mapping[str, Any] = obj.get("Properties") or {}
    enabled = props.get("enabled")
    b.add_node(
        oid,
        [kind],
        str(props.get("name") or oid),
        tier_zero=default_tier_zero(
            oid, kind, {**props, "isdc": props.get("isdc") or obj.get("IsDC")}
        ),
        enabled=True if enabled is None else bool(enabled),
        source=Source.AD,
    )
    for ace in obj.get("Aces") or []:
        right = ace.get("RightName")
        if right:
            b.add_edge(
                str(right),
                _norm(ace.get("PrincipalSID")),
                oid,
                src_kind=str(ace.get("PrincipalType", "Base")),
                dst_kind=kind,
            )
    for item in _results(obj.get("Members")):
        mid, mkind = _ref(item)
        b.add_edge("MemberOf", mid, oid, src_kind=mkind, dst_kind="Group")
    if pg := obj.get("PrimaryGroupSID"):
        b.add_edge("MemberOf", oid, _norm(pg), src_kind=kind, dst_kind="Group")
    _parse_local_rights(obj, oid, b)
    for prop in ("Sessions", "PrivilegedSessions", "RegistrySessions"):
        for s in _results(obj.get(prop)):
            if s.get("UserSID") and s.get("ComputerSID"):
                b.add_edge(
                    "HasSession",
                    _norm(s["ComputerSID"]),
                    _norm(s["UserSID"]),
                    src_kind="Computer",
                    dst_kind="User",
                )
    for target in obj.get("AllowedToDelegate") or []:
        tid, tkind = _ref(target) if isinstance(target, Mapping) else (_norm(target), "Computer")
        b.add_edge("AllowedToDelegate", oid, tid, src_kind=kind, dst_kind=tkind)
    for item in _results(obj.get("AllowedToAct")):
        pid, pkind = _ref(item)
        b.add_edge("AllowedToAct", pid, oid, src_kind=pkind, dst_kind=kind)
    for item in _results(obj.get("HasSIDHistory")):
        tid, tkind = _ref(item)
        b.add_edge("HasSIDHistory", oid, tid, src_kind=kind, dst_kind=tkind)
    for item in _results(obj.get("DumpSMSAPassword")):
        tid, tkind = _ref(item)
        b.add_edge("DumpSMSAPassword", oid, tid, src_kind=kind, dst_kind=tkind)
    for spn in _results(obj.get("SPNTargets")):
        if spn.get("Service") == "SQLAdmin" and spn.get("ComputerSID"):
            b.add_edge(
                "SQLAdmin", oid, _norm(spn["ComputerSID"]), src_kind=kind, dst_kind="Computer"
            )
    for item in _results(obj.get("ChildObjects")):
        cid, ckind = _ref(item)
        b.add_edge("Contains", oid, cid, src_kind=kind, dst_kind=ckind)
    parent = obj.get("ContainedBy")  # SharpHound v6 (CE) records containment on the child
    if isinstance(parent, Mapping) and parent.get("ObjectIdentifier"):
        pid, pkind = _ref(parent)
        b.add_edge("Contains", pid, oid, src_kind=pkind, dst_kind=kind)
    for link in _results(obj.get("Links")):
        if link.get("GUID"):
            b.add_edge("GPLink", _norm(link["GUID"]), oid, src_kind="GPO", dst_kind=kind)
    _parse_gpo_changes(obj.get("GPOChanges"), b)


def _parse_local_rights(obj: Mapping[str, Any], computer: str, b: GraphBuilder) -> None:
    for group in _results(obj.get("LocalGroups")):
        gid = str(group.get("ObjectIdentifier", "")).upper()
        right = next((r for suffix, r in _LOCAL_GROUP_RIGHTS.items() if gid.endswith(suffix)), None)
        if right is None:
            continue
        for item in _results(group.get("Results")):
            pid, pkind = _ref(item)
            b.add_edge(right, pid, computer, src_kind=pkind, dst_kind="Computer")
    for prop, right in _LEGACY_LOCAL_RIGHTS.items():
        for item in _results(obj.get(prop)):
            pid, pkind = _ref(item)
            b.add_edge(right, pid, computer, src_kind=pkind, dst_kind="Computer")


def _parse_gpo_changes(changes: object, b: GraphBuilder) -> None:
    if not isinstance(changes, Mapping):
        return
    computers = [_ref(c)[0] for c in _results(changes.get("AffectedComputers"))]
    for prop, right in _LEGACY_LOCAL_RIGHTS.items():
        for item in _results(changes.get(prop)):
            pid, pkind = _ref(item)
            for comp in computers:
                b.add_edge(right, pid, comp, src_kind=pkind, dst_kind="Computer")


def _mark_domain_controllers(b: GraphBuilder) -> None:
    """Computers that are members of Domain Controllers (or ENTERPRISE DCs) are Tier Zero."""
    for kind, src, dst in b.edge_keys():
        if kind == "MemberOf" and dst.endswith(_DC_GROUP_RIDS) and "Computer" in b.node_kinds(src):
            b.mark_tier_zero(src)
