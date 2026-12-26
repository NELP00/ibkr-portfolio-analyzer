# Playbook 03 — Intraday Search AI Mode Alerts, Native Markdown Review & Calendar Agent Sync

> **Grounded in live repo snapshots (2026-12-26 HKT):** [`data/watchlist.json`](../data/watchlist.json), [`data/reports/fedwatch.md`](../data/reports/fedwatch.md), [`data/reports/ai-credit.md`](../data/reports/ai-credit.md), [`data/reports/gpu-rent.md`](../data/reports/gpu-rent.md), and ticker briefings (`nbis.md`, `be.md`, `eroc.md`, `rkt.md`).

---

## How This Playbook Fits the Daily Desk Schedule

GitHub Actions publishes fresh reports once per morning in a 30-minute window (**06:00–06:30 HKT**):

| Time (HKT) | Monitor | Published Artifact | Gap Covered by This Playbook |
| :--- | :--- | :--- | :--- |
| **06:00** | Stocks Watchlist (`NBIS`, `EROC`, `BE`, `RKT`) | `data/reports/{ticker}.md` | **Section A:** Intraday Search AI Mode alerts (06:30 → next 06:00 HKT) |
| **06:20** | Cloud GPU Rental Pricing | `data/reports/gpu-rent.md` | **Section A:** Spot/OD repricing & NVIDIA financing alerts |
| **06:25** | FedWatch & US Rates | `data/reports/fedwatch.md` | **Section C:** 2027 FOMC & OPEX Calendar sync + 06:45 HKT voice brief |
| **06:30** | AI Credit Stress (5Y CDS & TRACE) | `data/reports/ai-credit.md` | **Section B:** Native Markdown review, comments & diffs in Drive/Docs |

---

## Section A — Intraday Search AI Mode Watchlist Alerts (Tip #19)

Between the **06:30 HKT** GitHub Actions finish and the next day's **06:00 HKT** run—especially during **US pre-market (16:00–21:30 HKT)** and **US cash/after-hours (21:30–06:00 HKT)**—use **Google Search AI Mode** ongoing alerts to catch breaking SEC filings, credit regime breaks, and GPU price cuts before the next cron cycle.

### Quick Setup
1. Open **Google Search → AI Mode** on desktop or mobile.
2. Paste one prompt below per monitoring lane and enable **ongoing updates / follow-up alerts** (or pin the thread to re-run at US pre-market 20:30 HKT and US close 05:00 HKT).
3. Keep each alert tied to the exact quantitative thresholds from `data/reports/*.md` so you filter out recycled listicles.

### 1. `NBIS` — Nebius Group (CIK `0001513845`)
> **Current baseline (`nbis.md`):** Last **$95.17** (-0.15%) · Short Interest **23.60%** (2.28 DTC) · 30d IV **85.1%** (IV Rank 14) · P/C OI **0.97** · Analyst Mean **$204.96** (21 Buy / 9 Hold / 0 Sell). Active catalysts: NVIDIA >9% stake, $778M Israel AI deal, customer-funded share of $42.5B buildout, 2027 pre-tax breakeven path, Jane Street 5.8% 13G (Dec 2).

```text
Monitor Nebius Group (NASDAQ: NBIS, CIK 0001513845) for breaking intraday catalysts between 06:30 HKT and 06:00 HKT. Alert me immediately only on:
1. New SEC EDGAR filings (Form 6-K, 20-F, F-3/424B5 shelf or convertible offerings, Schedule 13D/13G institutional stakes, or Form 4/144 insider sales).
2. Material updates on NVIDIA's >9% stake, the $778M Israel AI deal, or customer prepayments / financing for the $42.5B data center buildout.
3. New hyperscaler/sovereign GPU capacity contracts, power/DC delivery delays, or analyst rating/target changes vs. the current $204.96 consensus.
Ignore generic retail commentary and recycled comparison articles. Return: timestamp (HKT), source URL, 2-bullet summary, and whether it is bullish, bearish, or dilution-related.
```

### 2. `BE` — Bloom Energy (CIK `0001664703`)
> **Current baseline (`be.md`):** Last **$212.42** (-2.34%) · Short Interest **8.57%** (1.50 DTC) · 30d IV **71.2%** (IV Rank 0) · P/C Vol **0.47** · Analyst Mean **$286.44** (26 Buy / 13 Hold / 1 Sell). Active catalysts: Off-grid AI data center fuel-cell demand, SpaceX power catalyst (Jefferies), Mizuho 2027 Top Long, Dec 17 Form 4 executive cluster sales (CCO, COO, CAO).

