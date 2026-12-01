"""Phase 1 gate: compare The Professor's reachability and paths with BloodHound CE.

This is a benchmark tool, not part of the product. It talks only to a BloodHound CE instance
on the local machine (default ``http://127.0.0.1:8080``) that the operator started with Docker,
and it never contacts any directory or target system. The CE admin secret is read from the
``BHCE_SECRET`` environment variable and is never written anywhere.

Steps:
  1. upload a SharpHound collection zip to CE and wait for CE's analysis to finish;
  2. ask CE's own shortest-path endpoint, with the relationship filter CE's UI uses for
     pathfinding, for every enabled user/computer and every Tier Zero node, whether a path
     exists and how many hops it has;
  3. export CE's post-processed graph and run our Moscow pipeline on it (comparison A);
  4. ingest the raw zip with our Rio parser and run Moscow on that (comparison B);
  5. write full results to ``private/`` (may contain names; never committed) and print an
     aggregate summary with counts only.

Usage:
  BHCE_SECRET=... uv run python bench/bhce_compare.py private/ce-sample/ad_sampledata.zip
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path
from typing import Any

from professor.graph import Edge, Graph
from professor.kinds import T0_ID, TIER_ZERO_EDGE_KIND, TRAVERSABLE_KINDS
from professor.moscow import contract_memberof_chains, prune_to_tier_zero
from professor.moscow.view import WeightedView
from professor.rio import load_documents, load_files

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "private" / "gate-phase1"


class CE:
    """Minimal client for a local BloodHound CE API."""

    def __init__(self, base: str) -> None:
        host = urllib.parse.urlparse(base).hostname
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise SystemExit("refusing to talk to a non-local BloodHound CE instance")
        self.base = base.rstrip("/")
        self.token = ""

    def call(
        self, method: str, path: str, body: bytes | None = None, ctype: str = "application/json"
    ) -> Any:
        req = urllib.request.Request(self.base + path, data=body, method=method)
        req.add_header("Content-Type", ctype)
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        for attempt in range(12):
            try:
                with urllib.request.urlopen(req, timeout=300) as resp:
                    raw = resp.read()
                return json.loads(raw) if raw else None
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    return None
                if exc.code == 429:  # CE rate limit: back off and retry
                    time.sleep(float(exc.headers.get("Retry-After") or 2 ** min(attempt, 5)))
                    continue
                raise SystemExit(f"{method} {path}: HTTP {exc.code}") from exc
        raise SystemExit(f"{method} {path}: still rate limited after retries")

    def login(self, secret: str) -> None:
        body = json.dumps({"login_method": "secret", "username": "admin", "secret": secret})
        self.token = self.call("POST", "/api/v2/login", body.encode())["data"]["session_token"]

    def upload(self, zip_path: Path) -> None:
        job = self.call("POST", "/api/v2/file-upload/start", b"{}")["data"]["id"]
        self.call("POST", f"/api/v2/file-upload/{job}", zip_path.read_bytes(), "application/zip")
        self.call("POST", f"/api/v2/file-upload/{job}/end", b"{}")

    def wait_for_analysis(self, since: float, timeout: float = 1800) -> None:
        start = time.time()
        while time.time() - start < timeout:
            jobs = self.call("GET", "/api/v2/file-upload?sort_by=-id&limit=1")["data"]
            status = self.call("GET", "/api/v2/datapipe/status")["data"]
            done = jobs and jobs[0].get("status") in (2, 8)  # complete, partially complete
            last = status.get("last_complete_analysis_at") or ""
            if done and status.get("status") == "idle" and last and _ts(last) > since:
                return
            time.sleep(5)
        raise SystemExit("timed out waiting for BloodHound CE analysis")

    def cypher(self, query: str) -> dict[str, Any]:
        body = json.dumps({"query": query, "include_properties": True}).encode()
        res = self.call("POST", "/api/v2/graphs/cypher", body)
        return res["data"] if res else {"nodes": {}, "edges": []}

    def shortest_hops(self, start: str, end: str) -> int | None:
        kinds = "in:" + ",".join(sorted(TRAVERSABLE_KINDS))  # the filter CE's UI sends
        q = urllib.parse.urlencode(
            {"start_node": start, "end_node": end, "relationship_kinds": kinds}
        )
        res = self.call("GET", f"/api/v2/graphs/shortest-path?{q}")
        if not res or not res.get("data", {}).get("edges"):
            return None
        return path_length(res["data"], start, end)


def path_length(data: dict[str, Any], start: str, end: str) -> int | None:
    """Hop count from ``start`` to ``end`` inside a CE shortest-path response.

    CE returns the union of *all* shortest paths, so the edge count overstates the length when
    several shortest paths exist; a BFS inside the returned subgraph gives the true length.
    """
    key_of = {str(n.get("objectId", "")).upper(): k for k, n in data["nodes"].items()}
    src, dst = key_of.get(start.upper()), key_of.get(end.upper())
    if src is None or dst is None:
        return None
    adj: dict[str, list[str]] = {}
    for e in data["edges"]:
        adj.setdefault(str(e["source"]), []).append(str(e["target"]))
    dist, frontier = {src: 0}, [src]
    while frontier:
        nxt = []
        for u in frontier:
            for v in adj.get(u, []):
                if v not in dist:
                    dist[v] = dist[u] + 1
                    nxt.append(v)
        frontier = nxt
    return dist.get(dst)


def _ts(value: str) -> float:
    from datetime import datetime

    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def hop_weight(edge: Edge) -> float:
    """One per original edge; zero for the virtual sink edge."""
    if edge.kind == TIER_ZERO_EDGE_KIND:
        return 0.0
    return float(len(edge.members) or 1)


def our_hops(graph: Graph, starts: list[str]) -> dict[str, int | None]:
    """Hops from each start to its nearest Tier Zero node via the full Moscow pipeline."""
    pruned = prune_to_tier_zero(graph)
    kept = [s for s in starts if pruned.has_node(s)]
    con = contract_memberof_chains(pruned, protected=kept).graph
    view = WeightedView(con, hop_weight)
    t0 = view.node_index(T0_ID)
    out: dict[str, int | None] = {s: None for s in starts}
    for s in kept:
        found = view.dijkstra([view.node_index(s)], t0)
        out[s] = None if found is None else int(found[0])
    return out


def starts_of(graph: Graph) -> list[str]:
    """Enabled users and computers that are not Tier Zero."""
    return [
        n.id
        for n in graph.nodes()
        if n.kind in ("User", "Computer") and n.enabled and not n.tier_zero
    ]


def compare(name: str, ce: dict[str, int | None], ours: dict[str, int | None]) -> dict[str, Any]:
    common = sorted(set(ce) & set(ours))
    reach_ce = {s for s in common if ce[s] is not None}
    reach_us = {s for s in common if ours[s] is not None}
    hop_diff = [s for s in sorted(reach_ce & reach_us) if ce[s] != ours[s]]
    return {
        "comparison": name,
        "principals_compared": len(common),
        "ce_reaching_tier_zero": len(reach_ce),
        "ours_reaching_tier_zero": len(reach_us),
        "reachability_mismatches": sorted(reach_ce ^ reach_us),
        "hop_length_mismatches": hop_diff,
        "match": not (reach_ce ^ reach_us) and not hop_diff,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("zip", type=Path)
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--skip-upload", action="store_true")
    args = ap.parse_args()
    secret = os.environ.get("BHCE_SECRET")
    if not secret:
        raise SystemExit("set BHCE_SECRET to the local BloodHound CE admin secret")
    OUT.mkdir(parents=True, exist_ok=True)

    ce = CE(args.url)
    ce.login(secret)
    version = ce.call("GET", "/api/version")["data"]
    if not args.skip_upload:
        t = time.time()
        ce.upload(args.zip)
        ce.wait_for_analysis(t)

    exported = ce.cypher("MATCH (a)-[r]->(b) RETURN a, r, b")
    lone = ce.cypher("MATCH (n) WHERE NOT (n)--() RETURN n")
    exported["nodes"].update(lone["nodes"])
    (OUT / "ce_graph.json").write_text(json.dumps(exported), encoding="utf-8")
    ce_graph = load_documents([exported]).graph
    ours_graph = load_files([args.zip]).graph

    starts = starts_of(ce_graph)
    t0_targets = ce_graph.tier_zero_ids()
    cache = OUT / "ce_hops.json"
    ce_hops: dict[str, int | None] = (
        json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    )
    for s in starts:
        if s in ce_hops:
            continue
        best: int | None = None
        for t in t0_targets:
            h = ce.shortest_hops(s, t)
            if h is not None and (best is None or h < best):
                best = h
        ce_hops[s] = best
        cache.write_text(json.dumps(ce_hops), encoding="utf-8")  # resume point

    result = {
        "bloodhound_ce": version,
        "dataset": args.zip.name,
        "ce_graph": {
            "nodes": ce_graph.num_nodes,
            "edges": ce_graph.num_edges,
            "tier_zero": len(t0_targets),
        },
        "ours_raw_ingest": {
            "nodes": ours_graph.num_nodes,
            "edges": ours_graph.num_edges,
            "tier_zero": len(ours_graph.tier_zero_ids()),
        },
        "A": compare("Moscow on CE post-processed graph", ce_hops, our_hops(ce_graph, starts)),
        "B": compare(
            "Rio raw ingest + Moscow",
            ce_hops,
            our_hops(ours_graph, [s for s in starts if ours_graph.has_node(s)]),
        ),
        "tier_zero_only_in_ce": sorted(set(t0_targets) - set(ours_graph.tier_zero_ids())),
        "tier_zero_only_in_ours": sorted(set(ours_graph.tier_zero_ids()) - set(t0_targets)),
        "edge_kinds_ce": dict(Counter(e.kind for e in ce_graph.edges())),
        "edge_kinds_ours": dict(Counter(e.kind for e in ours_graph.edges())),
        "edges_only_in_ce_by_kind": dict(
            Counter(e.kind for e in ce_graph.edges() if not ours_graph.has_edge(e.id))
        ),
        "edges_only_in_ours_by_kind": dict(
            Counter(e.kind for e in ours_graph.edges() if not ce_graph.has_edge(e.id))
        ),
        "hops": {s: [ce_hops[s]] for s in starts},
    }
    (OUT / "result.json").write_text(json.dumps(result, indent=1, sort_keys=True), encoding="utf-8")
    summary = {k: v for k, v in result.items() if k != "hops"}
    for key in ("A", "B"):
        summary[key] = {k: (len(v) if isinstance(v, list) else v) for k, v in result[key].items()}
    for key in ("tier_zero_only_in_ce", "tier_zero_only_in_ours"):
        summary[key] = len(result[key])
    print(json.dumps(summary, indent=1, sort_keys=True))
    return 0 if result["A"]["match"] else 1


if __name__ == "__main__":
    sys.exit(main())
