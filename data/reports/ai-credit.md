## AI Credit Stress Daily Monitor — 2026-12-26 (06:30 HKT)

> **Stress Regime: `ELEVATED (TIGHTENING)`** — Spreads remain structurally elevated (ORCL 300–400 bp / CRWV 1,000–1,300 bp) vs. 2025 norms, but 1W tightening signals easing acute pressure. **Idiosyncratic AI Premium:** `ORCL` trades **+182.7 bp** vs. non-AI BBB-/BB+ benchmark `Ford` (173.8 bp).

### Core AI Credit Barometers (5-Year CDS)

| Issuer | Latest 5Y CDS | 1D Change | 1W Change | 1M Change | Implied 5Y Default* | Latest Print & Liquidity |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| **Oracle (`ORCL`)** | **356.5 bp** | +0.3 bp | **-7.0 bp** | -4.7 bp | **25.7%** | 2026-12-24 · _Mark (7 trd 5D)_ |
| **CoreWeave (`CRWV`)** | **1,154.4 bp** | 0.0 bp | **-39.8 bp** | -178.0 bp | **61.8%** (20% rec: 51.4%) | 2026-12-24 · _Mark (7 trd 5D)_ |
| **Ford (`F` — Non-AI BBB-/BB+)** | **173.8 bp** | -0.4 bp | **-4.9 bp** | +4.7 bp | 13.5% | 2026-12-24 · _Mark (5 trd 5D)_ |

_*Implied 5Y default assumes 40% recovery (IG convention); `CRWV` HoldCo 144A notes are structurally subordinated behind GPU-SPV project debt, so 20% recovery is also shown. `Mark (N trd 5D)` flags 0 DTCC/SDR trades on the latest session (dealer mark rather than traded print)._

### Cash Corporate Bond Spreads & Credit Curve (FINRA TRACE vs. U.S. Treasury)

| Issuer | Rating | ~5Y Benchmark | Price | YTM | 5Y G-Spread (3D Med) | 1W Chg | Excess Basis* | 10Y G-Spread | 5s10s Slope |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **CoreWeave** (`CRWV`) | B1 / B | 9.75% Oct '31 (144A HoldCo Unsec) | 81.00 | 15.52% | **1,065.1 bp** (1,065) | -87.2 bp | +64.4 bp | — | — |
| **Oracle** (`ORCL`) | Baa2 / BBB- | 7.45% Nov '31 (Sr Unsec) | 97.75 | 8.01% | **314.1 bp** (308) | -27.1 bp | +17.3 bp | 351.5 bp | +37.4 bp |
| **Meta** (`META`) | Aa3 / AA- | 5.85% Nov '31 | 100.73 | 5.67% | **80.1 bp** (75) | -14.1 bp | +1.1 bp | 135.3 bp | +55.3 bp |
| **Amazon** (`AMZN`) | A1 / AA | 4.80% Jul '31 | 97.37 | 5.46% | **59.2 bp** (60) | +8.6 bp | -1.0 bp | 85.5 bp | +26.3 bp |
| **Alphabet** (`GOOG`) | Aa2 / AA+ | 4.875% Aug '31 | 98.10 | 5.34% | **47.2 bp** (49) | -2.3 bp | +12.3 bp | 77.2 bp | +30.0 bp |
| **Microsoft** (`MSFT`) | Aaa / AAA | 5.20% Nov '31 | 100.05 | 5.18% | **31.1 bp** (32) | -3.1 bp | -12.4 bp | 51.5 bp | +20.4 bp |
| **Hyperscaler Avg (4)** | Aa/AA | META/AMZN/GOOG/MSFT | — | 5.41% | **54.4 bp** | -2.7 bp | 0.0 bp (raw +24.8 bp) | 87.4 bp | +33.0 bp |

**Front-End Maturity Wall (`2Y–3.5Y`) & CoreWeave Convertible Check:**
| Instrument | Issue | Price | YTM | G-Spread | Curve / Distress Read |
| :--- | :--- | ---: | ---: | ---: | :--- |
| **`ORCL` Front-End** | 4.80% Aug '28 (~2Y) | **96.98** | 6.81% | **199.3 bp** | +114.8 bp to 5Y (Steep / No near-term wall) |
| **`CRWV` Front-End** | 9.25% Jun '30 (144A ~3.5Y) | **87.02** | 14.14% | **927.8 bp** | +137.3 bp to 5Y (Steep / No near-term wall) |
| **`CRWV` Convertible** | 1.75% Dec '31 Conv | **76.55** | 7.52% | 265.0 bp | Busted / credit-sensitive convert (<85) |

