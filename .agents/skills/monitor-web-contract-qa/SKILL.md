---
name: monitor-web-contract-qa
description: Cross-layer QA verification runbook for validating Markdown-to-dashboard regex contracts, SVG allowlists, .gitignore CSV allowlists, cron schedules, and Python/Node/.NET test suites before merging.
---

# Cross-Layer Contract & Regression QA Runbook

Use this skill as the **read-only QA verifier** before any commit/push or at the close of a `/swarm` wave. Its job is to catch silent contract drift between `scripts/`, `data/`, `.github/workflows/`, and `web/`.

## 1. Automated Verification Suite (Run All Applicable Checks)

```bash
# Python syntax & full unit test suite
python3 -m py_compile scripts/*.py
python3 -m unittest discover -s tests -p "test_*.py" -v

# Node.js dashboard syntax checks
node --check web/server.js && node --check web/app.js

# C#/.NET core tests (when src/ or tests/IbkrPortfolioAnalyzer.Tests/ changed)
dotnet test
```

## 2. Monitor -> Dashboard Contract Checks

Whenever a `scripts/monitor_*.py` report format or `web/server.js` changes, verify **every** `extractSummaryMetrics` regex against live `data/reports/*.md`:

```bash
node -e '
const fs = require("fs");
const check = (file, patterns) => {
  const md = fs.readFileSync(file, "utf8");
  const res = {};
  for (const [k, re] of Object.entries(patterns)) res[k] = md.match(re)?.slice(1) || null;
  console.log(file, res);
};
check("data/reports/fedwatch.md", { regime: /\*\*Rates Regime:\s*`([^`]+)`\*\*/, us10y: /\|\s*\*\*10 Yr\*\*\s*\|\s*\*\*([\d.]+%)\*\*/, real10y: /Real\s+\*\*([\d.]+%)\*\*/ });
check("data/reports/ai-credit.md", { regime: /\*\*Stress Regime:\s*`([^`]+)`\*\*/, orcl: /\|\s*\*\*Oracle\s*\(`ORCL`\)\*\*\s*\|\s*\*\*([\d.,]+\s*bp)\*\*/ });
check("data/reports/positioning.md", { regime: /\*\*Positioning Regime:\s*`([^`]+)`\*\*/, vix: /VIX\s+\*\*([\d.]+)\*\*/, skew: /SKEW\s+\*\*([\d.]+)\*\*/ });
check("data/reports/cybersecurity.md", { regime: /\*\*Theme Regime:\s*`([^`]+)`\*\*/, cibr: /`CIBR`\s+\*\*([+-]?[\d.]+%)\*\*\s+1M/, kev: /\*\*30D:\s*(\d+)\*\*/ });
'
```

Every expected key MUST be non-null.

## 3. Repository Hygiene & Safety Gates

- **`.gitignore` CSV Allowlist:** Every `data/*-history.csv` committed by a workflow MUST have an explicit `!data/<file>.csv` entry in `.gitignore` (root `.gitignore` ignores `*.csv` by default).
- **SVG Proxy Allowlist:** Every `data/*-trend.svg` embedded in Markdown MUST have a matching `/api/*-trend.svg` route in `web/server.js` AND a matching allowlist check in `web/app.js` `formatInline`.
- **Cron Staggering:** Check `.github/workflows/*-daily-monitor.yml` cron expressions so no two workflows push at the same minute (staggered across `22:00`–`22:45 UTC` / `06:00`–`06:45 HKT`), and confirm every workflow uses `git pull --rebase origin main` + `[skip ci]`.
- **Zero Dependency & Privacy Audit:** Inspect `git diff` to confirm:
  - Zero `pip install` or third-party imports in `scripts/`.
  - Zero `npm` runtime dependencies or server-side IBKR CSV uploads in `web/`.
  - Zero `Dockerfile` additions or Starter Tier budget violations in `DEPLOY.md` / GCP commands.
  - Zero hardcoded API keys, PATs, or webhooks.
