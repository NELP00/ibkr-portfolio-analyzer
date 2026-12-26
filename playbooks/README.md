# Daily Trading & Research Workflows (No-Code Playbooks)

Ready-to-use templates, prompts, and checklists pairing Google's 2026 AI workflows with the automated daily reports in [`data/reports/`](../data/reports) and the live dashboard at `https://daily-market-monitors.cloud.run`.

| # | Workflow | Files | Google 2026 Tip | Works in HK? |
| :--- | :--- | :--- | :--- | :--- |
| **1** | **Citation-Backed Peer Comps in Google Sheets** | [`01-google-sheets-ai-comps.md`](./01-google-sheets-ai-comps.md) · [`sheets-comps-template.csv`](./sheets-comps-template.csv) | Tip #4 (`=AI` / Fill with Gemini) | Yes (Sheets) |
| **2** | **Reusable Due-Diligence Skills (`/`)** | [`02-chrome-skills-prompts.md`](./02-chrome-skills-prompts.md) | Tips #6 & #35 (Chrome / Gemini Skills) | Gradual in Chrome *(works now in `gemini.google.com` Skills)* |
| **3** | **Intraday Catalyst Alerts, Markdown Review & Calendar Sync** | [`03-search-alerts-and-calendar-agent.md`](./03-search-alerts-and-calendar-agent.md) | Tips #5, #13, #16, #19 | Yes |
| **4** | **Per-Thesis Gemini Skills Hubs & Trade Journal** | [`04-gemini-notebooks-and-thesis-hubs.md`](./04-gemini-notebooks-and-thesis-hubs.md) | Gemini Skills + 1-Click Copy / `/brief/<hub>` | Yes *(NotebookLM not yet in HK)* |

## Quick Daily Routine (HKT)

1. **06:00–06:30 HKT:** GitHub Actions updates [`data/reports/`](../data/reports) (`nbis`, `be`, `eroc`, `rkt`, `gpu-rent`, `fedwatch`, `ai-credit`) and refreshes `https://daily-market-monitors.cloud.run`.
2. **06:45 HKT:** On `https://daily-market-monitors.cloud.run`, click **`📋 Full Desk`** (or **`📋 AI Infra Hub`**) in the **✨ Copy for Gemini** bar and paste into your Gemini Skill chat—or run the **Gemini Live** morning rundown ([`03-search-alerts-and-calendar-agent.md`](./03-search-alerts-and-calendar-agent.md)).
3. **Intraday (US Pre-Market & Session):** Let **Search AI Mode** alerts watch for breaking GPU spot shifts, `CRWV`/`ORCL` credit headlines, and surprise `8-K`s; use `/dilution-check` and `/options-flow-read` before sizing trades.
4. **Weekly / Post-Earnings:** Refresh `Comps` in Google Sheets ([`sheets-comps-template.csv`](./sheets-comps-template.csv)), verify clickable web citations, and log a 5-minute debrief in your **Gemini Skills Thesis Hub** ([`04-gemini-notebooks-and-thesis-hubs.md`](./04-gemini-notebooks-and-thesis-hubs.md)).

> **Privacy Reminder:** Never upload raw IBKR brokerage CSV exports to Google Sheets, Chrome side panels, or Gemini Skills—keep portfolio CSV parsing 100% client-side in `https://daily-market-monitors.cloud.run`.
