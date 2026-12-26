# Daily Market Monitors

Automated daily market intelligence monitors powered by **GitHub Actions** and served on a hosted **Google Cloud Run** web dashboard (`https://daily-market-monitors.cloud.run`), paired with a 100% client-side IBKR CSV Portfolio Analyzer.

---

## 1. Automated Daily Market Monitors (GitHub Actions)

This repository runs **6 automated daily market monitors** via **GitHub Actions** (Python 3.12 stdlib only, zero external pip dependencies). Each monitor posts a rolling briefing to a dedicated GitHub Issue and publishes its latest Markdown report to [`data/reports/`](./data/reports) for the hosted web dashboard.

### Daily Schedule (Hong Kong Time / UTC)

| Monitor | Schedule | Workflow & Script | Rolling Issue & Outputs |
| :--- | :--- | :--- | :--- |
| **Stocks Watchlist** (`NBIS`, `EROC`, `BE`, `RKT`, …) | **06:00 HKT** (`0 22 * * *` UTC) | [`.github/workflows/stocks-daily-monitor.yml`](./.github/workflows/stocks-daily-monitor.yml) · [`scripts/monitor_stock.py`](./scripts/monitor_stock.py) | One rolling issue per ticker (`#1`–`#4`, …) · [`data/watchlist.json`](./data/watchlist.json) |
| **GPU Rental Pricing** | **06:20 HKT** (`20 22 * * *` UTC) | [`.github/workflows/gpu-rent-daily-monitor.yml`](./.github/workflows/gpu-rent-daily-monitor.yml) · [`scripts/monitor_gpu_rent.py`](./scripts/monitor_gpu_rent.py) | Issue `#7` · [`data/gpu-rent-history.csv`](./data/gpu-rent-history.csv), [`data/gpu-market-index.csv`](./data/gpu-market-index.csv), [`data/gpu-rent-trend.svg`](./data/gpu-rent-trend.svg) |
| **FedWatch & US Rates** | **06:25 HKT** (`25 22 * * *` UTC) | [`.github/workflows/fedwatch-daily-monitor.yml`](./.github/workflows/fedwatch-daily-monitor.yml) · [`scripts/monitor_fedwatch.py`](./scripts/monitor_fedwatch.py) | Issue `#6` · [`data/fedwatch-history.csv`](./data/fedwatch-history.csv), [`data/fedwatch-trend.svg`](./data/fedwatch-trend.svg) |
| **AI Credit Stress (5Y CDS)** | **06:30 HKT** (`30 22 * * *` UTC) | [`.github/workflows/ai-credit-daily-monitor.yml`](./.github/workflows/ai-credit-daily-monitor.yml) · [`scripts/monitor_ai_credit.py`](./scripts/monitor_ai_credit.py) | Issue `#8` · [`data/ai-credit-history.csv`](./data/ai-credit-history.csv), [`data/ai-credit-trend.svg`](./data/ai-credit-trend.svg) |
| **Systematic Flows & Positioning** | **06:35 HKT** (`35 22 * * *` UTC) | [`.github/workflows/positioning-daily-monitor.yml`](./.github/workflows/positioning-daily-monitor.yml) · [`scripts/monitor_positioning.py`](./scripts/monitor_positioning.py) | Issue `#9` · [`data/positioning-history.csv`](./data/positioning-history.csv), [`data/positioning-trend.svg`](./data/positioning-trend.svg) |
| **Cybersecurity Theme** | **06:40 HKT** (`40 22 * * *` UTC) | [`.github/workflows/cybersecurity-daily-monitor.yml`](./.github/workflows/cybersecurity-daily-monitor.yml) · [`scripts/monitor_cybersecurity.py`](./scripts/monitor_cybersecurity.py) | Issue `#10` · [`data/cybersecurity-history.csv`](./data/cybersecurity-history.csv), [`data/cybersecurity-trend.svg`](./data/cybersecurity-trend.svg) |

### What Each Monitor Tracks