```text
Monitor Bloom Energy (NYSE: BE, CIK 0001664703) for breaking intraday catalysts. Alert me only on:
1. New behind-the-meter / off-grid AI data center fuel-cell orders, utility/hyperscaler/SpaceX power agreements, or backlog disclosures.
2. SEC Form 8-K, Form 4/144 insider selling clusters (following the Dec 17 executive sales), or debt/convertible refinancing news.
3. Major broker upgrades, downgrades, or price target revisions vs. the $286.44 consensus (especially Mizuho, Jefferies, or tier-1 energy/AI analysts).
4. Peer read-throughs from FuelCell Energy (FCEL) or grid-interconnection policy rulings affecting data center power timelines.
Summarize each alert in 3 bullets with exact MW/dollar figures and source links.
```

### 3. `EROC` — ERock, Inc. (CIK `0002110029`)
> **Current baseline (`eroc.md`):** Last **$8.77** (+6.69%) · Short Interest **56.02%** of float (16.12M shares, **5.02 DTC**) · Insider ownership **86.89%** · 30d IV **116.9%** (IV Rank 24) · P/C OI **0.23** · Analyst Mean **$17.67**. Active catalysts: Q3 $152.8M revenue & return to profit; heavy Dec 22 Form 4 conversions/sales by President, CFO, COO, and GC.

```text
Monitor ERock, Inc. (NYSE: EROC, CIK 0002110029) for high-impact intraday events—note the 56.02% short float and 5.02 days-to-cover squeeze profile. Alert me only on:
1. New SEC Form 4, Form 144, S-1/S-3 registration, or lockup-release filings (especially follow-on sales after the Dec 22 officer conversions/disposals).
2. Earnings release date confirmations, guidance updates following Q3's $152.8M revenue and return to profitability, or major customer/infrastructure contract wins.
3. Trading halts, abnormal volume spikes (>3x the 3.21M average), or short-squeeze / borrow-fee reports.
Keep alerts concise: filing/event type, share count or dollar impact, and source URL.
```

### 4. `RKT` — Rocket Companies (CIK `0001805284`)
> **Current baseline (`rkt.md`):** Last **$15.64** (+1.82%) · Short Interest **16.70%** (4.65 DTC) · 30d IV **41.8%** (IV Rank 0) · P/C Vol **0.23** / P/C OI **0.20** · Analyst Mean **$16.62**. Active catalysts: Upcoming S&P 500 inclusion flows, macro sensitivity to **10Y UST at 5.04%** and **30Y UST at 5.43%**, Dec 18 S-8 filing & Daniel Gilbert Dec 4 13D/A.

```text
Monitor Rocket Companies (NYSE: RKT, CIK 0001805284) ONLY—strictly exclude Reckitt Benckiser (LSE: RKT) news. Alert me on:
1. S&P 500 inclusion timeline updates, index rebalance effective dates, and estimated passive inflow figures.
2. SEC filings (Form 8-K, Form 4, Schedule 13D/A involving Daniel Gilbert, or equity/debt issuance).
3. US mortgage rate moves (30Y fixed MBA/Freddie Mac weekly prints), 10Y Treasury yield breaks above 5.15% or below 4.85% (current: 5.04%), and FOMC speaker remarks shifting Jan/Mar 2027 hike odds.
Output: event, rate/flow impact on NYSE: RKT, and link.
```

### 5. AI Credit Stress — CoreWeave (`CRWV`) & Oracle (`ORCL`) 5Y CDS & Debt Issuance
> **Current baseline (`ai-credit.md`):** Regime **`ELEVATED`** · `CRWV` 5Y CDS **1,154.4 bp** (61.8% implied 5Y default) / 5Y Cash Bond (`9.75% Oct '31 144A`, B1/B) **1,065.1 bp G-Spread** · `ORCL` 5Y CDS **356.5 bp** (25.7% implied default) / 5Y Cash Bond (`7.45% Nov '31`, Baa2/BBB-) **314.1 bp G-Spread** · Hyperscaler 4-name avg **79.2 bp CDS / 54.4 bp 5Y bond**.

