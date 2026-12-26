# Deploying the Daily Market Monitors Web App

This guide covers testing and deploying the Node.js dashboard in [`web/`](./web) to **Google Cloud Run** (free **Starter Tier**, no `Dockerfile` or Cloud Build required).

- **GCP Project:** `synthetic-ocean-r3zd3`
- **Region:** `asia-east1`
- **Cloud Run Service:** `ibkr-portfolio-analyzer`
- **Live URL:** `https://daily-market-monitors.cloud.run` (default `.run.app` URL also stays active)

---

## 1. Prerequisites

- **Starter Tier Deployment Requirement (Important for Agents & Humans):** `synthetic-ocean-r3zd3` is a free Google Cloud **Starter Tier** project. `--no-build --run-upload` deployments are **only permitted via an Antigravity session with the Google Cloud plugin connected** (using the injected plugin access token + `--billing-project=synthetic-ocean-r3zd3`).
  - Running `gcloud alpha run deploy` with standard end-user credentials in **Google Cloud Shell** or a local terminal will fail with:
    `PERMISSION_DENIED: Deployments using end-user credentials are not allowed for this account.`
  - To deploy from Cloud Shell, a local machine, or GitHub Actions directly, the project must first be upgraded from Starter Tier to a standard billed GCP project.
- **Google Cloud CLI (`gcloud`)** with the `alpha` component (preinstalled in Antigravity).
- **Node.js 22+** (optional, for local syntax checks and previewing before deploy).

---

## 2. Verify Locally Before Deploying

The app uses Node.js 22 built-in modules (`node:http`, `fs`, `fetch`) with zero external npm dependencies.

```bash
cd web
node --check server.js
node --check app.js
```

To run locally on `http://localhost:8080`:

```bash
npm start
# In another terminal:
curl http://localhost:8080/health
```

Make sure `web/.gcloudignore` is intact so only the runtime web files (`server.js`, `index.html`, `app.js`, `styles.css`, `package.json`) are uploaded.

---

## 3. Deploy / Redeploy to Google Cloud Run (Starter Tier)

Run the following command from inside the `web/` directory:

```bash
cd web
CLOUDSDK_CORE_INTERACTIVE_UX_STYLE=OFF gcloud alpha run deploy ibkr-portfolio-analyzer \
  --project=synthetic-ocean-r3zd3 \
  --source . \
  --no-build \
  --base-image=nodejs22 \
  --run-upload \
  --region=asia-east1 \
  --allow-unauthenticated \
  --max=1 \
  --no-cpu-boost \
  --labels=managed-by=antigravity \
  --quiet
```

### Flag Summary
- `--no-build --base-image=nodejs22`: Mounts `web/` directly onto Google's managed Node.js 22 runtime (no `Dockerfile`, Cloud Build, or Artifact Registry needed).
- `--run-upload`: Uploads source directly without creating a Cloud Storage bucket.
- `--max=1 --no-cpu-boost`: Required free Starter Tier limits.
- `--allow-unauthenticated`: Exposes the public read-only dashboard without requiring Google IAM login.

> **Note on token-based auth (remote dev environments):** If you are using `CLOUDSDK_AUTH_ACCESS_TOKEN` or `CLOUDSDK_AUTH_ACCESS_TOKEN_FILE`, also pass `--billing-project=synthetic-ocean-r3zd3`.

---

## 4. Verify the Deployment

Confirm the service reports `Ready: True` and check the active `.run.app` URL:

```bash
gcloud run services describe ibkr-portfolio-analyzer \
  --project=synthetic-ocean-r3zd3 \
  --region=asia-east1 \
  --format="value(status.url)" \
  --quiet

gcloud run services describe ibkr-portfolio-analyzer \
  --project=synthetic-ocean-r3zd3 \
  --region=asia-east1 \
  --format="yaml(status.conditions)" \
  --quiet
```

---

## 5. Custom Domain Mapping (One-Time Setup)

`https://daily-market-monitors.cloud.run` is already mapped to `ibkr-portfolio-analyzer`. If you ever recreate the service or map a new free `.cloud.run` subdomain:

```bash
gcloud alpha run domain-mappings create \
  --service=ibkr-portfolio-analyzer \
  --domain=daily-market-monitors.cloud.run \
  --project=synthetic-ocean-r3zd3 \
  --region=asia-east1 \
  --quiet
```

- New `.cloud.run` mappings take **8–10 seconds** to propagate before `https://daily-market-monitors.cloud.run` is reachable.
- To list active mappings:
  ```bash
  gcloud alpha run domain-mappings list \
    --project=synthetic-ocean-r3zd3 \
    --region=asia-east1 \
    --limit=20 \
    --quiet
  ```

---

## 6. When Do You Need to Redeploy?

| Change Type | Redeploy Required? | Notes |
| :--- | :--- | :--- |
| Daily monitor briefings (Stocks, GPU Rent, FedWatch, AI Credit) | **No** | GitHub Actions updates GitHub Issues and `data/*.svg`; `server.js` fetches them live. |
| Adding/removing tickers via **+ Manage Tickers** | **No** | Updates `data/watchlist.json` on GitHub and triggers `stocks-daily-monitor.yml`. |
| Editing Python monitor scripts (`scripts/`) or workflows (`.github/workflows/`) | **No** | Runs entirely on GitHub Actions. |
| Editing dashboard code (`web/server.js`, `web/app.js`, `web/index.html`, `web/styles.css`) | **Yes** | Run Step 3 (`gcloud alpha run deploy`) from `web/`. |

---

## 7. Optional Configuration

- `GITHUB_REPO`: Defaults to `NELP00/daily-market-monitors`. To point at a different public repo, pass `--set-env-vars GITHUB_REPO=owner/repo` on deploy.
- Browser-side watchlist management (**+ Manage Tickers**) uses a GitHub Fine-Grained Personal Access Token stored only in your browser's `localStorage` (sent per-request via `X-GitHub-Token`, never stored on the server).
