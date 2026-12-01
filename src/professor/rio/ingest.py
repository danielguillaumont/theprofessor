"""Load one or more input files into a single :class:`Graph`.

Accepted inputs: SharpHound collection ``.json`` files (or a ``.zip`` of them), BloodHound CE
graph JSON, and OpenGraph JSON. Files are read from local disk only; nothing is fetched.
Files are processed in sorted path order so the result does not depend on argument order.
"""

import json
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from professor.errors import IngestError
from professor.graph import Graph
from professor.rio.builder import BuildStats, GraphBuilder
from professor.rio.ce_graph import is_ce_graph, parse_ce_graph
from professor.rio.opengraph import is_opengraph, parse_opengraph
from professor.rio.sharphound import is_sharphound, parse_sharphound


@dataclass(slots=True)
class IngestResult:
    """A built graph plus what happened while building it."""

    graph: Graph
    stats: BuildStats
    formats: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


def detect_format(doc: object) -> str:
    """Return ``"sharphound"``, ``"ce_graph"`` or ``"opengraph"``; raise if unknown."""
    if is_sharphound(doc):
        return "sharphound"
    if is_opengraph(doc):
        return "opengraph"
    if is_ce_graph(doc):
        return "ce_graph"
    raise IngestError("unrecognised input: expected SharpHound, BloodHound CE graph or OpenGraph")


def add_document(doc: Any, builder: GraphBuilder) -> str:
    """Parse one decoded JSON document into ``builder``; return its detected format."""
    fmt = detect_format(doc)
    if fmt == "sharphound":
        parse_sharphound(doc, builder)
    elif fmt == "opengraph":
        parse_opengraph(doc, builder)
    else:
        parse_ce_graph(doc, builder)
    return fmt


MAX_ZIP_MEMBER_BYTES = 4 << 30
"""Largest uncompressed JSON member read from a zip (4 GiB). Guards against zip bombs."""


def _decode(raw: bytes, label: str) -> Any:
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise IngestError(f"{label}: not valid UTF-8 JSON ({exc})") from exc
    except RecursionError as exc:
        raise IngestError(f"{label}: JSON nested too deeply") from exc


def _documents(path: Path) -> Iterator[tuple[str, Any]]:
    if not path.is_file():
        raise IngestError(f"input file not found: {path}")
    if path.suffix.lower() == ".zip":
        try:
            archive = zipfile.ZipFile(path)
        except zipfile.BadZipFile as exc:
            raise IngestError(f"{path}: not a valid zip file ({exc})") from exc
        with archive:
            for info in sorted(archive.infolist(), key=lambda i: i.filename):
                if not info.filename.lower().endswith(".json"):
                    continue
                if info.file_size > MAX_ZIP_MEMBER_BYTES:
                    raise IngestError(
                        f"{path}!{info.filename}: {info.file_size:,} bytes uncompressed is over "
                        f"the {MAX_ZIP_MEMBER_BYTES:,}-byte limit"
                    )
                try:
                    raw = archive.read(info)
                except (zipfile.BadZipFile, OSError) as exc:
                    raise IngestError(f"{path}!{info.filename}: unreadable ({exc})") from exc
                yield f"{path}!{info.filename}", _decode(raw, info.filename)
        return
    yield str(path), _decode(path.read_bytes(), str(path))


def load_documents(docs: Iterable[Any], *, include_non_traversable: bool = False) -> IngestResult:
    """Build a graph from already-decoded JSON documents (in the given order)."""
    builder = GraphBuilder()
    formats: dict[str, int] = {}
    for doc in docs:
        fmt = add_document(doc, builder)
        formats[fmt] = formats.get(fmt, 0) + 1
    graph, stats = builder.build(include_non_traversable=include_non_traversable)
    return IngestResult(graph, stats, formats, list(builder.warnings))


def load_files(
    paths: Iterable[str | Path], *, include_non_traversable: bool = False
) -> IngestResult:
    """Read and merge every input file. O(total input size)."""
    ordered = sorted(Path(p) for p in paths)
    if not ordered:
        raise IngestError("no input files given")
    docs = (doc for path in ordered for _, doc in _documents(path))
    return load_documents(docs, include_non_traversable=include_non_traversable)