```text
Monitor AI infrastructure credit markets for CoreWeave (CRWV), Oracle (ORCL), SoftBank (SFTBY), and major AI data center SPVs. Alert me immediately on:
1. CoreWeave 5Y CDS crossing below 1,000 bp (regime normalization—bullish NBIS multiple read-through) or above 1,300 bp (acute stress), or major price moves in the CRWV 9.75% Oct 2031 144A bond (current ~81.00 / 15.52% YTM).
2. Oracle 5Y CDS crossing below 300 bp (normalization) or above 400 bp (fallen-angel stress—read-through to BE and EROC), or Moody's/S&P/Fitch rating outlook changes on ORCL (currently Baa2/BBB-).
3. New high-yield bond offerings, GPU-backed debt facilities, covenant amendments, or distressed-debt headlines involving neoclouds or NVIDIA's $118B AI financing exposure.
Include exact spread/yield numbers, regime implication (NORMALIZING / ELEVATED / ACUTE STRESS), and read-across to NBIS, BE, and EROC.
```

### 6. Cloud GPU Spot & On-Demand Pricing (`H100` / `B200` / `B300` / `NVL72`)
> **Current baseline (`gpu-rent.md`):** **B300** List Index **$10.46** / Daily Settle **$8.08** / Nebius **$9.50** / CoreWeave **$18.80 OD ($5.40 Spot)** · **B200** List **$8.31** / Settle **$6.58** / Nebius **$8.50** / Lambda **$7.69** · **H100 SXM** List **$4.25** / Settle **$3.20** / Nebius **$4.50** / Vast.ai Median **$3.25** · **CoreWeave NVL72 Spot:** `GB200` **$5.85**, `GB300` **$7.69**.

```text
Monitor cloud GPU rental pricing and neocloud compute supply across Nebius AI Cloud, CoreWeave, Lambda Labs, RunPod, Vast.ai, and Gloom GPU Index. Alert me on:
1. Official on-demand or reserved rate changes for NVIDIA B300 (current Nebius $9.50, index $10.46), B200 (Nebius $8.50, index $8.31), H200 SXM (Nebius $5.40), or H100 SXM (Nebius $4.50, index $4.25).
2. Daily clearing settle drops >5% in a single day or list-to-settle discounts widening beyond -30% (currently -20.8% to -24.7%).
3. Strategic shifts in NVIDIA direct GPU rentals, GB200/GB300 NVL72 rack availability, or neocloud CapEx/financing pauses (e.g., SoftBank Ohio DC or hyperscaler cluster cancellations).
Format as a 1-line price delta plus a 2-sentence read-across for NBIS pricing power.
```

### Intraday Alert Triage Cheatsheet

| Signal | Trigger Threshold | Immediate Desk Action |
| :--- | :--- | :--- |
| **`CRWV` 5Y CDS** | `< 1,000 bp` or `> 1,300 bp` | Reassess `NBIS` valuation overhang / neocloud beta sizing |
| **`ORCL` 5Y CDS** | `< 300 bp` or `> 400 bp` | Check fallen-angel risk read-through to `BE` & `EROC` |
| **10Y UST Yield** | `< 4.85%` or `> 5.15%` (now `5.04%`) | Re-evaluate `RKT` mortgage beta & high-duration AI names |
| **B300 / B200 Settle** | `> ±5%` 1D move or Nebius list change | Audit `NBIS` unit economics vs. CoreWeave/Lambda |
| **SEC Form 4 / S-3 / F-3** | Any new shelf or officer cluster sale | Run `/dilution-check` (see `playbooks/02-chrome-skills-prompts.md`) |

---

## Section B — Native Markdown Review in Google Drive & Docs (Tip #5)

Because every daily monitor in this repo publishes clean GitHub-Flavored Markdown to `data/reports/*.md`, you can review, annotate, and archive briefings **natively in Google Drive and Google Docs without converting them to `.gdoc`**.

### Step-by-Step Review Workflow
1. **Sync or Drop Reports into Drive (Keep `.md` Extension)**
   - Create a Drive folder: `Daily Market Monitors/Daily Reports/`.
   - Copy or sync `data/reports/fedwatch.md`, `ai-credit.md`, `gpu-rent.md`, `nbis.md`, `be.md`, `eroc.md`, and `rkt.md` (either via **Google Drive for Desktop** pointed at a local export folder, or drag-and-drop weekly snapshots directly into Drive).
   - **Do not** enable "Convert uploads to Google Docs editor format" in Drive Settings—keep them as native `.md` files so tables and headings stay Git-compatible.
