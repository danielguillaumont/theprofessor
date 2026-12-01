import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from professor.cli import app
from professor.errors import ScenarioError
from professor.rio import load_files
from professor.scenario import generate, generate_documents, load_spec, write_documents
from professor.scenario.spec import ScenarioSpec


def test_royal_mint_shape() -> None:
    spec = load_spec("royal-mint")
    g = generate(spec)
    assert 250 <= g.num_nodes <= 350
    assert spec.domain.endswith(".TEST")
    assert len(g.tier_zero_ids()) >= 5
    kinds = {e.kind for e in g.edges()}
    for k in (
        "MemberOf",
        "AdminTo",
        "HasSession",
        "ForceChangePassword",
        "DCSync",
        "GPLink",
        "Contains",
        "AllowedToDelegate",
        "AllowedToAct",
        "SQLAdmin",
        "CanRDP",
    ):
        assert k in kinds


def test_same_seed_is_byte_identical_and_seed_matters() -> None:
    spec = load_spec("royal-mint")
    a = json.dumps(generate_documents(spec, 7), sort_keys=True)
    b = json.dumps(generate_documents(spec, 7), sort_keys=True)
    c = json.dumps(generate_documents(spec, 8), sort_keys=True)
    assert a == b
    assert a != c
    assert generate(spec, 7).edge_ids() == generate(spec, 7).edge_ids()


def test_round_trip_through_files(tmp_path: Path) -> None:
    spec = load_spec("royal-mint")
    paths = write_documents(generate_documents(spec), tmp_path, "rm")
    assert len(paths) == 6
    assert sorted(load_files(paths).graph.edge_ids()) == sorted(generate(spec).edge_ids())


def test_reserved_tld_is_enforced() -> None:
    doc = load_spec("royal-mint").model_dump()
    doc["domain"] = "corp.example.com"
    with pytest.raises(ValueError, match="synthetic domains"):
        ScenarioSpec.model_validate(doc)


def test_bad_scenarios_raise(tmp_path: Path) -> None:
    with pytest.raises(ScenarioError):
        load_spec("does-not-exist")
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: x\n")
    with pytest.raises(ScenarioError):
        load_spec(bad)


def test_cli_scenario(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        app, ["scenario", "royal-mint", "--seed", "7", "--out", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    assert "Royal Mint" in result.stdout and "seed 7" in result.stdout
    assert len(list(tmp_path.glob("royal-mint-7_*.json"))) == 6
    bad = CliRunner().invoke(app, ["scenario", "nope"])
    assert bad.exit_code == 1
