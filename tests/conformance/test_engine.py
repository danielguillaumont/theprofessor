"""BUILD_PLAN §8 conformance: the demo engine's path and cut results equal the server's.

The engine (``web/src/site/heist_engine.py``) runs here under CPython. ``web/scripts/
conformance.mjs`` runs the same file under Pyodide against the same expected answers.
"""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest
from scripts.site_data import EXPECTED, SNAPSHOT, conformance, dump, snapshot

ENGINE = Path(__file__).resolve().parents[2] / "web" / "src" / "site" / "heist_engine.py"


def _engine() -> ModuleType:
    spec = importlib.util.spec_from_file_location("heist_engine", ENGINE)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def expected() -> dict:  # type: ignore[type-arg]
    return json.loads(EXPECTED.read_text(encoding="utf-8"))


def test_site_data_is_current(expected: dict) -> None:  # type: ignore[type-arg]
    """The committed snapshot and server answers match what this code produces now."""
    snap = snapshot()
    assert SNAPSHOT.read_text(encoding="utf-8") == dump(snap)
    assert json.loads(json.dumps(conformance(snap))) == expected


def test_engine_matches_server_on_every_step(expected: dict) -> None:  # type: ignore[type-arg]
    engine = _engine()
    text = SNAPSHOT.read_text(encoding="utf-8")
    cases = expected["cases"]
    assert {c["chase"] for c in cases} == {"tokyo", "berlin", "palermo", "containment"}
    got = engine.run_sequences(text, [[s["fix"] for s in c["steps"][1:]] for c in cases])
    for case, steps in zip(cases, got, strict=True):
        assert len(steps) == len(case["steps"]) >= 2
        for want, have in zip(case["steps"], steps, strict=True):
            assert have["plan"] == want["plan"], (case["chase"], want["fix"])
            assert have["events"] == want["events"], (case["chase"], want["fix"])


def test_engine_reaches_containment_and_rejects_bad_fixes() -> None:
    engine = _engine()
    heist = engine.load(SNAPSHOT.read_text(encoding="utf-8"))
    cut = heist.plan()["containment"]
    assert cut["feasible"] and cut["edges"]
    for edge_id in cut["edges"]:
        heist.fix(edge_id)
    plan = heist.plan()
    assert all(r["contained"] for r in plan["routes"]) and plan["exposure"] == 0.0
    assert plan["containment"] == {"feasible": True, "edges": [], "cost": 0.0}
    with pytest.raises(ValueError, match="already fixed"):
        heist.fix(cut["edges"][0])
    with pytest.raises(ValueError, match="unknown edge"):
        heist.fix("nope")
    tz = next(e["id"] for e in heist.snap.edges if not e["interdictable"])
    with pytest.raises(ValueError, match="cannot be removed"):
        heist.fix(tz)
    for _ in cut["edges"]:
        heist.undo()
    with pytest.raises(ValueError, match="no fix to undo"):
        heist.undo()
    assert heist.plan()["containment"] == cut
