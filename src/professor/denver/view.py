"""A plan as one exportable view, optionally redacted (BUILD_PLAN §3 Denver exports).

:func:`build_view` collects everything the exports need from a saved planning state: the
inputs, every persona's cheapest route before and after the plan, each fix with its detection
rule, KQL and Arturo estimates, the vetoes, and exposure before and after. The Markdown,
Attack Flow and ATT&CK Navigator exports all render this one view, so they always agree.

**Redaction** (``redact=True``) replaces every node name and id with a stable pseudonym by kind
(``User-007``, ``Computer-012``, ...) and every edge id with ``E-0042``. Numbering follows the
sorted ids, so the same input always gives the same pseudonyms. Input file paths become
``input-N``. Veto reasons and admin overrides with string values are free text and are
dropped. Cost-card, rule and technique names are kept: they describe the product, not the
customer.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from professor import __version__
from professor.denver.sigma import DetectionRule, load_rules, to_kql
from professor.errors import ExportError
from professor.graph import Edge, Graph
from professor.kinds import T0_ID
from professor.metrics import exposure
from professor.moscow.paths import shortest_path_in_view
from professor.moscow.view import WeightedView
from professor.paths import default_detections_dir
from professor.solver.personas import Persona
from professor.solver.problem import fix_options
from professor.workspace import Workspace

#: Pseudonym prefix per node kind; anything else becomes ``Object``.
PREFIX = {
    "User": "User",
    "Computer": "Computer",
    "Group": "Group",
    "Domain": "Domain",
    "OU": "OU",
    "GPO": "GPO",
    "Container": "Container",
    "CertTemplate": "Template",
    "EnterpriseCA": "CA",
    "RootCA": "CA",
    "AIACA": "CA",
    "NTAuthStore": "PKIStore",
    "AZUser": "EntraUser",
    "AZGroup": "EntraGroup",
    "AZServicePrincipal": "ServicePrincipal",
    "AZApp": "App",
    "AZRole": "Role",
    "AZTenant": "Tenant",
    "AZSubscription": "Subscription",
    "AZResourceGroup": "ResourceGroup",
    "AZVM": "VM",
    "AZDevice": "Device",
}


@dataclass(frozen=True, slots=True)
class NodeView:
    key: str
    name: str
    kind: str
    tier_zero: bool


@dataclass(frozen=True, slots=True)
class EdgeView:
    key: str
    kind: str
    src: NodeView
    dst: NodeView
    techniques: tuple[str, ...]
    rule: str | None

    @property
    def text(self) -> str:
        return f"{self.src.name} -[{self.kind}]-> {self.dst.name}"


@dataclass(frozen=True, slots=True)
class EstimateView:
    name: str
    value: str
    label: str
    basis: str


@dataclass(frozen=True, slots=True)
class FixView:
    edge: EdgeView
    action: str
    cost: float
    kql: str | None
    estimates: tuple[EstimateView, ...]
    affected: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class StepView:
    edge: EdgeView
    status: str  # "removed", "detected" or "open"


@dataclass(frozen=True, slots=True)
class RouteView:
    persona: str
    persona_name: str
    before_cost: float | None
    before: tuple[StepView, ...]
    after_cost: float | None
    after: tuple[StepView, ...]


@dataclass(frozen=True, slots=True)
class VetoView:
    edge: EdgeView
    reason: str


@dataclass(frozen=True, slots=True)
class PlanView:
    source: str
    inputs: tuple[tuple[str, str], ...]
    budget: float
    spend: float
    solver: str
    optimal: bool
    objective: float
    card_set: tuple[str, str]
    personas_version: str
    principals: int
    exposure_before: float
    exposure_after: float
    routes: tuple[RouteView, ...]
    fixes: tuple[FixView, ...]
    vetoes: tuple[VetoView, ...]
    redacted: bool
    version: str = __version__


class Names:
    """Node and edge labels, either real or pseudonymous."""

    def __init__(self, graph: Graph, redact: bool):
        self.graph = graph
        self.redact = redact
        self._node: dict[str, str] = {}
        self._edge: dict[str, str] = {}
        if redact:
            counts: dict[str, int] = {}
            for node in sorted(graph.nodes(), key=lambda n: n.id):
                if node.id == T0_ID:
                    continue
                prefix = next((PREFIX[k] for k in node.kinds if k in PREFIX), "Object")
                counts[prefix] = counts.get(prefix, 0) + 1
                self._node[node.id] = f"{prefix}-{counts[prefix]:03d}"
            for i, edge in enumerate(sorted(graph.edges(), key=lambda e: e.id), start=1):
                self._edge[edge.id] = f"E-{i:04d}"

    def node(self, node_id: str) -> NodeView:
        n = self.graph.node(node_id)
        if n.id == T0_ID:
            return NodeView("T0", "Tier Zero", "TierZero", True)
        if self.redact:
            label = self._node[n.id]
            return NodeView(label, label, n.kind, n.tier_zero)
        return NodeView(n.id, n.name, n.kind, n.tier_zero)

    def edge_key(self, edge_id: str) -> str:
        return self._edge[edge_id] if self.redact else edge_id


def _route(
    graph: Graph, starts: list[str], persona: Persona, uplift: Mapping[str, float]
) -> tuple[float | None, tuple[str, ...]]:
    view = WeightedView(graph, persona.weight(uplift))
    idx = sorted(view.node_index(s) for s in starts if s in view.index)
    if not idx or T0_ID not in view.index:
        return None, ()
    path = shortest_path_in_view(view, idx, view.node_index(T0_ID))
    return (None, ()) if path is None else (path.cost, path.edges)


def build_view(ws: Workspace, *, redact: bool = False) -> PlanView:
    """The view of ``ws``'s saved plan. Raises :class:`ExportError` if no plan was made.

    Cost: one shortest-path run per persona before and after the plan, plus Arturo per fix.
    """
    record = ws.state.plan
    if record is None:
        raise ExportError("the state has no plan yet; run `professor plan` first")
    graph, names = ws.graph, Names(ws.graph, redact)
    rules: dict[str, DetectionRule] = {r.path: r for r in load_rules(default_detections_dir())}

    def edge_view(edge: Edge) -> EdgeView:
        card = ws.cards.card_for(edge.kind)
        rule_path = card.detection_rule if card is not None else None
        rule = rules.get(rule_path) if rule_path else None
        return EdgeView(
            names.edge_key(edge.id),
            edge.kind,
            names.node(edge.src),
            names.node(edge.dst),
            rule.techniques if rule else (),
            rule_path,
        )

    removed = {f.edge_id for f in record.fixes if f.action == "remove"}
    detected = {f.edge_id for f in record.fixes if f.action == "detect"}
    options = fix_options(graph, ws.cards)
    uplift = {e: options[e].noise_uplift for e in detected if e in options}

    def steps(edge_ids: Iterable[str]) -> tuple[StepView, ...]:
        return tuple(
            StepView(
                edge_view(graph.edge(e)),
                "removed" if e in removed else "detected" if e in detected else "open",
            )
            for e in edge_ids
            if graph.edge(e).kind != "TierZero"
        )

    after_graph = graph.without_edges(removed)
    starts = ws.starts
    routes = []
    for persona in ws.personas.personas:
        b_cost, b_edges = _route(graph, starts, persona, {})
        a_cost, a_edges = _route(after_graph, starts, persona, uplift)
        routes.append(
            RouteView(persona.key, persona.name, b_cost, steps(b_edges), a_cost, steps(a_edges))
        )

    fixes = []
    for f in record.fixes:
        ev = edge_view(graph.edge(f.edge_id))
        kql = to_kql(rules[ev.rule]) if f.action == "detect" and ev.rule in rules else None
        impact = ws.impact(f.edge_id)
        estimates = tuple(
            EstimateView(e.name, str(e.value), e.label, e.basis)
            for e in impact.estimates
            if not (redact and e.label == "override" and isinstance(e.value, str))
        )
        affected = tuple(names.node(a).name for a in impact.affected)
        fixes.append(FixView(ev, f.action, f.cost, kql, estimates, affected))

    vetoes = tuple(
        VetoView(edge_view(graph.edge(v.edge_id)), "[redacted]" if redact else v.reason)
        for v in ws.state.vetoes
    )
    src = ws.state.source
    if src.scenario is not None:
        source = f"scenario {src.scenario} (seed {src.seed}, synthetic)"
        inputs: tuple[tuple[str, str], ...] = ()
    else:
        source = f"{len(src.files)} input file(s)"
        inputs = tuple(
            (f"input-{i}" if redact else Path(f.path).name, f.sha256)
            for i, f in enumerate(src.files, start=1)
        )
    return PlanView(
        source=source,
        inputs=inputs,
        budget=ws.state.budget,
        spend=record.spend,
        solver=record.solver,
        optimal=record.optimal,
        objective=record.objective,
        card_set=(ws.state.card_set_version, ws.state.card_set_hash),
        personas_version=ws.state.personas_version,
        principals=len(starts),
        exposure_before=exposure(graph, starts),
        exposure_after=exposure(after_graph, starts),
        routes=tuple(routes),
        fixes=tuple(fixes),
        vetoes=vetoes,
        redacted=redact,
    )
