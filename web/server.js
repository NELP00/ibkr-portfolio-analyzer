'use strict';

const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const PORT = Number(process.env.PORT || 8080);
const HOST = process.env.K_SERVICE ? '0.0.0.0' : '127.0.0.1';
const GITHUB_REPO = process.env.GITHUB_REPO || 'NELP00/daily-market-monitors';
const WATCHLIST_PATH = 'data/watchlist.json';
const WORKFLOW_FILE = 'stocks-daily-monitor.yml';
const CACHE_TTL_MS = 5 * 60 * 1000; // 5 minutes
const UNAUTH_REFRESH_COOLDOWN_MS = 60 * 1000; // 60s cooldown for unauthenticated ?refresh=1
const SEC_TICKERS_TTL_MS = 24 * 60 * 60 * 1000; // 24 hours
const MAX_WATCHLIST_SIZE = 25;

const REPO_OWNER = GITHUB_REPO.split('/')[0];
const AUTHORIZED_USERS = new Set(
  (process.env.AUTHORIZED_GITHUB_USERS || REPO_OWNER)
    .split(',')
    .map((u) => u.trim().toLowerCase())
    .filter(Boolean)
);
const TRUSTED_ISSUE_AUTHORS = new Set(['github-actions[bot]', REPO_OWNER]);
const TRUSTED_COMMENT_AUTHORS = new Set(['github-actions[bot]']);
const authCache = new Map(); // sha256(token) -> { login, expiresAt }

const SECURITY_HEADERS = {
  'Content-Security-Policy':
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'no-referrer',
  'Permissions-Policy': 'geolocation=(), microphone=(), camera=()',
};

const MACRO_MONITORS = [
  {
    id: 'gpu-rent',
    label: 'GPU Rent',
    subtitle: 'Cloud GPU Pricing',
    category: 'macro',
    scheduleHkt: '06:20 HKT',
    issueTitle: 'GPU Rental Pricing Daily Monitor',
    fallbackIssueNumber: 7,
  },
  {
    id: 'fedwatch',
    label: 'FedWatch',
    subtitle: 'FOMC & US Rates',
    category: 'macro',
    scheduleHkt: '06:25 HKT',
    issueTitle: 'FedWatch & US Rates Daily Monitor',
    fallbackIssueNumber: 6,
  },
  {
    id: 'ai-credit',
    label: 'AI Credit',
    subtitle: 'CDS & Bond Spreads',
    category: 'macro',
    scheduleHkt: '06:30 HKT',
    issueTitle: 'AI Credit Stress Daily Monitor',
    fallbackIssueNumber: 8,
  },
  {
    id: 'positioning',
    label: 'Positioning',
    subtitle: 'CTAs, Vol-Ctrl & COT',
    category: 'macro',
    scheduleHkt: '06:35 HKT',
    issueTitle: 'Systematic Flows & Positioning Daily Monitor',
    fallbackIssueNumber: 9,
  },
  {
    id: 'cybersecurity',
    label: 'Cybersecurity',
    subtitle: 'ETFs, Comps & CISA KEV',
    category: 'macro',
    scheduleHkt: '06:40 HKT',
    issueTitle: 'Cybersecurity Theme Daily Monitor',
    fallbackIssueNumber: 10,
  },
];

const DEFAULT_WATCHLIST = [
  { ticker: 'NBIS', companyName: 'Nebius Group', cik: '0001513845' },
  { ticker: 'EROC', companyName: 'ERock, Inc.', cik: '0002110029' },
  { ticker: 'BE', companyName: 'Bloom Energy', cik: '0001664703' },
  { ticker: 'RKT', companyName: 'Rocket Companies', cik: '0001805284' },
];

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.svg': 'image/svg+xml; charset=utf-8',
  '.png': 'image/png',
  '.json': 'application/json; charset=utf-8',
  '.ico': 'image/x-icon',
};

let monitorsCache = { fetchedAt: 0, payload: null };
let svgCache = { fetchedAt: 0, body: null };
let aiCreditSvgCache = { fetchedAt: 0, body: null };
let positioningSvgCache = { fetchedAt: 0, body: null };
let fedwatchSvgCache = { fetchedAt: 0, body: null };
let cybersecuritySvgCache = { fetchedAt: 0, body: null };
let secTickersCache = { fetchedAt: 0, map: new Map() };

function githubHeaders(token = '') {
  const headers = {
    'User-Agent': 'ibkr-portfolio-analyzer-web/1.0',
    Accept: 'application/vnd.github+json',
    'X-GitHub-Api-Version': '2022-11-28',
  };
  const authToken = token || process.env.GITHUB_TOKEN || '';
  if (authToken) {
    headers.Authorization = `Bearer ${authToken}`;
  }
  return headers;
}

