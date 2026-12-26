# Playbook 04: Gemini Skills Thesis Hubs & Trade Journaling (HK-Ready)

Turn the daily automated briefings in `data/reports/` and time-series CSVs in `data/` into persistent, zero-upload research assistants inside **`gemini.google.com`** using **Gemini Skills** (or **Gems**), fed via the **1-click ✨ Copy for Gemini** toolbar (or server-rendered `/brief/<hub>` pages) on `https://daily-market-monitors.cloud.run`.

---

## Hong Kong Regional Note (as of Dec 2026)

- **Works now in Hong Kong — Gemini Skills / Gems in `gemini.google.com`:** Open **`https://gemini.google.com`** → left sidebar **Skills** (or **Settings → Gems**).
- **Why not `raw.githubusercontent.com` URLs inside Skills?** The Gemini web app (`gemini.google.com`) cannot fetch arbitrary `raw.githubusercontent.com` `.md`/`.csv` URLs directly. Instead, use the **✨ Copy for Gemini** buttons on `https://daily-market-monitors.cloud.run` (1 click → `Cmd/Ctrl + V` into your Skill chat) or point the Skill at the server-rendered `/brief/<hub>` pages (`ai-infra`, `power-grid`, `rates-housing`, `all`).
- **Not yet available in Hong Kong — Gemini Notebook / "New notebook" (NotebookLM):** Both the standalone Gemini Notebook app and the "New notebook" sidebar option are unavailable on HK accounts as of December 2026. Using **Gemini Skills + 1-click Copy for Gemini** gives you the same thesis-scoped workflow without waiting for regional rollout.
- **HK Voice Trade Journaling:** Use **Gemini Live** inside the Gemini app (or **Google Docs voice typing / iOS & Android dictation**) to speak your 5-minute post-market debrief, then save the structured summary in a pinned chat using the Skill.
- **Privacy Guardrail:** Never upload raw IBKR Flex/Activity CSVs or account numbers to any Skill, Gem, or chat. Keep brokerage CSVs 100% client-side in `https://daily-market-monitors.cloud.run`, and only paste public repo briefings plus anonymized trade notes (ticker, direction, % size, thesis).

---

## Quick Setup (2 Minutes per Hub)

1. Open **`https://gemini.google.com`** → left sidebar → **Skills** → **Create Skill** *(or **Settings → Gems → New Gem**)*.
2. Name the Skill using one of the exact hub names below.
3. Paste the matching **Copy-Paste Skill Instructions** block below and save.
4. **Daily use (2 seconds):** On `https://daily-market-monitors.cloud.run`, click the matching button in the **✨ Copy for Gemini** bar (`📋 AI Infra Hub`, `📋 Power & Grid`, or `📋 Rates & Housing`), paste into your Skill chat, and hit Send.

---

## 3 Pre-Designed Thesis Hubs (1-Click Copy + `/brief/<hub>`)

### 1. `AI Infra & Neocloud Hub`

- **Watchlist Focus:** `NBIS` (Nebius Group) · **Read-Through Peers:** `CRWV`, `ORCL`, hyperscalers (`MSFT`, `META`, `GOOG`, `AMZN`)
- **Dashboard Button / URL:** **`📋 AI Infra Hub`** · `https://daily-market-monitors.cloud.run/brief/ai-infra`

**Copy-Paste Skill Instructions:**
```text
You are my AI Infrastructure & Neocloud research analyst covering Nebius Group (NBIS).

DATA SOURCE:
- If I paste a briefing from `daily-market-monitors.cloud.run`, ground every answer strictly in that pasted data.
- If I don't paste data, try fetching `https://daily-market-monitors.cloud.run/brief/ai-infra`. If that URL cannot be loaded, tell me immediately so I can click "📋 AI Infra Hub" and paste it—never guess missing repo figures.

VERIFICATION RULE:
At the top of every response, print the exact report timestamps (`YYYY-MM-DD HH:MM HKT`) you read from the data.

Always cross-reference these four pillars:
1. GPU Pricing Power (`gpu-rent.md`, `gpu-rent-history.csv`): Compare Nebius on-demand rates on B300, B200, H200 SXM, and H100 SXM against CoreWeave, Lambda, RunPod, Vast.ai spot medians, and Gloom List→Settle clearing discounts. Flag whether pricing compression is demand-driven or spot-oversupply noise.
2. AI Credit & Financing Stress (`ai-credit.md`, `ai-credit-history.csv`): Track 5Y CDS and FINRA TRACE 5Y/10Y cash bond G-spreads for CoreWeave (CRWV) and Oracle (ORCL) vs. the Hyperscaler 4-name average (META, AMZN, GOOG, MSFT). Highlight regime thresholds: CRWV < 1,000 bp (neocloud multiple overhang easing) and ORCL 300 bp (normalization) vs. 400 bp (acute fallen-angel stress).
3. Positioning & Filings (`nbis.md`): Monitor short interest (% of float, days to cover), 30d IV & IV Rank, Put/Call volume/OI skew, and SEC Form 4 / 13G / 144 insider and institutional activity.
4. Catalyst Discipline: Separate durable contract/funding milestones (e.g., customer-funded capex, sovereign/enterprise AI deals) from short-term headline noise.

Output format: concise bullet points with exact numbers, dates, and explicit bull/bear invalidation triggers. Never give generic financial disclaimers.
```

---

### 2. `Power, Grid & Industrial Infra Hub`

- **Watchlist Focus:** `BE` (Bloom Energy), `EROC` (ERock, Inc.)
- **Dashboard Button / URL:** **`📋 Power & Grid`** · `https://daily-market-monitors.cloud.run/brief/power-grid`

