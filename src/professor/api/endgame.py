"""Budget solve with vetoes for a session: the Endgame and Lisbon views of the UI.

Each request is stateless: the session's priced graph, the requested budget, vetoes and owners
go into an in-memory planning state (the same one ``professor plan`` saves), which is solved
and turned into change tickets. Same request, same answer.

With ``robust`` set, the plan comes from robust mode (double oracle per sample, seed
:data:`ROBUST_SEED`), and the response adds each fix's stability and the nominal plan it
replaced.
"""

from professor.api.schemas import PlannedFixOut, RobustOut, SolveIn, SolveOut, TicketOut
from professor.api.session import Session
from professor.denver.view import build_view
from professor.lisbon.tickets import build_tickets
from professor.solver.problem import Plan, Problem
from professor.solver.robust import RobustResult, solve_robust
from professor.solver.veto import plan_with_vetoes
from professor.workspace import PlanState, Source, VetoRecord, Workspace, plan_record

ROBUST_SEED = 7
"""Seed of the robust-mode Latin hypercube, the same one bench/run.py uses."""


def _fixes(plan: Plan) -> list[PlannedFixOut]:
    return [PlannedFixOut(edge_id=f.edge_id, action=f.action, cost=f.cost) for f in plan.fixes]


def _robust_out(r: RobustResult) -> RobustOut:
    return RobustOut(
        samples=r.samples,
        seed=r.seed,
        swapped=r.plan.key() != r.nominal.key(),
        stability={k[0]: v for k, v in r.fix_stability().items()},
        nominal_fixes=_fixes(r.nominal),
        nominal_stability={k[0]: v for k, v in r.fix_stability(r.nominal).items()},
        mean_value=r.mean_value,
        worst_value=r.worst_value,
        nominal_mean_value=r.nominal_mean_value,
        nominal_worst_value=r.nominal_worst_value,
    )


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
    results: list[RobustResult] = []
    if body.robust:

        def robust(problem: Problem) -> Plan:
            r = solve_robust(problem, session.cards, samples=body.samples, seed=ROBUST_SEED)
            results.append(r)
            return r.plan

        plan = plan_with_vetoes(
            ws.graph, ws.starts, ws.personas, body.budget, ws.cards, ws.vetoes, robust
        )
        ws.state.plan = plan_record(plan)
    else:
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
        fixes=_fixes(plan),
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
        robust=_robust_out(results[-1]) if results else None,
    )