async function fetchJson(url, token = '') {
  const res = await fetch(url, { headers: githubHeaders(token) });
  if (!res.ok) {
    const errText = await res.text().catch(() => '');
    const err = new Error(`GitHub API HTTP ${res.status}${errText ? `: ${errText.slice(0, 160)}` : ''}`);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

async function fetchText(url) {
  const res = await fetch(url, { headers: { 'User-Agent': 'ibkr-portfolio-analyzer-web/1.0' } });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status} for ${url}`);
  }
  return res.text();
}

async function readBodyJson(req) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > 64 * 1024) {
      throw new Error('Request body too large');
    }
    chunks.push(chunk);
  }
  const raw = Buffer.concat(chunks).toString('utf8').trim();
  return raw ? JSON.parse(raw) : {};
}

async function lookupSecTicker(ticker) {
  const now = Date.now();
  if (secTickersCache.map.size === 0 || now - secTickersCache.fetchedAt > SEC_TICKERS_TTL_MS) {
    try {
      const res = await fetch('https://www.sec.gov/files/company_tickers.json', {
        headers: {
          'User-Agent': 'IbkrPortfolioAnalyzer contact@ibkr-analyzer.local',
          Accept: 'application/json',
        },
      });
      if (res.ok) {
        const data = await res.json();
        const map = new Map();
        for (const entry of Object.values(data)) {
          if (entry && entry.ticker) {
            map.set(String(entry.ticker).toUpperCase(), {
              cik: String(entry.cik_str).padStart(10, '0'),
              companyName: String(entry.title || entry.ticker).trim(),
            });
          }
        }
        secTickersCache = { fetchedAt: now, map };
      }
    } catch (err) {
      console.error('[warn] SEC company_tickers lookup failed:', err.message);
    }
  }
  return secTickersCache.map.get(ticker.toUpperCase()) || null;
}

async function fetchWatchlistFromGitHub(token = '') {
  if (!token) {
    try {
      const raw = await fetchText(
        `https://raw.githubusercontent.com/${GITHUB_REPO}/main/${WATCHLIST_PATH}`
      );
      const list = JSON.parse(raw);
      return { watchlist: Array.isArray(list) ? list : DEFAULT_WATCHLIST, sha: null };
    } catch (err) {
      console.error('[warn] Raw watchlist.json fetch failed:', err.message);
      return { watchlist: DEFAULT_WATCHLIST, sha: null };
    }
  }
  const fileData = await fetchJson(
    `https://api.github.com/repos/${GITHUB_REPO}/contents/${WATCHLIST_PATH}`,
    token
  );
  const decoded = Buffer.from(fileData.content || '', 'base64').toString('utf8');
  const list = JSON.parse(decoded);
  return {
    watchlist: Array.isArray(list) ? list : DEFAULT_WATCHLIST,
    sha: fileData.sha || null,
  };
}

