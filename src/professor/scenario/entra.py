"""Synthetic Entra ID tenant for hybrid scenarios, emitted as one OpenGraph document.

The tenant is built from the AD users the domain generator made: a fraction of them sync to
Entra (``SyncedToEntraUser`` AD -> Entra, and ``SyncedToADUser`` back when password writeback is
on). Cloud-only users, groups, directory roles, app registrations with service principals,
and Azure VMs with managed identities are added around them. Then the configured
misconfigurations are planted. Global Administrator, Privileged Role Administrator, Privileged
Authentication Administrator and the tenant are Tier Zero, and so is every principal that holds
one of those roles (the Global Administrators, the role-assignable group, and the privileged
managed identity). The plan then protects them instead of stripping their roles.

Everything comes from one ``random.Random`` that is separate from the AD generator's, so adding
a tenant never changes the AD half of a scenario. Ids are UUIDs drawn from that generator.
"""

import random
import uuid
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

ROLES = {
    "Global Administrator": True,
    "Privileged Role Administrator": True,
    "Privileged Authentication Administrator": True,
    "Application Administrator": False,
    "Cloud Application Administrator": False,
    "User Administrator": False,
    "Helpdesk Administrator": False,
    "Groups Administrator": False,
}
APPS = [
    "Payments",
    "Treasury",
    "Ledger",
    "Reporting",
    "Compliance",
    "Payroll",
    "Markets",
    "Archive",
    "Statistics",
    "Supervision",
]


class EntraMisconfig(BaseModel):
    """Planted hybrid and Entra misconfigurations."""

    model_config = ConfigDict(extra="forbid")

    password_writeback: bool = True
    helpdesk_admins: int = Field(3, ge=0)
    reset_targets_with_roles: int = Field(2, ge=0)
    app_admins: int = Field(2, ge=0)
    app_owners: int = Field(4, ge=0)
    privileged_app: bool = True
    role_group_owner: bool = True
    vm_contributors: int = Field(2, ge=0)
    privileged_managed_identity: bool = True
    synced_ad_admins_with_roles: int = Field(2, ge=0)


class EntraSpec(BaseModel):
    """An Entra ID tenant attached to a scenario's AD domain."""

    model_config = ConfigDict(extra="forbid")

    seed_offset: int = 1
    synced_fraction: float = Field(0.8, ge=0, le=1)
    cloud_users: int = Field(50, ge=0)
    global_admins: int = Field(2, ge=1)
    groups: int = Field(10, ge=1)
    apps: int = Field(10, ge=1)
    vms: int = Field(5, ge=0)
    misconfig: EntraMisconfig = Field(default_factory=EntraMisconfig)


@dataclass(frozen=True, slots=True)
class AdUser:
    """What the tenant generator needs to know about one AD user."""

    oid: str
    name: str
    enabled: bool
    admin: bool


class _Tenant:
    def __init__(self, rng: random.Random, domain: str) -> None:
        self.rng = rng
        self.domain = domain.upper()
        self.nodes: list[dict[str, Any]] = []
        self.edges: list[dict[str, Any]] = []
        self.tenant_id = self.guid()

    def guid(self) -> str:
        return str(uuid.UUID(int=self.rng.getrandbits(128), version=4)).upper()

    def node(self, kind: str, name: str, *, tier_zero: bool = False, **props: Any) -> str:
        oid = self.guid()
        base = {"name": name, "tenantid": self.tenant_id, "isTierZero": tier_zero, "enabled": True}
        self.nodes.append({"id": oid, "kinds": [kind], "properties": {**base, **props}})
        return oid

    def edge(self, kind: str, src: str, dst: str) -> None:
        self.edges.append({"kind": kind, "start": {"value": src}, "end": {"value": dst}})


