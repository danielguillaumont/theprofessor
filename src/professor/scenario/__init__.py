"""Seeded synthetic scenarios (Royal Mint, Bank of Spain)."""

import json
from pathlib import Path
from typing import Any

from professor.graph import Graph
from professor.rio.ingest import load_documents
from professor.scenario.generator import generate_documents
from professor.scenario.spec import ScenarioSpec, load_spec

__all__ = [
    "ScenarioSpec",
    "generate",
    "generate_documents",
    "load_documents",
    "load_spec",
    "write_documents",
]


def generate(spec: ScenarioSpec, seed: int | None = None) -> Graph:
    """Generate the scenario and ingest it through Rio. Deterministic in ``(spec, seed)``."""
    return load_documents(generate_documents(spec, seed)).graph


def write_documents(docs: list[dict[str, Any]], out_dir: str | Path, prefix: str) -> list[Path]:
    """Write documents as ``<prefix>_<type>.json`` files; return the paths.

    SharpHound documents are named by their ``meta.type``; an OpenGraph tenant document is
    written as ``<prefix>_entra.json``.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for doc in docs:
        kind = doc["meta"]["type"] if "meta" in doc else "entra"
        path = out / f"{prefix}_{kind}.json"
        path.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        paths.append(path)
    return paths
