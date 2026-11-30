"""Build the static demo site in docs/ (served by GitHub Pages from main /docs).

The monitor pages in docs/live/ are the unchanged monitor looks from tallyman/, with docs/live/replay.js loaded
first: it feeds each page from a recorded audit trail instead of the live agent. The agent itself never runs on
the site; it runs on your own computer.

usage: python demo/build_site.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE = ROOT / "docs" / "live"
LOOKS = {"studio": "monitor_studio.html", "mac": "monitor_mac.html", "ios": "monitor_ios.html", "classic": "monitor.html"}
TRACES = {"main": ROOT / "traces" / "audit-chain.jsonl", "kill": ROOT / "traces" / "kill-switch-audit-chain.jsonl"}


def main() -> None:
    LIVE.mkdir(parents=True, exist_ok=True)
    for look, src in LOOKS.items():
        html = (ROOT / "tallyman" / src).read_text(encoding="utf-8")
        i = html.lower().index("<head>") + len("<head>")
        html = html[:i] + '\n<script src="replay.js"></script>' + html[i:]  # before any of the page's own scripts
        (LIVE / f"{look}.html").write_text(html, encoding="utf-8")
    for name, path in TRACES.items():
        recs = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        (LIVE / f"{name}.json").write_text(json.dumps(recs, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"{name}: {len(recs)} records from {path.relative_to(ROOT)}")
    (ROOT / "docs" / ".nojekyll").write_text("")
    print(f"wrote {', '.join(f'docs/live/{k}.html' for k in LOOKS)}")


if __name__ == "__main__":
    main()
