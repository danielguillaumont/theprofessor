"""Sigma detections (BUILD_PLAN §3 Denver): load rules, test them on log samples, compile to KQL.

Rules live in ``detections/<area>/<name>.yml``. Each rule has a sibling
``<name>.samples.yml`` with ``positive`` and ``negative`` lists of log events (flat field ->
value maps). The events are synthetic and use the field names of the KQL table the rule
targets.

Rules are parsed by pySigma, and :func:`matches` walks pySigma's own parsed condition tree, so
samples are evaluated with the same reading of the rule that the KQL compiler uses. KQL comes
from pySigma's Kusto backend with the Azure Monitor pipeline (Microsoft Sentinel / Log
Analytics tables). The table is chosen from the rule's log source (:data:`TABLES`). Neither
step makes network calls (checked by ``tests/detections``).

Value semantics follow the Sigma specification: string matches are case-insensitive, ``*``/``?``
wildcards come from the ``contains``/``startswith``/``endswith`` modifiers, ``re`` is a
case-sensitive regular-expression search, and ``null`` matches a missing or empty field.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, cast

import yaml
from sigma.backends.kusto.kusto import KustoBackend
from sigma.collection import SigmaCollection
from sigma.conditions import (
    ConditionAND,
    ConditionFieldEqualsValueExpression,
    ConditionNOT,
    ConditionOR,
    ConditionValueExpression,
)
from sigma.exceptions import SigmaError
from sigma.pipelines.azuremonitor.azuremonitor import azure_monitor_pipeline
from sigma.rule import SigmaRule
from sigma.types import (
    SigmaBool,
    SigmaNull,
    SigmaNumber,
    SigmaRegularExpression,
    SigmaString,
    SpecialChars,
)

from professor.errors import DetectionError

Event = Mapping[str, Any]

#: (product, service) of a rule's log source -> Log Analytics table its KQL queries.
TABLES: dict[tuple[str, str], str] = {
    ("windows", "security"): "SecurityEvent",
    ("azure", "auditlogs"): "AuditLogs",
    ("azure", "activitylogs"): "AzureActivity",
}


@dataclass(frozen=True, slots=True)
class DetectionRule:
    """A Sigma rule with its repo-relative path and log samples."""

    path: str
    rule: SigmaRule
    positive: tuple[Event, ...]
    negative: tuple[Event, ...]

    @property
    def title(self) -> str:
        return str(self.rule.title)

    @property
    def rule_id(self) -> str:
        return str(self.rule.id)

    @property
    def table(self) -> str:
        return table_for(self.rule)

    @property
    def techniques(self) -> tuple[str, ...]:
        """ATT&CK technique ids from the rule's tags, e.g. ``T1003.006``."""
        out = []
        for tag in self.rule.tags:
            if tag.namespace == "attack" and re.fullmatch(r"t\d{4}(\.\d{3})?", tag.name):
                out.append(tag.name.upper())
        return tuple(out)


def table_for(rule: SigmaRule) -> str:
    """The KQL table for ``rule``'s log source. Raises :class:`DetectionError` if unsupported."""
    key = (str(rule.logsource.product), str(rule.logsource.service))
    if key not in TABLES:
        raise DetectionError(f"{rule.title}: unsupported log source {key}")
    return TABLES[key]


