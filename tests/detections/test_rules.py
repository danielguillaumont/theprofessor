"""BUILD_PLAN §8: every Sigma rule fires on all its positive samples and none of its negatives.

Also: every rule compiles to KQL without network access, carries ATT&CK tags and references,
and is linked from at least one cost card, and every detectable card links to a real rule.
"""

import re
import socket
from collections.abc import Iterator
from typing import Any

import pytest
from sigma.rule import SigmaRule

from professor.denver.sigma import DetectionRule, load_rules, matches, to_kql
from professor.errors import DetectionError
from professor.paths import default_cards_dir, default_detections_dir
from professor.rio.cost_cards import load_card_set

RULES = load_rules(default_detections_dir())


@pytest.fixture
def no_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    def blocked(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    yield


def test_rules_exist() -> None:
    assert len(RULES) >= 20


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.path)
def test_samples(rule: DetectionRule) -> None:
    for i, event in enumerate(rule.positive):
        assert matches(rule.rule, event), f"positive sample {i} not detected"
    for i, event in enumerate(rule.negative):
        assert not matches(rule.rule, event), f"negative sample {i} detected"


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.path)
def test_compiles_to_kql_offline(rule: DetectionRule, no_network: None) -> None:
    kql = to_kql(rule)
    assert kql.startswith(rule.table + "\n| where ")


@pytest.mark.parametrize("rule", RULES, ids=lambda r: r.path)
def test_metadata(rule: DetectionRule) -> None:
    assert rule.techniques, "needs an ATT&CK technique tag"
    assert rule.rule.references and rule.rule.falsepositives
    assert rule.rule.level is not None and rule.rule.description


def test_samples_are_synthetic() -> None:
    domain = re.compile(r"\b[a-z0-9-]+\.(com|net|org|local|corp|lan|io)\b", re.IGNORECASE)
    for rule in RULES:
        for event in [*rule.positive, *rule.negative]:
            for value in event.values():
                assert not domain.search(str(value)), f"{rule.path}: non-synthetic name {value}"


def test_cards_and_rules_link_both_ways() -> None:
    cards = load_card_set(default_cards_dir())
    paths = {r.path for r in RULES}
    linked = set()
    for card in cards.cards.values():
        if card.detectable:
            assert card.detection_rule in paths, f"{card.edge_kind}: no rule"
            linked.add(card.detection_rule)
        else:
            assert card.detection_rule is None
    assert linked == paths, f"rules no card uses: {sorted(paths - linked)}"


def _rule(detection: str) -> SigmaRule:
    return SigmaRule.from_yaml(
        "title: t\nlogsource: {product: windows, service: security}\ndetection:\n" + detection
    )


def test_matcher_semantics() -> None:
    r = _rule(
        "  sel:\n    Name|endswith: '\\cmd.exe'\n    Cmd|contains|all: [a, b]\n"
        "  other:\n    Tag|re: '^x\\d$'\n  empty:\n    Gone: null\n"
        "  condition: (sel or other) and empty\n"
    )
    assert matches(r, {"Name": "C:\\WINDOWS\\CMD.EXE", "Cmd": "b then a"})
    assert not matches(r, {"Name": "C:\\cmd.exe", "Cmd": "only a"})
    assert matches(r, {"Tag": "x7"}) and not matches(r, {"Tag": "X7"})
    assert not matches(r, {"Tag": "x7", "Gone": "here"})
    assert matches(r, {"Tag": "x7", "Gone": ""})
    num = _rule("  sel:\n    EventID: [4624, 4625]\n    Name: 'a?c'\n  condition: sel\n")
    assert matches(num, {"EventID": "4625", "Name": "abc"})
    assert not matches(num, {"EventID": 4626, "Name": "abc"})
    assert not matches(num, {"EventID": 4624, "Name": "abbc"})
    kw = _rule("  keywords: ['*mimikatz*']\n  condition: keywords\n")
    assert matches(kw, {"CommandLine": "run Mimikatz.exe"}) and not matches(kw, {"x": "y"})


def test_bad_rule_files(tmp_path: Any) -> None:
    root = tmp_path / "detections"
    (root / "ad").mkdir(parents=True)
    rule = root / "ad" / "r.yml"
    rule.write_text(
        "title: t\nlogsource: {product: windows, service: security}\n"
        "detection:\n  sel:\n    EventID: 1\n  condition: sel\n",
        encoding="utf-8",
    )
    with pytest.raises(DetectionError):  # no samples file
        load_rules(root)
    (root / "ad" / "r.samples.yml").write_text("positive: [{EventID: 1}]\n", encoding="utf-8")
    with pytest.raises(DetectionError):  # no negatives
        load_rules(root)
    (root / "ad" / "r.samples.yml").write_text(
        "positive: [{EventID: 1}]\nnegative: [{EventID: 2}]\n", encoding="utf-8"
    )
    loaded = load_rules(root)
    assert [r.path for r in loaded] == ["detections/ad/r.yml"] and loaded[
        0
    ].table == "SecurityEvent"
    rule.write_text(rule.read_text().replace("windows", "linux"), encoding="utf-8")
    with pytest.raises(DetectionError):
        to_kql(load_rules(root)[0])


def test_cli_detections() -> None:
    from typer.testing import CliRunner

    from professor.cli import app

    runner = CliRunner()
    r = runner.invoke(app, ["detections", "--kind", "DCSync", "--kql"])
    assert r.exit_code == 0, r.output
    assert "dcsync_replication_by_non_dc.yml" in r.output and "SecurityEvent" in r.output
    assert "EventID == 4662" in r.output
    r = runner.invoke(app, ["detections"])
    assert r.exit_code == 0 and r.output.count("covers:") == len(RULES)
    assert runner.invoke(app, ["detections", "--kind", "MemberOf"]).exit_code == 1