def generate_tenant(
    spec: EntraSpec, seed: int, domain: str, ad_users: list[AdUser]
) -> dict[str, Any]:
    """OpenGraph document for the tenant of ``domain``, seeded by ``seed``.

    ``ad_users`` are the domain's users in generation order. Complexity
    O(users + groups + apps x (app admins + reset targets) + VMs x contributors).
    """
    rng = random.Random(seed * 7919 + spec.seed_offset)
    t = _Tenant(rng, domain)
    tenant = t.node("AZTenant", f"{domain} TENANT", tier_zero=True)
    roles = {n: t.node("AZRole", f"{n.upper()}@{domain}", tier_zero=z) for n, z in ROLES.items()}
    t.edge("AZGlobalAdmin", roles["Global Administrator"], tenant)
    t.edge("AZPrivilegedRoleAdmin", roles["Privileged Role Administrator"], tenant)

    def az_user(name: str, tier_zero: bool = False, **props: Any) -> str:
        return t.node("AZUser", f"{name.upper()}@{t.domain}", tier_zero=tier_zero, **props)

    m = spec.misconfig
    synced: dict[str, str] = {}  # AD oid -> Entra user id
    for u in ad_users:
        if u.enabled and rng.random() < spec.synced_fraction:
            uid = az_user(u.name.split("@")[0], onpremsyncenabled=True, onpremid=u.oid)
            synced[u.oid] = uid
            t.edge("SyncedToEntraUser", u.oid, uid)
            if m.password_writeback:
                t.edge("SyncedToADUser", uid, u.oid)
    cloud = [az_user(f"cloud.user{i + 1:03d}") for i in range(spec.cloud_users)]
    # Holders of Tier Zero roles are Tier Zero themselves, as Domain Admins members are.
    gas = [az_user(f"ga.admin{i + 1}", tier_zero=True) for i in range(spec.global_admins)]
    for g in gas:
        t.edge("AZHasRole", g, roles["Global Administrator"])

    members = list(synced.values()) + cloud
    groups = [t.node("AZGroup", f"GRP-{i + 1:03d}@{t.domain}") for i in range(spec.groups)]
    for i, uid in enumerate(members):
        t.edge("AZMemberOf", uid, groups[i % len(groups)])
    role_group = t.node(
        "AZGroup", f"CLOUD PLATFORM ADMINS@{t.domain}", tier_zero=True, isassignabletorole=True
    )
    t.edge("AZHasRole", role_group, roles["Privileged Role Administrator"])

    apps: list[str] = []
    sps: list[str] = []
    for i in range(spec.apps):
        label = f"{APPS[i % len(APPS)].upper()}-{i // len(APPS) + 1:02d}"
        app = t.node("AZApp", f"{label}@{t.domain}")
        sp = t.node("AZServicePrincipal", f"{label} SP@{t.domain}")
        t.edge("AZRunsAs", app, sp)
        apps.append(app)
        sps.append(sp)
    vms = [t.node("AZVM", f"VM-{i + 1:03d}") for i in range(spec.vms)]
    mis: list[str] = []
    for i, vm in enumerate(vms):
        privileged = i == 0 and m.privileged_managed_identity
        mi = t.node(
            "AZServicePrincipal",
            f"MI-VM-{i + 1:03d}@{t.domain}",
            tier_zero=privileged,
            serviceprincipaltype="Managed",
        )
        t.edge("AZManagedIdentity", vm, mi)
        mis.append(mi)

    # --- misconfigurations -------------------------------------------------------------------
    pool = sorted(synced.values()) + cloud
    admins = {u.oid for u in ad_users if u.admin}
    admin_synced = sorted(uid for oid, uid in synced.items() if oid in admins)
    helpdesk = rng.sample(pool, k=min(m.helpdesk_admins, len(pool)))
    for h in helpdesk:
        t.edge("AZHasRole", h, roles["Helpdesk Administrator"])
    # Helpdesk admins can reset passwords of users that hold privileged-looking roles.
    targets = rng.sample(pool, k=min(m.reset_targets_with_roles, len(pool)))
    for target in targets:
        t.edge("AZHasRole", target, roles["Application Administrator"])
        for h in helpdesk:
            if h != target:
                t.edge("AZResetPassword", h, target)
    app_admins = rng.sample(pool, k=min(m.app_admins, len(pool)))
    for a in [*app_admins, *targets]:
        for app in apps:
            t.edge("AZAddSecret", a, app)
    for o in rng.sample(pool, k=min(m.app_owners, len(pool))):
        t.edge("AZOwns", o, rng.choice(apps))
    if m.privileged_app:
        t.edge("AZMGGrantAppRoles", sps[0], tenant)
    if m.role_group_owner:
        t.edge("AZAddMembers", rng.choice(pool), role_group)
    if vms:
        contributors = rng.sample(pool, k=min(m.vm_contributors, len(pool)))
        for c in contributors:
            for vm in vms:
                t.edge("AZContributor", c, vm)
        t.edge("AZExecuteCommand", rng.choice(pool), rng.choice(vms))
        if m.privileged_managed_identity:
            t.edge("AZHasRole", mis[0], roles["Privileged Authentication Administrator"])
    for uid in admin_synced[: m.synced_ad_admins_with_roles]:
        t.edge("AZHasRole", uid, roles["Cloud Application Administrator"])
        for app in apps[:3]:
            t.edge("AZAddSecret", uid, app)

    return {
        "metadata": {"source_kind": "AZBase"},
        "graph": {"nodes": t.nodes, "edges": t.edges},
    }