async function saveWatchlistToGitHub(watchlist, sha, commitMessage, token) {
  const contentB64 = Buffer.from(`${JSON.stringify(watchlist, null, 2)}\n`, 'utf8').toString('base64');
  const payload = {
    message: commitMessage,
    content: contentB64,
    branch: 'main',
  };
  if (sha) payload.sha = sha;

  const res = await fetch(
    `https://api.github.com/repos/${GITHUB_REPO}/contents/${WATCHLIST_PATH}`,
    {
      method: 'PUT',
      headers: {
        ...githubHeaders(token),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    }
  );
  if (!res.ok) {
    const errText = await res.text().catch(() => '');
    const err = new Error(`Failed to update watchlist on GitHub (HTTP ${res.status}): ${errText.slice(0, 180)}`);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

async function triggerStockWorkflow(ticker, token) {
  const res = await fetch(
    `https://api.github.com/repos/${GITHUB_REPO}/actions/workflows/${WORKFLOW_FILE}/dispatches`,
    {
      method: 'POST',
      headers: {
        ...githubHeaders(token),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        ref: 'main',
        inputs: { ticker: ticker || '' },
      }),
    }
  );
  if (!res.ok) {
    const errText = await res.text().catch(() => '');
    const err = new Error(`Failed to trigger workflow (HTTP ${res.status}): ${errText.slice(0, 180)}`);
    err.status = res.status;
    throw err;
  }
  return true;
}

function extractSummaryMetrics(monitor, markdown) {
  const summary = {};
  if (!markdown) return summary;

  if (monitor.category === 'stock') {
    const priceMatch = markdown.match(
      /\|\s*\*\*Last Price\*\*\s*\|\s*\*\*\$([\d.,]+)\*\*(?:\s*\(\*\*([+-]?[\d.]+%)\*\*)?/
    );
    if (priceMatch) {
      summary.price = `$${priceMatch[1]}`;
      summary.changePct = priceMatch[2] || null;
    }
    const siMatch = markdown.match(/\|\s*\*\*Short Interest\*\*\s*\|\s*\*\*([\d.]+%)\*\*/);
    if (siMatch) summary.shortFloat = siMatch[1];

    const ivMatch = markdown.match(
      /30d IV\s+\*\*([\d.]+%)\*\*(?:\s*\(IV Rank\s+\*\*([\d.]+)\*\*\))?/
    );
    if (ivMatch) {
      summary.iv30d = ivMatch[1];
      summary.ivRank = ivMatch[2] || null;
    }

    const pcMatch = markdown.match(/Put\/Call Vol\s+\*\*([\d.]+)\*\*/);
    if (pcMatch) summary.pcVol = pcMatch[1];

    const sentMatch = markdown.match(/\|\s*\*\*Headline Sentiment\*\*\s*\|\s*\*\*([^*]+)\*\*/);
    if (sentMatch) summary.sentiment = sentMatch[1].trim();

    const targetMatch = markdown.match(/Mean Target\s+\*\*\$([\d.,]+)\*\*/);
    if (targetMatch) summary.target = `$${targetMatch[1]}`;
  } else if (monitor.id === 'gpu-rent') {
    const b200 = markdown.match(/\|\s*\*\*B200\*\*\s*\|\s*\*\*\$([\d.]+)\*\*/);
    const h200 = markdown.match(/\|\s*\*\*H200 SXM\*\*\s*\|\s*\*\*\$([\d.]+)\*\*/);
    const h100 = markdown.match(/\|\s*\*\*H100 SXM\*\*\s*\|\s*\*\*\$([\d.]+)\*\*/);
    if (b200) summary.b200 = `$${b200[1]}/hr`;
    if (h200) summary.h200 = `$${h200[1]}/hr`;
    if (h100) summary.h100 = `$${h100[1]}/hr`;
  } else if (monitor.id === 'fedwatch') {
    const regimeMatch = markdown.match(/\*\*Rates Regime:\s*`([^`]+)`\*\*/);
    if (regimeMatch) summary.regime = regimeMatch[1].trim();
    const nextRow = markdown.match(
      /\|\s*\*\*([A-Z][a-z]{2}\s+\d{4})\*\*\s*\|[^|]+\|[^|]+\|[^|]+\|[^|]+\|[^|]+\|\s*\*\*([^*]+)\*\*/
    );
    if (nextRow) {
      summary.nextMeeting = nextRow[1];
      summary.baseCase = nextRow[2].trim();
    }
    const y10 = markdown.match(/\|\s*\*\*10 Yr\*\*\s*\|\s*\*\*([\d.]+%)\*\*\s*\|\s*([^|]+)\|/);
    if (y10) {
      summary.us10y = y10[1];
      summary.us10yWow = y10[2].trim();
    }
    const real10 = markdown.match(/Real\s+\*\*([\d.]+%)\*\*/);
    if (real10) summary.real10y = real10[1].trim();
  } else if (monitor.id === 'ai-credit') {
    const regimeMatch = markdown.match(/\*\*Stress Regime:\s*`([^`]+)`\*\*/);
    if (regimeMatch) summary.regime = regimeMatch[1].trim();
    const orclMatch = markdown.match(
      /\|\s*\*\*Oracle\s*\(`ORCL`\)\*\*\s*\|\s*\*\*([\d.,]+\s*bp)\*\*\|?[^|]*\|[^|]*\|\s*\*\*([+-]?[\d.,]+\s*bp|—)\*\*/
    );
    if (orclMatch) {
      summary.orclCds = orclMatch[1].trim();
      summary.orclWow = orclMatch[2].trim();
    }
    const crwvMatch = markdown.match(
      /\|\s*\*\*CoreWeave\s*\(`CRWV`\)\*\*\s*\|\s*\*\*([\d.,]+\s*bp)\*\*\|?[^|]*\|[^|]*\|\s*\*\*([+-]?[\d.,]+\s*bp|—)\*\*/
    );
    if (crwvMatch) {
      summary.crwvCds = crwvMatch[1].trim();
      summary.crwvWow = crwvMatch[2].trim();
    }
  } else if (monitor.id === 'positioning') {
    const regimeMatch = markdown.match(/\*\*Positioning Regime:\s*`([^`]+)`\*\*/);
    if (regimeMatch) summary.regime = regimeMatch[1].trim();
    const vixMatch = markdown.match(/VIX\s+\*\*([\d.]+)\*\*/);
    if (vixMatch) summary.vix = vixMatch[1].trim();
    const ratioMatch = markdown.match(/Ratio\s+\*\*([\d.]+)\*\*/);
    if (ratioMatch) summary.vixRatio = ratioMatch[1].trim();
    const skewMatch = markdown.match(/SKEW\s+\*\*([\d.]+)\*\*/);
    if (skewMatch) summary.skew = skewMatch[1].trim();
    const ctaMatch = markdown.match(/Composite Score\s+\*\*([+-]?\d+)\s*\/\s*100\*\*/);
    if (ctaMatch) summary.ctaScore = ctaMatch[1].trim();
    const corMatch = markdown.match(/COR1M\s+\*\*([\d.]+%)\*\*/);
    if (corMatch) summary.cor1m = corMatch[1].trim();
    const pmScoreMatch = markdown.match(/Scorecard\s+\*\*([+-]?\d+)\*\*/);
    if (pmScoreMatch) summary.pmScore = pmScoreMatch[1].trim();
  } else if (monitor.id === 'cybersecurity') {
    const regimeMatch = markdown.match(/\*\*Theme Regime:\s*`([^`]+)`\*\*/);
    if (regimeMatch) summary.regime = regimeMatch[1].trim();
    const cibrMatch = markdown.match(/`CIBR`\s+\*\*([+-]?[\d.]+%)\*\*\s+1M/);
    if (cibrMatch) summary.cibr1m = cibrMatch[1].trim();
    const vsIgvMatch = markdown.match(/vs\s+`IGV`\s+\*\*([+-]?[\d.]+%)\*\*\s+1M/);
    if (vsIgvMatch) summary.vsIgv1m = vsIgvMatch[1].trim();
    const kevMatch = markdown.match(/\*\*30D:\s*(\d+)\*\*/);
    if (kevMatch) summary.kev30d = kevMatch[1].trim();
    const psMatch = markdown.match(/Median P\/S\s+\*\*([\d.]+x)\*\*/);
    if (psMatch) summary.medPs = psMatch[1].trim();
    const pmCallMatch = markdown.match(/\*\*PM Sizing Call:\s*`([^`]+)`\*\*/);
    if (pmCallMatch) summary.pmCall = pmCallMatch[1].trim();
    const pmScoreMatch = markdown.match(/Scorecard\s+\*\*([+-]?\d+)\*\*/);
    if (pmScoreMatch) summary.pmScore = pmScoreMatch[1].trim();
  }
  return summary;
}

async function loadMonitorsData(forceRefresh = false, token = '') {
  const now = Date.now();
  const canBypassCache =
    forceRefresh && (Boolean(token) || now - monitorsCache.fetchedAt >= UNAUTH_REFRESH_COOLDOWN_MS);
  if (canBypassCache) {
    svgCache = { fetchedAt: 0, body: null };
    aiCreditSvgCache = { fetchedAt: 0, body: null };
    positioningSvgCache = { fetchedAt: 0, body: null };
    fedwatchSvgCache = { fetchedAt: 0, body: null };
    cybersecuritySvgCache = { fetchedAt: 0, body: null };
  }
  if (!canBypassCache && monitorsCache.payload && now - monitorsCache.fetchedAt < CACHE_TTL_MS) {
    return monitorsCache.payload;
  }

  const cacheBust = canBypassCache ? `?t=${now}` : '';
  const rawBase = `https://raw.githubusercontent.com/${GITHUB_REPO}/main`;

  const { watchlist } = await fetchWatchlistFromGitHub('');

  const stockMonitors = watchlist.map((item) => {
    const ticker = String(item.ticker || '').trim().toUpperCase();
    return {
      id: ticker.toLowerCase(),
      ticker,
      label: ticker,
      subtitle: item.companyName || ticker,
      cik: item.cik || '',
      category: 'stock',
      scheduleHkt: '06:00 HKT',
      issueTitle: `${ticker} Daily News & Catalyst Monitor`,
      fallbackIssueNumber: null,
    };
  });

  const allMonitors = [...stockMonitors, ...MACRO_MONITORS];

  let reportsIndex = {};
  try {
    const idxRaw = await fetchText(`${rawBase}/data/reports/index.json${cacheBust}`);
    const parsed = JSON.parse(idxRaw);
    if (parsed && typeof parsed === 'object') reportsIndex = parsed;
  } catch (err) {
    console.error('[warn] Failed to load data/reports/index.json:', err.message);
  }

  const results = await Promise.all(
    allMonitors.map(async (m) => {
      const meta = reportsIndex[m.id] || {};
      const issueNumber = meta.issueNumber || m.fallbackIssueNumber || null;
      const issueUrl =
        meta.issueUrl ||
        (issueNumber
          ? `https://github.com/${GITHUB_REPO}/issues/${issueNumber}`
          : `https://github.com/${GITHUB_REPO}/issues`);

      try {
        const res = await fetch(`${rawBase}/data/reports/${encodeURIComponent(m.id)}.md${cacheBust}`, {
          headers: { 'User-Agent': 'ibkr-portfolio-analyzer-web/1.0' },
        });
        if (res.status === 404) {
          return {
            ...m,
            issueNumber,
            issueUrl,
            updatedAt: meta.updatedAt || null,
            markdown: '',
            historyCount: 0,
            summary: {},
            pendingFirstRun: true,
            error: null,
          };
        }
        if (!res.ok) {
          throw new Error(`HTTP ${res.status} loading report`);
        }
        const markdown = await res.text();
        return {
          ...m,
          issueNumber,
          issueUrl,
          updatedAt: meta.updatedAt || null,
          markdown,
          historyCount: markdown ? 1 : 0,
          summary: extractSummaryMetrics(m, markdown),
          pendingFirstRun: !markdown,
          error: null,
        };
      } catch (err) {
        return {
          ...m,
          issueNumber,
          issueUrl,
          updatedAt: meta.updatedAt || null,
          markdown: '',
          historyCount: 0,
          summary: {},
          pendingFirstRun: false,
          error: err.message,
        };
      }
    })
  );

  let gpuHistoryCsv = '';
  try {
    gpuHistoryCsv = await fetchText(`${rawBase}/data/gpu-rent-history.csv${cacheBust}`);
  } catch (err) {
    console.error('[warn] Failed to load GPU history CSV:', err.message);
  }

  let aiCreditHistoryCsv = '';
  try {
    aiCreditHistoryCsv = await fetchText(`${rawBase}/data/ai-credit-history.csv${cacheBust}`);
  } catch (err) {
    console.error('[warn] Failed to load AI credit history CSV:', err.message);
  }

  const payload = {
    repo: GITHUB_REPO,
    fetchedAt: new Date().toISOString(),
    watchlist,
    monitors: results,
    gpuHistoryCsv,
    aiCreditHistoryCsv,
  };

  monitorsCache = { fetchedAt: now, payload };
  return payload;
}

async function loadGpuSvg(forceRefresh = false, token = '') {
  const now = Date.now();
  const canBypassCache =
    forceRefresh && (Boolean(token) || now - svgCache.fetchedAt >= UNAUTH_REFRESH_COOLDOWN_MS);
  if (!canBypassCache && svgCache.body && now - svgCache.fetchedAt < CACHE_TTL_MS) {
    return svgCache.body;
  }
  const body = await fetchText(
    `https://raw.githubusercontent.com/${GITHUB_REPO}/main/data/gpu-rent-trend.svg`
  );
  svgCache = { fetchedAt: now, body };
  return body;
}

async function loadAiCreditSvg(forceRefresh = false, token = '') {
  const now = Date.now();
  const canBypassCache =
    forceRefresh && (Boolean(token) || now - aiCreditSvgCache.fetchedAt >= UNAUTH_REFRESH_COOLDOWN_MS);
  if (!canBypassCache && aiCreditSvgCache.body && now - aiCreditSvgCache.fetchedAt < CACHE_TTL_MS) {
    return aiCreditSvgCache.body;
  }
  const body = await fetchText(
    `https://raw.githubusercontent.com/${GITHUB_REPO}/main/data/ai-credit-trend.svg`
  );
  aiCreditSvgCache = { fetchedAt: now, body };
  return body;
}

async function loadPositioningSvg(forceRefresh = false, token = '') {
  const now = Date.now();
  const canBypassCache =
    forceRefresh && (Boolean(token) || now - positioningSvgCache.fetchedAt >= UNAUTH_REFRESH_COOLDOWN_MS);
  if (!canBypassCache && positioningSvgCache.body && now - positioningSvgCache.fetchedAt < CACHE_TTL_MS) {
    return positioningSvgCache.body;
  }
  const body = await fetchText(
    `https://raw.githubusercontent.com/${GITHUB_REPO}/main/data/positioning-trend.svg`
  );
  positioningSvgCache = { fetchedAt: now, body };
  return body;
}

async function loadFedwatchSvg(forceRefresh = false, token = '') {
  const now = Date.now();
  const canBypassCache =
    forceRefresh && (Boolean(token) || now - fedwatchSvgCache.fetchedAt >= UNAUTH_REFRESH_COOLDOWN_MS);
  if (!canBypassCache && fedwatchSvgCache.body && now - fedwatchSvgCache.fetchedAt < CACHE_TTL_MS) {
    return fedwatchSvgCache.body;
  }
  const body = await fetchText(
    `https://raw.githubusercontent.com/${GITHUB_REPO}/main/data/fedwatch-trend.svg`
  );
  fedwatchSvgCache = { fetchedAt: now, body };
  return body;
}

async function loadCybersecuritySvg(forceRefresh = false, token = '') {
  const now = Date.now();
  const canBypassCache =
    forceRefresh && (Boolean(token) || now - cybersecuritySvgCache.fetchedAt >= UNAUTH_REFRESH_COOLDOWN_MS);
  if (!canBypassCache && cybersecuritySvgCache.body && now - cybersecuritySvgCache.fetchedAt < CACHE_TTL_MS) {
    return cybersecuritySvgCache.body;
  }
  const body = await fetchText(
    `https://raw.githubusercontent.com/${GITHUB_REPO}/main/data/cybersecurity-trend.svg`
  );
  cybersecuritySvgCache = { fetchedAt: now, body };
  return body;
}

function sendJson(res, status, data) {
  const body = JSON.stringify(data);
  res.writeHead(status, {
    ...SECURITY_HEADERS,
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

function serveStatic(res, filePath, cacheControl = '') {
  const resolved = path.resolve(__dirname, filePath);
  if (!resolved.startsWith(__dirname + path.sep)) {
    res.writeHead(403, SECURITY_HEADERS);
    res.end('Forbidden');
    return;
  }
  fs.readFile(resolved, (err, content) => {
    if (err) {
      res.writeHead(404, { ...SECURITY_HEADERS, 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('Not Found');
      return;
    }
    const ext = path.extname(resolved).toLowerCase();
    const headers = {
      ...SECURITY_HEADERS,
      'Content-Type': MIME_TYPES[ext] || 'application/octet-stream',
      'Content-Length': content.length,
    };
    if (cacheControl) {
      headers['Cache-Control'] = cacheControl;
    }
    res.writeHead(200, headers);
    res.end(content);
  });
}

async function verifyAuthorizedToken(token) {
  if (!token) {
    const err = new Error('Authorization required. Only authorized users can manage daily monitors.');
    err.status = 401;
    throw err;
  }

  const key = crypto.createHash('sha256').update(token).digest('hex');
  const cached = authCache.get(key);
  if (cached && Date.now() < cached.expiresAt) {
    return cached.login;
  }

  let user;
  try {
    user = await fetchJson('https://api.github.com/user', token);
  } catch {
    const err = new Error('Invalid or expired GitHub token.');
    err.status = 401;
    throw err;
  }

  const login = String(user?.login || '').trim();
  if (!login || !AUTHORIZED_USERS.has(login.toLowerCase())) {
    const err = new Error(`Access denied: GitHub account "${login || 'unknown'}" is not authorized to manage monitors.`);
    err.status = 403;
    throw err;
  }

  let repoInfo;
  try {
    repoInfo = await fetchJson(`https://api.github.com/repos/${GITHUB_REPO}`, token);
  } catch {
    const err = new Error(`Token does not have access to ${GITHUB_REPO}.`);
    err.status = 403;
    throw err;
  }

  if (!repoInfo?.permissions?.push) {
    const err = new Error(`Token lacks write (push) permission on ${GITHUB_REPO}.`);
    err.status = 403;
    throw err;
  }

  // Keep cache bounded and short-lived (5 min)
  if (authCache.size > 50) authCache.clear();
  authCache.set(key, { login, expiresAt: Date.now() + CACHE_TTL_MS });
  return login;
}

const server = http.createServer(async (req, res) => {
  try {
    const reqUrl = new URL(req.url || '/', `http://${req.headers.host || 'localhost'}`);
    const pathname = reqUrl.pathname;
    const reqToken = String(req.headers['x-github-token'] || '').trim();

    if (pathname === '/health') {
      return sendJson(res, 200, { status: 'ok', timestamp: new Date().toISOString() });
    }

    if (pathname === '/api/auth/verify' && req.method === 'POST') {
      const login = await verifyAuthorizedToken(reqToken);
      return sendJson(res, 200, { ok: true, user: login, repo: GITHUB_REPO });
    }

    if (pathname === '/api/monitors' && req.method === 'GET') {
      const force = reqUrl.searchParams.get('refresh') === '1';
      const data = await loadMonitorsData(force, reqToken);
      return sendJson(res, 200, data);
    }

    if (pathname === '/api/watchlist/add' && req.method === 'POST') {
      await verifyAuthorizedToken(reqToken);
      const body = await readBodyJson(req);
      const ticker = String(body.ticker || '').trim().toUpperCase();
      if (!/^[A-Z0-9.-]{1,10}$/.test(ticker)) {
        return sendJson(res, 400, { error: 'Invalid ticker symbol (use 1–10 letters/numbers, e.g. PGY or COIN).' });
      }

      const { watchlist, sha } = await fetchWatchlistFromGitHub(reqToken);
      if (watchlist.length >= MAX_WATCHLIST_SIZE) {
        return sendJson(res, 400, { error: `Watchlist limit reached (max ${MAX_WATCHLIST_SIZE} tickers).` });
      }
      if (watchlist.some((w) => String(w.ticker).toUpperCase() === ticker)) {
        return sendJson(res, 409, { error: `${ticker} is already in your daily watchlist.` });
      }

      const secInfo = await lookupSecTicker(ticker);
      const rawCompany = String(body.companyName || '').replace(/[\r\n\t]/g, ' ').trim();
      const companyName = (rawCompany || secInfo?.companyName || ticker).slice(0, 80);
      const rawCik = String(body.cik || '').trim();
      if (rawCik && !/^\d{1,10}$/.test(rawCik)) {
        return sendJson(res, 400, { error: 'Invalid SEC CIK format (digits only, up to 10 digits).' });
      }
      const cik = rawCik ? rawCik.padStart(10, '0') : (secInfo?.cik || '');

      const newEntry = { ticker, companyName, cik };
      const updatedList = [...watchlist, newEntry];
      await saveWatchlistToGitHub(updatedList, sha, `Add ${ticker} to daily stock watchlist`, reqToken);

      let triggeredRun = false;
      let triggerWarning = null;
      try {
        await triggerStockWorkflow(ticker, reqToken);
        triggeredRun = true;
      } catch (err) {
        triggerWarning = err.message;
      }

      monitorsCache = { fetchedAt: 0, payload: null };
      return sendJson(res, 200, {
        ok: true,
        entry: newEntry,
        watchlist: updatedList,
        triggeredRun,
        triggerWarning,
      });
    }

    if (pathname === '/api/watchlist/remove' && req.method === 'POST') {
      await verifyAuthorizedToken(reqToken);
      const body = await readBodyJson(req);
      const ticker = String(body.ticker || '').trim().toUpperCase();
      if (!ticker) {
        return sendJson(res, 400, { error: 'Missing ticker symbol.' });
      }

      const { watchlist, sha } = await fetchWatchlistFromGitHub(reqToken);
      const updatedList = watchlist.filter((w) => String(w.ticker).toUpperCase() !== ticker);
      if (updatedList.length === watchlist.length) {
        return sendJson(res, 404, { error: `${ticker} was not found in the watchlist.` });
      }

      await saveWatchlistToGitHub(updatedList, sha, `Remove ${ticker} from daily stock watchlist`, reqToken);
      monitorsCache = { fetchedAt: 0, payload: null };
      return sendJson(res, 200, { ok: true, ticker, watchlist: updatedList });
    }

    if (pathname === '/api/watchlist/run' && req.method === 'POST') {
      await verifyAuthorizedToken(reqToken);
      const body = await readBodyJson(req);
      const ticker = String(body.ticker || '').trim().toUpperCase();
      await triggerStockWorkflow(ticker, reqToken);
      return sendJson(res, 200, { ok: true, ticker: ticker || 'ALL' });
    }

    if (pathname === '/api/gpu-trend.svg') {
      const force = reqUrl.searchParams.get('refresh') === '1';
      try {
        const svg = await loadGpuSvg(force, reqToken);
        res.writeHead(200, {
          ...SECURITY_HEADERS,
          'Content-Type': 'image/svg+xml; charset=utf-8',
          'Cache-Control': 'public, max-age=300',
        });
        res.end(svg);
      } catch (err) {
        res.writeHead(502, { ...SECURITY_HEADERS, 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('GPU trend chart temporarily unavailable');
      }
      return;
    }

    if (pathname === '/api/ai-credit-trend.svg') {
      const force = reqUrl.searchParams.get('refresh') === '1';
      try {
        const svg = await loadAiCreditSvg(force, reqToken);
        res.writeHead(200, {
          ...SECURITY_HEADERS,
          'Content-Type': 'image/svg+xml; charset=utf-8',
          'Cache-Control': 'public, max-age=300',
        });
        res.end(svg);
      } catch (err) {
        res.writeHead(502, { ...SECURITY_HEADERS, 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('AI credit trend chart temporarily unavailable');
      }
      return;
    }

    if (pathname === '/api/positioning-trend.svg') {
      const force = reqUrl.searchParams.get('refresh') === '1';
      try {
        const svg = await loadPositioningSvg(force, reqToken);
        res.writeHead(200, {
          ...SECURITY_HEADERS,
          'Content-Type': 'image/svg+xml; charset=utf-8',
          'Cache-Control': 'public, max-age=300',
        });
        res.end(svg);
      } catch (err) {
        res.writeHead(502, { ...SECURITY_HEADERS, 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Positioning trend chart temporarily unavailable');
      }
      return;
    }

    if (pathname === '/api/fedwatch-trend.svg') {
      const force = reqUrl.searchParams.get('refresh') === '1';
      try {
        const svg = await loadFedwatchSvg(force, reqToken);
        res.writeHead(200, {
          ...SECURITY_HEADERS,
          'Content-Type': 'image/svg+xml; charset=utf-8',
          'Cache-Control': 'public, max-age=300',
        });
        res.end(svg);
      } catch (err) {
        res.writeHead(502, { ...SECURITY_HEADERS, 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('FedWatch rates trend chart temporarily unavailable');
      }
      return;
    }

    if (pathname === '/api/cybersecurity-trend.svg') {
      const force = reqUrl.searchParams.get('refresh') === '1';
      try {
        const svg = await loadCybersecuritySvg(force, reqToken);
        res.writeHead(200, {
          ...SECURITY_HEADERS,
          'Content-Type': 'image/svg+xml; charset=utf-8',
          'Cache-Control': 'public, max-age=300',
        });
        res.end(svg);
      } catch (err) {
        res.writeHead(502, { ...SECURITY_HEADERS, 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Cybersecurity trend chart temporarily unavailable');
      }
      return;
    }

    if (pathname.startsWith('/brief/') && req.method === 'GET') {
      const rawSlug = pathname.slice('/brief/'.length).replace(/\/+$/, '');
      const wantsMd = rawSlug.endsWith('.md') || reqUrl.searchParams.get('format') === 'md';
      const hubKey = rawSlug.replace(/\.md$/, '').toLowerCase();
      const hubDefs = {
        'ai-infra': {
          title: 'AI Infra & Neocloud Hub Briefing',
          ids: ['nbis', 'gpu-rent', 'ai-credit', 'positioning'],
          includeCsvs: ['gpu', 'ai-credit'],
        },
        'power-grid': {
          title: 'Power, Grid & Industrial Infra Hub Briefing',
          ids: ['be', 'eroc', 'fedwatch', 'ai-credit', 'positioning'],
          includeCsvs: [],
        },
        'rates-housing': {
          title: 'US Rates & Mortgage/Housing Beta Hub Briefing',
          ids: ['rkt', 'fedwatch', 'positioning'],
          includeCsvs: [],
        },
        positioning: {
          title: 'Systematic Flows & Institutional Positioning Briefing',
          ids: ['positioning', 'fedwatch', 'ai-credit'],
          includeCsvs: [],
        },
        cybersecurity: {
          title: 'Cybersecurity Theme & Threat Telemetry Briefing',
          ids: ['cybersecurity', 'positioning', 'fedwatch'],
          includeCsvs: [],
        },
        all: {
          title: 'Full Daily Market Monitors Briefing',
          ids: null,
          includeCsvs: ['gpu', 'ai-credit'],
        },
      };
      const hub = hubDefs[hubKey];
      if (!hub) {
        res.writeHead(404, { ...SECURITY_HEADERS, 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Unknown brief hub. Valid hubs: ai-infra, power-grid, rates-housing, positioning, cybersecurity, all');
        return;
      }

      const force = reqUrl.searchParams.get('refresh') === '1';
      const data = await loadMonitorsData(force, reqToken);
      const selected = hub.ids
        ? hub.ids
            .map((id) => data.monitors.find((m) => m.id === id))
            .filter(Boolean)
        : data.monitors;

      const tailCsv = (csvText, maxRows = 12) => {
        if (!csvText || !csvText.trim()) return '';
        const lines = csvText.trim().split(/\r?\n/);
        if (lines.length <= maxRows + 1) return lines.join('\n');
        return [lines[0], ...lines.slice(-maxRows)].join('\n');
      };

      const sections = [
        `# ${hub.title}`,
        `Source: https://daily-market-monitors.cloud.run/brief/${hubKey} | Repo: ${data.repo} | Served: ${data.fetchedAt}`,
        '',
      ];
      for (const m of selected) {
        sections.push('---');
        sections.push(m.markdown && m.markdown.trim() ? m.markdown.trim() : `## ${m.label}\n_No report available yet._`);
        sections.push('');
      }
      if (hub.includeCsvs.includes('gpu') && data.gpuHistoryCsv) {
        sections.push('---');
        sections.push('### Recent GPU Rent History (CSV — Latest 12 Rows)');
        sections.push('```csv');
        sections.push(tailCsv(data.gpuHistoryCsv, 12));
        sections.push('```');
        sections.push('');
      }
      if (hub.includeCsvs.includes('ai-credit') && data.aiCreditHistoryCsv) {
        sections.push('---');
        sections.push('### Recent AI Credit 5Y CDS History (CSV — Latest 12 Rows)');
        sections.push('```csv');
        sections.push(tailCsv(data.aiCreditHistoryCsv, 12));
        sections.push('```');
        sections.push('');
      }

      const md = sections.join('\n');
      if (wantsMd) {
        res.writeHead(200, {
          ...SECURITY_HEADERS,
          'Content-Type': 'text/markdown; charset=utf-8',
          'Cache-Control': 'public, max-age=300',
        });
        res.end(md);
        return;
      }

      const esc = (s) =>
        String(s)
          .replace(/&/g, '&amp;')
          .replace(/</g, '&lt;')
          .replace(/>/g, '&gt;')
          .replace(/"/g, '&quot;');
      const html = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="theme-color" content="#0b1120" />
  <title>${esc(hub.title)} — Daily Market Monitors</title>
  <meta name="description" content="Automated institutional daily briefing: ${esc(hub.title)}." />
  <meta property="og:type" content="article" />
  <meta property="og:site_name" content="Daily Market Monitors" />
  <meta property="og:title" content="${esc(hub.title)} — Daily Market Monitors" />
  <meta property="og:description" content="Automated institutional daily market intelligence briefing served live from Daily Market Monitors." />
  <meta property="og:url" content="https://daily-market-monitors.cloud.run/brief/${esc(hubKey)}" />
  <meta property="og:image" content="https://daily-market-monitors.cloud.run/og-image.png" />
  <meta property="og:image:secure_url" content="https://daily-market-monitors.cloud.run/og-image.png" />
  <meta property="og:image:type" content="image/png" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="${esc(hub.title)} — Daily Market Monitors" />
  <meta name="twitter:image" content="https://daily-market-monitors.cloud.run/og-image.png" />
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <link rel="icon" href="/favicon.ico" sizes="any" />
  <link rel="apple-touch-icon" href="/apple-touch-icon.png" />
  <style>
    body { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; background: #0b1120; color: #e2e8f0; max-width: 960px; margin: 0 auto; padding: 24px; line-height: 1.5; }
    a { color: #60a5fa; }
    nav { margin-bottom: 16px; font-family: system-ui, sans-serif; font-size: 14px; }
    pre { white-space: pre-wrap; word-break: break-word; background: #111827; padding: 20px; border-radius: 10px; border: 1px solid #1f2937; }
  </style>
</head>
<body>
  <nav>
    <a href="/">← Dashboard</a> ·
    <a href="/brief/ai-infra">AI Infra</a> ·
    <a href="/brief/power-grid">Power &amp; Grid</a> ·
    <a href="/brief/rates-housing">Rates &amp; Housing</a> ·
    <a href="/brief/all">All</a> ·
    <a href="/brief/${esc(hubKey)}.md">Raw Markdown (.md)</a>
  </nav>
  <main><pre>${esc(md)}</pre></main>
</body>
</html>`;
      res.writeHead(200, {
        ...SECURITY_HEADERS,
        'Content-Type': 'text/html; charset=utf-8',
        'Cache-Control': 'public, max-age=300',
      });
      res.end(html);
      return;
    }

    if (pathname === '/' || pathname === '/index.html') {
      return serveStatic(res, 'index.html');
    }
    if (pathname === '/styles.css') {
      return serveStatic(res, 'styles.css');
    }
    if (pathname === '/app.js') {
      return serveStatic(res, 'app.js');
    }
    if (pathname === '/favicon.svg') {
      return serveStatic(res, 'favicon.svg', 'public, max-age=86400');
    }
    if (pathname === '/favicon.ico') {
      return serveStatic(res, 'favicon.ico', 'public, max-age=86400');
    }
    if (pathname === '/apple-touch-icon.png') {
      return serveStatic(res, 'apple-touch-icon.png', 'public, max-age=86400');
    }
    if (pathname === '/og-image.png') {
      return serveStatic(res, 'og-image.png', 'public, max-age=86400');
    }

    res.writeHead(404, { ...SECURITY_HEADERS, 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('Not Found');
  } catch (err) {
    console.error('[error] Request handler failed:', err.message);
    const status = err.status && err.status >= 400 && err.status < 600 ? err.status : 500;
    sendJson(res, status, { error: err.message || 'Internal server error' });
  }
});

server.listen(PORT, HOST, () => {
  console.log(`Server listening on http://localhost:${PORT}`);
});
