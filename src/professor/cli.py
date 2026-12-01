"""Command-line interface: ``professor ...``.

The CLI only reads and writes local files. It never connects to a target system.
"""

from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

from professor import __version__
from professor.errors import ProfessorError

if TYPE_CHECKING:
    from professor.arturo import Impact, Value
    from professor.solver.problem import Plan
    from professor.workspace import Workspace

app = typer.Typer(
    name="professor",
    help="Attack-path remediation planner for AD and Entra ID. Plans, never executes.",
    no_args_is_help=True,
)


@app.callback()
def _root() -> None:
    """Attack-path remediation planner for AD and Entra ID. Plans, never executes."""


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(__version__)


@app.command()
def scenario(
    name: Annotated[str, typer.Argument(help="Shipped scenario name (royal-mint) or YAML path.")],
    seed: Annotated[int | None, typer.Option(help="Override the scenario's seed.")] = None,
    out: Annotated[
        Path | None, typer.Option(help="Write SharpHound-format JSON files to this directory.")
    ] = None,
) -> None:
    """Generate a synthetic scenario and print a summary."""
    from professor.scenario import generate_documents, load_documents, load_spec, write_documents

    try:
        spec = load_spec(name)
        docs = generate_documents(spec, seed)
        graph = load_documents(docs).graph
    except ProfessorError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    used_seed = spec.seed if seed is None else seed
    typer.echo(f"{spec.title} ({spec.domain}), seed {used_seed}")
    typer.echo(f"  nodes: {graph.num_nodes}  edges: {graph.num_edges}")
    typer.echo(
        f"  tier zero: {len(graph.tier_zero_ids())}  principals: {len(graph.principal_ids())}"
    )
    kinds = Counter(e.kind for e in graph.edges())
    typer.echo("  edges by kind: " + ", ".join(f"{k}={v}" for k, v in sorted(kinds.items())))
    if out is not None:
        paths = write_documents(docs, out, f"{spec.name}-{used_seed}")
        typer.echo(f"  wrote {len(paths)} files to {out}")


@app.command()
def serve(
    host: Annotated[
        str, typer.Option(help="Interface to bind. Keep 127.0.0.1 unless you need LAN access.")
    ] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port to listen on.")] = 8000,
    ui: Annotated[
        Path | None, typer.Option(help="Built Heist Board directory (web/dist) to serve at /.")
    ] = None,
    allow_host: Annotated[
        list[str] | None,
        typer.Option(help="Extra Host header to accept besides localhost (repeatable)."),
    ] = None,
) -> None:
    """Run the API (and optionally the Heist Board UI)."""
    import uvicorn

    from professor.api import create_app

    app_ = create_app(static_dir=ui, allowed_hosts=allow_host or ())
    uvicorn.run(app_, host=host, port=port, log_level="info")


StateOpt = Annotated[Path, typer.Option("--state", help="Plan state file.")]
DEFAULT_STATE = Path("professor-plan.json")


def _fail(exc: ProfessorError) -> typer.Exit:
    typer.echo(f"error: {exc}", err=True)
    return typer.Exit(1)


def _label(ws: "Workspace", node_id: str) -> str:
    return ws.graph.node(node_id).name if ws.graph.has_node(node_id) else node_id


def _edge_text(ws: "Workspace", edge_id: str) -> str:
    e = ws.graph.edge(edge_id)
    return f"{_label(ws, e.src)} -[{e.kind}]-> {_label(ws, e.dst)}"


def _print_plan(ws: "Workspace", plan: "Plan") -> None:
    state = (
        "optimal"
        if plan.optimal
        else f"best found (gap {plan.gap:.2%})"
        if plan.gap
        else "best found"
    )
    typer.echo(
        f"Plan ({plan.solver}, {state}): spend {plan.spend:g} of {plan.budget:g} admin-hours"
    )
    if not plan.fixes:
        typer.echo("  no fixes")
    for f in plan.fixes:
        typer.echo(f"  {f.action:<6} {_edge_text(ws, f.edge_id)}  ({f.cost:g} h)  [{f.edge_id}]")
    for o in plan.outcomes:
        name = ws.personas.get(o.persona).name
        typer.echo(
            f"  {name:<8} " + ("contained" if o.cost is None else f"cheapest route {o.cost:.2f}")
        )


