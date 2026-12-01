"""FastAPI app: load a scenario, list paths, apply fixes, re-plan, budget solve with vetoes.

The API only reads shipped scenario and card files and answers requests. It makes no outbound
network calls and never touches a directory or target system.
"""

import math
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated

import yaml
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from professor import __version__
from professor.api.endgame import solve_session
from professor.api.layout import layered_layout
from professor.api.schemas import (
    CardOut,
    CardSetOut,
    ContainmentOut,
    CostOut,
    EdgeOut,
    EventOut,
    FixIn,
    FixOut,
    GraphOut,
    NodeOut,
    PathOut,
    PersonaOut,
    PlanOut,
    RouteOut,
    ScenarioOut,
    SessionIn,
    SessionOut,
    SolveIn,
    SolveOut,
)
from professor.api.session import Session, SessionNotFoundError, SessionStore
from professor.errors import ProfessorError
from professor.kinds import T0_ID
from professor.metrics import cheapest_costs, exposure
from professor.moscow import k_shortest_paths
from professor.moscow.view import Path as MPath
from professor.paths import default_scenarios_dir
from professor.rio.personas import load_personas
from professor.solver.counterplay import Route, containment_plan


def _path(p: MPath | None) -> PathOut | None:
    return None if p is None else PathOut(edges=list(p.edges), nodes=list(p.nodes), cost=p.cost)


def _route(r: Route) -> RouteOut:
    return RouteOut(
        persona=r.persona, codename=r.codename, contained=r.contained, path=_path(r.path)
    )


def plan_of(s: Session) -> PlanOut:
    """Current plan for a session."""
    h = s.heist
    remaining = h.remaining_graph()
    cut = containment_plan(h)
    return PlanOut(
        fixes=list(h.fixes),
        routes=[_route(h.routes[k]) for k in s.personas.keys],
        containment=ContainmentOut(
            feasible=cut.feasible,
            edges=list(cut.edges),
            cost=cut.cost if math.isfinite(cut.cost) else None,
        ),
        exposure=exposure(remaining, s.principals),
        exposure_before=exposure(h.graph, s.principals),
        cheapest=cheapest_costs(remaining, h.starts, s.personas),
    )


LOOPBACK_HOSTS = ("127.0.0.1", "localhost")
"""Host headers accepted by default. Anything else is refused, which stops DNS rebinding."""