1. **Stocks Daily Monitor (`scripts/monitor_stock.py`)**
   - Driven dynamically by [`data/watchlist.json`](./data/watchlist.json) (tickers can be added or removed directly from the web dashboard's **+ Manage Tickers** modal).
   - Pulls **Last Price & daily % change** (Finnhub / Finviz), **Short Interest, Institutional/Insider Ownership, RSI & Beta** (Finviz), **Options Flow, Put/Call OI, 30d IV & IV Rank** (OptionCharts), **Analyst Consensus & Insider MSPR** (Finnhub), **plain-English SEC EDGAR filing summaries** (Form 4, 13G/13D, 144, 6-K, 8-K, 10-Q, 20-F), and **tagged news catalysts**.
2. **GPU Rental Pricing Monitor (`scripts/monitor_gpu_rent.py`)**
   - **Hybrid history:** Combines a 2025–2026 monthly backfill + daily updates from the **Gloom Public GPU Index** (`B300`, `B200`, `H200`, `H100`, plus `MI300X`, `A100`, `L40S`, `RTX PRO 6000`) and **Daily Clearing Settle** with live provider rates from **Nebius AI Cloud**, **CoreWeave** (On-Demand, Spot, and `GB200`/`GB300 NVL72`), **Lambda Labs** (On-Demand + 2w–1yr Reserved Clusters), **RunPod**, and **Vast.ai Spot**.
   - Auto-generates [`data/gpu-rent-trend.svg`](./data/gpu-rent-trend.svg) plotting the multi-month market index against Nebius's live on-demand rates.
3. **FedWatch & US Rates Monitor (`scripts/monitor_fedwatch.py`)**
   - Tracks upcoming **FOMC rate-cut/hold probabilities** (Kalshi `KXFEDDECISION`), the official **US Treasury Yield Curve** (`home.treasury.gov`), and Federal Reserve macro headlines.
4. **AI Credit Stress Monitor (`scripts/monitor_ai_credit.py`)**
   - Tracks daily **5-Year CDS** settlement spreads and implied 5-year default probabilities for **CoreWeave (`CRWV`)**, **Oracle (`ORCL`)**, **Hyperscalers (`META`, `GOOG`, `MSFT`)**, and AI/Tech credit peers (`SFTBY`, `AVGO`, `INTC`, `NVDA`, `AMZN`, `AAPL`), classifies the daily credit stress regime (`NORMALIZING`, `ELEVATED`, `ACUTE STRESS`), and pulls 7-day AI debt/credit headlines.
   - Auto-generates [`data/ai-credit-trend.svg`](./data/ai-credit-trend.svg) comparing Neocloud (`CRWV`) vs. `ORCL` vs. Hyperscalers (`META`, `GOOG`, `MSFT`).

### GitHub Repository Secrets
- `FINNHUB_API_KEY` *(required for `stocks-daily-monitor.yml`)*: Free Finnhub API key for stock quotes, analyst consensus, insider MSPR, and company news.
- `ALERT_WEBHOOK_URL` *(optional)*: Discord/Slack webhook URL if you also want daily briefings pushed to chat.

---

## 2. Hosted Web Dashboard (`web/`)

- **Live URL:** `https://daily-market-monitors.cloud.run`
- **Features:**
  - **Daily Monitors Hub:** Displays summary cards, full Markdown briefings, and live SVG trend charts for all watchlist stocks and macro monitors. Reads published reports from `raw.githubusercontent.com/.../main/data/reports/` (published by [`scripts/publish_report.py`](./scripts/publish_report.py)) so dashboard loads never hit GitHub REST API rate limits.
  - **+ Manage Tickers:** Add or remove stock tickers in [`data/watchlist.json`](./data/watchlist.json) with automatic SEC CIK lookup and on-demand workflow dispatch (uses a browser-stored GitHub Fine-Grained PAT in `localStorage`).
  - **Client-Side IBKR CSV Portfolio Analyzer:** Upload your IBKR CSV export directly in the browser—all parsing and analytics run 100% client-side and never leave your device.
- **Deployment Instructions:** See [`DEPLOY.md`](./DEPLOY.md).

---

## 3. Leveraging Gemini Skills with the Daily Reports (`playbooks/`)

Every morning at **06:00–06:30 HKT**, fresh Markdown briefings (`data/reports/*.md`) and CSV histories (`data/*.csv`) are published and served on `https://daily-market-monitors.cloud.run` with **1-click ✨ Copy for Gemini** buttons and server-rendered `/brief/<hub>` pages (`/brief/ai-infra`, `/brief/power-grid`, `/brief/rates-housing`, `/brief/all`).

### Quick Start (2 Minutes, Works in Hong Kong)
1. Open **`https://gemini.google.com`** → left sidebar **Skills** → **Create Skill** *(or **Settings → Gems → New Gem**)*.
2. Paste any pre-built Skill from [`playbooks/04-gemini-notebooks-and-thesis-hubs.md`](./playbooks/04-gemini-notebooks-and-thesis-hubs.md) or [`playbooks/02-chrome-skills-prompts.md`](./playbooks/02-chrome-skills-prompts.md).
3. On `https://daily-market-monitors.cloud.run`, click **`📋 AI Infra Hub`** (or **Power & Grid**, **Rates & Housing**, **Full Desk**) in the **✨ Copy for Gemini** bar and paste (`Cmd/Ctrl + V`) straight into your Gemini Skill chat—no file downloads, no failed URL fetches, and 100% of your exact Gloom, TRACE, IV, and SEC numbers intact.

### Available No-Code Playbooks ([`playbooks/README.md`](./playbooks/README.md))
- **Per-Thesis Gemini Skills Hubs & Trade Journal:** [`playbooks/04-gemini-notebooks-and-thesis-hubs.md`](./playbooks/04-gemini-notebooks-and-thesis-hubs.md) — 3 thesis Skills (*AI Infra & Neocloud*, *Power, Grid & Industrial Infra*, *US Rates & Mortgage/Housing Beta*) + post-market trade journal & Sunday thesis-drift audit prompts.
- **Live Due-Diligence Skills (`/desk-triage`, `/dilution-check`, `/options-flow-read`, …):** [`playbooks/02-chrome-skills-prompts.md`](./playbooks/02-chrome-skills-prompts.md) — 6 reusable Skills for `https://daily-market-monitors.cloud.run`, SEC EDGAR filings, OptionCharts, Finviz, and earnings releases.
- **Citation-Backed Google Sheets Comps (`=AI`):** [`playbooks/01-google-sheets-ai-comps.md`](./playbooks/01-google-sheets-ai-comps.md) · [`playbooks/sheets-comps-template.csv`](./playbooks/sheets-comps-template.csv) — Watchlist & credit peer comps with clickable web citations + live `=IMPORTDATA` history tabs.
- **Intraday Search AI Mode Alerts, Markdown Review & Calendar Sync:** [`playbooks/03-search-alerts-and-calendar-agent.md`](./playbooks/03-search-alerts-and-calendar-agent.md) — Bridges the 06:30→06:00 HKT cron gap and syncs FOMC/OPEX dates to Google Calendar.

> **Privacy Reminder:** Never upload raw IBKR brokerage CSV exports to Gemini Skills, Google Sheets, or external tools—keep portfolio CSV analysis 100% client-side in `https://daily-market-monitors.cloud.run`.

