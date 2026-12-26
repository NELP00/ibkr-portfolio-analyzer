# Playbook 04: Gemini App Notebooks, Thesis Hubs & Trade Journaling

Turn the daily automated briefings in `data/reports/` and time-series CSVs in `data/` into persistent, thesis-scoped research workspaces inside the **Gemini app** (Tip #10), paired with a 5-minute post-market voice/text trade journal (Tips #21–22).

---

## Hong Kong Regional Note (as of Dec 2026)

- **Available now in Hong Kong — Notebooks in the Gemini App (Tip #10):** Open the Gemini app side panel → **New notebook**. You can attach local `.md`/`.csv` files, set per-notebook Custom Instructions, and keep chat history grounded in those sources.
- **Not yet available in Hong Kong — Standalone Gemini Notebook / NotebookLM Mobile App (Tips #21–22):** The dedicated mobile app (native mobile Audio Overviews and one-tap audio capture) is not yet available in Hong Kong as of December 2026.
- **HK Workaround for Voice Trade Journaling:** Use **Gemini Live** inside the Gemini app (or **Google Docs voice typing / iOS & Android dictation**) to speak your 5-minute post-market debrief, then save the structured summary directly into your Gemini app notebook.
- **Privacy Guardrail:** Never upload raw IBKR Flex/Activity CSVs or account numbers to any notebook. Keep brokerage CSVs 100% client-side in `web/`, and only attach public repo reports (`data/reports/*.md`, `data/*.csv`) plus anonymized trade notes (ticker, direction, % size, thesis).

---

## Quick Setup (2 Minutes per Hub)

1. Open the **Gemini app** → left side panel → **New notebook**.
2. Name the notebook using one of the exact hub names below.
3. Click **Add sources** and upload the listed `data/reports/*.md` and `data/*.csv` files from this repo (re-upload weekly or ahead of earnings/FOMC).
4. Open **Custom Instructions** for the notebook and paste the matching block below.

---

## 3 Pre-Designed Thesis Hubs

### 1. `AI Infra & Neocloud Hub`

- **Watchlist Focus:** `NBIS` (Nebius Group) · **Read-Through Peers:** `CRWV`, `ORCL`, hyperscalers (`MSFT`, `META`, `GOOG`, `AMZN`)
- **Attach Sources:**
  - `data/reports/nbis.md`
  - `data/reports/gpu-rent.md`
  - `data/reports/ai-credit.md`
  - `data/gpu-rent-history.csv`
  - `data/ai-credit-history.csv`

**Copy-Paste Custom Instructions:**
```text
You are my AI Infrastructure & Neocloud research analyst covering Nebius Group (NBIS).
Ground every answer strictly in the attached daily briefings and CSV histories before using general knowledge.

Always track and cross-reference these four pillars:
1. GPU Pricing Power (`gpu-rent.md`, `gpu-rent-history.csv`): Compare Nebius on-demand rates on B300, B200, H200 SXM, and H100 SXM against CoreWeave, Lambda, RunPod, Vast.ai spot medians, and Gloom List→Settle clearing discounts. Flag whether pricing compression is demand-driven or spot-oversupply noise.
2. AI Credit & Financing Stress (`ai-credit.md`, `ai-credit-history.csv`): Track 5Y CDS and FINRA TRACE 5Y/10Y cash bond G-spreads for CoreWeave (CRWV) and Oracle (ORCL) vs. the Hyperscaler 4-name average (META, AMZN, GOOG, MSFT). Highlight regime thresholds: CRWV < 1,000 bp (neocloud multiple overhang easing) and ORCL 300 bp (normalization) vs. 400 bp (acute fallen-angel stress).
3. Positioning & Filings (`nbis.md`): Monitor short interest (% of float, days to cover), 30d IV & IV Rank, Put/Call volume/OI skew, and SEC Form 4 / 13G / 144 insider and institutional activity.
4. Catalyst Discipline: Separate durable contract/funding milestones (e.g., customer-funded capex, sovereign/enterprise AI deals) from short-term headline noise.

Output format: concise bullet points with exact numbers, dates, and explicit bull/bear invalidation triggers. Never give generic financial disclaimers.
```

---

### 2. `Power, Grid & Industrial Infra Hub`

- **Watchlist Focus:** `BE` (Bloom Energy), `EROC` (ERock, Inc.)
- **Attach Sources:**
  - `data/reports/be.md`
  - `data/reports/eroc.md`
  - `data/reports/fedwatch.md`
  - *(Optional credit read-across: `data/reports/ai-credit.md` for `ORCL` AI data-center offtaker stress)*

**Copy-Paste Custom Instructions:**
```text
You are my Power, Grid & Industrial Infrastructure research analyst covering Bloom Energy (BE) and ERock, Inc. (EROC).
Ground every answer in the attached briefings before adding outside context.

Always track and cross-reference these four pillars:
1. Off-Grid AI Power & Backlog Execution (`be.md`): Track AI data-center power catalysts, utility/SpaceX/hyperscaler demand signals, analyst rating shifts, and peer backlog read-throughs (e.g., fuel-cell / behind-the-meter power peers).
2. Squeeze Mechanics vs. Insider Supply (`eroc.md`, `be.md`): Contrast short interest (% float, days to cover) and options Put/Call skew against SEC Form 4 / 144 insider conversions and sales (especially for high-insider-ownership names like EROC). Explicitly flag when insider selling contradicts bullish tape momentum.
3. Rates & Capex Discounting (`fedwatch.md`): Map moves in 10Y and 30Y US Treasury yields and Kalshi FOMC hike/cut probabilities to capital-intensive industrial/power valuation multiples and project financing costs.
4. Earnings & Profitability Inflections: Distinguish one-off headline pops from repeatable revenue/margin turns.

Output format: compact tables or bullets with exact figures, dates, and clear "What Changed Today" vs. "Thesis Risk" callouts.
```

---

### 3. `US Rates & Mortgage/Housing Beta Hub`

- **Watchlist Focus:** `RKT` (Rocket Companies)
- **Attach Sources:**
  - `data/reports/rkt.md`
  - `data/reports/fedwatch.md`

**Copy-Paste Custom Instructions:**
```text
You are my US Rates & Housing/Mortgage Beta research analyst covering Rocket Companies (RKT).
Ground every answer in `rkt.md` and `fedwatch.md`.

Always track and cross-reference these four pillars:
1. Rate Path & Mortgage Spread Proxy (`fedwatch.md`): Track Kalshi FOMC meeting probabilities, cumulative implied bps moves across 2027 meetings, and the US Treasury curve (especially 2Y, 10Y, 30Y yields and 2s10s spread) as the primary driver of mortgage origination and refi volume.
2. Positioning & Technical Flows (`rkt.md`): Monitor short interest (% float, days to cover), Put/Call volume & OI skew, 30d IV / IV Rank, and index-flow catalysts (e.g., S&P 500 inclusion/rebalancing).
3. Insider & Equity Dilution Filings (`rkt.md`): Track SEC Form 4, S-8 employee equity registrations, and Schedule 13D/A updates from major insiders.
4. Data Hygiene: Ignore any news headlines referring to Reckitt Benckiser Group (LSE:RKT) that occasionally appear in ticker-matched news feeds—only analyze NYSE:RKT (Rocket Companies).

Output format: concise bullets linking the latest Treasury/FOMC move directly to RKT's upside/downside risk-reward and key price/yield invalidation levels.
```

---

## Post-Market Trade Journal & Weekly Synthesis Prompts

### A. 5-Minute End-of-Day Voice/Text Trade Journal (HK-Ready)

Use **Gemini Live** (voice) or paste directly into the relevant thesis hub (or a dedicated `Trade Journal — 2026–2027` notebook) right after US market close / HKT morning review:

```text
Log today's post-market trade journal entry from my raw notes below. Format it strictly using this template, keep it under 200 words, and challenge any weak reasoning against the attached briefings:

### Trade Journal — [YYYY-MM-DD]
- **Ticker & Action:** (Buy / Add / Trim / Exit / No Trade + % portfolio size, no dollar totals)
- **Thesis Pillar:** (Which hub & specific catalyst/metric drove the decision)
- **Market Alignment:** (Does today's `gpu-rent.md`, `ai-credit.md`, or `fedwatch.md` data confirm or contradict this trade?)
- **Execution Grade (1–5):** (Entry discipline, sizing, patience)
- **Behavioral Check:** (FOMO, revenge trading, anchoring, or calm execution?)
- **Hard Invalidation Trigger:** (Exact price, credit spread, GPU rate, or Treasury yield that proves me wrong)
- **Tomorrow's 1 Action:** (Single concrete check or alert)

My raw debrief:
[Speak via Gemini Live / voice dictation or paste bullet notes here]
```

### B. Weekly Thesis-Drift Audit (Run Every Sunday HKT)

Refresh the attached `data/reports/*.md` and `data/*.csv` files in each hub, then run this prompt:

```text
Run a Weekly Thesis-Drift Audit comparing my trade journal entries from this week against the latest attached briefings and CSV time series.

Deliver a concise 4-section audit:
1. **Fundamental Delta (WoW):** What actually changed in the numbers (GPU List→Settle spreads, CRWV/ORCL 5Y CDS & bond G-spreads, 10Y/30Y UST yields, FOMC probabilities, SEC Form 4/13G filings)?
2. **Thesis Drift Check:** Where did my trades or narrative drift away from the original thesis or ignore a stated invalidation trigger?
3. **Crowding & Risk Flags:** Highlight any elevated short-interest squeeze risk, extreme Put/Call skew, low/high IV Rank, or insider selling divergence across my positions.
4. **Next Week's Decision Tree:** Give 3 concrete "If X happens → Do Y" rules for the coming week.
```
