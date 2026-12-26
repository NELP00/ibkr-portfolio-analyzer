# Playbook 02 — Gemini in Chrome Skills (`/`) & Side Panel Prompts

A copy-paste library of reusable **Gemini in Chrome Skills** (Tip #6) and **Side Panel / multi-tab workflows** (Tip #35) tailored to this desk's watchlist (`NBIS`, `EROC`, `BE`, `RKT`) and live dashboard (`https://daily-market-monitors.cloud.run`).

> **Privacy guardrail:** Never invoke Chrome Side Panel prompts on raw IBKR CSV exports, account statements, or open brokerage positions. Keep IBKR CSV analysis 100% client-side inside the dashboard's local analyzer.

---

## Quick Setup: Saving a Skill

### Option A — Gemini in Chrome (when available on your profile)
1. Open **Gemini in Chrome** (click the Gemini icon in the top-right toolbar to open the **Side Panel**; check `chrome://settings/ai` on latest desktop Chrome while signed in and not in Incognito).
2. In the prompt box, click **`+`** (or type **`/`**) → **Create / Save Skill** (or run a prompt once and click **Save as Skill**).
3. Enter the **Skill Name** (e.g., `dilution-check`), paste the exact **Copy-Paste Prompt** below, and save.
4. On any target page (or with multiple research tabs open), open the Side Panel, type **`/`** (or click **`+`**), select the skill, and press Enter.

### Option B — Hong Kong / No "Ask Gemini" Button Yet? Use `gemini.google.com` Skills
Gemini in Chrome is rolling out gradually in Hong Kong, so some accounts do not see the Chrome toolbar icon yet. You can save the **exact same 6 prompts** inside **`https://gemini.google.com` → Skills → Create Skill** (or **Settings → Gems**):
- For **`/desk-triage`**: click **`📋 Full Desk`** in the **✨ Copy for Gemini** bar on `https://daily-market-monitors.cloud.run` and paste straight into your Gemini Skill chat.
- For SEC filings / OptionCharts / earnings releases: paste the relevant section or text directly into your Gemini Skill chat.

| Skill | Primary Target Pages | Desk Use Case |
| :--- | :--- | :--- |
| `/dilution-check` | SEC EDGAR (`S-1`, `F-3`, `424B5`, `10-Q`, `20-F`) | Catch ATM programs, convertibles, warrants, lockups, share drift |
| `/compare-tabs` | Multi-tab (`NBIS` vs `CRWV` vs `ORCL` tabs) | Side-by-side earnings, GPU pricing, or analyst note comparison |
| `/desk-triage` | `https://daily-market-monitors.cloud.run` *(or `📋 Full Desk` copy)* | Morning top-3 cross-monitor synthesis (Stocks + Rates + GPU + Credit) |
| `/options-flow-read` | OptionCharts, Finviz quote/options pages | Translate 30d IV, IV Rank, P/C OI, short float & DTC into sizing |
| `/earnings-red-flags` | Earnings press releases & call transcripts | Flag guidance walk-backs, CapEx spikes, RPO caveats, margin squeeze |
| `/credit-stress-check` | Bond/CDS news, TRACE/Gloom, credit notes | Extract maturity walls, covenants & neocloud equity multiple read-through |

---

## 1. `/dilution-check`

- **Target websites:** SEC EDGAR HTML filings (`sec.gov/Archives/edgar/...`) for `S-1`, `F-3`, `424B5`, `10-Q`, `20-F`, `6-K`, or `8-K` (e.g., `NBIS` CIK `0001513845`, `EROC` `0002110029`, `BE` `0001664703`, `RKT` `0001805284`).
- **Expected output:** A 5-row Dilution Risk Table (Instrument, Size/Cap, Conversion/Strike Price, Expiry/Lockup Date, % Potential Dilution) + a 2-sentence **Overhang Verdict** (`LOW` / `MODERATE` / `HIGH`).

**Copy-Paste Prompt:**
```text
Act as an equity capital markets analyst auditing this SEC filing for dilution overhang. Scan the current page strictly for:
1. Active or newly registered ATM (at-the-market) equity offerings and remaining capacity ($).
2. Shelf registrations (`S-3`/`F-3`/`424B5`) and resale prospectuses for selling shareholders.
3. Convertible notes (principal, coupon, conversion price, capped-call/hedge offsets, maturity).
4. Warrants, RSUs/options overhang, and upcoming insider/IPO lockup expiration dates.
5. Basic vs. diluted share count drift (QoQ and YoY) and any recent Form 4 / 144 / 13G supply signals referenced.

Output:
- A Markdown table with columns: `Instrument | Size / Shares | Trigger / Strike Price | Key Date / Lockup | Est. % Dilution | Exact Filing Section`.
- Quote exact dollar figures and share counts; write "Not disclosed in this filing" if absent (never guess).
- End with a 2-sentence **Overhang Verdict** (`LOW`, `MODERATE`, or `HIGH`) stating the nearest price or date catalyst where supply could hit the tape.
```

---

## 2. `/compare-tabs`

- **Target websites:** 2–4 open Chrome tabs comparing `NBIS`, `CRWV`, and `ORCL` (earnings releases, cloud GPU pricing pages, Gloom/provider rate cards, or sell-side/Substack notes). *Tip #35: Select/reference the open tabs via `@` or tab-context toggle in the Side Panel.*
- **Expected output:** A normalized side-by-side comparison table across open tabs + a 3-bullet **Relative Value & Edge** takeaway.

**Copy-Paste Prompt:**
```text
Compare all open tabs I have attached for `NBIS`, `CRWV`, and/or `ORCL` (or the peers currently open). Normalize units across tabs before comparing.

Extract and align side by side:
1. Growth & Demand: Revenue/ARR growth, RPO/backlog, and contracted vs. uncontracted capacity.
2. Unit Economics & Pricing: GPU $/GPU-hr rates (`B300`, `B200`, `H200`, `H100`, `GB200/GB300 NVL72`), on-demand vs. spot/reserved discounts, and gross/EBITDA margins.
3. Capital Intensity & Funding: CapEx run-rate, customer prepayments/deposits, debt/lease obligations, and financing cost.
4. Key Divergence: Where the narratives or numbers directly contradict each other.

Output:
- One compact Markdown comparison table with columns for each open tab/ticker.
- 3 concise bullets under **Relative Value & Edge** identifying which name has the strongest pricing power, cleanest balance sheet, and most mispriced risk. Cite the tab/source for every number.
```

---

## 3. `/desk-triage`

- **Target websites:** `https://daily-market-monitors.cloud.run` (run after the 06:00–06:30 HKT daily monitor batch lands).
- **Expected output:** Top 3 ranked cross-monitor trade/risk signals + a 1-line **Regime Banner** covering Rates, GPU Pricing, and Credit Stress.

**Copy-Paste Prompt:**
```text
Read the current `daily-market-monitors.cloud.run` dashboard briefing and synthesize cross-monitor signals across:
- **Stocks Watchlist** (`NBIS`, `EROC`, `BE`, `RKT`): price move, short float/DTC, 30d IV & IV Rank, P/C OI, RSI/Rel Vol, insider MSPR, Form 4/13G/144/8-K/10-Q/20-F filings, and flagged catalysts.
- **GPU Rental Pricing**: Gloom List Index vs. Daily Settle (`B300`, `B200`, `H200`, `H100`), List→Settle discount, and Nebius vs. CoreWeave/Vast.ai spot spreads.
- **FedWatch & US Rates**: Kalshi FOMC hike/cut/hold base case, cumulative implied move, 2Y/10Y yields, and 2s10s spread.
- **AI Credit Stress**: Stress regime (`NORMALIZING` / `ELEVATED` / `ACUTE STRESS`), `CRWV` 5Y CDS vs. 1,000 bp threshold, `ORCL` 5Y CDS vs. 300/400 bp bands, and hyperscaler bond G-spreads.

Output:
1. **Regime Line:** One line summarizing Rates | GPU Pricing Power | AI Credit Stress.
2. **Top 3 Actionable Signals:** Ranked #1–#3. For each: `Signal → Cross-Monitor Confirmation or Contradiction → Ticker(s) Impacted → Concrete Watch Level / Action`.
3. **Noise to Ignore:** 1–2 headlines or prints on the page that look loud but lack positioning or credit confirmation.
Keep the entire response under 250 words.
```

---

## 4. `/options-flow-read`

- **Target websites:** OptionCharts (`optioncharts.io/options/<TICKER>`), Finviz (`finviz.com/quote.ashx?t=<TICKER>`), or the options/positioning table inside a ticker report on `daily-market-monitors.cloud.run`.
- **Expected output:** Structured positioning breakdown (Vol Regime, Skew/Flow, Squeeze Profile) + a concrete **Structure & Sizing Suggestion**.

**Copy-Paste Prompt:**
```text
Interpret the options flow, volatility, and short-positioning metrics on this page for an active swing/position trader:
1. **Volatility Regime:** Evaluate 30d IV, IV Rank / IV Percentile, and OI vs. 30d average. Is premium cheap (favor long gamma/debit spreads) or rich (favor credit spreads/collars/covered calls)?
2. **Skew & Positioning:** Interpret Put/Call Volume ratio vs. Put/Call OI ratio, notable strike concentrations, and institutional/insider ownership. Distinguish hedging flow from directional bets.
3. **Squeeze / Crowding Risk:** Combine Short % of Float, Days to Cover (DTC), Beta, and Relative Volume / RSI(14) to score short-squeeze or air-pocket risk (`LOW` / `MEDIUM` / `HIGH`).
4. **Sizing & Structure:** Recommend (a) stock vs. defined-risk options structure, (b) position sizing tier (`Half / Standard / Starter`) given Beta and IV, and (c) the single invalidation signal to watch on the next session.

Output as 4 tight bullet sections with exact numbers from the page. No generic textbook disclaimers.
```

---

## 5. `/earnings-red-flags`

- **Target websites:** Earnings press releases, shareholder letters, `8-K`/`6-K` Item 2.02 exhibits, or earnings call transcripts (Seeking Alpha, Quartr, IR pages, SEC EDGAR).
- **Expected output:** Severity-tagged Red Flag Checklist (`HIGH` / `MED` / `WATCH`) + a **Bull vs. Bear Reality Check** table.

**Copy-Paste Prompt:**
```text
Audit this earnings release or transcript with a skeptical forensic lens. Hunt specifically for:
1. **Guidance Walk-Backs:** Narrowed ranges, back-half-loaded ramps, shifted metric definitions (e.g., switching from revenue to ARR or adjusted EBITDA), or softened Q+1 language.
2. **CapEx & Cash Burn Spikes:** CapEx guidance raises, lease/financing commitments, customer prepayment dependence, or widening gap between Adjusted EBITDA and Free Cash Flow.
3. **RPO / Backlog Caveats:** Cancellation clauses, non-binding LOIs, customer concentration, or delayed GPU/power delivery timelines.
4. **Margin Compression:** Gross margin pressure from depreciation schedules, GPU utilization/pricing softness, power/colocation costs, or stock-based compensation (SBC) creep.
5. **Q&A Evasions:** Analyst questions management deflected or answered vaguely.

Output:
- Bullet list of findings tagged `[HIGH]`, `[MED]`, or `[WATCH]`, each with a verbatim short quote or exact figure from the page.
- A 2-column mini-table: `Headline Bull Takeaway | Underlying Bear Caveat`.
If a category shows no red flags, state "Clean" in one line.
```

---

## 6. `/credit-stress-check`

- **Target websites:** AI debt/bond/CDS articles (WSJ, Bloomberg, Yahoo Finance, Seeking Alpha, Trefis), Gloom credit pages (`gloom.sh/credit/...`), FINRA TRACE bond snapshots, or the AI Credit Stress tab on `daily-market-monitors.cloud.run`.
- **Expected output:** Credit Mechanics Summary (Maturity Wall, Covenants, Spread/Basis Signal) + **Neocloud & Power Equity Read-Through** for `NBIS`, `CRWV`, `ORCL`, `BE`, and `EROC`.

**Copy-Paste Prompt:**
```text
Analyze this credit, debt, or CDS page for equity read-through to AI infrastructure stocks. Extract:
1. **Spread & Regime Context:** 5Y CDS level and direction, cash bond YTM / G-spread, CDS−Bond basis, and where it sits vs. key desk thresholds (`CRWV` 1,000 bp overhang line; `ORCL` 300 bp normalization vs. 400 bp fallen-angel stress; hyperscalers ~40–110 bp CDS).
2. **Maturity Wall & Refinancing Risk:** Near-term debt maturities (2026–2028), coupon step-ups, GPU-backed/SPV debt structures, and refinancing dependency.
3. **Covenant & Rating Triggers:** Leverage/DSCR covenants, collateral hair-cuts on depreciating GPUs, downgrade watch / fallen-angel risk, or liquidity runway constraints.
4. **Equity Multiple Read-Through:** Map the credit signal directly to:
   - **Neoclouds (`NBIS` vs. `CRWV`):** Does this widen or narrow the neocloud multiple discount?
   - **AI Power / DC Offtakers (`BE`, `EROC`):** Does counterparty credit risk threaten backlog funding or project financing?

Output: 4 crisp sections using exact bps, yields, and dates from the page, ending with a 1-line **Credit-to-Equity Signal** (`TAILWIND`, `CONTAINED`, or `CONTAGION RISK`).
```
