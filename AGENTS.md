# AGENTS.md — IBKR Market Desk & Daily Market Monitors

Project-level instructions automatically discovered by Antigravity, `/swarm` workers, and compatible coding agents.

## 1. Repository Architecture & Stack Invariants

| Area | Path | Runtime / Stack | Hard Constraints |
| :--- | :--- | :--- | :--- |
| **Daily Monitors** | `scripts/*.py`, `.github/workflows/*.yml` | Python 3.12 **stdlib only** | Zero external `pip` dependencies. Publish reports via `scripts/publish_report.py` to `data/reports/`. |
| **Web Dashboard** | `web/` (`server.js`, `app.js`, `index.html`, `styles.css`) | Node.js 22 **built-ins only** | Zero runtime `npm` dependencies. **IBKR CSV Portfolio Analyzer must remain 100% client-side** (never transmit brokerage CSVs to any server). |
| **Core Analyzer** | `src/IbkrPortfolioAnalyzer/`, `tests/IbkrPortfolioAnalyzer.Tests/` | C# / .NET | Keep models, IBKR CSV parsing, and unit tests aligned with client-side logic. |
| **Published Data** | `data/reports/`, `data/*.csv`, `data/*.svg`, `data/watchlist.json` | Static artifacts | Dashboard reads `raw.githubusercontent.com/.../main/data/reports/` to avoid GitHub API rate limits. |

## 2. Deployment & Security Guardrails

- **Cloud Run Starter Tier (`synthetic-ocean-r3zd3`, `asia-east1`):** Deploy via `--no-build --run-upload` per `DEPLOY.md`. Never introduce a `Dockerfile`, Cloud Build step, or paid GCP resource without explicit user approval.
- **Secrets:** Never hardcode API keys, GitHub PATs, or webhooks. Use GitHub Actions secrets (`FINNHUB_API_KEY`, `ALERT_WEBHOOK_URL`, etc.) or browser `localStorage` for user-supplied Fine-Grained PATs.
- **Documentation Integrity:** Preserve existing comments, docstrings, and `DEPLOY.md` notes unrelated to your change.

## 3. Gemini API & Docs MCP Guidelines

When writing or reviewing any Gemini API code in this repository:
- Consult the **Gemini Docs MCP server** (`gemini_search_docs` / `gemini_get_doc` via `https://gemini-api-docs-mcp.dev`) or `https://aistudio.google.com/llms.txt` before guessing schemas or model names.
- Never use deprecated SDKs (`google-generativeai`, `@google/generative-ai`) or legacy Gemini 1.x/2.0 models. Prefer current Gemini 4 models (`gemini-helium`, `gemini-4-neon`, `gemini-4-carbon`) and either zero-dependency REST or `google-genai` / `@google/genai`.
- **Region awareness (Hong Kong):** Google AI Studio (`generativelanguage.googleapis.com`) is unavailable in Hong Kong; any Gemini API integration intended for local HK use must also support Google Cloud's Gemini platform (`aiplatform.googleapis.com`, `locations/global`).

## 4. Verification Commands (Run Before Finishing)

```bash
# C# unit tests
dotnet test

# Web dashboard syntax checks
node --check web/server.js && node --check web/app.js

# Python script syntax & unit tests
python3 -m py_compile scripts/*.py
python3 -m unittest discover -s tests -p "test_*.py" -v
```

## 5. Parallel `/swarm` File Ownership Boundaries

When coordinating parallel agents with `/swarm`, keep edits disjoint across these boundaries:
- **`monitors` worker:** `scripts/monitor_*.py`, `scripts/publish_report.py`, `.github/workflows/*.yml`, `data/watchlist.json`
- **`web` worker:** `web/index.html`, `web/app.js`, `web/styles.css`, `web/server.js`
- **`csharp` worker:** `src/IbkrPortfolioAnalyzer/**`, `tests/IbkrPortfolioAnalyzer.Tests/**`
- **`qa` verifier (read-only):** Runs all verification commands in §4 and audits diffs for privacy/dependency regressions.
