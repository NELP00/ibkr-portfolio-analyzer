## Systematic Flows & Positioning Daily Briefing — 2026-12-26 19:39 HKT

**Positioning Regime: `STOCK-PICKER GRIND`**
> **Desk Stance:** Balanced systematic flows without acute forced selling or extreme crowding. Let idiosyncratic catalysts (GPU rent spreads, CDS thresholds, earnings) drive sizing.

### Executive Positioning Snapshot
| Pillar | Live Signal | Interpretation |
| :--- | :--- | :--- |
| **VIX Term Structure** | VIX **14.82** (-5.56 5D) · VIX3M **18.71** · Ratio **0.792** | **Contango (Calm)** (1Y VIX pct: 7th) |
| **Vol-Control (10% Target)** | Implied Equity Alloc **71%** (SPY ~13.8% est. 1M RV) | Balanced allocation |
| **CTA Equity Trend** | Composite Score **-4 / 100** (SPY/QQQ/IWM) | **Neutral / Mixed** |
| **CFTC COT (Leveraged Funds)** | ES Net **-376,183** (44th 52W pct) · NQ **-9,957** | Report as of `2026-12-21` |

![VIX vs VIX3M Term Structure Trend](https://raw.githubusercontent.com/NELP00/daily-market-monitors/main/data/positioning-trend.svg)

### 1. CTA Trend Signals & Flip Trigger Levels
| Ticker | Asset | Price (1W / 1M / YTD) | vs 20 / 50 / 200-DMA | Flip Triggers (20D / 50D / 200D) | Est. 1M RV | CTA Score |
| :--- | :--- | :--- | :--- | :--- | ---: | ---: |
| **`SPY`** | S&P 500 | **$740.23** (2.93% / 2.98% / 8.55%) | 2.46% / 0.22% / 0.43% | $722.46 / $738.61 / $737.06 | 13.8% | **+17** |
| **`QQQ`** | Nasdaq-100 | **$680.84** (2.02% / 6.70% / 10.83%) | 3.62% / 1.19% / -1.12% | $657.05 / $672.83 / $688.55 | 19.1% | **+17** |
| **`IWM`** | Russell 2000 | **$268.07** (1.19% / 0.35% / 8.90%) | -0.16% / -1.57% / -4.39% | $268.50 / $272.35 / $280.38 | 14.6% | **-47** |
| **`TLT`** | 20Y Treasury | **$79.67** (-1.13% / -2.23% / -8.59%) | -1.33% / -1.48% / -4.22% | $80.74 / $80.87 / $83.18 | 6.1% | **-51** |
| **`DBMF`** | Managed Futures (CTA ETF) | **$31.90** (0.00% / 1.01% / 13.68%) | 0.25% / -0.38% / 1.79% | $31.82 / $32.02 / $31.34 | 4.4% | **+13** |

### 2. CFTC Commitment of Traders (TFF — Leveraged Funds vs. Asset Managers)
| Contract | Market | Report Date | Lev Funds Net | WoW Chg | % of OI | 52W Pct | Asset Mgrs Net |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| **`ES`** | S&P 500 E-Mini | 2026-12-21 | **-376,183** | -199,899 | -20.1% | **44%** | +899,685 |
| **`NQ`** | Nasdaq-100 E-Mini | 2026-12-21 | **-9,957** | -16,523 | -3.8% | **79%** | +72,801 |
| **`RTY`** | Russell 2000 E-Mini | 2026-12-21 | **-26,229** | -18,091 | -6.7% | **88%** | +14,553 |
| **`ZN`** | 10Y US Treasury | 2026-12-21 | **-2,607,232** | -68,010 | -41.4% | **4%** | +3,242,774 |

_Note: CFTC Leveraged Funds = hedge funds, CTAs & commodity pools; 52W Pct < 20% indicates washed-out/short positioning (contrarian fuel), > 85% indicates crowded longs._

---
_Automated daily monitor via GitHub Actions (`scripts/monitor_positioning.py`)._
