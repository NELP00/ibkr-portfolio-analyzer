---
name: market-monitor-dev
description: Build, extend, or debug automated daily market monitors in scripts/ and .github/workflows/ while preserving zero-dependency Python 3.12 stdlib, report publishing, .gitignore CSV allowlisting, and GitHub Actions conventions.
---

# Market Monitor Development Runbook

Use this skill when adding a new daily market monitor, modifying an existing `scripts/monitor_*.py` script, or updating `.github/workflows/*-daily-monitor.yml`. Pair it with `free-market-data-sources` before picking APIs, `institutional-report-auditor` before shipping, and `dashboard-wire-and-deploy` when exposing a new monitor on `https://daily-market-monitors.cloud.run`.

## Architecture Contract

1. **Zero External Dependencies**
   - Every script in `scripts/` MUST run on stock Python 3.12 (`urllib.request`, `json`, `csv`, `re`, `statistics`, `xml.etree.ElementTree`, `datetime`, `pathlib`).
   - Do not add `pip install` steps to workflows unless explicitly requested by the user.

2. **Verified Free Data & Graceful Degradation**
   - Consult `free-market-data-sources` before adding any HTTP endpoint (never rely on Yahoo Finance 429s, Stooq bot blocks, FRED timeouts, or mixed stock+ETF Finviz queries).
   - Wrap each independent data source in `try/except`, log `[warn] ...` to `sys.stderr`, and still emit a valid Markdown report with all available sections.

3. **Report Publishing & Cross-Layer Markdown Contract**
   - Output Markdown with `--output <path>` and timestamps in **Hong Kong Time (HKT / UTC+8)**.
   - Publish to `data/reports/<id>.md` and update `data/reports/index.json` using `scripts/publish_report.py`.
   - Preserve exact summary lines/table headers parsed by `web/server.js` (`extractSummaryMetrics`), or coordinate regex updates in the same PR.

4. **SVG Trend Charts, CSV History & `.gitignore` Allowlisting**
   - Append to `data/<id>-history.csv` idempotently by date (replace today's row on re-run) and generate self-contained dark-theme SVGs under `data/<id>-trend.svg` using pure Python string formatting.
   - **CRITICAL:** Root `.gitignore` ignores `*.csv` by default — always add `!data/<id>-history.csv` to `.gitignore` when introducing a new history CSV.

5. **GitHub Actions Schedule & Commits**
   - Stagger cron schedules between `22:00` and `22:45 UTC` (`06:00–06:45 HKT`) so workflows don't race on `git push` (current slots: `22:00` Stocks, `22:20` GPU Rent, `22:25` FedWatch, `22:30` AI Credit, `22:35` Positioning, `22:40` Cybersecurity).
   - Always run `git pull --rebase origin main` before `git push` and include `[skip ci]` in automated data commit messages.

## Verification Checklist

- [ ] `python3 -m py_compile scripts/*.py` passes.
- [ ] `python3 -m unittest discover -s tests -p "test_*.py" -v` passes (including unit tests for the new/modified monitor).
- [ ] Live dry-run produces valid Markdown, CSV, and SVG without 429s or broken parsers.
- [ ] New history CSV is allowlisted in `.gitignore` and new SVG is proxied in `web/server.js` + `web/app.js`.
- [ ] No API keys or secrets are logged or written into `data/reports/`.
