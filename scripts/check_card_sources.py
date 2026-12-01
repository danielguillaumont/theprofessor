"""Developer check: every cost-card source URL resolves (HTTP 200).

Run manually: ``uv run python scripts/check_card_sources.py``. It makes outbound HTTPS requests
to the cited documentation sites, so it is not part of the offline test suite.
"""

import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml


def main() -> int:
    root = Path(__file__).resolve().parents[1] / "cost_cards"
    urls: set[str] = set()
    for path in sorted(root.rglob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(doc, dict):
            urls.update(s["url"] for s in doc.get("sources", []))
    failures = 0
    for url in sorted(urls):
        req = urllib.request.Request(url, headers={"User-Agent": "professor-card-check"})
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                status = resp.status
        except urllib.error.HTTPError as exc:
            status = exc.code
        except urllib.error.URLError as exc:
            print(f"ERR  {url} ({exc.reason})")
            failures += 1
            continue
        if status != 200:
            failures += 1
        print(f"{status}  {url}")
    print(f"{len(urls)} urls, {failures} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
