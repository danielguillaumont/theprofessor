"""Command-line interface: ``professor ...``.

The CLI only reads and writes local files. It never connects to a target system.
"""

from collections import Counter
from pathlib import Path
from typing import Annotated

import typer

from professor import __version__
from professor.errors import ProfessorError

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


def main() -> None:
    """Entry point used by ``python -m professor``."""
    app()
