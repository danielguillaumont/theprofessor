"""Synthetic benchmark graphs: the Royal Mint spec scaled to a target node count.

Every count in the spec (people, machines, misconfigurations) is multiplied by the same factor, so
larger graphs keep Royal Mint's shape. Domains use the reserved ``.test`` TLD; nothing here is
real data.
"""

from professor.graph import Graph, with_super_sink
from professor.paths import default_cards_dir
from professor.rio.cost_cards import CardSet, apply_cards, load_card_set
from professor.scenario import generate, load_spec
from professor.scenario.spec import ScenarioSpec

PROBE = 4.0  # second calibration point (scale factor)


def scaled_spec(target_nodes: int) -> ScenarioSpec:
    """Royal Mint scaled so the generated graph has roughly ``target_nodes`` nodes.

    Node count is close to linear in the scale factor plus a fixed overhead (departments, built-in
    groups), so the factor is fitted from Royal Mint at x1 and at x``PROBE``.
    """
    base = load_spec("royal-mint")
    n1 = generate(base, base.seed).num_nodes
    n4 = generate(_scaled(base, PROBE, "probe"), base.seed).num_nodes
    slope = (n4 - n1) / (PROBE - 1.0)
    f = max(0.05, 1.0 + (target_nodes - n1) / slope)
    return _scaled(base, f, f"scaled-{target_nodes}")


def _scaled(base: ScenarioSpec, f: float, name: str) -> ScenarioSpec:
    def s(n: int, floor: int = 1) -> int:
        return max(floor, round(n * f))

    misconfig = base.misconfig.model_copy(
        update={
            "helpdesk_reset_admins": s(base.misconfig.helpdesk_reset_admins),
            "domain_users_rdp_servers": s(base.misconfig.domain_users_rdp_servers),
            "da_sessions_on_servers": s(base.misconfig.da_sessions_on_servers),
            "admin_sessions_on_workstations": s(base.misconfig.admin_sessions_on_workstations),
            "stale_acl_grants": s(base.misconfig.stale_acl_grants),
            "svc_delegation_to_dc": s(base.misconfig.svc_delegation_to_dc),
            "rbcd_grants": s(base.misconfig.rbcd_grants),
            "legacy_wrapper_groups": s(base.misconfig.legacy_wrapper_groups),
        }
    )
    return base.model_copy(
        update={
            "name": name,
            "title": f"Royal Mint x{f:.2f}",
            "domain": f"{name.upper().replace('-', '')}.TEST",
            "staff_users": s(base.staff_users, 4),
            "admin_users": s(base.admin_users),
            "domain_admins": s(base.domain_admins),
            "service_accounts": min(12, s(base.service_accounts)),
            "workstations": s(base.workstations),
            "servers": s(base.servers, 2),
            "domain_controllers": s(base.domain_controllers),
            "misconfig": misconfig,
        }
    )


def priced_graph(spec: ScenarioSpec, seed: int, cards: CardSet | None = None) -> Graph:
    """Generate, add the super-sink and price with cost cards."""
    card_set = cards or load_card_set(default_cards_dir())
    graph, _ = apply_cards(with_super_sink(generate(spec, seed)), card_set)
    return graph
