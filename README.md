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
