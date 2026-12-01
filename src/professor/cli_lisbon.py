"""Lisbon command: ``professor tickets`` (change tickets for the saved plan).

Registered on the main Typer app by :func:`register`. Reads and writes local files only.
"""

from pathlib import Path
from typing import Annotated

import typer

from professor.errors import ProfessorError

FORMATS = ("text", "markdown", "csv")


def tickets(
    fmt: Annotated[str, typer.Option("--format", help="text, markdown or csv.")] = "text",
    assign: Annotated[
        list[str] | None,
        typer.Option(help="Record an owner: EDGE_ID=OWNER (repeatable; saved in the state)."),
    ] = None,
    redact: Annotated[
        bool, typer.Option("--redact", help="Replace names and ids with stable pseudonyms.")
    ] = False,
    out: Annotated[Path | None, typer.Option(help="Write here instead of stdout.")] = None,
    state: Annotated[Path, typer.Option(help="Planning state file.")] = Path("professor-plan.json"),
) -> None:
    """Change tickets for every planned and vetoed fix: owner, reason, impact, detection."""
    from professor.lisbon.tickets import tickets_for, to_csv, to_markdown
    from professor.workspace import Workspace

    if fmt not in FORMATS:
        typer.echo(f"error: --format must be one of {', '.join(FORMATS)}", err=True)
        raise typer.Exit(2)
    try:
        ws = Workspace.load(state)
        for item in assign or []:
            edge_id, sep, owner = item.partition("=")
            if not sep:
                raise ProfessorError(f"--assign expects EDGE_ID=OWNER, got {item!r}")
            ws.assign(edge_id.strip(), owner)
        found = tickets_for(ws, redact=redact)
    except ProfessorError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    if assign:
        ws.save(state)
    if fmt == "csv":
        text = to_csv(found)
    elif fmt == "markdown":
        text = to_markdown(found)
    else:
        lines = []
        for t in found:
            cost = "" if t.cost is None else f", {t.cost:g} h"
            lines += [
                f"{t.key} [{t.status}{cost}] {t.title}",
                f"  owner: {t.owner} ({t.owner_label})",
                f"  why:   {t.reason}",
            ]
            if t.rule:
                lines.append(f"  rule:  {t.rule}")
        text = "\n".join(lines or ["No changes planned."]) + "\n"
    if out is None:
        typer.echo(text, nl=False)
    else:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        typer.echo(f"Wrote {len(found)} ticket(s) to {out}")


def register(app: typer.Typer) -> None:
    """Add the Lisbon commands to ``app``."""
    app.command()(tickets)
