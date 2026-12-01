"""Generate a synthetic Active Directory domain as SharpHound v6 collection files.

The output is the same JSON BloodHound CE ingests, so a scenario can be loaded by Rio, by
BloodHound CE itself, or by both for comparison. Everything is derived from one
``random.Random(seed)``; the same spec and seed always produce byte-identical files.

Names are built from fixed synthetic word lists and the domain must use a reserved TLD.
"""

import random
import uuid
from dataclasses import dataclass, field
from typing import Any

from professor.scenario.entra import AdUser, generate_tenant
from professor.scenario.spec import ScenarioSpec

FIRST = [
    "ada",
    "bram",
    "cora",
    "dov",
    "elin",
    "fen",
    "gale",
    "hal",
    "isa",
    "jory",
    "kit",
    "lune",
    "milo",
    "nell",
    "oren",
    "pia",
    "quin",
    "rhea",
    "sol",
    "tam",
    "uma",
    "vale",
    "wren",
    "yara",
]
LAST = [
    "alder",
    "birch",
    "cedar",
    "dune",
    "elm",
    "fern",
    "glen",
    "heath",
    "iris",
    "juniper",
    "kestrel",
    "larch",
    "moss",
    "north",
    "oak",
    "pine",
    "quarry",
    "reed",
    "sorrel",
    "thorn",
]
SERVER_ROLES = ["FILE", "SQL", "WEB", "APP", "PRINT", "BACKUP", "TS", "MGMT", "SCCM", "HR"]
SERVICE_NAMES = [
    "sql",
    "backup",
    "web",
    "sccm",
    "legacy",
    "print",
    "app",
    "monitor",
    "scan",
    "erp",
    "vpn",
    "mail",
]

# Well-known RIDs (domain-relative) and builtin SIDs.
RID_ADMINISTRATOR, RID_KRBTGT = 500, 502
RID_DA, RID_DU, RID_DC_COMPUTERS, RID_DCS, RID_SA, RID_EA = 512, 513, 515, 516, 518, 519
BUILTIN_ADMINS = "S-1-5-32-544"


@dataclass
class _Obj:
    kind: str
    oid: str
    props: dict[str, Any]
    aces: list[dict[str, Any]] = field(default_factory=list)
    members: list[dict[str, str]] = field(default_factory=list)
    children: list[dict[str, str]] = field(default_factory=list)
    links: list[dict[str, Any]] = field(default_factory=list)
    local: dict[str, list[dict[str, str]]] = field(default_factory=dict)
    sessions: list[dict[str, str]] = field(default_factory=list)
    allowed_to_act: list[dict[str, str]] = field(default_factory=list)
    delegate: list[dict[str, str]] = field(default_factory=list)
    spn_targets: list[dict[str, Any]] = field(default_factory=list)
    primary_group: str | None = None


class _Domain:
    """Accumulates synthetic objects for one domain."""

    def __init__(self, spec: ScenarioSpec, rng: random.Random) -> None:
        self.spec, self.rng = spec, rng
        self.name = spec.domain
        self.sid = (
            f"S-1-5-21-{rng.randint(10**8, 10**9)}-{rng.randint(10**8, 10**9)}-"
            f"{rng.randint(10**8, 10**9)}"
        )
        self.objs: dict[str, _Obj] = {}
        self._rid = 1100
        self._names: set[str] = set()

    def guid(self) -> str:
        return str(uuid.UUID(int=self.rng.getrandbits(128), version=4)).upper()

    def next_sid(self) -> str:
        self._rid += 1
        return f"{self.sid}-{self._rid}"

    def add(self, kind: str, name: str, oid: str | None = None, **props: Any) -> _Obj:
        oid = oid or (self.guid() if kind in ("OU", "GPO", "Container") else self.next_sid())
        full = name if kind == "Domain" else f"{name.upper()}@{self.name}"
        if kind == "Computer":
            full = f"{name.upper()}.{self.name}"
        obj = _Obj(
            kind,
            oid,
            {"name": full, "domain": self.name, "domainsid": self.sid, "enabled": True, **props},
        )
        self.objs[oid] = obj
        return obj

    def person_name(self) -> str:
        n = ""
        for _ in range(100):
            n = f"{self.rng.choice(FIRST)}.{self.rng.choice(LAST)}"
            if n not in self._names:
                self._names.add(n)
                return n
            n = f"{n}{self.rng.randint(2, 99)}"
            if n not in self._names:
                self._names.add(n)
                return n
        # Very large scenarios exhaust first.last[2-99]; fall back to a unique counter suffix.
        n = f"{n}.{len(self._names)}"
        self._names.add(n)
        return n


