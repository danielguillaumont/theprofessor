"""Budget solve with vetoes for a session: the Endgame and Lisbon views of the UI.

Each request is stateless: the session's priced graph, the requested budget, vetoes and owners
go into an in-memory planning state (the same one ``professor plan`` saves), which is solved
and turned into change tickets. Same request, same answer.
"""

from professor.api.schemas import PlannedFixOut, SolveIn, SolveOut, TicketOut
from professor.api.session import Session
from professor.denver.view import build_view
from professor.lisbon.tickets import build_tickets
from professor.workspace import PlanState, Source, VetoRecord, Workspace


def solve_session(session: Session, body: SolveIn) -> SolveOut:
    """Solve ``session`` at ``body.budget`` with ``body.vetoes``; return plan and tickets."""
    state = PlanState(
        source=Source(scenario=session.scenario, seed=session.seed),
        budget=body.budget,
        solver=body.solver,
        card_set_version=session.cards.version,
        card_set_hash=session.cards.hash,
        personas_version=session.personas.version,
        vetoes=[VetoRecord(edge_id=v.edge_id, reason=v.reason) for v in body.vetoes],
    )
    ws = Workspace(state, session.full, session.cards, session.personas)
    for edge_id, owner in body.owners.items():
        ws.assign(edge_id, owner)
    plan = ws.solve()
    view = build_view(ws)
    ids = [f.edge_id for f in plan.fixes] + [v.edge_id for v in body.vetoes]
    tickets = build_tickets(view, ids, ws.state.owners)
    return SolveOut(
        budget=body.budget,
        spend=plan.spend,
        solver=plan.solver,
        optimal=plan.optimal,
        objective=plan.objective,
        fixes=[PlannedFixOut(edge_id=f.edge_id, action=f.action, cost=f.cost) for f in plan.fixes],
        exposure_before=view.exposure_before,
        exposure_after=view.exposure_after,
        cheapest_before={r.persona: r.before_cost for r in view.routes},
        cheapest_after={r.persona: r.after_cost for r in view.routes},
        tickets=[
            TicketOut(
                key=t.key,
                status=t.status,
                action=t.action,
                title=t.title,
                edge_id=edge_id,
                edge_kind=t.edge.kind,
                src=t.edge.src.name,
                dst=t.edge.dst.name,
                cost=t.cost,
                owner=t.owner,
                owner_label=t.owner_label,
                reason=t.reason,
                rule=t.rule,
                arturo=t.arturo,
            )
            for t, edge_id in zip(tickets, ids, strict=True)
        ],
    )
