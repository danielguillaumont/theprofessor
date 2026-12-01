"""Edge and node kind vocabulary shared by ingest, Moscow and the solver.

BloodHound CE only walks a subset of edge kinds when it computes attack paths. To match its
reachability we keep a deny-list of kinds that describe facts but are not traversable on their
own (for example ``GetChanges`` only matters when paired with ``GetChangesAll``, which ingest
turns into ``DCSync``). Any kind not listed here, including custom OpenGraph kinds, is treated
as traversable, which mirrors how BloodHound CE handles OpenGraph edges.
"""

from typing import Final

T0_ID: Final = "T0"
"""Identifier of the virtual super-sink that every Tier Zero node connects to."""

TIER_ZERO_EDGE_KIND: Final = "TierZero"
"""Kind of the zero-cost virtual edges from each Tier Zero node to :data:`T0_ID`."""

CONTRACTED_EDGE_KIND: Final = "MemberOf"
"""Kind given to edges produced by Moscow's MemberOf-chain contraction."""

NON_TRAVERSABLE_KINDS: Final[frozenset[str]] = frozenset(
    {
        # AD replication rights: only the pair is abusable; ingest emits DCSync for the pair.
        "GetChanges",
        "GetChangesAll",
        "GetChangesInFilteredSet",
        # AD CS facts that feed post-processed ESC edges but are not steps by themselves.
        "Enroll",
        "ManageCA",
        "ManageCertificates",
        "PublishedTo",
        "IssuedSignedBy",
        "EnterpriseCAFor",
        "RootCAFor",
        "NTAuthStoreFor",
        "TrustedForNTAuth",
        "HostsCAService",
        "DelegatedEnrollmentAgent",
        "EnrollOnBehalfOf",
        "WritePKIEnrollmentFlag",
        "WritePKINameFlag",
        "ExtendedByPolicy",
        "OIDGroupLink",
        # Local group plumbing that post-processing folds into AdminTo / CanRDP / ...
        "LocalToComputer",
        "MemberOfLocalGroup",
        "RemoteInteractiveLogonRight",
        # Trust metadata.
        "TrustedBy",
        "CrossForestTrust",
        # Entra permission facts; the abusable AZMG* edges are emitted separately.
        "AZScopedTo",
        "AZMGApplication_ReadWrite_All",
        "AZMGAppRoleAssignment_ReadWrite_All",
        "AZMGDirectory_ReadWrite_All",
        "AZMGGroupMember_ReadWrite_All",
        "AZMGGroup_ReadWrite_All",
        "AZMGRoleManagement_ReadWrite_Directory",
        "AZMGServicePrincipalEndpoint_ReadWrite_All",
    }
)

PRINCIPAL_KINDS: Final[frozenset[str]] = frozenset(
    {"User", "Computer", "AZUser", "AZServicePrincipal"}
)
"""Node kinds that count as principals for exposure and default attacker start sets."""


def is_traversable(kind: str) -> bool:
    """Return whether an attacker can walk an edge of ``kind``. O(1)."""
    return kind not in NON_TRAVERSABLE_KINDS
