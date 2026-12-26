---
name: market-monitor-dev
description: Build, extend, or debug automated daily market monitors in scripts/ and .github/workflows/ while preserving zero-dependency Python 3.12 stdlib, report publishing, and GitHub Actions conventions.
---

# Market Monitor Development Runbook

Use this skill when adding a new daily market monitor, modifying an existing `scripts/monitor_*.py` script, or updating `.github/workflows/*-daily-monitor.yml`.

## Architecture Contract

1. **Zero External Dependencies**
   - Every script in `scripts/` MUST run on stock Python 3.12 (`urllib.request`, `json`, `csv`, `re`, `xml.etree.ElementTree`, `datetime`, `pathlib`).
   - Do not add `pip install` steps to workflows unless explicitly requested by the user.

2. **Graceful Degradation**
   - Public market data sources (Finviz, OptionCharts, SEC EDGAR, Treasury, RSS) can rate-limit or momentarily fail.
   - Wrap each independent data source in `try/except`, log `[warn] ...` to `sys.stderr`, and still emit a valid Markdown report with all available sections.

3. **Report Publishing Contract**
   - Output Markdown with `--output <path>` and timestamps in **Hong Kong Time (HKT / UTC+8)**.
   - Publish to `data/reports/<id>.md` and update `data/reports/index.json` using `scripts/publish_report.py`.
   - Never rely on client-side GitHub REST API calls from `web/`; the dashboard reads `raw.githubusercontent.com/.../main/data/reports/`.

4. **SVG Trend Charts & CSV History**
   - When tracking time-series metrics (like `gpu-rent-history.csv` or `ai-credit-history.csv`), append idempotently by date (replace today's row if re-run) and generate self-contained SVG charts under `data/` using pure Python string formatting.

5. **GitHub Actions Schedule & Commits**
   - Stagger cron schedules between `22:00` and `22:45 UTC` (`06:00–06:45 HKT`) so workflows don't race on `git push`.
   - Always run `git pull --rebase origin main` before `git push` and include `[skip ci]` in automated data commit messages.

## Verification Checklist

- [ ] `python3 -m py_compile scripts/*.py` passes.
- [ ] `python3 scripts/<monitor>.py --help` runs cleanly without external packages.
- [ ] Unit tests in `tests/` pass (`python3 -m unittest discover -s tests -p "test_*.py" -v`).
- [ ] No API keys or secrets are logged or written into `data/reports/`.