2. **Fast Morning Scan via Drive Preview**
   - Double-click any `.md` file in Google Drive to open the **rendered Markdown preview**—all pipe tables (e.g., the 8-meeting Kalshi FOMC probability grid in `fedwatch.md`, the 7-session TRACE/CDS tapes in `ai-credit.md`, and the 6-provider GPU pricing matrix in `gpu-rent.md`) and clickable SEC EDGAR / news links render cleanly.
3. **Deep Review & Inline Comments in Google Docs**
   - Click **Open with → Google Docs** to edit or review the `.md` file directly in Docs while preserving its Markdown structure.
   - Highlight specific rows to drop timestamped **Comments (`Ctrl+Alt+M` / `Cmd+Option+M`)** for trade-plan accountability, for example:
     - On `ai-credit.md`: *"CRWV 5Y CDS tightened -178.0 bp 1M to 1,154.4 bp; watch 1,000 bp break for NBIS add."*
     - On `eroc.md`: *"Four officers filed Form 4 conversions/sales on Dec 22 with 56.02% short float—size conservatively into Q4 print."*
     - On `rkt.md`: *"Ignore LSE:RKT Reckitt RSS headlines; focus on S&P 500 inclusion date & 10Y UST 5.04%."*
4. **Track Regime Shifts with Version History**
   - When you upload a newer day's `ai-credit.md` or `gpu-rent.md` with the same filename in Drive, Drive automatically stores it as a new version (right-click → **File information → Manage versions** or **File → Version history** inside Docs).
   - Compare weekly snapshots side-by-side to audit how `ORCL` 5Y CDS, `B300` settle rates, or `NBIS` short interest drifted over time—without manually building a changelog.
5. **Chart Visibility Note**
   - `ai-credit.md` and `gpu-rent.md` embed remote SVGs (`raw.githubusercontent.com/NELP00/daily-market-monitors/main/data/ai-credit-trend.svg` and `gpu-rent-trend.svg`). If Drive/Docs preview does not render external SVGs inline, keep the hosted dashboard (`https://daily-market-monitors.cloud.run`) open in an adjacent tab while annotating the Markdown in Docs.

---

## Section C — Gemini Agent & Gemini Live Calendar Sync (Tips #16 & #13)

