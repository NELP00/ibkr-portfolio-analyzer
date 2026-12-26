---
name: swarm-repo-workflow
description: Playbook for running parallel /swarm agents safely on ibkr-portfolio-analyzer across Python monitors, Node.js web dashboard, and C#/.NET core without merge conflicts.
---

# `/swarm` Playbook for `ibkr-portfolio-analyzer`

Use this skill when the user invokes `/swarm` to tackle a multi-part feature, refactor, or audit spanning multiple layers of this repository.

## 1. Disjoint File-Ownership Roster

Assign each editing worker an exclusive directory slice so parallel edits never collide:

| Worker Name | Owned Paths | Workspace Mode | Done Criteria |
| :--- | :--- | :--- | :--- |
| `monitors` | `scripts/*.py`, `.github/workflows/*.yml`, `data/watchlist.json` | `share` | `python3 -m py_compile scripts/*.py` + unit tests pass; stdlib-only preserved. |
| `web` | `web/index.html`, `web/app.js`, `web/styles.css`, `web/server.js` | `share` | `node --check web/server.js && node --check web/app.js`; CSV analyzer stays 100% client-side. |
| `csharp` | `src/IbkrPortfolioAnalyzer/**`, `tests/IbkrPortfolioAnalyzer.Tests/**` | `share` | `dotnet test` passes with zero warnings/errors. |
| `qa` | Read-only (no edits) | `inherit` | Reviews diffs for secret leaks, dependency bloat, and runs full test suite. |

> **Note:** In remote environments where `share`/`branch` workspaces are unavailable, keep `workspace: "inherit"` and strictly enforce disjoint file ownership in every worker brief.

## 2. Example `/swarm` Prompts for This Repo

- **Add a new market monitor end-to-end:**
  - `monitors`: Implement `scripts/monitor_<topic>.py` + `.github/workflows/<topic>-daily-monitor.yml` following the `market-monitor-dev` skill.
  - `web`: Add the new monitor card and chart rendering to `web/app.js` and `web/styles.css`.
  - `qa`: Verify Python syntax, Node syntax, and `data/reports/index.json` compatibility.
- **Upgrade IBKR portfolio analytics (C# + Web parity):**
  - `csharp`: Add new metric (e.g., Sharpe / drawdown / options Greeks grouping) in `src/IbkrPortfolioAnalyzer/Analysis/` + xUnit tests.
  - `web`: Mirror the client-side calculation and UI table/chart in `web/app.js` and `web/index.html`.
  - `qa`: Cross-check C# and JS outputs against sample CSV fixtures.

## 3. Merge & Release Gate

Before landing `/swarm` output to `main`:
1. Run `dotnet test`.
2. Run `node --check web/server.js && node --check web/app.js`.
3. Run `python3 -m py_compile scripts/*.py`.
4. Confirm `git diff` introduces no hardcoded secrets, no unexpected `pip`/`npm` dependencies, and no changes to `DEPLOY.md` Starter Tier constraints.
