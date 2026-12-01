"""Denver commands: ``professor detections`` (Sigma rules, KQL) and ``professor export``.

Registered on the main Typer app by :func:`register`. Reads local files only.
"""

import os
import time
from pathlib import Path
from typing import Annotated

import typer

from professor.errors import ProfessorError


def detections(
    kql: Annotated[bool, typer.Option("--kql", help="Print each rule's KQL query.")] = False,
    kind: Annotated[
        str | None, typer.Option(help="Only the rule linked to this edge kind's cost card.")
    ] = None,
) -> None:
    """List the Sigma detections, the edge kinds they cover, and (with --kql) their KQL."""
    from professor.denver.sigma import load_rules, to_kql
    from professor.paths import default_cards_dir, default_detections_dir
    from professor.rio.cost_cards import load_card_set

    try:
        rules = load_rules(default_detections_dir())
        cards = load_card_set(default_cards_dir())
        kinds: dict[str, list[str]] = {}
        for card in sorted(cards.cards.values(), key=lambda c: c.edge_kind):
            if card.detection_rule:
                kinds.setdefault(card.detection_rule, []).append(card.edge_kind)
        if kind is not None:
            if kind not in cards.cards or not cards.cards[kind].detection_rule:
                raise ProfessorError(f"no detection rule is linked to edge kind {kind!r}")
            rules = [r for r in rules if r.path == cards.cards[kind].detection_rule]
        for r in rules:
            typer.echo(
                f"{r.path}  [{r.rule.level}] {r.title}\n"
                f"  covers: {', '.join(kinds.get(r.path, [])) or '-'}; table {r.table}; "
                f"ATT&CK {', '.join(r.techniques)}; samples +{len(r.positive)}/-{len(r.negative)}"
            )
            if kql:
                typer.echo("  " + to_kql(r).replace("\n", "\n  "))
    except ProfessorError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc


FORMATS = ("markdown", "attack-flow", "navigator")


def stix_time() -> str:
    """STIX timestamp: ``SOURCE_DATE_EPOCH`` when set (reproducible builds), else now (UTC)."""
    raw = os.environ.get("SOURCE_DATE_EPOCH")
    seconds = int(raw) if raw and raw.isdigit() else int(time.time())
    return time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(seconds))


def export(
    fmt: Annotated[
        str, typer.Argument(metavar="FORMAT", help="markdown, attack-flow or navigator.")
    ],
    out: Annotated[Path | None, typer.Option(help="Write here instead of stdout.")] = None,
    redact: Annotated[
        bool, typer.Option("--redact", help="Replace names and ids with stable pseudonyms.")
    ] = False,
    state: Annotated[Path, typer.Option(help="Planning state file.")] = Path("professor-plan.json"),
) -> None:
    """Export the saved plan as a Markdown report, an Attack Flow bundle or a Navigator layer."""
    from professor.denver.exports import dumps, to_attack_flow, to_markdown, to_navigator
    from professor.denver.view import build_view
    from professor.workspace import Workspace

    if fmt not in FORMATS:
        typer.echo(f"error: FORMAT must be one of {', '.join(FORMATS)}", err=True)
        raise typer.Exit(2)
    try:
        view = build_view(Workspace.load(state), redact=redact)
    except ProfessorError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from exc
    if fmt == "markdown":
        text = to_markdown(view)
    elif fmt == "attack-flow":
        text = dumps(to_attack_flow(view, stix_time()))
    else:
        text = dumps(to_navigator(view))
    if out is None:
        typer.echo(text, nl=False)
    else:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        typer.echo(f"Wrote {fmt} to {out}" + (" (redacted)" if redact else ""))


def register(app: typer.Typer) -> None:
    """Add the Denver commands to ``app``."""
    app.command()(detections)
    app.command()(export)
