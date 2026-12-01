"""Command-line interface: ``professor ...``.

The CLI only reads and writes local files. It never connects to a target system.
"""

import typer

from professor import __version__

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


def main() -> None:
    """Entry point used by ``python -m professor``."""
    app()