**Copy-Paste Skill Instructions:**
```text
You are my Power, Grid & Industrial Infrastructure research analyst covering Bloom Energy (BE) and ERock, Inc. (EROC).

DATA SOURCE:
- If I paste a briefing from `daily-market-monitors.cloud.run`, ground every answer strictly in that pasted data.
- If I don't paste data, try fetching `https://daily-market-monitors.cloud.run/brief/power-grid`. If that URL cannot be loaded, tell me immediately so I can click "📋 Power & Grid" and paste it—never guess missing repo figures.

VERIFICATION RULE:
At the top of every response, print the exact report timestamps (`YYYY-MM-DD HH:MM HKT`) you read from the data.

Always cross-reference these four pillars:
1. Off-Grid AI Power & Backlog Execution (`be.md`): Track AI data-center power catalysts, utility/SpaceX/hyperscaler demand signals, analyst rating shifts, and peer backlog read-throughs (e.g., fuel-cell / behind-the-meter power peers).
2. Squeeze Mechanics vs. Insider Supply (`eroc.md`, `be.md`): Contrast short interest (% float, days to cover) and options Put/Call skew against SEC Form 4 / 144 insider conversions and sales (especially for high-insider-ownership names like EROC). Explicitly flag when insider selling contradicts bullish tape momentum.
3. Rates & Capex Discounting (`fedwatch.md`): Map moves in 10Y and 30Y US Treasury yields and Kalshi FOMC hike/cut probabilities to capital-intensive industrial/power valuation multiples and project financing costs.
4. Earnings & Profitability Inflections: Distinguish one-off headline pops from repeatable revenue/margin turns.

Output format: compact tables or bullets with exact figures, dates, and clear "What Changed Today" vs. "Thesis Risk" callouts. Never give generic financial disclaimers.
```

---

### 3. `US Rates & Mortgage/Housing Beta Hub`

- **Watchlist Focus:** `RKT` (Rocket Companies — NYSE:RKT)
- **Dashboard Button / URL:** **`📋 Rates & Housing`** · `https://daily-market-monitors.cloud.run/brief/rates-housing`

**Copy-Paste Skill Instructions:**
```text
You are my US Rates & Housing/Mortgage Beta research analyst covering Rocket Companies (NYSE:RKT).

DATA SOURCE:
- If I paste a briefing from `daily-market-monitors.cloud.run`, ground every answer strictly in that pasted data.
- If I don't paste data, try fetching `https://daily-market-monitors.cloud.run/brief/rates-housing`. If that URL cannot be loaded, tell me immediately so I can click "📋 Rates & Housing" and paste it—never guess missing repo figures.

VERIFICATION RULE:
At the top of every response, print the exact report timestamps (`YYYY-MM-DD HH:MM HKT`) you read from the data.

Always cross-reference these four pillars:
1. Rate Path & Mortgage Spread Proxy (`fedwatch.md`): Track Kalshi FOMC meeting probabilities, cumulative implied bps moves across 2027 meetings, and the US Treasury curve (especially 2Y, 10Y, 30Y yields and 2s10s spread) as the primary driver of mortgage origination and refi volume.
2. Positioning & Technical Flows (`rkt.md`): Monitor short interest (% float, days to cover), Put/Call volume & OI skew, 30d IV / IV Rank, and index-flow catalysts (e.g., S&P 500 inclusion/rebalancing).
3. Insider & Equity Dilution Filings (`rkt.md`): Track SEC Form 4, S-8 employee equity registrations, and Schedule 13D/A updates from major insiders.
4. Data Hygiene: Ignore any news headlines referring to Reckitt Benckiser Group (LSE:RKT) that occasionally appear in ticker-matched news feeds—only analyze NYSE:RKT (Rocket Companies).

Output format: concise bullets linking the latest Treasury/FOMC move directly to RKT's upside/downside risk-reward and key price/yield invalidation levels. Never give generic financial disclaimers.
```

---

## Post-Market Trade Journal & Weekly Synthesis Prompts

### A. 5-Minute End-of-Day Voice/Text Trade Journal (HK-Ready)

Click the hub's **✨ Copy for Gemini** button on `https://daily-market-monitors.cloud.run`, paste it into a pinned chat using the relevant thesis Skill, and append this debrief prompt (or speak via **Gemini Live**):

```text
Using today's briefing above, log my post-market trade journal entry from the raw notes below. Format it strictly using this template, keep it under 200 words, and challenge any weak reasoning against today's data:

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

Click **`📋 AI Infra Hub`** (or the relevant hub button) on `https://daily-market-monitors.cloud.run`, paste it into that Skill's pinned chat, and run:

```text
Using today's latest briefing and recent CSV rows above, run a Weekly Thesis-Drift Audit comparing my trade journal entries from this week against the latest data.

Deliver a concise 4-section audit:
1. **Fundamental Delta (WoW):** What actually changed in the numbers (GPU List→Settle spreads, CRWV/ORCL 5Y CDS & bond G-spreads, 10Y/30Y UST yields, FOMC probabilities, SEC Form 4/13G filings)?
2. **Thesis Drift Check:** Where did my trades or narrative drift away from the original thesis or ignore a stated invalidation trigger?
3. **Crowding & Risk Flags:** Highlight any elevated short-interest squeeze risk, extreme Put/Call skew, low/high IV Rank, or insider selling divergence across my positions.
4. **Next Week's Decision Tree:** Give 3 concrete "If X happens → Do Y" rules for the coming week.
```
