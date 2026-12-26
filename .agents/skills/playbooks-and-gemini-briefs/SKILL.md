---
name: playbooks-and-gemini-briefs
description: Keep playbooks/, README.md monitor schedules, /brief/<hub> endpoints, and Google Sheets comps synchronized whenever monitors, CSVs, or watchlist tickers change.
---

# Playbooks, Gemini Skills & `/brief/<hub>` Synchronization

Use this skill whenever adding or renaming a daily monitor, changing watchlist tickers, or auditing `playbooks/` and `README.md`.

## 1. Canonical URLs & Repo Identifiers

Always verify every playbook, prompt, and doc uses the current canonical coordinates (never legacy names):
- **GitHub Repository:** `NELP00/daily-market-monitors` (`https://github.com/NELP00/daily-market-monitors`)
- **Hosted Dashboard:** `https://daily-market-monitors.cloud.run`
- **Raw Artifact Base:** `https://raw.githubusercontent.com/NELP00/daily-market-monitors/main/data/`
- **Server-Rendered Gemini Brief Hubs:**
  - `/brief/ai-infra` (`nbis`, `gpu-rent`, `ai-credit`, `positioning` + GPU & AI Credit CSVs)
  - `/brief/power-grid` (`be`, `eroc`, `fedwatch`, `ai-credit`, `positioning`)
  - `/brief/rates-housing` (`rkt`, `fedwatch`, `positioning`)
  - `/brief/positioning` (`positioning`, `fedwatch`, `ai-credit`)
  - `/brief/cybersecurity` (`cybersecurity`, `positioning`, `fedwatch`)
  - `/brief/all` (full desk briefing)

## 2. Synchronization Checklist When Adding a Monitor or Ticker

1. **`README.md`:**
   - Update the total automated daily monitor count and the **Daily Schedule (HKT / UTC)** table with workflow path, script path, rolling issue number, and CSV/SVG outputs.
   - Update the `/brief/<hub>` list if a new hub was added.
2. **`web/server.js` (`hubDefs`):**
   - Fold new macro/theme monitors into relevant hubs so 1-click **Copy for Gemini** and `/brief/<hub>` stay complete.
3. **`playbooks/` (`01`–`04` & `playbooks/README.md`):**
   - Keep `playbooks/04-gemini-notebooks-and-thesis-hubs.md` and `playbooks/02-chrome-skills-prompts.md` aligned with live `/brief/<hub>` URLs (prefer copying from `https://daily-market-monitors.cloud.run` over asking Gemini to fetch raw GitHub URLs directly, which can fail in Gemini web).
   - Keep `playbooks/01-google-sheets-ai-comps.md` and `playbooks/sheets-comps-template.csv` aligned with live `=IMPORTDATA("https://raw.githubusercontent.com/NELP00/daily-market-monitors/main/data/...")` CSVs.

## 3. Regional & Privacy Guardrails

- **Hong Kong Region:** Google AI Studio (`generativelanguage.googleapis.com`) is unavailable in Hong Kong; Gemini App web (`gemini.google.com` Skills/Gems) and Vertex AI (`aiplatform.googleapis.com`, `locations/global`) work. Never instruct the user to rely on AI Studio in Hong Kong.
- **Brokerage Privacy:** Never instruct the user to paste or upload raw IBKR brokerage CSVs into Gemini Skills, Google Sheets, or any third-party tool — portfolio CSV analytics must remain 100% client-side on `https://daily-market-monitors.cloud.run`.
