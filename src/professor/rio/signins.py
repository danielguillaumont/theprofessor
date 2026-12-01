"""Import sign-in activity for Arturo (BUILD_PLAN §6.7) from a CSV file.

Expected columns: ``principal`` (object id or name, case-insensitive) and ``sign_ins`` (a
non-negative integer count for the export window). Extra columns are ignored. Rows naming
principals that are not in the graph are skipped and counted, never guessed.
"""

import csv
from dataclasses import dataclass
from pathlib import Path

from professor.errors import IngestError
from professor.graph import Graph


@dataclass(frozen=True, slots=True)
class SignIns:
    """Sign-in counts by node id, plus how many CSV rows matched nothing."""

    counts: dict[str, int]
    unmatched: int


def load_signins_csv(path: Path, graph: Graph) -> SignIns:
    """Read a sign-in activity CSV and resolve principals against ``graph``. O(rows + V)."""
    by_key: dict[str, str] = {}
    for node in graph.nodes():
        by_key[node.id.upper()] = node.id
        by_key.setdefault(node.name.upper(), node.id)
    counts: dict[str, int] = {}
    unmatched = 0
    try:
        with path.open(newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            fields = {f.strip().lower() for f in reader.fieldnames or []}
            if not {"principal", "sign_ins"} <= fields:
                raise IngestError(f"{path}: CSV needs 'principal' and 'sign_ins' columns")
            for line, row in enumerate(reader, start=2):
                clean = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
                try:
                    n = int(clean["sign_ins"])
                except ValueError as exc:
                    raise IngestError(f"{path}:{line}: sign_ins must be an integer") from exc
                if n < 0:
                    raise IngestError(f"{path}:{line}: sign_ins must be >= 0")
                node_id = by_key.get(clean["principal"].upper())
                if node_id is None:
                    unmatched += 1
                    continue
                counts[node_id] = counts.get(node_id, 0) + n
    except OSError as exc:
        raise IngestError(f"cannot read {path}: {exc}") from exc
    return SignIns(counts, unmatched)