def load_rule(path: Path, root: Path) -> DetectionRule:
    """Load one rule and its ``.samples.yml`` sibling. O(size of the files)."""
    try:
        rule = SigmaRule.from_yaml(path.read_text(encoding="utf-8"))
    except (OSError, SigmaError) as exc:
        raise DetectionError(f"cannot load Sigma rule {path}: {exc}") from exc
    samples_path = path.with_name(path.stem + ".samples.yml")
    try:
        samples = yaml.safe_load(samples_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise DetectionError(f"cannot load samples for {path}: {exc}") from exc
    if not isinstance(samples, dict):
        raise DetectionError(f"{samples_path}: expected a mapping with positive/negative")
    positive, negative = samples.get("positive") or [], samples.get("negative") or []
    if not positive or not negative:
        raise DetectionError(f"{samples_path}: needs at least one positive and one negative event")
    for event in [*positive, *negative]:
        if not isinstance(event, dict):
            raise DetectionError(f"{samples_path}: every sample must be a field -> value map")
    return DetectionRule(
        path=path.relative_to(root.parent).as_posix(),
        rule=rule,
        positive=tuple(positive),
        negative=tuple(negative),
    )


def load_rules(directory: Path) -> list[DetectionRule]:
    """Every rule under ``directory`` (the ``detections/`` folder), sorted by path."""
    paths = sorted(p for p in directory.rglob("*.yml") if not p.name.endswith(".samples.yml"))
    rules = [load_rule(p, directory) for p in paths]
    ids = [r.rule_id for r in rules]
    if len(set(ids)) != len(ids):
        raise DetectionError("duplicate Sigma rule ids")
    return rules


# --- evaluation ---------------------------------------------------------------------------


def _string_regex(value: SigmaString) -> re.Pattern[str]:
    parts = []
    for part in value.s:
        if part is SpecialChars.WILDCARD_MULTI:
            parts.append(".*")
        elif part is SpecialChars.WILDCARD_SINGLE:
            parts.append(".")
        else:
            parts.append(re.escape(str(part)))
    return re.compile("".join(parts), re.IGNORECASE | re.DOTALL)


def _field_matches(actual: Any, value: Any) -> bool:
    if isinstance(value, SigmaNull):
        return actual is None or actual == ""
    if actual is None:
        return False
    if isinstance(value, SigmaNumber):
        try:
            return float(actual) == float(value.number)
        except (TypeError, ValueError):
            return False
    if isinstance(value, SigmaBool):
        return bool(actual) is value.boolean
    if isinstance(value, SigmaRegularExpression):
        return re.search(value.regexp, str(actual)) is not None
    if isinstance(value, SigmaString):
        return _string_regex(value).fullmatch(str(actual)) is not None
    raise DetectionError(f"unsupported Sigma value type {type(value).__name__}")


def _evaluate(node: Any, event: Event) -> bool:
    if isinstance(node, ConditionAND):
        return all(_evaluate(a, event) for a in node.args)
    if isinstance(node, ConditionOR):
        return any(_evaluate(a, event) for a in node.args)
    if isinstance(node, ConditionNOT):
        return not _evaluate(node.args[0], event)
    if isinstance(node, ConditionFieldEqualsValueExpression):
        return _field_matches(event.get(node.field), node.value)
    if isinstance(node, ConditionValueExpression):  # keyword: any field value matches
        return any(_field_matches(v, node.value) for v in event.values())
    raise DetectionError(f"unsupported Sigma condition node {type(node).__name__}")


def matches(rule: SigmaRule, event: Event) -> bool:
    """True when ``event`` satisfies any of ``rule``'s conditions. O(size of the condition)."""
    return any(_evaluate(c.parsed, event) for c in rule.detection.parsed_condition)


# --- compilation --------------------------------------------------------------------------


@cache
def _backend(table: str) -> KustoBackend:
    # The Kusto backend's constructor is unannotated; the cast keeps mypy strict elsewhere.
    return cast(KustoBackend, cast(Any, KustoBackend)(azure_monitor_pipeline(query_table=table)))


def to_kql(rule: DetectionRule) -> str:
    """Compile ``rule`` to one KQL query. Raises :class:`DetectionError` if pySigma cannot."""
    try:
        queries = _backend(rule.table).convert(SigmaCollection([rule.rule]))
    except SigmaError as exc:
        raise DetectionError(f"{rule.path}: cannot compile to KQL: {exc}") from exc
    if len(queries) != 1:
        raise DetectionError(f"{rule.path}: expected one KQL query, got {len(queries)}")
    return str(queries[0])