Use **Gemini Agent (Tip #16)** with Google Calendar connected to keep every macro rate decision, earnings release, and monthly OPEX on your HKT calendar—then run **Gemini Live (Tip #13)** at **06:45 HKT** right after the automated monitors finish.

### 1. Sync 2027 FOMC Meetings from `fedwatch.md` (Gemini Agent — Tip #16)

Current Kalshi base cases from [`data/reports/fedwatch.md`](../data/reports/fedwatch.md) (as of **2026-12-26**):

| Meeting | Kalshi Base Case | Cum. Implied Move | Announcement Time (HKT) |
| :--- | :--- | ---: | :--- |
| **Jan 2027** | **Hike 25bp (86.3%)** · Hold 11.2% | +22 bps | **03:00 HKT** (+1d, EST) |
| **Mar 2027** | **Hike 25bp (60.9%)** · Hold 34.2% | +36 bps | **02:00 HKT** (+1d, EDT) |
| **Apr 2027** | **Hold (64.8%)** · Hike 25bp 24.4% | +40 bps | **02:00 HKT** (+1d, EDT) |
| **Jun 2027** | **Hold (61.9%)** · Hike 25bp 31.2% | +46 bps | **02:00 HKT** (+1d, EDT) |
| **Jul 2027** | **Hold (81.9%)** · Cut 25bp 11.6% | +45 bps | **02:00 HKT** (+1d, EDT) |
| **Sep 2027** | **Hold (80.5%)** · Cut 25bp 13.2% | +42 bps | **02:00 HKT** (+1d, EDT) |
| **Oct 2027** | **Hold (87.9%)** · Cut 25bp 9.2% | +40 bps | **02:00 HKT** (+1d, EDT) |
| **Dec 2027** | **Hold (90.5%)** · Cut 25bp 6.5% | +39 bps | **03:00 HKT** (+1d, EST) |

**Copy-paste prompt for Gemini Agent:**
```text
Look up the official Federal Reserve 2027 FOMC meeting schedule for all 8 meetings (Jan, Mar, Apr, Jun, Jul, Sep, Oct, Dec 2027) and create Google Calendar events on my calendar in Hong Kong Time (Asia/Hong_Kong, UTC+8):
- Event title format: "FOMC Rate Decision — [Month 2027]"
- Event time: 2:00 PM ET statement converted to HKT (03:00–04:00 HKT the next morning during US Standard Time for Jan & Dec 2027; 02:00–03:00 HKT the next morning during US Daylight Saving Time for Mar–Oct 2027).
- Add a 24-hour reminder ("Check data/reports/fedwatch.md, 10Y UST vs 5.04%, and RKT positioning").
- In each event description, include the current Kalshi baseline from my Dec 26, 2026 FedWatch report:
  • Jan 2027: Hike 25bp (86%), cum. +22 bps
  • Mar 2027: Hike 25bp (61%), cum. +36 bps
  • Apr 2027: Hold (65%), cum. +40 bps
  • Jun 2027: Hold (62%), cum. +46 bps (SEP / Dot Plot)
  • Jul 2027: Hold (82%), cum. +45 bps
  • Sep 2027: Hold (80%), cum. +42 bps (SEP / Dot Plot)
  • Oct 2027: Hold (88%), cum. +40 bps
  • Dec 2027: Hold (91%), cum. +39 bps (SEP / Dot Plot)
Confirm the exact dates and HKT times before creating any duplicate events.
```

### 2. Sync Watchlist Earnings & Monthly OPEX (Gemini Agent — Tip #16)

**Copy-paste prompt for Gemini Agent:**
```text
Create Google Calendar events in Hong Kong Time (Asia/Hong_Kong) for Q1 2027 trading catalysts across my watchlist and macro bellwethers:
1. Next confirmed or estimated earnings release dates for:
   - Watchlist: NBIS (Nebius Group — 23.6% short float, 85.1% IV), BE (Bloom Energy — 71.2% IV, SpaceX/AI power catalyst), EROC (ERock, Inc. — 56.0% short float, 116.9% IV), RKT (Rocket Companies — S&P 500 inclusion & 10Y UST beta).
   - Credit & GPU bellwethers: ORCL (Oracle — 356.5 bp 5Y CDS), CRWV (CoreWeave — 1,154.4 bp 5Y CDS), NVDA (NVIDIA — GPU rental/financing exposure).
   Mark unconfirmed dates as "[Est.]" and set a 48-hour reminder to review SEC EDGAR filings and options IV Rank.
2. Monthly US Equity Options Expiration (OPEX) for Jan–Jun 2027 (3rd Friday of each month, set at 21:30 HKT US open, tagging Mar & Jun as "Quad Witching"). In the description note: "Check high-OI tickers: NBIS (1.79M OI, 0.97 P/C), RKT (1.01M OI, 0.20 P/C), BE (969K OI, 1.03 P/C), EROC (56% short float)."
```

### 3. Morning 06:45 HKT Voice Rundown (Gemini Live — Tip #13)

Run this in **Gemini Live** (mobile or desktop voice mode) at **06:45 HKT** right after the 06:00–06:30 HKT cron runs finish, while commuting or prepping for the day:

```text
Good morning—give me a crisp 90-second HK morning market desk briefing in plain spoken English. Check my Google Calendar for any FOMC, earnings, or OPEX events in the next 72 hours, then walk me through overnight developments across my four desk pillars:
1. Watchlist movers & filings: NBIS (baseline $95.17, 23.6% short float), BE ($212.42, AI data center power), EROC ($8.77, 56% short float), and NYSE: RKT ($15.64, S&P 500 inclusion—skip Reckitt Benckiser).
2. US Rates & FedWatch: Any shift in 10Y Treasury yield vs. 5.04% or Jan/Mar 2027 Fed hike odds (86% / 61%).
3. AI Credit Stress: Whether CoreWeave 5Y CDS (1,154 bp) or Oracle 5Y CDS (357 bp) moved toward their regime thresholds (CRWV 1,000/1,300 bp; ORCL 300/400 bp).
4. GPU Compute Pricing: Any overnight pricing or financing headlines for B300 ($8.08 settle), B200 ($6.58 settle), or Nebius vs. CoreWeave.
End with my top 2 action items before US pre-market opens at 16:00 HKT. Ask me if I want to drill into any single ticker.
```

---

*Related playbooks: [`01-google-sheets-ai-comps.md`](./01-google-sheets-ai-comps.md) · [`02-chrome-skills-prompts.md`](./02-chrome-skills-prompts.md) · [`04-gemini-notebooks-and-thesis-hubs.md`](./04-gemini-notebooks-and-thesis-hubs.md)*