def _ref(obj: _Obj) -> dict[str, str]:
    return {"ObjectIdentifier": obj.oid, "ObjectType": obj.kind}


def _ace(principal: _Obj, right: str) -> dict[str, Any]:
    return {
        "PrincipalSID": principal.oid,
        "PrincipalType": principal.kind,
        "RightName": right,
        "IsInherited": False,
    }


def _member(group: _Obj, *members: _Obj) -> None:
    for m in members:
        ref = _ref(m)
        if ref not in group.members:
            group.members.append(ref)


def _local(computer: _Obj, right: str, *principals: _Obj) -> None:
    lst = computer.local.setdefault(right, [])
    for p in principals:
        if _ref(p) not in lst:
            lst.append(_ref(p))


def generate_documents(spec: ScenarioSpec, seed: int | None = None) -> list[dict[str, Any]]:
    """Build the scenario and return SharpHound v6 documents (one per object type).

    With ``spec.entra`` set, an OpenGraph document for the synced Entra ID tenant follows the
    SharpHound documents. ``seed`` overrides ``spec.seed``. Complexity O(objects + planted
    relationships).
    """
    seed = spec.seed if seed is None else seed
    rng = random.Random(seed)
    d = _Domain(spec, rng)

    domain = d.add("Domain", d.name, oid=d.sid, functionallevel="2016")
    ous = {
        n: d.add("OU", n)
        for n in (
            "Tier 0",
            "Servers",
            "Workstations",
            "Staff",
            "Service Accounts",
            "Admins",
            "Groups",
        )
    }
    domain.children += [_ref(o) for o in ous.values()]

    def grp(name: str, rid: int | None = None, oid: str | None = None) -> _Obj:
        g = d.add("Group", name, oid=oid or (f"{d.sid}-{rid}" if rid else None))
        ous["Groups"].children.append(_ref(g))
        return g

    da, du = grp("Domain Admins", RID_DA), grp("Domain Users", RID_DU)
    dcomp, dcs = grp("Domain Computers", RID_DC_COMPUTERS), grp("Domain Controllers", RID_DCS)
    ea, sa = grp("Enterprise Admins", RID_EA), grp("Schema Admins", RID_SA)
    admins = grp("Administrators", oid=f"{d.name}-{BUILTIN_ADMINS}")
    _member(admins, da, ea)
    for t0 in (da, ea, admins):
        domain.aces.append(_ace(t0, "GenericAll"))
    for right in ("GetChanges", "GetChangesAll"):
        domain.aces.append(_ace(dcs, right))

    roles = {
        n: grp(n)
        for n in (
            "Helpdesk",
            "IT Admins",
            "Server Admins",
            "Workstation Admins",
            "SQL Admins",
            "LAPS Readers",
            "Remote Desktop Staff",
            "GPO Editors",
            "All Staff",
        )
    }
    depts = {n: grp(f"{n} Staff") for n in spec.departments}
    _member(roles["All Staff"], *depts.values())

    def user(name: str, ou: str, rid: int | None = None, **props: Any) -> _Obj:
        u = d.add("User", name, oid=f"{d.sid}-{rid}" if rid else None, **props)
        u.primary_group = du.oid
        ous[ou].children.append(_ref(u))
        return u

    administrator = user("Administrator", "Tier 0", RID_ADMINISTRATOR)
    user("krbtgt", "Tier 0", RID_KRBTGT, enabled=False)
    _member(da, administrator)
    _member(ea, administrator)
    _member(sa, administrator)

    staff = []
    dept_names = list(depts)
    for i in range(spec.staff_users):
        u = user(d.person_name(), "Staff", enabled=rng.random() >= spec.disabled_fraction)
        dept = dept_names[i % len(dept_names)]
        _member(depts[dept], u)
        staff.append(u)
    it_staff = [u for u in staff if u.props["enabled"]][: max(4, spec.staff_users // 10)]
    half = len(it_staff) // 2
    _member(roles["Helpdesk"], *it_staff[:half])
    _member(roles["IT Admins"], *it_staff[half:])

    admin_users = [user(f"adm.{d.person_name()}", "Admins") for _ in range(spec.admin_users)]
    domain_admins = admin_users[: spec.domain_admins]
    _member(da, *domain_admins)
    _member(roles["Server Admins"], *admin_users[spec.domain_admins :])
    _member(roles["Workstation Admins"], *admin_users[spec.domain_admins :])

    services = []
    for name in SERVICE_NAMES[: spec.service_accounts]:
        svc = user(
            f"svc_{name}",
            "Service Accounts",
            hasspn=True,
            serviceprincipalnames=[f"{name.upper()}/{name}.{d.name.lower()}"],
        )
        services.append(svc)

    def computer(name: str, ou: str, dc: bool = False, **props: Any) -> _Obj:
        c = d.add("Computer", name, isdc=dc, **props)
        c.primary_group = dcs.oid if dc else dcomp.oid
        ous[ou].children.append(_ref(c))
        _local(c, "-544", da)
        return c

    dc_hosts = [
        computer(f"DC{i + 1:02d}", "Tier 0", dc=True) for i in range(spec.domain_controllers)
    ]
    _member(dcs, *dc_hosts)
    servers = [
        computer(
            f"SRV-{SERVER_ROLES[i % len(SERVER_ROLES)]}{i // len(SERVER_ROLES) + 1:02d}", "Servers"
        )
        for i in range(spec.servers)
    ]
    workstations = [computer(f"WS-{i + 1:04d}", "Workstations") for i in range(spec.workstations)]

    for s in servers:
        _local(s, "-544", roles["Server Admins"])
        if "SQL" in s.props["name"]:
            _local(s, "-544", roles["SQL Admins"])
        if "-TS" in s.props["name"]:
            _local(s, "-555", roles["Remote Desktop Staff"])
    for w in workstations:
        _local(w, "-544", roles["Workstation Admins"])
    _member(roles["Remote Desktop Staff"], *depts.values())

    # Sessions: owners on their workstations, admins on servers, DAs on DCs.
    enabled_staff = [u for u in staff if u.props["enabled"]]
    for i, w in enumerate(workstations):
        owner = enabled_staff[i % len(enabled_staff)]
        w.sessions.append({"UserSID": owner.oid, "ComputerSID": w.oid})
    for s in servers:
        for a in rng.sample(admin_users[spec.domain_admins :] or admin_users, k=1):
            s.sessions.append({"UserSID": a.oid, "ComputerSID": s.oid})
    for dc in dc_hosts:
        for a in domain_admins:
            dc.sessions.append({"UserSID": a.oid, "ComputerSID": dc.oid})

    gpos = {
        n: d.add("GPO", n)
        for n in (
            "Default Domain Policy",
            "Default DC Policy",
            "Server Baseline",
            "Workstation Baseline",
        )
    }
    domain.links.append({"GUID": gpos["Default Domain Policy"].oid, "IsEnforced": False})
    ous["Tier 0"].links.append({"GUID": gpos["Default DC Policy"].oid, "IsEnforced": True})
    ous["Servers"].links.append({"GUID": gpos["Server Baseline"].oid, "IsEnforced": False})
    ous["Workstations"].links.append(
        {"GUID": gpos["Workstation Baseline"].oid, "IsEnforced": False}
    )
    for g in gpos.values():
        g.aces.append(_ace(da, "GenericAll"))

    _plant(
        d,
        rng,
        spec,
        roles=roles,
        staff=enabled_staff,
        admin_users=admin_users,
        domain_admins=domain_admins,
        services=services,
        servers=servers,
        workstations=workstations,
        dc_hosts=dc_hosts,
        domain=domain,
        gpos=gpos,
        du=du,
    )
    docs = _documents(d)
    if spec.entra is not None:
        ad_users = [
            AdUser(
                o.oid, o.props["name"], bool(o.props["enabled"]), o.props["name"].startswith("ADM.")
            )
            for o in d.objs.values()
            if o.kind == "User" and o.props["name"].split("@")[0] not in ("ADMINISTRATOR", "KRBTGT")
        ]
        docs.append(generate_tenant(spec.entra, seed, d.name, ad_users))
    return docs


def _plant(
    d: _Domain,
    rng: random.Random,
    spec: ScenarioSpec,
    *,
    roles: dict[str, _Obj],
    staff: list[_Obj],
    admin_users: list[_Obj],
    domain_admins: list[_Obj],
    services: list[_Obj],
    servers: list[_Obj],
    workstations: list[_Obj],
    dc_hosts: list[_Obj],
    domain: _Obj,
    gpos: dict[str, _Obj],
    du: _Obj,
) -> None:
    """Plant the configured misconfigurations."""
    m = spec.misconfig
    tier1_admins = admin_users[spec.domain_admins :] or admin_users
    for u in rng.sample(staff, k=int(len(staff) * m.helpdesk_reset_fraction)):
        u.aces.append(_ace(roles["Helpdesk"], "ForceChangePassword"))
    for a in rng.sample(tier1_admins, k=min(m.helpdesk_reset_admins, len(tier1_admins))):
        a.aces.append(_ace(roles["Helpdesk"], "ForceChangePassword"))
    for s in rng.sample(servers, k=min(m.domain_users_rdp_servers, len(servers))):
        _local(s, "-555", du)
    for s in rng.sample(servers, k=min(m.da_sessions_on_servers, len(servers))):
        a = rng.choice(domain_admins)
        s.sessions.append({"UserSID": a.oid, "ComputerSID": s.oid})
    for w in rng.sample(workstations, k=min(m.admin_sessions_on_workstations, len(workstations))):
        a = rng.choice(admin_users)
        w.sessions.append({"UserSID": a.oid, "ComputerSID": w.oid})
    targets = [
        roles["Helpdesk"],
        roles["IT Admins"],
        roles["SQL Admins"],
        *tier1_admins,
        *services,
        *servers[:4],
    ]
    for _ in range(m.stale_acl_grants):
        who, target = rng.choice(staff), rng.choice(targets)
        right = rng.choice(["GenericAll", "GenericWrite", "WriteDacl", "WriteOwner", "Owns"])
        if target.kind == "Group" and rng.random() < 0.5:
            right = "AddMember"
        target.aces.append(_ace(who, right))
    if m.dcsync_service_account:
        legacy = next((s for s in services if "legacy" in s.props["name"].lower()), services[-1])
        domain.aces += [_ace(legacy, "GetChanges"), _ace(legacy, "GetChangesAll")]
    if m.laps_readers:
        _member(roles["LAPS Readers"], roles["Helpdesk"])
        for w in workstations:
            w.aces.append(_ace(roles["LAPS Readers"], "ReadLAPSPassword"))
    for svc in rng.sample(services, k=min(m.svc_delegation_to_dc, len(services))):
        svc.delegate.append(_ref(dc_hosts[0]))
    for _ in range(m.rbcd_grants):
        rng.choice(servers).allowed_to_act.append(_ref(rng.choice(services)))
    if m.it_admins_add_member_server_admins:
        roles["Server Admins"].aces.append(_ace(roles["IT Admins"], "AddMember"))
    if m.gpo_editors:
        _member(roles["GPO Editors"], rng.choice(staff))
        gpos["Server Baseline"].aces.append(_ace(roles["GPO Editors"], "GenericWrite"))
    sql = next((s for s in services if "sql" in s.props["name"].lower()), None)
    if sql is not None:
        for s in servers:
            if "SQL" in s.props["name"]:
                sql.spn_targets.append({"ComputerSID": s.oid, "Port": 1433, "Service": "SQLAdmin"})
    previous = roles["IT Admins"]
    for i in range(m.legacy_wrapper_groups):
        wrapper = d.add("Group", f"Legacy IT Wrapper {i + 1}")
        _member(wrapper, previous)
        previous = wrapper
    if m.legacy_wrapper_groups:
        _member(roles["SQL Admins"], previous)


def _documents(d: _Domain) -> list[dict[str, Any]]:
    by_type: dict[str, list[dict[str, Any]]] = {
        "domains": [],
        "ous": [],
        "gpos": [],
        "groups": [],
        "users": [],
        "computers": [],
    }
    type_of = {
        "Domain": "domains",
        "OU": "ous",
        "GPO": "gpos",
        "Group": "groups",
        "User": "users",
        "Computer": "computers",
    }
    for o in d.objs.values():
        entry: dict[str, Any] = {
            "ObjectIdentifier": o.oid,
            "Properties": o.props,
            "Aces": o.aces,
            "IsDeleted": False,
            "IsACLProtected": False,
        }
        if o.kind == "Group":
            entry["Members"] = o.members
        if o.kind in ("Domain", "OU"):
            entry["ChildObjects"] = o.children
            entry["Links"] = o.links
        if o.kind in ("User", "Computer"):
            entry["PrimaryGroupSID"] = o.primary_group
            entry["AllowedToDelegate"] = o.delegate
            entry["HasSIDHistory"] = []
        if o.kind == "User":
            entry["SPNTargets"] = o.spn_targets
        if o.kind == "Computer":
            entry["AllowedToAct"] = o.allowed_to_act
            entry["Sessions"] = {"Results": o.sessions, "Collected": True, "FailureReason": None}
            entry["LocalGroups"] = [
                {
                    "ObjectIdentifier": f"{o.oid}{rid}",
                    "Name": f"LOCAL{rid}@{o.props['name']}",
                    "Results": refs,
                    "Collected": True,
                }
                for rid, refs in sorted(o.local.items())
            ]
        by_type[type_of[o.kind]].append(entry)
    return [
        {"data": data, "meta": {"methods": 0, "type": t, "count": len(data), "version": 6}}
        for t, data in by_type.items()
    ]
