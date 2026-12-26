# Daily Market Monitors

Agent-powered institutional daily market intelligence — built and maintained with AI coding agents ([`AGENTS.md`](./AGENTS.md), [`.agents/skills/`](./.agents/skills)), automated via **GitHub Actions** (Python 3.12 stdlib only), and served on **Google Cloud Run** (**[daily-market-monitors.cloud.run](https://daily-market-monitors.cloud.run)**).

---

## 1. Automated Daily Monitors (HKT Schedule)

All 6 monitors run daily on GitHub Actions, post to rolling GitHub Issues, and publish Markdown briefings + CSV/SVG artifacts to [`data/reports/`](./data/reports) for the dashboard.

| Monitor | Time (HKT) | Tracks (v2 Institutional) | Script & Workflow |
| :--- | :--- | :--- | :--- |
| **Stocks Watchlist** (`NBIS`, `BE`, `EROC`, `RKT`, …) | **06:00** | Top-line setup scorecard, EV/margins/growth, DMA triggers, 1σ 1W move, `IV − RV`, options flow, SI, SEC Form 4/13D/13G, peer comps & macro read-across | [`monitor_stock.py`](./scripts/monitor_stock.py) · [workflow](./.github/workflows/stocks-daily-monitor.yml) |
| **GPU Rental Pricing** | **06:20** | Gloom GPU Index (`B300`, `B200`, `H200`, `H100`, …) + Daily Clearing Settle vs. Nebius, CoreWeave, Lambda, RunPod & Vast.ai (`gpu-rent-trend.svg`) | [`monitor_gpu_rent.py`](./scripts/monitor_gpu_rent.py) · [workflow](./.github/workflows/gpu-rent-daily-monitor.yml) |
| **FedWatch & US Rates** | **06:25** | Kalshi FOMC odds + liquidity, U.S. Treasury Nominal + TIPS Real Yields, Breakevens & `5Y5Y`, NY Fed `EFFR`/`SOFR`/`ON RRP`, `RKT`/MBS tape (`fedwatch-trend.svg`) | [`monitor_fedwatch.py`](./scripts/monitor_fedwatch.py) · [workflow](./.github/workflows/fedwatch-daily-monitor.yml) |
| **AI Credit Stress** | **06:30** | `CRWV`, `ORCL`, `Ford` (non-AI BBB-/BB+) & Hyperscaler 5Y CDS + liquidity marks, FINRA TRACE `2Y/3.5Y/5Y/10Y` & Conv bonds, excess basis, credit-vs-equity & private-credit tape (`ai-credit-trend.svg`) | [`monitor_ai_credit.py`](./scripts/monitor_ai_credit.py) · [workflow](./.github/workflows/ai-credit-daily-monitor.yml) |
| **Systematic Positioning** | **06:35** | CBOE `VIX1D`–`VIX6M`, `COR1M`/`DSPX` dispersion pinch, `VXN`/`RVX`, official CBOE Options Put/Call & OI split, Vol-Control & CTA cliffs/shock matrix, style/breadth tape (`SMH`/`MTUM`/`SPHB`/`IWF`/`FXY`), 6-contract CFTC COT (`ES`/`NQ`/`RTY`/`ZN`/`VIX`/`JPY`) & PM Gross/Net scorecard (`positioning-trend.svg`) | [`monitor_positioning.py`](./scripts/monitor_positioning.py) · [workflow](./.github/workflows/positioning-daily-monitor.yml) |
| **Cybersecurity Theme** | **06:40** | `CIBR`/`HACK`/`BUG` vs. `IGV`/`QQQ`, 14-stock Rule-of-40 & growth-adjusted comps, batch-adjusted CISA KEV velocity & vendor attack-surface risk, `ransomware.live` extortion velocity, SEC 8-K Items 1.05/8.01 & PM scorecard (`cybersecurity-trend.svg`) | [`monitor_cybersecurity.py`](./scripts/monitor_cybersecurity.py) · [workflow](./.github/workflows/cybersecurity-daily-monitor.yml) |

**Repo Secrets:** `FINNHUB_API_KEY` *(for stock quotes/filings/consensus)* · `ALERT_WEBHOOK_URL` *(optional Discord/Slack push)*.

---

## 2. Hosted Web Dashboard & Gemini Brief Hubs (`web/`)

- **Live Dashboard:** **[https://daily-market-monitors.cloud.run](https://daily-market-monitors.cloud.run)** *(Node.js 22 built-ins only; reads GitHub raw artifacts to avoid API rate limits — deploy guide in [`DEPLOY.md`](./DEPLOY.md))*
- **Manage Tickers:** Add/remove stocks in [`data/watchlist.json`](./data/watchlist.json) directly from the UI (uses a Fine-Grained GitHub PAT saved only in browser `localStorage`).
- **IBKR Portfolio Analyzer:** Drag-and-drop IBKR CSV exports run **100% client-side** in the browser — brokerage data never leaves your device.
- **Server-Rendered Gemini Brief Hubs (`/brief/<hub>`):**
  - [`/brief/ai-infra`](https://daily-market-monitors.cloud.run/brief/ai-infra) · [`/brief/power-grid`](https://daily-market-monitors.cloud.run/brief/power-grid) · [`/brief/rates-housing`](https://daily-market-monitors.cloud.run/brief/rates-housing) · [`/brief/positioning`](https://daily-market-monitors.cloud.run/brief/positioning) · [`/brief/cybersecurity`](https://daily-market-monitors.cloud.run/brief/cybersecurity) · [`/brief/all`](https://daily-market-monitors.cloud.run/brief/all)

---

## 3. Using Gemini Skills & Playbooks (`playbooks/`)

1. Open **[gemini.google.com](https://gemini.google.com)** *(works in Hong Kong)* → **Skills** (or **Gems**) and paste a prompt from [`playbooks/04-gemini-notebooks-and-thesis-hubs.md`](./playbooks/04-gemini-notebooks-and-thesis-hubs.md) or [`playbooks/02-chrome-skills-prompts.md`](./playbooks/02-chrome-skills-prompts.md).
2. On **[daily-market-monitors.cloud.run](https://daily-market-monitors.cloud.run)**, click a **✨ Copy for Gemini** button (or open a `/brief/<hub>` URL) and paste straight into Gemini — 100% of your live numbers intact, no file uploads needed.
3. Optional Google Sheets live comps & intraday alerts: [`playbooks/01-google-sheets-ai-comps.md`](./playbooks/01-google-sheets-ai-comps.md) · [`playbooks/03-search-alerts-and-calendar-agent.md`](./playbooks/03-search-alerts-and-calendar-agent.md).

> **Privacy:** Never upload raw IBKR brokerage CSVs to Gemini, Google Sheets, or any external tool.

---

## 4. Architecture & Agent Collaboration

- **Zero-Dependency Invariants:** Python 3.12 stdlib (`scripts/`), Node.js 22 built-ins (`web/`), C#/.NET core (`src/IbkrPortfolioAnalyzer/`).
- **Agent Instructions & Skills:** See [`AGENTS.md`](./AGENTS.md) and [`.agents/skills/`](./.agents/skills) (7 specialized skills for monitor dev, verified free data sources, web wiring/deploy, buy-side auditing, contract QA, playbooks sync, and parallel `/swarm` workflows).

```bash
# Quick verification
python3 -m py_compile scripts/*.py && python3 -m unittest discover -s tests -p "test_*.py" -v
node --check web/server.js && node --check web/app.js
dotnet test
```
