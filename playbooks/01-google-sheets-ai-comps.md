# Playbook 01 — Google Sheets Comps & `Fill with Gemini` (`=AI`)

Use Google Sheets' **`=AI()`** function and **Fill with Gemini** (with live Google Search grounding and clickable web citations) to maintain a live comps sheet alongside this repo's automated daily monitors.

> **Privacy boundary:** Keep IBKR brokerage CSVs strictly inside the 100% client-side Portfolio Analyzer (`web/`). Only import public market artifacts (`playbooks/sheets-comps-template.csv`, `data/gpu-rent-history.csv`, and `data/ai-credit-history.csv`) into Google Sheets.

---

## 1. Import the Three Tabs into Google Sheets

Create a new Google Sheet (e.g., `Daily Market Monitors — AI Comps & History`) and import each CSV into its own tab:

1. **Tab 1 — `Comps` (Watchlist + Neocloud + Credit Peers)**
   - Go to **File → Import → Upload** and select `playbooks/sheets-comps-template.csv`.
   - **Import location:** `Replace current sheet`
   - **Separator type:** `Comma`
   - **Convert text to numbers, dates, and formulas:** **Checked** (required so `=AI(...)` cells import as live formulas).
   - Rename the tab to `Comps`.

2. **Tab 2 — `GPU_Rent_History`**
   - Go to **File → Import → Upload** and select `data/gpu-rent-history.csv`.
   - **Import location:** `Insert new sheet(s)`
   - Rename the tab to `GPU_Rent_History`.

3. **Tab 3 — `AI_Credit_History`**
   - Go to **File → Import → Upload** and select `data/ai-credit-history.csv`.
   - **Import location:** `Insert new sheet(s)`
   - Rename the tab to `AI_Credit_History`.

### Optional: Auto-Sync History Tabs from GitHub Raw
If you prefer the two history tabs to stay synced with the daily GitHub Actions commits instead of re-uploading CSVs, paste these into cell `A1` of `GPU_Rent_History` and `AI_Credit_History` respectively:

```excel
=IMPORTDATA("https://raw.githubusercontent.com/NELP00/daily-market-monitors/main/data/gpu-rent-history.csv")
```

```excel
=IMPORTDATA("https://raw.githubusercontent.com/NELP00/daily-market-monitors/main/data/ai-credit-history.csv")
```

> **One-time browser step:** After pasting `=IMPORTDATA(...)`, cell `A1` initially shows `#REF!` until you click `A1` in a desktop web browser and click **Allow access** once.

---

## 2. Run `Fill with Gemini` & Verify Citations Before Trading

1. Select the formula block `E2:I11` on the `Comps` tab (50 cells — **Fill with Gemini** supports up to **3,000 cells per request**).
2. Click **Generate and insert** (or open the **Gemini** side panel → **Fill with Gemini**). Sheets will evaluate each `=AI(...)` prompt with live web search and attach **clickable web citations** to populated cells.
3. **Pre-trade citation verification checklist:**
   - **Primary source check:** Click the citation link in the cell hover card. Confirm numbers come from an SEC filing (`10-Q`, `10-K`, `8-K`, `S-3`, `Form 4`), official earnings release, or IR deck — not a syndicated blog or AI-scraped recap.
   - **Ticker disambiguation:** Always pass `A2:B2` (Ticker + Company) into `=AI(...)`. Notice `RKT` collides with LSE: Reckitt Benckiser in news feeds; the template explicitly scopes row 5 to `NYSE: RKT (Rocket Companies)`.
   - **Date & fiscal period check:** Verify the quarter/as-of date matches the latest filing (for example, `EROC` Q3 revenue/profit return, `NBIS` buildout funding updates, or `NVDA` 10-Q financing disclosures).
   - **Deterministic data stays separate:** Treat `GPU_Rent_History` (`B300`/`B200`/`H200`/`H100` $/GPU-hr) and `AI_Credit_History` (5Y CDS & TRACE 5Y/10Y bond G-spreads) as ground truth; use `=AI(...)` for qualitative filings/catalysts, never to overwrite time-series data.

---

## 3. Five Copy-Paste `=AI(...)` Prompts Tailored to This Watchlist

Paste any of these into row 2 of the `Comps` tab and drag down to row 11 (adjust cell ranges as needed):

### 1) Next Earnings Date & Implied Event Window
```excel
=AI("Find the next confirmed or estimated earnings release date and fiscal quarter for this company (use Ticker + Company to avoid ticker collisions). Return YYYY-MM-DD, fiscal quarter, confirmed vs. estimated, and source citation.", A2:B2)
```

### 2) Cash, Debt & Liquidity Runway (Credit Stress Cross-Check)
```excel
=AI("From the most recent 10-Q, 10-K, or earnings release, report cash & equivalents, total debt, net cash/debt, and any near-term debt maturities or liquidity runway commentary. Keep under 35 words with citation.", A2:B2)
```

### 3) CapEx, GPU/Power Buildout & Customer Prepayments
```excel
=AI("Summarize current fiscal-year CapEx or AI data center / power buildout guidance, including any disclosed customer prepayments, project financing, or backlog milestones. Keep under 35 words with citation.", A2:B2)
```

### 4) Dilution, Shelf Registration (S-3/ATM) & Insider Selling Risk
```excel
=AI("Review recent SEC filings (S-3, F-3, S-8, ATM equity programs, convertibles, and Form 4/144 sales in the last 90 days) for dilution or supply overhang risk. Return Low, Medium, or High plus a 1-sentence reason and citation.", A2:B2)
```

### 5) Cross-Tab Credit & GPU Pricing Regime Signal
```excel
=AI("Given this company's bucket and latest price/credit/GPU-rent snapshot, summarize in 1 sentence whether recent news (last 14 days) confirms or contradicts current market pricing and credit/rental spreads. Cite the primary source.", A2:D2)
```
