#!/usr/bin/env python3
"""Save a monitor's latest Markdown briefing into data/reports/<id>.md and update data/reports/index.json."""

from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description="Publish latest monitor report to data/reports/")
    ap.add_argument("--id", required=True, help="Monitor ID (e.g. nbis, gpu-rent, fedwatch, ai-credit)")
    ap.add_argument("--input", required=True, help="Path to generated markdown file")
    ap.add_argument("--issue-number", type=int, default=0, help="GitHub Issue number")
    ap.add_argument("--repo", default="NELP00/ibkr-portfolio-analyzer", help="owner/repo")
    ap.add_argument("--updated-at", default="", help="ISO-8601 UTC timestamp (defaults to now)")
    args = ap.parse_args()

    mon_id = args.id.strip().lower()
    reports_dir = Path("data/reports")
    reports_dir.mkdir(parents=True, exist_ok=True)

    md_text = Path(args.input).read_text(encoding="utf-8")
    (reports_dir / f"{mon_id}.md").write_text(md_text, encoding="utf-8")

    index_path = reports_dir / "index.json"
    index: dict = {}
    if index_path.exists():
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
        except Exception:
            index = {}

    updated_at = args.updated_at.strip() or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    issue_num = args.issue_number or index.get(mon_id, {}).get("issueNumber")
    issue_url = (
        f"https://github.com/{args.repo}/issues/{issue_num}"
        if issue_num
        else f"https://github.com/{args.repo}/issues"
    )

    index[mon_id] = {
        "issueNumber": issue_num,
        "issueUrl": issue_url,
        "updatedAt": updated_at,
    }
    index_path.write_text(json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Published data/reports/{mon_id}.md (issue #{issue_num})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
