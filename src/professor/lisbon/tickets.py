"""Change tickets (BUILD_PLAN §3 Lisbon): one ticket per fix and per vetoed fix.

A ticket says what to change, who owns the change, and why the plan wants it. Tickets are
derived from a :class:`~professor.denver.view.PlanView` and the planning state, so they are
deterministic and redact with the view.

* **Owner**: the admin-assigned owner (label ``assigned``) when one was recorded with
  ``professor tickets --assign``. Otherwise a suggested team from the target object's kind
  (label ``estimate``), e.g. a change to a Tier Zero object goes to the Tier Zero
  administrators.
* **Reason**: the personas whose cheapest route crosses the edge before the plan, plus the
  plan's effect on each persona's cheapest route. For a vetoed fix, the admin's reason.
"""

import csv
import io
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from professor.denver.view import EdgeView, FixView, PlanView, VetoView, build_view
from professor.errors import ExportError
from professor.workspace import Workspace

ENTRA_KINDS = ("AZ",)
PKI_KINDS = {"CertTemplate", "EnterpriseCA", "RootCA", "AIACA", "NTAuthStore"}


@dataclass(frozen=True, slots=True)
class Ticket:
    """One change ticket."""

    key: str
    status: str  # "planned" or "vetoed"
    action: str  # "remove", "detect" or "keep"
    title: str
    edge: EdgeView
    cost: float | None
    owner: str
    owner_label: str  # "assigned" or "estimate"
    reason: str
    rule: str | None
    arturo: str


def suggested_owner(edge: EdgeView) -> str:
    """The team a change to ``edge`` most likely belongs to, from its target's kind."""
    dst = edge.dst
    if dst.tier_zero:
        return "Tier Zero administrators"
    if dst.kind in PKI_KINDS:
        return "PKI administrators"
    if dst.kind.startswith(ENTRA_KINDS):
        if dst.kind in ("AZVM", "AZSubscription", "AZResourceGroup", "AZKeyVault"):
            return "Azure subscription owners"
        return "Entra ID administrators"
    if dst.kind == "Computer":
        return "Server and endpoint owners"
    if dst.kind == "GPO":
        return "Group Policy administrators"
    return "Directory administrators"


def _title(action: str, edge: EdgeView) -> str:
    verb = {"remove": "Remove", "detect": "Detect use of", "keep": "Keep (vetoed)"}[action]
    return f"{verb} {edge.kind} from {edge.src.name} to {edge.dst.name}"


def _why(view: PlanView, edge: EdgeView) -> str:
    users = [r.persona_name for r in view.routes if any(s.edge.key == edge.key for s in r.before)]
    effect = "; ".join(
        f"{r.persona_name} "
        + (
            "contained"
            if r.after_cost is None
            else f"{r.before_cost:.2f} -> {r.after_cost:.2f}"
            if r.before_cost is not None
            else "no route"
        )
        for r in view.routes
    )
    on = f"On the cheapest route of {', '.join(users)}. " if users else ""
    return f"{on}Plan effect on cheapest routes: {effect}."


def build_tickets(
    view: PlanView, edge_ids: Sequence[str], owners: Mapping[str, str] | None = None
) -> list[Ticket]:
    """Tickets for ``view``'s fixes then its vetoes, keyed ``LIS-001``...

    ``edge_ids`` are the real edge ids of ``view.fixes`` followed by ``view.vetoes``, in order
    (the view may show pseudonyms). ``owners`` maps real edge id -> assigned owner. O(fixes x
    route length).
    """
    items: list[FixView | VetoView] = [*view.fixes, *view.vetoes]
    if len(edge_ids) != len(items):
        raise ValueError("edge_ids must list every fix, then every veto")
    owners = owners or {}
    tickets = []
    for i, (item, edge_id) in enumerate(zip(items, edge_ids, strict=True), start=1):
        edge = item.edge
        assigned = owners.get(edge_id)
        owner, label = (assigned, "assigned") if assigned else (suggested_owner(edge), "estimate")
        key = f"LIS-{i:03d}"
        if isinstance(item, FixView):
            arturo = "; ".join(f"{e.name} {e.value} ({e.label})" for e in item.estimates)
            rule = edge.rule if item.action == "detect" else None
            tickets.append(
                Ticket(
                    key,
                    "planned",
                    item.action,
                    _title(item.action, edge),
                    edge,
                    item.cost,
                    owner,
                    label,
                    _why(view, edge),
                    rule,
                    arturo,
                )
            )
        else:
            tickets.append(
                Ticket(
                    key,
                    "vetoed",
                    "keep",
                    _title("keep", edge),
                    edge,
                    None,
                    owner,
                    label,
                    f"Vetoed: {item.reason}",
                    None,
                    "",
                )
            )
    return tickets


def tickets_for(ws: Workspace, *, redact: bool = False) -> list[Ticket]:
    """Tickets for the plan saved in ``ws``, with its vetoes and assigned owners."""
    if ws.state.plan is None:
        raise ExportError("the state has no plan yet; run `professor plan` first")
    view = build_view(ws, redact=redact)
    ids = [f.edge_id for f in ws.state.plan.fixes] + [v.edge_id for v in ws.state.vetoes]
    return build_tickets(view, ids, ws.state.owners)


COLUMNS = ("key", "status", "action", "title", "edge", "cost_h", "owner", "owner_label",
           "reason", "detection_rule", "arturo")  # fmt: skip


def _row(t: Ticket) -> list[str]:
    return [t.key, t.status, t.action, t.title, t.edge.key,
            "" if t.cost is None else f"{t.cost:g}", t.owner, t.owner_label, t.reason,
            t.rule or "", t.arturo]  # fmt: skip


def to_csv(tickets: Sequence[Ticket]) -> str:
    """Tickets as CSV (header + one row each), for import into a ticketing system."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(COLUMNS)
    w.writerows(_row(t) for t in tickets)
    return buf.getvalue()


def to_markdown(tickets: Sequence[Ticket]) -> str:
    """Tickets as Markdown sections."""
    out = ["# Change tickets", ""]
    if not tickets:
        out.append("No changes planned.")
    for t in tickets:
        cost = "" if t.cost is None else f" | {t.cost:g} admin-hours"
        out += [
            f"## {t.key} {t.title}",
            "",
            f"- Status: {t.status}{cost}",
            f"- Owner: {t.owner} ({t.owner_label})",
            f"- Edge: `{t.edge.key}`",
            f"- Why: {t.reason}",
        ]
        if t.rule:
            out.append(f"- Detection rule: `{t.rule}`")
        if t.arturo:
            out.append(f"- Arturo: {t.arturo}")
        out.append("")
    return "\n".join(out)
