"""Import engagement results: which edges a red team confirmed or could not reproduce.

CSV columns: either ``edge_id,status`` or ``kind,src,dst,status`` (an optional ``note`` column
is ignored). ``status`` is ``confirmed`` or ``not_reproduced``. The import only annotates edges;
it never removes them, because "not reproduced" is evidence, not proof of absence.
"""

import csv
import io
from dataclasses import replace

from professor.errors import IngestError
from professor.graph import Graph, make_edge_id

_STATUS = {"confirmed": True, "not_reproduced": False}


def apply_engagement_csv(graph: Graph, text: str) -> Graph:
    """Return a copy of ``graph`` with ``Edge.confirmed`` set from the CSV. O(V + E + rows)."""
    reader = csv.DictReader(io.StringIO(text))
    fields = set(reader.fieldnames or [])
    if "status" not in fields or not ({"edge_id"} <= fields or {"kind", "src", "dst"} <= fields):
        raise IngestError("engagement CSV needs status plus edge_id or kind,src,dst columns")
    out = graph.copy()
    for line, row in enumerate(reader, start=2):
        status = (row.get("status") or "").strip().lower()
        if status not in _STATUS:
            raise IngestError(f"line {line}: status must be confirmed or not_reproduced")
        edge_id = (row.get("edge_id") or "").strip()
        if not edge_id:
            kind, src, dst = row["kind"].strip(), row["src"].strip(), row["dst"].strip()
            edge_id = make_edge_id(kind, src, dst)
            if not out.has_edge(edge_id):  # AD ids are stored upper-case
                edge_id = make_edge_id(kind, src.upper(), dst.upper())
        if not out.has_edge(edge_id):
            raise IngestError(f"line {line}: unknown edge {edge_id!r}")
        out.replace_edge(replace(out.edge(edge_id), confirmed=_STATUS[status]))
    return out
