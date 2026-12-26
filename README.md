# IBKR Portfolio Analyzer (C# / .NET)

A local .NET console application that connects to **Interactive Brokers TWS** or **IB Gateway** via the socket API (`IBApi` via `OpenTws.IbApi`) and analyzes your portfolio's **allocation and exposure**:

- **Portfolio Summary**: Net Liquidation Value (NAV), Cash, Long/Short/Gross/Net Exposure, Gross Leverage, Unrealized P&L, and Concentration Metrics (Top 5 %, Top 10 %, HHI, Effective Number of Positions).
- **Asset Class Allocation**: Equities (Stocks), ETFs, REITs, Options, Fixed Income/Bonds, Futures, Crypto, Cash, etc.
- **Sector Allocation**: Enriched automatically from IBKR `reqContractDetails` (`Industry` / `Category` / `Subcategory`).
- **Currency Exposure**: Combines both invested positions and cash balances per currency, converted to your account's base currency using IBKR's live `ExchangeRate` feed.
- **Exports**: Console report with ASCII bar charts, CSV (`--export-csv`), JSON (`--export-json`), and a self-contained offline HTML dashboard (`--export-html`).

## 1. Enable the API in TWS or IB Gateway

1. Open **TWS** or **IB Gateway** and sign in.
2. Go to **File → Global Configuration → API → Settings** (in IB Gateway: **Configure → Settings → API → Settings**).
3. Check **Enable ActiveX and Socket Clients**.
4. Check **Read-Only API** (recommended — this tool only reads portfolio/account data and never places orders).
5. Note the **Socket port**:
   - `7497` — TWS Paper Trading (default)
   - `7496` — TWS Live Trading
   - `4002` — IB Gateway Paper Trading
   - `4001` — IB Gateway Live Trading

## 2. Run the Analyzer

### Offline Demo Mode (no TWS required)
```bash
dotnet run --project src/IbkrPortfolioAnalyzer -- --demo --export-html demo-report.html
```

### Live / Paper TWS or IB Gateway
```bash
# TWS Paper (default port 7497)
dotnet run --project src/IbkrPortfolioAnalyzer

# TWS Live (port 7496) with HTML + CSV export
dotnet run --project src/IbkrPortfolioAnalyzer -- --port 7496 --export-html portfolio.html --export-csv positions.csv

# IB Gateway Live (port 4001) for a specific account
dotnet run --project src/IbkrPortfolioAnalyzer -- --port 4001 --account U1234567
```

## 3. Run Unit Tests
```bash
dotnet test
```

---

## 4. Automated Daily Market Monitors (GitHub Actions)

In addition to the local C#/.NET TWS analyzer, this repository runs **4 automated daily market monitors** via **GitHub Actions** (Python 3.12 stdlib only, zero external pip dependencies). Each monitor posts a rolling briefing to a dedicated GitHub Issue and publishes its latest Markdown report to [`data/reports/`](./data/reports) for the hosted web dashboard.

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
- `ALERT_WEBHOOK_URL` *(optional)*: Discord/Slack webhook URL if you also want daily briefings pushed to chat.

---

## 5. Hosted Web Dashboard (`web/`)

- **Live URL:** `https://ibkr-market-desk.cloud.run`
- **Features:**
  - **Daily Monitors Hub:** Displays summary cards, full Markdown briefings, and live SVG trend charts for all watchlist stocks and macro monitors. Reads published reports from `raw.githubusercontent.com/.../main/data/reports/` (published by [`scripts/publish_report.py`](./scripts/publish_report.py)) so dashboard loads never hit GitHub REST API rate limits.
  - **+ Manage Tickers:** Add or remove stock tickers in [`data/watchlist.json`](./data/watchlist.json) with automatic SEC CIK lookup and on-demand workflow dispatch (uses a browser-stored GitHub Fine-Grained PAT in `localStorage`).
  - **Client-Side IBKR CSV Portfolio Analyzer:** Upload your IBKR CSV export directly in the browser—all parsing and analytics run 100% client-side and never leave your device.
- **Deployment Instructions:** See [`DEPLOY.md`](./DEPLOY.md).