def create_app(
    store: SessionStore | None = None,
    static_dir: Path | None = None,
    allowed_hosts: Sequence[str] = (),
) -> FastAPI:
    """Build the app. ``static_dir`` (the built UI) is served at ``/`` when given.

    Requests must carry a loopback ``Host`` header or one in ``allowed_hosts`` (threat model
    T4). No CORS headers are sent, so other origins cannot read responses.
    """
    app = FastAPI(
        title="The Professor",
        version=__version__,
        description="Attack-path remediation planner. Plans, never executes.",
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[*LOOPBACK_HOSTS, *allowed_hosts])
    sessions = store or SessionStore()

    @app.exception_handler(SessionNotFoundError)
    async def _not_found(_: Request, exc: SessionNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(ProfessorError)
    async def _bad(_: Request, exc: ProfessorError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/api/scenarios")
    def scenarios() -> list[ScenarioOut]:
        out = []
        for path in sorted(default_scenarios_dir().glob("*.yaml")):
            doc = yaml.safe_load(path.read_text(encoding="utf-8"))
            out.append(
                ScenarioOut(
                    name=doc["name"],
                    title=doc["title"],
                    description=" ".join(str(doc["description"]).split()),
                    seed=doc.get("seed", 0),
                )
            )
        return out

    @app.get("/api/personas")
    def personas() -> list[PersonaOut]:
        return [
            PersonaOut(
                key=p.key,
                name=p.name,
                summary=p.summary,
                prior=p.prior,
                weights={"effort": p.effort, "noise": p.noise, "risk": p.risk},
                rationale=dict(p.rationale),
            )
            for p in load_personas().personas
        ]

    @app.post("/api/sessions", status_code=201)
    def create_session(body: SessionIn) -> SessionOut:
        s = sessions.create(body.scenario, body.seed)
        return SessionOut(
            id=s.id,
            scenario=s.scenario,
            seed=s.seed,
            card_set=CardSetOut(
                version=s.cards.version,
                hash=s.cards.hash,
                fallback_kinds=sorted(s.cards.fallback_kinds),
            ),
            personas_version=s.personas.version,
        )

    @app.get("/api/sessions/{sid}/graph")
    def graph(sid: str) -> GraphOut:
        g = sessions.get(sid).heist.graph
        pos = layered_layout(g)
        return GraphOut(
            nodes=[
                NodeOut(
                    id=n.id,
                    name=n.name,
                    kind=n.kind,
                    tier_zero=n.tier_zero,
                    principal=n.is_principal and n.enabled and not n.tier_zero,
                    x=pos[n.id][0],
                    y=pos[n.id][1],
                )
                for n in g.nodes()
            ],
            edges=[
                EdgeOut(
                    id=e.id,
                    kind=e.kind,
                    src=e.src,
                    dst=e.dst,
                    removable=e.removable,
                    locked=e.locked,
                    detectable=e.detectable,
                    removal_cost=e.removal_cost,
                    cost=CostOut(effort=e.cost.effort, noise=e.cost.noise, risk=e.cost.risk),
                )
                for e in g.edges()
            ],
        )

    @app.get("/api/sessions/{sid}/paths")
    def paths(sid: str, persona: str, k: Annotated[int, Query(ge=1, le=50)] = 5) -> list[PathOut]:
        s = sessions.get(sid)
        p = s.personas.get(persona)
        remaining = s.heist.remaining_graph()
        starts = [x for x in s.heist.starts if remaining.has_node(x)]
        if not starts:
            return []
        found = k_shortest_paths(remaining, starts, T0_ID, k, p.weight())
        return [PathOut(edges=list(x.edges), nodes=list(x.nodes), cost=x.cost) for x in found]

    @app.get("/api/sessions/{sid}/plan")
    def plan(sid: str) -> PlanOut:
        return plan_of(sessions.get(sid))

    @app.post("/api/sessions/{sid}/fixes")
    def fix(sid: str, body: FixIn) -> FixOut:
        s = sessions.get(sid)
        events = s.fix(body.edge_id)
        return FixOut(
            events=[
                EventOut(
                    persona=e.persona,
                    rerouted=e.rerouted,
                    previous=e.previous.codename,
                    current=e.current.codename,
                )
                for e in events
            ],
            plan=plan_of(s),
        )

    @app.delete("/api/sessions/{sid}/fixes/last")
    def undo(sid: str) -> PlanOut:
        s = sessions.get(sid)
        s.undo()
        return plan_of(s)

    @app.post("/api/sessions/{sid}/solve")
    def solve(sid: str, body: SolveIn) -> SolveOut:
        return solve_session(sessions.get(sid), body)

    @app.get("/api/sessions/{sid}/cards/{kind}")
    def card(sid: str, kind: str) -> CardOut:
        cs = sessions.get(sid).cards
        c = cs.card_for(kind)
        return CardOut(
            edge_kind=kind,
            card_version=c.card_version,
            effort=[c.effort.low, c.effort.typical, c.effort.high],
            noise=[c.noise.low, c.noise.typical, c.noise.high],
            reliability=[c.reliability.low, c.reliability.typical, c.reliability.high],
            removal_cost=c.removal_cost,
            removable=c.removable,
            detectable=c.detectable,
            rationale=c.rationale,
            sources=[{"title": x.title, "url": x.url} for x in c.sources],
            is_default=kind not in cs.cards,
        )

    @app.get("/api/{rest:path}", include_in_schema=False)
    def api_404(rest: str) -> None:
        raise HTTPException(status_code=404, detail=f"no such endpoint /api/{rest}")

    if static_dir is not None and static_dir.is_dir():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="ui")
    return app
