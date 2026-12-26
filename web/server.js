'use strict';

const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

const PORT = Number(process.env.PORT || 8080);
const HOST = process.env.K_SERVICE ? '0.0.0.0' : '127.0.0.1';
const GITHUB_REPO = process.env.GITHUB_REPO || 'NELP00/ibkr-portfolio-analyzer';
const WATCHLIST_PATH = 'data/watchlist.json';
const WORKFLOW_FILE = 'stocks-daily-monitor.yml';
const CACHE_TTL_MS = 5 * 60 * 1000; // 5 minutes
const UNAUTH_REFRESH_COOLDOWN_MS = 60 * 1000; // 60s cooldown for unauthenticated ?refresh=1
const SEC_TICKERS_TTL_MS = 24 * 60 * 60 * 1000; // 24 hours
const MAX_WATCHLIST_SIZE = 25;

const REPO_OWNER = GITHUB_REPO.split('/')[0];
const TRUSTED_ISSUE_AUTHORS = new Set(['github-actions[bot]', REPO_OWNER]);
const TRUSTED_COMMENT_AUTHORS = new Set(['github-actions[bot]']);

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
    subtitle: 'ORCL & CRWV 5Y CDS',
    category: 'macro',
    scheduleHkt: '06:30 HKT',
    issueTitle: 'AI Credit Stress Daily Monitor',
    fallbackIssueNumber: null,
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
  '.json': 'application/json; charset=utf-8',
  '.ico': 'image/x-icon',
};

let monitorsCache = { fetchedAt: 0, payload: null };
let svgCache = { fetchedAt: 0, body: null };
let aiCreditSvgCache = { fetchedAt: 0, body: null };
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
  try {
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
  } catch (err) {
    if (token) throw err;
    console.error('[warn] Falling back to raw watchlist.json:', err.message);
    try {
      const raw = await fetchText(
        `https://raw.githubusercontent.com/${GITHUB_REPO}/main/${WATCHLIST_PATH}`
      );
      const list = JSON.parse(raw);
      return { watchlist: Array.isArray(list) ? list : DEFAULT_WATCHLIST, sha: null };
    } catch {
      return { watchlist: DEFAULT_WATCHLIST, sha: null };
    }
  }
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
  }
  if (!canBypassCache && monitorsCache.payload && now - monitorsCache.fetchedAt < CACHE_TTL_MS) {
    return monitorsCache.payload;
  }

  const { watchlist } = await fetchWatchlistFromGitHub(token);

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

  let openIssues = [];
  try {
    openIssues = await fetchJson(
      `https://api.github.com/repos/${GITHUB_REPO}/issues?state=open&per_page=100`,
      token
    );
  } catch (err) {
    console.error('[warn] Failed to list GitHub issues:', err.message);
  }

  const issueByTitle = new Map();
  for (const issue of Array.isArray(openIssues) ? openIssues : []) {
    const author = issue?.user?.login || '';
    if (!issue.pull_request && issue.title && TRUSTED_ISSUE_AUTHORS.has(author)) {
      const existing = issueByTitle.get(issue.title);
      if (!existing || issue.number < existing.number) {
        issueByTitle.set(issue.title, issue);
      }
    }
  }

  const results = await Promise.all(
    allMonitors.map(async (m) => {
      const matched = issueByTitle.get(m.issueTitle);
      const issueNumber = matched ? matched.number : m.fallbackIssueNumber;
      const issueUrl = matched
        ? matched.html_url
        : issueNumber
          ? `https://github.com/${GITHUB_REPO}/issues/${issueNumber}`
          : `https://github.com/${GITHUB_REPO}/issues`;

      if (!issueNumber) {
        return {
          ...m,
          issueNumber: null,
          issueUrl,
          updatedAt: null,
          markdown: '',
          historyCount: 0,
          summary: {},
          pendingFirstRun: true,
          error: null,
        };
      }

      try {
        const comments = await fetchJson(
          `https://api.github.com/repos/${GITHUB_REPO}/issues/${issueNumber}/comments?per_page=30`,
          token
        );
        const trustedComments = Array.isArray(comments)
          ? comments.filter((c) => TRUSTED_COMMENT_AUTHORS.has(c?.user?.login || ''))
          : [];
        const sorted = [...trustedComments].sort(
          (a, b) => new Date(b.created_at) - new Date(a.created_at)
        );
        const newest = sorted[0] || null;
        const markdown = newest ? newest.body || '' : '';
        const updatedAt = newest ? newest.updated_at || newest.created_at : matched?.updated_at || null;

        return {
          ...m,
          issueNumber,
          issueUrl,
          updatedAt,
          markdown,
          historyCount: sorted.length,
          summary: extractSummaryMetrics(m, markdown),
          pendingFirstRun: !markdown,
          error: null,
        };
      } catch (err) {
        return {
          ...m,
          issueNumber,
          issueUrl,
          updatedAt: null,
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
    gpuHistoryCsv = await fetchText(
      `https://raw.githubusercontent.com/${GITHUB_REPO}/main/data/gpu-rent-history.csv`
    );
  } catch (err) {
    console.error('[warn] Failed to load GPU history CSV:', err.message);
  }

  const payload = {
    repo: GITHUB_REPO,
    fetchedAt: new Date().toISOString(),
    watchlist,
    monitors: results,
    gpuHistoryCsv,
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

function sendJson(res, status, data) {
  const body = JSON.stringify(data);
  res.writeHead(status, {
    ...SECURITY_HEADERS,
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

function serveStatic(res, filePath) {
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
    res.writeHead(200, {
      ...SECURITY_HEADERS,
      'Content-Type': MIME_TYPES[ext] || 'application/octet-stream',
    });
    res.end(content);
  });
}

const server = http.createServer(async (req, res) => {
  try {
    const reqUrl = new URL(req.url || '/', `http://${req.headers.host || 'localhost'}`);
    const pathname = reqUrl.pathname;
    const reqToken = String(req.headers['x-github-token'] || '').trim();

    if (pathname === '/health') {
      return sendJson(res, 200, { status: 'ok', timestamp: new Date().toISOString() });
    }

    if (pathname === '/api/monitors' && req.method === 'GET') {
      const force = reqUrl.searchParams.get('refresh') === '1';
      const data = await loadMonitorsData(force, reqToken);
      return sendJson(res, 200, data);
    }

    if (pathname === '/api/watchlist/add' && req.method === 'POST') {
      if (!reqToken) {
        return sendJson(res, 401, {
          error: 'GitHub Fine-Grained Token required. Save your token in Manage Tickers first.',
        });
      }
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
      if (!reqToken) {
        return sendJson(res, 401, {
          error: 'GitHub Fine-Grained Token required. Save your token in Manage Tickers first.',
        });
      }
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
      if (!reqToken) {
        return sendJson(res, 401, {
          error: 'GitHub Fine-Grained Token required to trigger a manual run.',
        });
      }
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

    if (pathname === '/' || pathname === '/index.html') {
      return serveStatic(res, 'index.html');
    }
    if (pathname === '/styles.css') {
      return serveStatic(res, 'styles.css');
    }
    if (pathname === '/app.js') {
      return serveStatic(res, 'app.js');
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