def _print_impact(ws: "Workspace", impact: "Impact") -> None:
    typer.echo(f"Arturo on {_edge_text(ws, impact.edge_id)}:")
    for est in impact.estimates:
        typer.echo(f"  {est.name:<20} {est.value!s:<8} [{est.label}; {est.basis}]")
    shown = ", ".join(_label(ws, n) for n in impact.affected[:10])
    more = f" (+{len(impact.affected) - 10} more)" if len(impact.affected) > 10 else ""
    if impact.affected:
        typer.echo(f"  affected: {shown}{more}")


@app.command()
def plan(
    files: Annotated[
        list[Path] | None, typer.Argument(help="BloodHound / SharpHound / OpenGraph files.")
    ] = None,
    budget: Annotated[float, typer.Option(help="Admin-hours available for fixes.")] = 8.0,
    scenario: Annotated[str | None, typer.Option(help="Plan a shipped scenario instead.")] = None,
    seed: Annotated[int | None, typer.Option(help="Scenario seed override.")] = None,
    solver: Annotated[str, typer.Option(help="exact or double-oracle.")] = "double-oracle",
    signins: Annotated[
        Path | None, typer.Option(help="Sign-in activity CSV for Arturo (principal,sign_ins).")
    ] = None,
    state: StateOpt = DEFAULT_STATE,
) -> None:
    """Plan the best fixes within a budget and save the planning state."""
    from professor.workspace import Workspace

    if solver not in ("exact", "double-oracle"):
        typer.echo("error: --solver must be exact or double-oracle", err=True)
        raise typer.Exit(2)
    try:
        ws = Workspace.create(
            budget=budget,
            scenario=scenario,
            seed=seed,
            files=list(files or []),
            solver=solver,  # type: ignore[arg-type]
            signins=signins,
        )
        result = ws.solve()
    except ProfessorError as exc:
        raise _fail(exc) from exc
    _print_plan(ws, result)
    ws.save(state)
    typer.echo(f"State saved to {state}")


@app.command()
def veto(
    edge_id: Annotated[str, typer.Argument(help="Edge id of the fix to reject.")],
    reason: Annotated[str, typer.Option(help="Why the fix cannot be made (logged).")],
    state: StateOpt = DEFAULT_STATE,
) -> None:
    """Reject a fix: lock the edge, log the reason, show Arturo's impact, re-solve."""
    from professor.workspace import Workspace

    try:
        ws = Workspace.load(state)
        impact = ws.impact(edge_id)
        result = ws.veto(edge_id, reason)
    except ProfessorError as exc:
        raise _fail(exc) from exc
    typer.echo(f"Vetoed {_edge_text(ws, edge_id)}: {reason}")
    _print_impact(ws, impact)
    if result.offer is not None:
        o = result.offer
        took = "taken by the new plan" if o.taken else "not worth the budget this time"
        typer.echo(
            f"Detection offered instead ({o.detection_cost:g} h, noise +{o.noise_uplift:g}"
            + (f", rule {o.rule}" if o.rule else "")
            + f"): {took}"
        )
    typer.echo(f"Objective {result.previous.objective:,.3f} -> {result.plan.objective:,.3f}")
    _print_plan(ws, result.plan)
    ws.save(state)


def _parse_value(raw: str) -> "Value":
    low = raw.lower()
    if low in ("true", "false"):
        return low == "true"
    for cast in (int, float):
        try:
            return cast(raw)
        except ValueError:
            pass
    return raw


@app.command()
def arturo(
    edge_id: Annotated[str, typer.Argument(help="Edge id to assess.")],
    set_: Annotated[
        list[str] | None, typer.Option("--set", help="Admin override, field=value (repeatable).")
    ] = None,
    state: StateOpt = DEFAULT_STATE,
) -> None:
    """Estimate what removing an edge would break (labelled estimates; admins may override)."""
    from professor.workspace import Workspace

    try:
        ws = Workspace.load(state)
        impact = ws.impact(edge_id)
        for item in set_ or []:
            field, sep, raw = item.partition("=")
            if not sep:
                raise ProfessorError(f"--set expects field=value, got {item!r}")
            impact = ws.override(edge_id, field.strip(), _parse_value(raw.strip()))
    except ProfessorError as exc:
        raise _fail(exc) from exc
    _print_impact(ws, impact)
    if set_:
        ws.save(state)


def _register_extra_commands() -> None:
    from professor import cli_denver, cli_lisbon

    cli_denver.register(app)
    cli_lisbon.register(app)


_register_extra_commands()


def main() -> None:
    """Entry point used by ``python -m professor``."""
    app()
