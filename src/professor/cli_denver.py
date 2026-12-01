"""``professor detections`` (Denver): list the shipped Sigma rules and print their KQL.

Registered on the main Typer app by :func:`register`. Reads local files only.
"""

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


def register(app: typer.Typer) -> None:
    """Add the Denver commands to ``app``."""
    app.command()(detections)
