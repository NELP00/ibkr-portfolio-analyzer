---
name: institutional-report-auditor
description: Read-only buy-side PM audit rubric for reviewing any daily market monitor report and script before shipping, checking relative benchmarks, flow convexity, data hygiene, portfolio transmission, and free-vs-paid boundaries.
---

# Institutional Market Report Auditor (Buy-Side Quality Gate)

Use this skill as a **read-only reviewer** (or QA subagent) whenever a new daily monitor is built or an existing monitor is upgraded. Audit both the **generated Markdown report (`data/reports/<id>.md`)** and the **source script (`scripts/monitor_*.py`)**.

## Five Mandatory Buy-Side Audit Gates

### Gate 1: Relative Benchmark & Driver Decomposition
Never accept raw standalone numbers without context that separates **idiosyncratic signal from broad market beta**:
- **Credit:** Compare issuer spread against a non-AI / broad-market benchmark (e.g., `ORCL` vs. `Ford` non-AI BBB-/BB+, `CRWV` vs. Hyperscalers, Excess Basis stripping out UST–SOFR swap spread).
- **Rates:** Decompose nominal yields into **Real Yields (TIPS) + Breakeven Inflation + 5Y5Y Forward** and state current **EFFR / Implied Terminal Rate**.
- **Themes / Equities:** Compare against sector/style benchmarks (`CIBR` vs. `IGV` Software & `QQQ`; single stocks vs. curated live peer comps with `EV/Sales`, `Fwd P/E`, `Sales Q/Q`, `GM`).

### Gate 2: Flow Direction, Curve Slope & Trigger Convexity
Static scores mask inflection points. Verify the report captures **direction and cliffs**:
- **Positioning:** `1W RV` vs. `1M RV` (Vol-Control buying vs. selling), `VIX9D`/`VVIX`/`SKEW`, exact 20/50/200-DMA trigger prices, Trigger-Cliff alerts (`±1.5%` of 50D/200D), and 1-week shock scenarios.
- **Credit / Rates:** Curve slope (`2s5s`, `5s10s`, `3M10Y`, `5s30s`), curve-move classification (`Bear Flattener`, `Bear Steepener`, etc.), and trend-aware regimes (`WIDENING` vs. `TIGHTENING`).
- **Single Stocks:** Exact 20/50/200-DMA dollar triggers, `1σ` weekly move, `IV − 1M RV` (VRP), and `%` upside/downside to mean target.

### Gate 3: Data Hygiene, Liquidity & Distortion Guards
Inspect the live output for subtle traps:
- **Liquidity / Staleness:** Surface zero-trade CDS marks, Kalshi open interest/spread width, and thin-volume holiday tape (`SPY RelVol < 0.65x`).
- **Noise Guards:** Flag TRACE odd-lot retail spikes (`3D median` + `⚠️`), quarterly COT roll-week noise & `ZN`/`ES` basis-trade distortion, and non-US ticker collisions (`LSE:RKT` Reckitt vs. `NYSE:RKT` Rocket).
- **Filing & Calendar Accuracy:** Verify `13D` = **active/control stake** (never passive), `13G` = passive, past Finviz earnings dates are labeled `(past)`, and SEC HTML cover-page boilerplate is stripped.
- **Live Universe Hygiene:** Confirm no acquired/delisted tickers (e.g. `CYBR`, `COOP`) remain hardcoded in peer or theme lists.

### Gate 4: Actionable Portfolio Transmission
Every report must explicitly answer **"So what for sizing?"**:
- Top-line **Regime / Setup Banner** + concise **Desk Stance / Alerts** (cluster insider selling, dilution filings, extreme short crowding, macro veto).
- Explicit read-across to active watchlist themes (`NBIS`, `BE`, `EROC`, `RKT`) via local repo CSVs (`gpu-rent-history.csv`, `ai-credit-history.csv`, `fedwatch-history.csv`, `positioning-history.csv`).

### Gate 5: Honest Free-vs-Paid Coverage Boundary
State clearly what free public feeds **cannot** observe (e.g. prime-brokerage gross/net leverage, bilateral private GPU-SPV covenants, intraday dealer 0DTE GEX, live stock borrow fee CTB, FactSet forward consensus revisions) so the investor never mistakes a proxy for institutional truth.

## Audit Output Format
Return:
1. **Verdict** (% institutional readiness + whether sufficient on its own for sizing).
2. **Concrete Flaws Visible in Today's Live Numbers** (cite exact lines/values).
3. **Free ($0) Actionable Upgrades** vs. **Institutional Paywall Limits**.
