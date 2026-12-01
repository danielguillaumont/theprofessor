import shutil
from pathlib import Path

import pytest
import yaml

from professor.errors import CostCardError
from professor.graph import Edge, Graph, Node, with_super_sink
from professor.kinds import T0_ID
from professor.paths import default_cards_dir
from professor.rio.cost_cards import apply_cards, load_card_set, load_schema, parse_card

CARDS = default_cards_dir()


def test_shipped_cards_validate_and_cover_common_kinds() -> None:
    cs = load_card_set(CARDS)
    assert len(cs.cards) >= 15
    for kind in (
        "MemberOf",
        "GenericAll",
        "AdminTo",
        "HasSession",
        "DCSync",
        "ADCSESC1",
        "AZAddSecret",
        "AZHasRole",
        "SyncedToEntraUser",
    ):
        assert kind in cs.cards
    for card in cs.cards.values():
        assert len(card.rationale) >= 40
        assert card.sources and all(s.url.startswith("https://") for s in card.sources)
        if card.detectable:
            assert card.detection_cost > 0
    assert cs.version == "1.2.0"
    assert len(cs.hash) == 64


def test_every_card_file_validates_against_schema() -> None:
    schema = load_schema(CARDS)
    files = sorted(CARDS.glob("*/**/*.yaml"))
    assert files
    for path in files:
        parse_card(yaml.safe_load(path.read_text(encoding="utf-8")), schema, path.name)


def _copy(tmp_path: Path) -> Path:
    dst = tmp_path / "cards"
    shutil.copytree(CARDS, dst)
    return dst


def test_hash_is_stable_and_content_sensitive(tmp_path: Path) -> None:
    d = _copy(tmp_path)
    a = load_card_set(d).hash
    card = d / "ad" / "GenericAll.yaml"
    card.write_text(card.read_text(encoding="utf-8").replace("\n", "\r\n"), encoding="utf-8")
    assert load_card_set(d).hash == a  # line endings do not matter
    card.write_text(
        card.read_text(encoding="utf-8").replace("typical: 2,", "typical: 3,", 1), encoding="utf-8"
    )
    assert load_card_set(d).hash != a


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (
            lambda d: (d / "ad" / "GenericAll.yaml").write_text(
                (d / "ad" / "GenericAll.yaml")
                .read_text()
                .replace("low: 1, typical: 2", "low: 3, typical: 2")
            ),
            "low <= typical",
        ),
        (
            lambda d: shutil.copy(d / "ad" / "GenericAll.yaml", d / "ad" / "Other.yaml"),
            "file name must match",
        ),
        (
            lambda d: shutil.copy(d / "ad" / "GenericAll.yaml", d / "entra" / "GenericAll.yaml"),
            "duplicate",
        ),
        (lambda d: (d / "_cardset.yaml").write_text("version: 1\n"), "version"),
        (
            lambda d: (d / "ad" / "MemberOf.yaml").write_text(
                (d / "ad" / "MemberOf.yaml").read_text().split("sources:")[0] + "sources: []\n"
            ),
            "sources",
        ),
        (
            lambda d: (d / "_default.yaml").write_text((d / "ad" / "MemberOf.yaml").read_text()),
            "_default",
        ),
        (lambda d: (d / "_schema.json").write_text("{"), "schema"),
        (lambda d: (d / "ad" / "AdminTo.yaml").write_text("a: [\n"), "cannot read"),
    ],
)
def test_invalid_card_sets_raise(tmp_path: Path, mutation: object, message: str) -> None:
    d = _copy(tmp_path)
    assert callable(mutation)
    mutation(d)
    with pytest.raises(CostCardError, match=message):
        load_card_set(d)


def test_detectable_card_requires_detection_fields() -> None:
    schema = load_schema(CARDS)
    doc = yaml.safe_load((CARDS / "ad" / "GenericAll.yaml").read_text(encoding="utf-8"))
    del doc["noise_uplift"]
    with pytest.raises(CostCardError, match="noise_uplift"):
        parse_card(doc, schema)


def test_apply_cards_prices_edges_and_records_fallbacks() -> None:
    g = Graph()
    for n in ("a", "b", "c"):
        g.add_node(Node(n, ("User",), n, tier_zero=n == "c"))
    g.add_edge(Edge("GenericAll:a->b", "GenericAll", "a", "b"))
    g.add_edge(Edge("CustomKind:b->c", "CustomKind", "b", "c", locked=True))
    g = with_super_sink(g)
    cs = load_card_set(CARDS)
    priced, used = apply_cards(g, cs)
    ga = priced.edge("GenericAll:a->b")
    assert ga.cost == cs.cards["GenericAll"].typical_cost()
    assert ga.detectable and ga.removal_cost == cs.cards["GenericAll"].removal_cost
    custom = priced.edge("CustomKind:b->c")
    assert custom.cost == cs.default.typical_cost() and custom.locked
    assert used.fallback_kinds == frozenset({"CustomKind"})
    sink = priced.edge(f"TierZero:c->{T0_ID}")
    assert sink.cost.effort == 0 and not sink.removable
    assert cs.card_for("Nope") is cs.default
