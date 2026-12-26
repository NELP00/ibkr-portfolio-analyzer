'use strict';

const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');

const PORT = Number(process.env.PORT || 8080);
const HOST = process.env.K_SERVICE ? '0.0.0.0' : '127.0.0.1';
const GITHUB_REPO = process.env.GITHUB_REPO || 'NELP00/ibkr-portfolio-analyzer';
const CACHE_TTL_MS = 5 * 60 * 1000; // 5 minutes

const MONITORS = [
  {
    id: 'nbis',
    label: 'NBIS',
    subtitle: 'Nebius Group',
    category: 'stock',
    scheduleHkt: '06:00 HKT',
    issueTitle: 'NBIS Daily News & Catalyst Monitor',
    fallbackIssueNumber: 1,
  },
  {
    id: 'eroc',
    label: 'EROC',
    subtitle: 'ERock, Inc.',
    category: 'stock',
    scheduleHkt: '06:05 HKT',
    issueTitle: 'EROC Daily News & Catalyst Monitor',
    fallbackIssueNumber: 2,
  },
  {
    id: 'be',
    label: 'BE',
    subtitle: 'Bloom Energy',
    category: 'stock',
    scheduleHkt: '06:10 HKT',
    issueTitle: 'BE Daily News & Catalyst Monitor',
    fallbackIssueNumber: 3,
  },
  {
    id: 'rkt',
    label: 'RKT',
    subtitle: 'Rocket Companies',
    category: 'stock',
    scheduleHkt: '06:15 HKT',
    issueTitle: 'RKT Daily News & Catalyst Monitor',
    fallbackIssueNumber: 4,
  },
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

function githubHeaders() {
  const headers = {
    'User-Agent': 'ibkr-portfolio-analyzer-web/1.0',
    Accept: 'application/vnd.github+json',
  };
  if (process.env.GITHUB_TOKEN) {
    headers.Authorization = `Bearer ${process.env.GITHUB_TOKEN}`;
  }
  return headers;
}

async function fetchJson(url) {
  const res = await fetch(url, { headers: githubHeaders() });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status} for ${url}`);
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

function extractSummaryMetrics(monitor, markdown) {
  const summary = {};
  if (!markdown) return summary;

  if (monitor.category === 'stock') {
    const priceMatch = markdown.match(/\|\s*\*\*Last Price\*\*\s*\|\s*\*\*\$([\d.,]+)\*\*(?:\s*\(\*\*([+-]?[\d.]+%)\*\*)?/);
    if (priceMatch) {
      summary.price = `$${priceMatch[1]}`;
      summary.changePct = priceMatch[2] || null;
    }
    const siMatch = markdown.match(/\|\s*\*\*Short Interest\*\*\s*\|\s*\*\*([\d.]+%)\*\*/);
    if (siMatch) summary.shortFloat = siMatch[1];

    const ivMatch = markdown.match(/30d IV\s+\*\*([\d.]+%)\*\*(?:\s*\(IV Rank\s+\*\*([\d.]+)\*\*\))?/);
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
    const nextRow = markdown.match(/\|\s*\*\*([A-Z][a-z]{2}\s+\d{4})\*\*\s*\|[^|]+\|[^|]+\|[^|]+\|[^|]+\|[^|]+\|\s*\*\*([^*]+)\*\*/);
    if (nextRow) {
      summary.nextMeeting = nextRow[1];
      summary.baseCase = nextRow[2].trim();
    }
    const y10 = markdown.match(/\|\s*\*\*10 Yr\*\*\s*\|\s*\*\*([\d.]+%)\*\*\s*\|\s*([^|]+)\|/);
    if (y10) {
      summary.us10y = y10[1];
      summary.us10yWow = y10[2].trim();
    }
  }
  return summary;
}

async function loadMonitorsData(forceRefresh = false) {
  const now = Date.now();
  if (!forceRefresh && monitorsCache.payload && now - monitorsCache.fetchedAt < CACHE_TTL_MS) {
    return monitorsCache.payload;
  }

  let openIssues = [];
  try {
    openIssues = await fetchJson(
      `https://api.github.com/repos/${GITHUB_REPO}/issues?state=open&per_page=30`
    );
  } catch (err) {
    console.error('[warn] Failed to list GitHub issues:', err.message);
  }

  const issueByTitle = new Map();
  for (const issue of Array.isArray(openIssues) ? openIssues : []) {
    if (!issue.pull_request && issue.title) {
      // Keep the lowest issue number when duplicates exist so it stays consistent with workflow head -n 1
      const existing = issueByTitle.get(issue.title);
      if (!existing || issue.number < existing.number) {
        issueByTitle.set(issue.title, issue);
      }
    }
  }

  const results = await Promise.all(
    MONITORS.map(async (m) => {
      const matched = issueByTitle.get(m.issueTitle);
      const issueNumber = matched ? matched.number : m.fallbackIssueNumber;
      const issueUrl = matched
        ? matched.html_url
        : `https://github.com/${GITHUB_REPO}/issues/${issueNumber}`;

      try {
        // Fetch most recent comments (sorted ascending by GitHub; take last page / latest 10)
        const comments = await fetchJson(
          `https://api.github.com/repos/${GITHUB_REPO}/issues/${issueNumber}/comments?per_page=30&direction=desc`
        );
        const latest = Array.isArray(comments) && comments.length > 0 ? comments[comments.length - 1] : null;
        // GitHub REST API ignores direction on issue comments and returns oldest-first; pick newest by created_at
        const sorted = Array.isArray(comments)
          ? [...comments].sort((a, b) => new Date(b.created_at) - new Date(a.created_at))
          : [];
        const newest = sorted[0] || latest;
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
    monitors: results,
    gpuHistoryCsv,
  };

  monitorsCache = { fetchedAt: now, payload };
  return payload;
}

async function loadGpuSvg(forceRefresh = false) {
  const now = Date.now();
  if (!forceRefresh && svgCache.body && now - svgCache.fetchedAt < CACHE_TTL_MS) {
    return svgCache.body;
  }
  const body = await fetchText(
    `https://raw.githubusercontent.com/${GITHUB_REPO}/main/data/gpu-rent-trend.svg`
  );
  svgCache = { fetchedAt: now, body };
  return body;
}

function sendJson(res, status, data) {
  const body = JSON.stringify(data);
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

function serveStatic(res, filePath) {
  const resolved = path.resolve(__dirname, filePath);
  if (!resolved.startsWith(__dirname)) {
    res.writeHead(403);
    res.end('Forbidden');
    return;
  }
  fs.readFile(resolved, (err, content) => {
    if (err) {
      res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('Not Found');
      return;
    }
    const ext = path.extname(resolved).toLowerCase();
    res.writeHead(200, { 'Content-Type': MIME_TYPES[ext] || 'application/octet-stream' });
    res.end(content);
  });
}

const server = http.createServer(async (req, res) => {
  try {
    const reqUrl = new URL(req.url || '/', `http://${req.headers.host || 'localhost'}`);
    const pathname = reqUrl.pathname;

    if (pathname === '/health') {
      return sendJson(res, 200, { status: 'ok', timestamp: new Date().toISOString() });
    }

    if (pathname === '/api/monitors') {
      const force = reqUrl.searchParams.get('refresh') === '1';
      const data = await loadMonitorsData(force);
      return sendJson(res, 200, data);
    }

    if (pathname === '/api/gpu-trend.svg') {
      const force = reqUrl.searchParams.get('refresh') === '1';
      try {
        const svg = await loadGpuSvg(force);
        res.writeHead(200, {
          'Content-Type': 'image/svg+xml; charset=utf-8',
          'Cache-Control': 'public, max-age=300',
        });
        res.end(svg);
      } catch (err) {
        res.writeHead(502, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('GPU trend chart temporarily unavailable');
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

    res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
    res.end('Not Found');
  } catch (err) {
    console.error('[error] Request handler failed:', err);
    sendJson(res, 500, { error: 'Internal server error' });
  }
});

server.listen(PORT, HOST, () => {
  console.log(`Server listening on http://localhost:${PORT}`);
});