_TRACE EOD print: **2026-12-23** (UST curve: 2026-12-24). *Excess Basis = issuer `(5Y CDS − 5Y G-Spread)` minus Hyperscaler Avg raw basis (+24.8 bp), stripping out the ~25–30 bp UST–SOFR swap-spread offset. `⚠️` flags single-day TRACE odd-lot spikes (`>20 bp` IG / `>75 bp` HY); check `(3D Med)` when flagged. 10Y benchmarks: `ORCL` 8.00% Feb '37, `META` 6.55% Nov '36, `AMZN` 5.30% Jul '36, `GOOG` 5.45% Aug '36, `MSFT` 5.55% Nov '36._

### Credit Spread Trends — 5Y CDS & 5Y Cash Bond G-Spreads

![AI Credit Stress CDS & Bond Spread Trend](https://raw.githubusercontent.com/NELP00/daily-market-monitors/main/data/ai-credit-trend.svg)

### Credit-vs-Equity Divergence & Private-Credit / DC-REIT Funding Tape

| Ticker | Role / Funding Channel | Price | 1W Equity | 1M Equity | YTD | vs 200-DMA | Credit / Funding Read |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| **`CRWV`** | CoreWeave (Neocloud Issuer) | $57.05 | 10.54% | **33.90%** | -20.33% | -31.64% | **DIVERGENCE:** Equity `+33.9%` 1M while HoldCo bond stays distressed at **81.00** — short squeeze until bond clears 88–90. |
| **`ORCL`** | Oracle (AI Cloud Issuer) | $120.04 | 0.02% | **9.63%** | -38.41% | -18.91% | **WATCH:** Equity bounced `+9.6%` 1M, but 5Y CDS still wide at **356.5 bp** — credit not yet confirming. |
| **`NBIS`** | Nebius (Watchlist Neocloud Read-Through) | $95.17 | -7.01% | **9.00%** | 13.70% | -47.01% | Watchlist Neocloud Read-Through |
| **`BE`** | Bloom Energy (Watchlist AI Power Offtaker) | $212.42 | 0.10% | **35.81%** | 144.47% | -7.04% | Watchlist AI Power Offtaker |
| **`OWL`** | Blue Owl Capital (Private Credit AI DC SPV Lender) | $9.60 | 7.14% | **5.26%** | -35.74% | -1.61% | **Private-credit AI SPV stress** (major YTD drawdown) |
| **`EQIX`** | Equinix (IG Data-Center REIT Funding) | $1072.96 | 2.23% | **9.18%** | 40.04% | 3.48% | IG Data-Center REIT Funding |
| **`DLR`** | Digital Realty (IG Data-Center REIT Funding) | $174.65 | 1.46% | **5.64%** | 12.89% | -4.75% | IG Data-Center REIT Funding |
| **`LQD`** | US IG Corporate | $103.04 | -0.40% | -0.72% | -6.49% | -3.07% | Broad IG Credit Beta — **Below 200D (-3.1%)** |
| **`HYG`** | US High Yield | $76.37 | 0.14% | -0.08% | -5.28% | -3.00% | Broad HY Credit Beta — **Below 200D (-3.0%)** |
| **`BKLN`** | Senior Lev Loans | $20.49 | -0.29% | 0.29% | -2.43% | 0.01% | Floating-Rate Leveraged Loan Market — Stable |
| **`BIZD`** | Private Credit BDCs | $12.24 | 4.17% | 0.25% | -13.68% | -2.90% | Private Credit / Direct Lending Health — Stable |

### AI & Tech Credit Peer Comparison (5Y CDS)

| Issuer | Sector | 5Y CDS | 1W Change | 1M Change | Implied 5Y Default |
| :--- | :--- | ---: | ---: | ---: | ---: |
| **CoreWeave** (`CRWV`) | Neocloud | **1,154.4 bp** | -39.8 bp | -178.0 bp | 61.8% |
| **SoftBank** (`SFTBY`) | AI HoldCo | **521.8 bp** | -51.4 bp | +50.7 bp | 35.3% |
| **Oracle** (`ORCL`) | AI Cloud / DB | **356.5 bp** | -7.0 bp | -4.7 bp | 25.7% |
| **Ford (Non-AI BBB-/BB+)** (`F`) | Non-AI Benchmark | **173.8 bp** | -4.9 bp | +4.7 bp | 13.5% |
| **Broadcom** (`AVGO`) | AI Semis | **166.5 bp** | +2.0 bp | -24.8 bp | 13.0% |
| **Intel** (`INTC`) | Semis | **142.1 bp** | -3.0 bp | -8.1 bp | 11.2% |
| **NVIDIA** (`NVDA`) | AI Semis | **129.9 bp** | -0.7 bp | -12.0 bp | 10.3% |
| **Meta** (`META`) | Hyperscaler | **106.1 bp** | -2.6 bp | -10.8 bp | 8.5% |
| **Alphabet** (`GOOGL`) | Hyperscaler | **83.9 bp** | -3.3 bp | -11.1 bp | 6.8% |
| **Amazon** (`AMZN`) | Hyperscaler | **83.1 bp** | -2.9 bp | -14.4 bp | 6.7% |
| **Apple** (`AAPL`) | Big Tech | **43.8 bp** | -1.3 bp | -1.9 bp | 3.6% |
| **Microsoft** (`MSFT`) | Hyperscaler | **43.3 bp** | -1.0 bp | -7.1 bp | 3.5% |

### Recent 7-Session Cash Bond Spread Tape (5Y G-Spread, bp)

| Date | CRWV | ORCL | META | AMZN | GOOG | MSFT | Hyperscaler Avg |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-12-23 | 1,065.1 bp | 314.1 bp | 80.1 bp | 59.2 bp | 47.2 bp | 31.1 bp | 54.4 bp |
| 2026-12-22 | 1,067.1 bp | 308.1 bp | 75.1 bp | 60.2 bp | 49.2 bp | 32.1 bp | 54.1 bp |
| 2026-12-21 | 1,056.0 bp | 294.0 bp | 61.0 bp | 63.0 bp | 52.0 bp | 32.0 bp | 52.0 bp |
| 2026-12-18 | 1,086.0 bp | 307.0 bp | 68.0 bp | 61.0 bp | 48.0 bp | 31.0 bp | 52.0 bp |
| 2026-12-17 | 1,124.1 bp | 316.1 bp | 91.0 bp | 63.2 bp | 49.2 bp | 32.1 bp | 58.9 bp |
| 2026-12-16 | 1,152.3 bp | 341.2 bp | 94.1 bp | 50.7 bp | 49.5 bp | 34.2 bp | 57.1 bp |
| 2026-12-15 | 1,208.0 bp | 296.0 bp | 97.0 bp | 62.0 bp | 52.0 bp | 35.0 bp | 61.5 bp |

### Recent 7-Session 5Y CDS Tape (bp)

| Date | CRWV | ORCL | Ford (Non-AI) | META | GOOG | AMZN | MSFT |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2026-12-24 | 1,154.4 bp | 356.5 bp | 173.8 bp | 106.1 bp | 83.9 bp | 83.1 bp | 43.3 bp |
| 2026-12-23 | 1,154.4 bp | 356.2 bp | 174.2 bp | 106.0 bp | 84.3 bp | 83.1 bp | 43.5 bp |
| 2026-12-22 | 1,156.1 bp | 355.2 bp | 174.9 bp | 105.1 bp | 84.9 bp | 83.4 bp | 43.3 bp |
| 2026-12-21 | 1,164.4 bp | 352.2 bp | 175.2 bp | 104.7 bp | 84.8 bp | 83.7 bp | 43.4 bp |
| 2026-12-18 | 1,175.2 bp | 355.5 bp | 177.1 bp | 106.9 bp | 85.9 bp | 85.3 bp | 43.9 bp |
| 2026-12-17 | 1,194.2 bp | 363.5 bp | 178.7 bp | 108.7 bp | 87.2 bp | 86.0 bp | 44.3 bp |
| 2026-12-16 | 1,286.1 bp | 377.9 bp | 180.8 bp | 111.4 bp | 90.2 bp | 88.9 bp | 45.5 bp |

### Portfolio Read-Across (`NBIS`, `EROC`, `BE`)

- **Neocloud vs. Hyperscaler Spread (`NBIS`):** `CRWV` trades at **1,154.4 bp** in 5Y CDS and **1,065.1 bp** in 5Y HoldCo cash bonds vs. hyperscalers at **43–106 bp** CDS (**54.4 bp** 5Y / **87.4 bp** 10Y bond avg). Stress remains concentrated in leveraged neocloud/private-credit balance sheets rather than core hyperscaler demand. Tightening in `CRWV` below **1,000 bp** and bond price > **88–90** removes neocloud multiple overhang.
- **AI Data Center & Power Offtakers (`BE`, `EROC`):** `ORCL` trades at **356.5 bp** in 5Y CDS (and **+182.7 bp** wider than non-AI BBB-/BB+ benchmark `Ford`) and **314.1 bp** 5Y / **351.5 bp** 10Y in cash bonds (`5s10s` slope **+37.4 bp** — positively sloped, multi-year CapEx overhang rather than immediate refi crisis). Watch **300 bp** (normalization) vs. **400 bp** (acute fallen-angel stress) and track `OWL`/`BIZD` for private-credit SPV funding capacity.

### Recent AI Credit & Debt Headlines (7d)

- `Dec 21` [‘Big Short’ Investor Steve Eisman Says CoreWeave Could Go Bankrupt and Sketched a $100 Million Bet Against Its Debt. CRWV Still Soared 36% Last Week](https://news.google.com/rss/articles/CBMinAFBVV95cUxOaEJvM2xIZ1BJdlJVTmhJcjlwNXQ5RGR4QXQ1WGlSS0tRbVgzaU9RMTNmeThuanVTNldRekp4VmdtakpuU3dQVlZMbUVSR1lXZTVCYlVnempUcUpuWW5wQmczamxKSk1DQ1VQT0VRUldFTUUwb1dEblhSYmVhdVpOS2ViZW5Ub1JxX0Eyb1JYVlZfZ0JMeElSOGF6enM?oc=5) — _Yahoo Finance_
- `Dec 23` [Oracle’s Debt-Fueled AI Bets Have Wiped $86 Billion From Larry Ellison’s Fortune In 2026](https://news.google.com/rss/articles/CBMimAFBVV95cUxNWUphdUdTZG53VFVXSGhKSjFpTGtxNWZQSlFfejhnNUZ3UWhUUW5XWE5hN0JKTlJSb3NfdVhWYzBYVkRGMm14YjNDMjItQmZ4T21ITDBvR2dQTWw3OVQyNlIybWIyenR4cml0S2ZZTmk5QTY1bTdTOFlpRnNxbDYtbko2Y05vZnJCaHVjeDdBeUJaSGY5VWNQUw?oc=5) — _Forbes_
- `Dec 21` [Warning Signs in AI Debt Are Making Stock Investors Nervous](https://news.google.com/rss/articles/CBMiqgFBVV95cUxPLXdKMkxSSXRnQ0NrOUxteF83RmlBSERzSy1Pc2E4NW4tWm9GcmJKOHJSZ2VOOEQzWmhIM1E5bFNjN3E0QjdsOFhNcU5SQjUxalVkNkhwU1NUM2pjNUlTWk53UWN2MnBIZ2xhdDNjLUR2Uk9SeEdoMHJMRjZyeENKT21DT0IyVEpRaGs4V19TSlhRdW5ZdmlJeVdYNm5yWXJqaS1FOXhLR0FBUQ?oc=5) — _WSJ_
- `Dec 19` [Oracle's Stock Collapsed in 2026. Is It a Buy for 2027?](https://news.google.com/rss/articles/CBMifEFVX3lxTE1vZWlXUTBxSlFnd1huZ0I1T1ZMZUl4NGhnNUp1MFc5NzJ1RnFncVMxLVpfcFFoTEVNVzM5QkxsRjVyQjIzTG9ZZWl4R21nMnpPSTdiZFlEWE42M0FqOU5ORjh4WTJSYzVhZVljOVRFVmZjTGZKc3NXZkFibUo?oc=5) — _Nasdaq_
- `Dec 23` [CoreWeave: Dirt Cheap, But Climbing A Huge Debt Wall (NASDAQ:CRWV)](https://news.google.com/rss/articles/CBMilgFBVV95cUxNSktJa0NrOHF5LTMxeTYzcDlxX1E5b2tKUHh3dXJsSjdhWjVMbXluRFlpNHE3Uzg0TnNucnFmRDdlUTJaYmpkRWNacEFxazNUcC04cWVhNnF3RzBSZVRTSmFLQWU3YlNiMjdnLXJfSzhXMkxYUHZLRDE4VW9VZGc4NWd2QlZ0Rlk0RjE4NkliUkZxVzF4d1E?oc=5) — _Seeking Alpha_
- `Dec 23` [What Has Oracle Stopped Telling Its Shareholders?](https://news.google.com/rss/articles/CBMirgFBVV95cUxPU0NSNTgtRkJFVVFjdVRlZUthMTh6bWJzUzZyekhrV0tGb2JrMTFGTWh1MEdPUHRrcnMxTS13SXJxeHFEZmZLLWFnNmdfOE94NzV1ZHdoUFNkSHhFazFHSkVqTlNrSFpzdzItSVBSNzVlSEY0SVh6bTdtZlhPOXlrSU0zbGwtNFBmNmw3cVJWSWx1Tjk1dFJhTVpWNTQ3SmlsNGFvZ3JDcmlERE1qWnc?oc=5) — _Trefis_

_Generated at 2026-12-26 12:06 UTC · Sources: [Gloom Data](https://gloom.sh/credit/oracle-cds) (5Y CDS: ORCL, CRWV, F, META, GOOG, AMZN, MSFT), [FINRA TRACE](https://www.finra.org/finra-data/fixed-income/corp-and-agency) (2Y/3.5Y/5Y/10Y & Conv cash bonds), [U.S. Treasury](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve) (par yield curve), Finviz (Credit-Equity & Private Credit tape), Google News RSS._
