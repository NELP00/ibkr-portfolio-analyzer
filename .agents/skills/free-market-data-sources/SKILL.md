---
name: free-market-data-sources
description: Verified zero-key public financial, macro, credit, SEC, and threat-telemetry endpoints that work from cloud/GitHub Actions IPs, plus known blocked/rate-limited sources to avoid.
---

# Verified Free Public Market Data Catalog (Python 3.12 Stdlib)

Consult this skill **before** choosing HTTP data sources for any new or upgraded monitor in `scripts/`. Every endpoint below is verified live from cloud VMs and GitHub Actions with **zero API keys** (except optional `FINNHUB_API_KEY`).

## 1. Verified Working Free Public Endpoints

| Domain | Source & Exact Endpoint | Schema / Key Notes |
| :--- | :--- | :--- |
| **Volatility & Tail Risk** | **CBOE Official CSVs:** `https://cdn.cboe.com/api/global/us_indices/daily_prices/{VIX,VIX3M,VIX9D,VVIX,SKEW}_History.csv` | Value columns: `CLOSE` for `VIX`/`VIX3M`/`VIX9D`; **`VVIX`** for `VVIX`; **`SKEW`** for `SKEW`. |
| **US Treasury Nominal & Real (TIPS) Curves** | **U.S. Treasury CSV:** `https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/{YEAR}/all?type={TYPE}&field_tdr_date_value={YEAR}&page&_format=csv` | `TYPE`: `daily_treasury_yield_curve` (Nominal: `1 Mo`..`30 Yr`) and `daily_treasury_real_yield_curve` (TIPS: `5 YR`, `7 YR`, `10 YR`, `20 YR`, `30 YR`). Newest-first; strip UTF-8 BOM `\ufeff`. |
| **Money-Market Plumbing** | **NY Fed Markets API:** `https://markets.newyorkfed.org/api/rates/unsecured/effr/last/5.json`, `.../rates/secured/sofr/last/5.json`, `.../rp/reverserepo/all/results/last/5.json` | Returns exact `percentRate`, `targetRateFrom`/`To`, `percentPercentile99`, `volumeInBillions`, and `totalAmtAccepted` (ON RRP). |
| **FOMC Odds** | **Kalshi Public API:** `https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=KXFEDDECISION&status=open&limit=200` | Use `yes_bid_dollars`/`yes_ask_dollars` midpoint plus `open_interest_fp` & spread width to flag thin far-dated meetings. |
| **Hedge Fund / CTA Futures COT** | **CFTC Socrata API (TFF):** `https://publicreporting.cftc.gov/resource/gpe5-46if.json` | Codes: `13874A` (`ES`), `209742` (`NQ`), `239742` (`RTY`), `043602` (`ZN`). Always compute 4W change and flag basis-trade (`ZN`/`ES`) & quarterly roll-week noise. |
| **Corporate Cash Bonds** | **FINRA TRACE API:** `https://services-dynarep.ddwa.finra.org/public/reporting/v2/data/group/FixedIncomeMarket/name/{corporateAndAgencySecurities,endOfDayPriceYield}` | Seed `XSRF-TOKEN` via bare GET (ignores HTTP 400) before POST with `X-XSRF-TOKEN`, `Origin`, `Referer`. Guard `lastSaleYield` with 3D median + odd-lot spike flag (`>20 bp` IG / `>75 bp` HY). |
| **5Y CDS & GPU Pricing** | **Gloom Data:** `https://gloom.sh/credit/{oracle,coreweave,ford,meta,alphabet,amazon,microsoft}-cds` and GPU index pages | Parse HTML tables; 4th column is `Trades` (surface `0`-trade holiday marks). |
| **Equities & ETFs (Anti-429 Batch)** | **Finviz Screener Batch:** `https://finviz.com/screener.ashx?v={VIEW}&t=T1,T2,...` | **CRITICAL:** Keep **stocks** and **ETFs** in **separate** batch calls (mixing them drops ETFs). Views: `121` (Val), `131` (Own/SI), `141` (Perf/Vol), `161` (Margins), `171` (Tech/SMA). Parse `data-column-id="..."` cells; sleep `0.35s` between calls. Use `quote.ashx?t=...` only for 1–4 tickers with `>=0.45s` pacing (needed for `Enterprise Value`, `Sales`, `Cash/sh`). |
| **Options Flow & IV** | **OptionCharts:** `https://optioncharts.io/options/{TICKER}` and `.../open-interest/{TICKER}` | Regex-extracts volume, P/C ratio, 30d IV, IV Rank, total OI & 30d avg OI. |
| **SEC Filings & Item 1.05 Breaches** | **SEC EDGAR:** `https://data.sec.gov/submissions/CIK{10d}.json` and `https://efts.sec.gov/LATEST/search-index` | **MUST** send descriptive email-style `User-Agent` (e.g. `DailyMarketMonitors/1.0 (contact@...)`) + `Accept: application/json`; generic browser UAs get HTTP 403. |
| **Cyber Threat Telemetry** | **CISA KEV Catalog:** `https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json` | Full official zero-day catalog (`dateAdded`, `vendorProject`, `product`, `knownRansomwareCampaignUse`) — compute 7D/30D velocity vs. 12M baseline directly. |

## 2. Known Blocked / Unreliable Sources (Do Not Use)

- **Yahoo Finance (`query1.finance.yahoo.com` & Yahoo RSS):** Frequently returns **HTTP 429 Too Many Requests** from cloud/Actions IPs. Never rely on it as a primary feed.
- **Stooq (`stooq.com/q/d/l/`):** Serves HTML anti-bot blocks (`</script></body></html>`) to cloud IPs.
- **FRED CSV (`fred.stlouisfed.org/graph/fredgraph.csv`):** Prone to read timeouts from cloud runners; prefer official U.S. Treasury & NY Fed APIs instead.
- **NAAIM (`naaim.org` HTML/WP JSON):** Static page contains no parseable exposure table/CSV link.
- **Rapid Finviz `quote.ashx` loops (`>5` tickers without `>=0.5s` sleep):** Triggers HTTP 429 — use Finviz batch screener views instead.
