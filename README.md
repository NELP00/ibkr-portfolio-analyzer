# IBKR Market Desk & Daily Market Monitors

Automated daily market intelligence monitors powered by **GitHub Actions** and served on a hosted **Google Cloud Run** web dashboard (`https://ibkr-market-desk.cloud.run`), paired with a 100% client-side IBKR CSV Portfolio Analyzer.

---

## 1. Automated Daily Market Monitors (GitHub Actions)

This repository runs **4 automated daily market monitors** via **GitHub Actions** (Python 3.12 stdlib only, zero external pip dependencies). Each monitor posts a rolling briefing to a dedicated GitHub Issue and publishes its latest Markdown report to [`data/reports/`](./data/reports) for the hosted web dashboard.

### Daily Schedule (Hong Kong Time / UTC)

| Monitor | Schedule | Workflow & Script | Rolling Issue & Outputs |
| :--- | :--- | :--- | :--- |
| **Stocks Watchlist** (`NBIS`, `EROC`, `BE`, `RKT`, …) | **06:00 HKT** (`0 22 * * *` UTC) | [`.github/workflows/stocks-daily-monitor.yml`](./.github/workflows/stocks-daily-monitor.yml) · [`scripts/monitor_stock.py`](./scripts/monitor_stock.py) | One rolling issue per ticker (`#1`–`#4`, …) · [`data/watchlist.json`](./data/watchlist.json) |
| **GPU Rental Pricing** | **06:20 HKT** (`20 22 * * *` UTC) | [`.github/workflows/gpu-rent-daily-monitor.yml`](./.github/workflows/gpu-rent-daily-monitor.yml) · [`scripts/monitor_gpu_rent.py`](./scripts/monitor_gpu_rent.py) | Issue `#7` · [`data/gpu-rent-history.csv`](./data/gpu-rent-history.csv), [`data/gpu-market-index.csv`](./data/gpu-market-index.csv), [`data/gpu-rent-trend.svg`](./data/gpu-rent-trend.svg) |
| **FedWatch & US Rates** | **06:25 HKT** (`25 22 * * *` UTC) | [`.github/workflows/fedwatch-daily-monitor.yml`](./.github/workflows/fedwatch-daily-monitor.yml) · [`scripts/monitor_fedwatch.py`](./scripts/monitor_fedwatch.py) | Issue `#6` · `data/reports/fedwatch.md` |
| **AI Credit Stress (5Y CDS)** | **06:30 HKT** (`30 22 * * *` UTC) | [`.github/workflows/ai-credit-daily-monitor.yml`](./.github/workflows/ai-credit-daily-monitor.yml) · [`scripts/monitor_ai_credit.py`](./scripts/monitor_ai_credit.py) | Issue `#8` · [`data/ai-credit-history.csv`](./data/ai-credit-history.csv), [`data/ai-credit-trend.svg`](./data/ai-credit-trend.svg) |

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
- `VERTEX_API_KEY` + `GOOGLE_CLOUD_PROJECT` *(recommended in Hong Kong & globally)* — **or** `GEMINI_API_KEY` *(Google AI Studio, supported regions)*: Enables **Deep SEC Filing Extraction via Gemini API File Slicing** (`gemini-helium` by default) for material filings (`10-Q`, `10-K`, `20-F`, `8-K`, `6-K`, `S-1`, `F-3`, `424B5`). Results are cached in `data/reports/filing-cache.json` so each filing is analyzed only once.
- `ALERT_WEBHOOK_URL` *(optional)*: Discord/Slack webhook URL if you also want daily briefings pushed to chat.

### Standalone Earnings & Filing Slicer (`scripts/gemini_file_slicer.py`)
Run 2-step **Gemini API File Slicing** (`PAGE_TEXT` skim → `MEDIA_RESOLUTION_HIGH` zoom on only the key pages) on any earnings PDF, investor deck, Excel workbook, or earnings-call audio recording. Works via **Google Cloud Gemini platform (`aiplatform.googleapis.com`)** in Hong Kong and globally, or via Google AI Studio:

```bash
# Google Cloud Gemini platform (Vertex AI — works in Hong Kong & globally)
VERTEX_API_KEY=... GOOGLE_CLOUD_PROJECT=your-project-id \
  python3 scripts/gemini_file_slicer.py --file Q4_Deck.pdf --ticker NBIS --form "Q4 Deck"

# Slice a specific sheet & cell range of a financial model
VERTEX_API_KEY=... GOOGLE_CLOUD_PROJECT=your-project-id \
  python3 scripts/gemini_file_slicer.py --file model.xlsx --ticker NBIS --sheet 1 --cells A1:H50

# Slice the Q&A segment of an earnings call recording
VERTEX_API_KEY=... GOOGLE_CLOUD_PROJECT=your-project-id \
  python3 scripts/gemini_file_slicer.py --file call.mp3 --ticker NBIS --start-offset 1800s --end-offset 3600s
```

---

## 2. Hosted Web Dashboard (`web/`)

- **Live URL:** `https://ibkr-market-desk.cloud.run`
- **Features:**
  - **Daily Monitors Hub:** Displays summary cards, full Markdown briefings, and live SVG trend charts for all watchlist stocks and macro monitors. Reads published reports from `raw.githubusercontent.com/.../main/data/reports/` (published by [`scripts/publish_report.py`](./scripts/publish_report.py)) so dashboard loads never hit GitHub REST API rate limits.
  - **+ Manage Tickers:** Add or remove stock tickers in [`data/watchlist.json`](./data/watchlist.json) with automatic SEC CIK lookup and on-demand workflow dispatch (uses a browser-stored GitHub Fine-Grained PAT in `localStorage`).
  - **Client-Side IBKR CSV Portfolio Analyzer:** Upload your IBKR CSV export directly in the browser—all parsing and analytics run 100% client-side and never leave your device.
- **Deployment Instructions:** See [`DEPLOY.md`](./DEPLOY.md).
