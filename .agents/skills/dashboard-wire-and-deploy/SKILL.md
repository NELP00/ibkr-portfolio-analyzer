---
name: dashboard-wire-and-deploy
description: Wire new or updated daily monitors, SVG charts, summary badges, and /brief/<hub> endpoints into web/ (Node.js 22 built-ins only) and deploy safely to Google Cloud Run Starter Tier without a Dockerfile.
---

# Web Dashboard Wiring & Cloud Run Starter-Tier Deploy

Use this skill whenever adding a new monitor to the hosted dashboard (`https://daily-market-monitors.cloud.run`), updating summary card regexes or SVG chart proxies, adding a `/brief/<hub>` endpoint, or redeploying `web/`.

## 1. Hard Stack & Privacy Invariants

- **Runtime:** Node.js 22 **built-ins only** — zero runtime `npm` dependencies.
- **Privacy:** The IBKR CSV Portfolio Analyzer in `web/app.js` MUST stay **100% client-side** (never transmit brokerage CSVs to `web/server.js` or any external host).
- **Zero GitHub REST Rate Limits:** Dashboard reads published reports and SVGs from `raw.githubusercontent.com/NELP00/daily-market-monitors/main/data/...` (never client-side GitHub API calls).

## 2. Seven-Point Wiring Checklist for Any New Monitor `<id>`

### In `web/server.js`
1. **`MACRO_MONITORS`:** Register `{ id, label, subtitle, category: 'macro', scheduleHkt, issueTitle, fallbackIssueNumber }`.
2. **SVG Cache:** Declare `let <camel>SvgCache = { fetchedAt: 0, body: null };` and reset it inside `loadMonitorsData` whenever `canBypassCache` is true.
3. **`extractSummaryMetrics(monitor, markdown)`:** Add an `else if (monitor.id === '<id>')` branch extracting compact card fields (`regime`, headline metric, secondary metric).
4. **SVG Loader:** Add `load<Camel>Svg(forceRefresh, token)` fetching `https://raw.githubusercontent.com/${GITHUB_REPO}/main/data/<id>-trend.svg` with 5-minute TTL caching.
5. **SVG Route:** Add `if (pathname === '/api/<id>-trend.svg')` returning `image/svg+xml; charset=utf-8` with `SECURITY_HEADERS`.
6. **Brief Hub (`/brief/<hub>`):** Add `<id>` to relevant `hubDefs` (e.g., `ai-infra`, `power-grid`, `rates-housing`, `positioning`, `cybersecurity`, `all`).

### In `web/app.js`
7. **Three UI Hooks:**
   - **`formatInline`:** Allowlist `<id>-trend.svg` -> `<img src="/api/<id>-trend.svg?t=${Date.now()}" ... />` (all other external image URLs remain blocked).
   - **`renderOverviewCards`:** Add card rendering with semantic pill colors (`pill-neg` for stress/shock/parabolic warnings, `pill-pos` for constructive/normalizing, `pill-neu` for neutral).
   - **`renderMonitorDetail`:** Add fallback `chartBanner` if the Markdown doesn't already embed `<id>-trend.svg`.

## 3. Pre-Deploy Verification (Mandatory)

```bash
node --check web/server.js && node --check web/app.js
# Verify summary regexes extract non-null values from the live Markdown report:
node -e 'const fs=require("fs"); const md=fs.readFileSync("data/reports/<id>.md","utf8"); console.log(md.slice(0, 300));'
```

## 4. Cloud Run Starter-Tier Deploy (`synthetic-ocean-r3zd3`, `asia-east1`)

Never add a `Dockerfile`, Cloud Build step, or paid GCP resource without explicit user approval. Deploy from `Cwd: web/`:

```bash
CLOUDSDK_CORE_INTERACTIVE_UX_STYLE=OFF gcloud alpha run deploy ibkr-portfolio-analyzer \
  --project=synthetic-ocean-r3zd3 \
  --billing-project=synthetic-ocean-r3zd3 \
  --source . \
  --no-build \
  --base-image=nodejs22 \
  --run-upload \
  --region=asia-east1 \
  --allow-unauthenticated \
  --max=1 \
  --no-cpu-boost \
  --labels=managed-by=antigravity \
  --quiet
```

Verify readiness (do not HTTP-probe blindly without checking Cloud Run status):

```bash
gcloud run services describe ibkr-portfolio-analyzer \
  --project=synthetic-ocean-r3zd3 \
  --billing-project=synthetic-ocean-r3zd3 \
  --region=asia-east1 \
  --format="yaml(status.conditions)" \
  --quiet
```

Confirm `type: Ready` has `status: 'True'` before reporting the live URL (`https://daily-market-monitors.cloud.run`).
