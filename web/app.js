'use strict';

(() => {
  const state = {
    monitors: [],
    selectedMonitorId: 'nbis',
    fetchedAt: null,
    positions: [],
    sortBy: 'value',
  };

  // --- Navigation ---
  const navBtns = document.querySelectorAll('.nav-btn');
  navBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      navBtns.forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      const target = btn.dataset.view;
      document.querySelectorAll('.view').forEach((v) => v.classList.remove('active'));
      document.getElementById(`view-${target}`)?.classList.add('active');
    });
  });

  // --- Safe HTML / Markdown Renderer ---
  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function formatInline(raw) {
    let s = escapeHtml(raw);
    // Only allow our own proxied trend SVGs (block arbitrary external images)
    s = s.replace(
      /!\[([^\]]*)\]\((https?:\/\/[^\s)]+)\)/g,
      (_, alt, url) => {
        if (url.includes('gpu-rent-trend.svg')) {
          return `<img src="/api/gpu-trend.svg?t=${Date.now()}" alt="${alt}" loading="lazy" />`;
        }
        if (url.includes('ai-credit-trend.svg')) {
          return `<img src="/api/ai-credit-trend.svg?t=${Date.now()}" alt="${alt}" loading="lazy" />`;
        }
        if (url.includes('positioning-trend.svg')) {
          return `<img src="/api/positioning-trend.svg?t=${Date.now()}" alt="${alt}" loading="lazy" />`;
        }
        if (url.includes('fedwatch-trend.svg')) {
          return `<img src="/api/fedwatch-trend.svg?t=${Date.now()}" alt="${alt}" loading="lazy" />`;
        }
        if (url.includes('cybersecurity-trend.svg')) {
          return `<img src="/api/cybersecurity-trend.svg?t=${Date.now()}" alt="${alt}" loading="lazy" />`;
        }
        return '';
      }
    );
    // Links
    s = s.replace(
      /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
      '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>'
    );
    // Catalyst tags like `[EARNINGS]`
    s = s.replace(/`\[([A-Z0-9 /]+)\]`/g, '<span class="tag-badge">$1</span>');
    // Inline code
    s = s.replace(/`([^`]+)`/g, '<code>$1</code>');
    // Bold
    s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    // Italic
    s = s.replace(/(^|[^*])_([^_]+)_/g, '$1<em>$2</em>');
    return s;
  }

  function renderMarkdown(md) {
    if (!md || !md.trim()) {
      return '<p class="muted">No briefing content posted yet.</p>';
    }
    const lines = md.replace(/\r\n/g, '\n').split('\n');
    const out = [];
    let i = 0;

    while (i < lines.length) {
      const line = lines[i].trim();

      if (!line) {
        i++;
        continue;
      }

      if (line === '---') {
        out.push('<hr />');
        i++;
        continue;
      }

      if (line.startsWith('## ')) {
        out.push(`<h2>${formatInline(line.slice(3))}</h2>`);
        i++;
        continue;
      }
      if (line.startsWith('### ')) {
        out.push(`<h3>${formatInline(line.slice(4))}</h3>`);
        i++;
        continue;
      }

      // Markdown table
      if (line.startsWith('|') && i + 1 < lines.length && lines[i + 1].trim().startsWith('|')) {
        const headerCells = line.split('|').slice(1, -1).map((c) => c.trim());
        const alignCells = lines[i + 1].trim().split('|').slice(1, -1).map((c) => c.trim());
        const aligns = alignCells.map((a) => (a.endsWith(':') && !a.startsWith(':') ? 'num' : ''));
        i += 2;
        const rows = [];
        while (i < lines.length && lines[i].trim().startsWith('|')) {
          rows.push(lines[i].trim().split('|').slice(1, -1).map((c) => c.trim()));
          i++;
        }
        let html = '<div class="table-wrap"><table><thead><tr>';
        headerCells.forEach((c, idx) => {
          html += `<th class="${aligns[idx] || ''}">${formatInline(c)}</th>`;
        });
        html += '</tr></thead><tbody>';
        rows.forEach((r) => {
          html += '<tr>';
          r.forEach((c, idx) => {
            html += `<td class="${aligns[idx] || ''}">${formatInline(c)}</td>`;
          });
          html += '</tr>';
        });
        html += '</tbody></table></div>';
        out.push(html);
        continue;
      }

      // Bullet list
      if (line.startsWith('- ')) {
        let html = '<ul>';
        while (i < lines.length && lines[i].trim().startsWith('- ')) {
          html += `<li>${formatInline(lines[i].trim().slice(2))}</li>`;
          i++;
        }
        html += '</ul>';
        out.push(html);
        continue;
      }

      out.push(`<p>${formatInline(line)}</p>`);
      i++;
    }
    return out.join('\n');
  }

  function formatHktTime(iso) {
    if (!iso) return 'Not yet run';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString('en-HK', {
      timeZone: 'Asia/Hong_Kong',
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }) + ' HKT';
  }

  function renderOverviewCards() {
    const grid = document.getElementById('overviewGrid');
    grid.innerHTML = '';

    state.monitors.forEach((m) => {
      const card = document.createElement('div');
      card.className = `monitor-card ${m.id === state.selectedMonitorId ? 'selected' : ''}`;
      card.addEventListener('click', () => {
        state.selectedMonitorId = m.id;
        renderOverviewCards();
        renderTabs();
        renderMonitorDetail();
      });

      const s = m.summary || {};
      let primaryHtml = '<span class="muted">View report</span>';
      let footHtml = `Updated ${formatHktTime(m.updatedAt)}`;

      if (m.category === 'stock') {
        const chg = s.changePct || '';
        const pillClass = chg.startsWith('+') ? 'pill-pos' : chg.startsWith('-') ? 'pill-neg' : 'pill-neu';
        primaryHtml = `<span>${escapeHtml(s.price || '—')}</span>${chg ? `<span class="${pillClass}">${escapeHtml(chg)}</span>` : ''}`;
        const footParts = [];
        if (s.shortFloat) footParts.push(`SI ${s.shortFloat}`);
        if (s.iv30d) footParts.push(`IV ${s.iv30d}`);
        if (s.sentiment) footParts.push(s.sentiment);
        footHtml = footParts.length ? escapeHtml(footParts.join(' · ')) : footHtml;
      } else if (m.id === 'gpu-rent') {
        primaryHtml = `<span>${escapeHtml(s.h100 || '—')}</span><span class="pill-neu">H100</span>`;
        const parts = [];
        if (s.h200) parts.push(`H200 ${s.h200}`);
        if (s.b200) parts.push(`B200 ${s.b200}`);
        footHtml = parts.length ? `Nebius · ${escapeHtml(parts.join(' · '))}` : footHtml;
      } else if (m.id === 'fedwatch') {
        const regime = s.regime || '';
        const isShock = regime.includes('SHOCK') || regime.includes('UNANCHORING') || regime.includes('HAWKISH');
        const isGood = regime.includes('GOLDILOCKS') || regime.includes('EASING');
        const pillClass = isShock ? 'pill-neg' : isGood ? 'pill-pos' : 'pill-neu';
        const pillLabel = s.real10y ? `Real ${s.real10y}` : '10Y UST';
        primaryHtml = `<span>${escapeHtml(s.us10y || '—')}</span><span class="${pillClass}">${escapeHtml(pillLabel)}</span>`;
        footHtml = s.nextMeeting && s.baseCase
          ? escapeHtml(`${s.nextMeeting}: ${s.baseCase}`)
          : footHtml;
      } else if (m.id === 'ai-credit') {
        const regime = s.regime || 'CDS';
        const pillClass =
          regime === 'ACUTE STRESS' ||
          regime === 'HYPERSCALER CONTAGION' ||
          regime === 'ELEVATED (WIDENING)'
            ? 'pill-neg'
            : regime === 'NORMALIZING'
              ? 'pill-pos'
              : 'pill-neu';
        primaryHtml = `<span>${escapeHtml(s.orclCds || '—')}</span><span class="${pillClass}">${escapeHtml(regime)}</span>`;
        const parts = [];
        if (s.orclCds) parts.push(`ORCL ${s.orclCds}`);
        if (s.crwvCds) parts.push(`CRWV ${s.crwvCds}`);
        footHtml = parts.length ? escapeHtml(parts.join(' · ')) : footHtml;
      } else if (m.id === 'positioning') {
        const regime = s.regime || 'FLOWS';
        const pillClass =
          regime === 'MECHANICAL FLUSH' ||
          regime === 'CROWDED / AIR-POCKET' ||
          regime === 'FRAGILE / TRIGGER CLIFF'
            ? 'pill-neg'
            : regime === 'ASYMMETRIC LONG'
              ? 'pill-pos'
              : 'pill-neu';
        primaryHtml = `<span>${escapeHtml(s.vix ? `VIX ${s.vix}` : '—')}</span><span class="${pillClass}">${escapeHtml(regime)}</span>`;
        const parts = [];
        if (s.pmScore) parts.push(`PM ${s.pmScore}`);
        if (s.vixRatio) parts.push(`VIX/3M ${s.vixRatio}`);
        if (s.cor1m) parts.push(`COR1M ${s.cor1m}`);
        else if (s.skew) parts.push(`SKEW ${s.skew}`);
        if (s.ctaScore) parts.push(`CTA ${s.ctaScore}`);
        footHtml = parts.length ? escapeHtml(parts.join(' · ')) : footHtml;
      } else if (m.id === 'cybersecurity') {
        const regime = s.regime || 'THEME';
        const isWarn = regime.includes('PARABOLIC') || regime.includes('COMPRESSION');
        const isPos = regime.includes('LEADERSHIP') || regime.includes('DEMAND');
        const pillClass = isWarn ? 'pill-neg' : isPos ? 'pill-pos' : 'pill-neu';
        const shortRegime = regime
          .replace('PARABOLIC / CROWDED BREAKOUT', 'PARABOLIC')
          .replace('MULTIPLE COMPRESSION / RISK-OFF', 'RISK-OFF')
          .replace('AI-SAFE-HAVEN LEADERSHIP', 'LEADING');
        primaryHtml = `<span>${escapeHtml(s.cibr1m ? `CIBR ${s.cibr1m}` : '—')}</span><span class="${pillClass}">${escapeHtml(shortRegime)}</span>`;
        const parts = [];
        if (s.pmScore) parts.push(`PM ${s.pmScore}`);
        if (s.vsIgv1m) parts.push(`vs IGV ${s.vsIgv1m}`);
        if (s.medPs) parts.push(`P/S ${s.medPs}`);
        if (s.kev30d) parts.push(`KEV ${s.kev30d}`);
        footHtml = parts.length ? escapeHtml(parts.join(' · ')) : footHtml;
      }

      card.innerHTML = `
        <div class="card-top">
          <span class="card-ticker">${escapeHtml(m.label)}</span>
          <span class="card-time">${escapeHtml(m.scheduleHkt)}</span>
        </div>
        <div class="card-sub">${escapeHtml(m.subtitle)}</div>
        <div class="card-primary">${primaryHtml}</div>
        <div class="card-foot">${footHtml}</div>
      `;
      grid.appendChild(card);
    });
  }

  function renderTabs() {
    const tabsEl = document.getElementById('monitorTabs');
    tabsEl.innerHTML = '';
    state.monitors.forEach((m) => {
      const btn = document.createElement('button');
      btn.className = `tab-btn ${m.id === state.selectedMonitorId ? 'active' : ''}`;
      btn.textContent = `${m.label} — ${m.subtitle}`;
      btn.addEventListener('click', () => {
        state.selectedMonitorId = m.id;
        renderOverviewCards();
        renderTabs();
        renderMonitorDetail();
      });
      tabsEl.appendChild(btn);
    });
  }

  function renderMonitorDetail() {
    const el = document.getElementById('monitorDetail');
    const m = state.monitors.find((x) => x.id === state.selectedMonitorId) || state.monitors[0];
    if (!m) {
      el.innerHTML = '<p class="muted">No monitors loaded yet.</p>';
      return;
    }

    let chartBanner = '';
    if (m.id === 'gpu-rent' && !m.markdown.includes('gpu-rent-trend.svg')) {
      chartBanner = `<h3>Price Trend</h3><img src="/api/gpu-trend.svg?t=${Date.now()}" alt="Cloud GPU Rental Price Trend" />`;
    } else if (m.id === 'ai-credit' && !m.markdown.includes('ai-credit-trend.svg')) {
      chartBanner = `<h3>5-Year CDS Trend</h3><img src="/api/ai-credit-trend.svg?t=${Date.now()}" alt="AI Credit Stress 5Y CDS Trend" />`;
    } else if (m.id === 'positioning' && !m.markdown.includes('positioning-trend.svg')) {
      chartBanner = `<h3>VIX Term Structure</h3><img src="/api/positioning-trend.svg?t=${Date.now()}" alt="VIX vs VIX3M Term Structure" />`;
    } else if (m.id === 'fedwatch' && !m.markdown.includes('fedwatch-trend.svg')) {
      chartBanner = `<h3>US Rates & Real Yield Trend</h3><img src="/api/fedwatch-trend.svg?t=${Date.now()}" alt="US Treasury Nominal, Real Yield and Breakeven Trend" />`;
    } else if (m.id === 'cybersecurity' && !m.markdown.includes('cybersecurity-trend.svg')) {
      chartBanner = `<h3>Threat Velocity & Theme Strength</h3><img src="/api/cybersecurity-trend.svg?t=${Date.now()}" alt="Cybersecurity Threat Velocity and Theme Strength" />`;
    }

    el.innerHTML = `
      <div class="detail-meta-bar">
        <span><strong>${escapeHtml(m.label)}</strong> (${escapeHtml(m.subtitle)}) · Daily at ${escapeHtml(m.scheduleHkt)} · Last updated ${escapeHtml(formatHktTime(m.updatedAt))}</span>
        <a href="${escapeHtml(m.issueUrl)}" target="_blank" rel="noopener noreferrer">Open History Thread (#${m.issueNumber}) ↗</a>
      </div>
      <div class="md-content">
        ${chartBanner}
        ${m.error ? `<p class="neg">Error loading briefing: ${escapeHtml(m.error)}</p>` : renderMarkdown(m.markdown)}
      </div>
    `;
  }

  async function fetchMonitors(force = false) {
    const btn = document.getElementById('refreshBtn');
    const meta = document.getElementById('monitorsMeta');
    const badge = document.getElementById('monitorCountBadge');
    btn.disabled = true;
    btn.textContent = '↻ Loading...';
    try {
      const headers = {};
      const token = getSavedToken();
      if (token) headers['X-GitHub-Token'] = token;
      const res = await fetch(`/api/monitors${force ? '?refresh=1' : ''}`, { headers });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      state.monitors = data.monitors || [];
      state.watchlist = data.watchlist || [];
      state.fetchedAt = data.fetchedAt;
      if (badge) badge.textContent = String(state.monitors.length);
      if (!state.monitors.some((m) => m.id === state.selectedMonitorId) && state.monitors.length) {
        state.selectedMonitorId = state.monitors[0].id;
      }
      meta.textContent = `Showing latest automated briefings · Synced ${formatHktTime(data.fetchedAt)}`;
      renderOverviewCards();
      renderTabs();
      renderMonitorDetail();
      renderWatchlistModalRows();
    } catch (err) {
      meta.textContent = `Unable to load monitors: ${err.message}`;
    } finally {
      btn.disabled = false;
      btn.textContent = '↻ Refresh';
    }
  }

  document.getElementById('refreshBtn').addEventListener('click', () => fetchMonitors(true));

  // --- Manage Tickers Modal (Owner-Only Authorization via GitHub API) ---
  const TOKEN_KEY = 'ibkr_monitor_gh_token';
  const manageModal = document.getElementById('manageModal');
  const modalStatus = document.getElementById('modalStatus');
  const tokenStatusPill = document.getElementById('tokenStatusPill');
  const ghTokenInput = document.getElementById('ghTokenInput');
  let authorizedUser = null;

  function getSavedToken() {
    try {
      return (localStorage.getItem(TOKEN_KEY) || '').trim();
    } catch {
      return '';
    }
  }

  function setControlsLocked(locked) {
    const ids = ['newTickerInput', 'newCompanyInput', 'addTickerSubmit', 'runAllStocksBtn'];
    ids.forEach((id) => {
      const el = document.getElementById(id);
      if (el) el.disabled = locked;
    });
    document.querySelectorAll('#watchlistRows .js-run-ticker, #watchlistRows .js-remove-ticker').forEach((btn) => {
      btn.disabled = locked;
    });
  }

  function updateTokenStatusUi() {
    if (authorizedUser) {
      tokenStatusPill.className = 'pill-pos';
      tokenStatusPill.textContent = `✓ Authorized (${authorizedUser})`;
      ghTokenInput.placeholder = `Verified as ${authorizedUser}`;
      setControlsLocked(false);
    } else if (getSavedToken()) {
      tokenStatusPill.className = 'pill-neu';
      tokenStatusPill.textContent = 'Verifying…';
      ghTokenInput.placeholder = '•••••••••••• (verifying saved token)';
      setControlsLocked(true);
    } else {
      tokenStatusPill.className = 'pill-neu';
      tokenStatusPill.textContent = 'Locked — Read Only';
      ghTokenInput.placeholder = 'github_pat_...';
      setControlsLocked(true);
    }
  }

  async function verifyTokenWithServer(token) {
    const res = await fetch('/api/auth/verify', {
      method: 'POST',
      headers: { 'X-GitHub-Token': token },
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `Authorization failed (HTTP ${res.status})`);
    }
    return data.user;
  }

  function setModalStatus(msg, type = 'info') {
    if (!msg) {
      modalStatus.classList.add('hidden');
      return;
    }
    modalStatus.textContent = msg;
    modalStatus.className = `status-banner ${type}`;
  }

  function renderWatchlistModalRows() {
    const container = document.getElementById('watchlistRows');
    if (!container) return;
    const list = state.watchlist || [];
    if (!list.length) {
      container.innerHTML = '<p class="muted small">No stock tickers configured yet.</p>';
      return;
    }
    const disabledAttr = authorizedUser ? '' : ' disabled';
    container.innerHTML = list
      .map(
        (w) => `
        <div class="watchlist-item">
          <div class="watchlist-item-info">
            <strong>${escapeHtml(w.ticker)} <span class="muted small" style="font-weight:400;">— ${escapeHtml(w.companyName || w.ticker)}</span></strong>
            <span class="muted small">${w.cik ? `SEC CIK ${escapeHtml(w.cik)}` : 'SEC CIK auto'}</span>
          </div>
          <div class="watchlist-item-actions">
            <button type="button" class="btn-secondary btn-sm js-run-ticker" data-ticker="${escapeHtml(w.ticker)}"${disabledAttr}>▶ Run</button>
            <button type="button" class="btn-danger-outline btn-sm js-remove-ticker" data-ticker="${escapeHtml(w.ticker)}"${disabledAttr}>Remove</button>
          </div>
        </div>`
      )
      .join('');

    container.querySelectorAll('.js-remove-ticker').forEach((btn) => {
      btn.addEventListener('click', () => handleRemoveTicker(btn.dataset.ticker));
    });
    container.querySelectorAll('.js-run-ticker').forEach((btn) => {
      btn.addEventListener('click', () => handleRunTicker(btn.dataset.ticker));
    });
  }

  async function apiMutate(endpoint, payload) {
    const token = getSavedToken();
    if (!token || !authorizedUser) {
      setModalStatus('Unauthorized: verify with an authorized owner token above first.', 'err');
      ghTokenInput.focus();
      return null;
    }
    const res = await fetch(endpoint, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-GitHub-Token': token,
      },
      body: JSON.stringify(payload),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      if (res.status === 401 || res.status === 403) {
        authorizedUser = null;
        updateTokenStatusUi();
      }
      throw new Error(data.error || `Request failed (HTTP ${res.status})`);
    }
    return data;
  }

  async function handleAddTicker(e) {
    e.preventDefault();
    if (!authorizedUser) {
      setModalStatus('Unauthorized: verify with your owner token above first.', 'err');
      return;
    }
    const tickerEl = document.getElementById('newTickerInput');
    const companyEl = document.getElementById('newCompanyInput');
    const submitBtn = document.getElementById('addTickerSubmit');
    const ticker = tickerEl.value.trim().toUpperCase();
    const companyName = companyEl.value.trim();
    if (!ticker) return;

    submitBtn.disabled = true;
    setModalStatus(`Adding ${ticker} and looking up SEC CIK...`, 'info');
    try {
      const data = await apiMutate('/api/watchlist/add', { ticker, companyName });
      if (!data) return;
      tickerEl.value = '';
      companyEl.value = '';
      const entry = data.entry;
      const runMsg = data.triggeredRun
        ? 'First briefing job triggered — click Refresh in ~20s to view it.'
        : `Saved to watchlist (manual trigger note: ${data.triggerWarning || 'runs at 06:00 HKT'}).`;
      setModalStatus(`Added ${entry.ticker} (${entry.companyName}). ${runMsg}`, 'ok');
      state.selectedMonitorId = entry.ticker.toLowerCase();
      await fetchMonitors(true);
    } catch (err) {
      setModalStatus(err.message, 'err');
    } finally {
      submitBtn.disabled = !authorizedUser;
    }
  }

  async function handleRemoveTicker(ticker) {
    if (!ticker || !authorizedUser) return;
    if (!confirm(`Remove ${ticker} from your daily stock monitors?`)) return;
    setModalStatus(`Removing ${ticker}...`, 'info');
    try {
      const data = await apiMutate('/api/watchlist/remove', { ticker });
      if (!data) return;
      setModalStatus(`Removed ${ticker} from your daily watchlist.`, 'ok');
      await fetchMonitors(true);
    } catch (err) {
      setModalStatus(err.message, 'err');
    }
  }

  async function handleRunTicker(ticker) {
    if (!authorizedUser) return;
    setModalStatus(`Triggering daily monitor for ${ticker || 'all tickers'}...`, 'info');
    try {
      const data = await apiMutate('/api/watchlist/run', { ticker: ticker || '' });
      if (!data) return;
      setModalStatus(`Triggered run for ${data.ticker}. Click Refresh in ~20s to see the latest briefing.`, 'ok');
    } catch (err) {
      setModalStatus(err.message, 'err');
    }
  }

  document.getElementById('manageTickersBtn').addEventListener('click', async () => {
    setModalStatus('');
    updateTokenStatusUi();
    renderWatchlistModalRows();
    manageModal.classList.remove('hidden');

    const saved = getSavedToken();
    if (saved && !authorizedUser) {
      try {
        authorizedUser = await verifyTokenWithServer(saved);
        updateTokenStatusUi();
        renderWatchlistModalRows();
      } catch (err) {
        authorizedUser = null;
        localStorage.removeItem(TOKEN_KEY);
        updateTokenStatusUi();
        renderWatchlistModalRows();
        setModalStatus(`Saved token was rejected and cleared: ${err.message}`, 'err');
      }
    }
  });

  document.getElementById('closeModalBtn').addEventListener('click', () => {
    manageModal.classList.add('hidden');
  });

  manageModal.addEventListener('click', (e) => {
    if (e.target === manageModal) manageModal.classList.add('hidden');
  });

  document.getElementById('addTickerForm').addEventListener('submit', handleAddTicker);
  document.getElementById('runAllStocksBtn').addEventListener('click', () => handleRunTicker(''));

  document.getElementById('saveTokenBtn').addEventListener('click', async () => {
    const val = ghTokenInput.value.trim();
    if (!val) {
      setModalStatus('Paste a valid GitHub Fine-Grained Token first.', 'err');
      return;
    }
    const btn = document.getElementById('saveTokenBtn');
    btn.disabled = true;
    setModalStatus('Verifying GitHub identity & repository write permission…', 'info');
    try {
      const login = await verifyTokenWithServer(val);
      localStorage.setItem(TOKEN_KEY, val);
      authorizedUser = login;
      ghTokenInput.value = '';
      updateTokenStatusUi();
      renderWatchlistModalRows();
      setModalStatus(`Authorized as ${login}. You can now add, remove, or run monitors.`, 'ok');
    } catch (err) {
      authorizedUser = null;
      updateTokenStatusUi();
      renderWatchlistModalRows();
      setModalStatus(err.message, 'err');
    } finally {
      btn.disabled = false;
    }
  });

  document.getElementById('clearTokenBtn').addEventListener('click', () => {
    localStorage.removeItem(TOKEN_KEY);
    authorizedUser = null;
    ghTokenInput.value = '';
    updateTokenStatusUi();
    renderWatchlistModalRows();
    setModalStatus('Locked. Token cleared from this browser.', 'info');
  });

  updateTokenStatusUi();

  // --- Client-Side IBKR CSV Portfolio Analyzer ---
  function parseCsv(text) {
    const rows = [];
    let cur = [];
    let field = '';
    let inQuotes = false;

    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      if (inQuotes) {
        if (ch === '"' && text[i + 1] === '"') {
          field += '"';
          i++;
        } else if (ch === '"') {
          inQuotes = false;
        } else {
          field += ch;
        }
      } else if (ch === '"') {
        inQuotes = true;
      } else if (ch === ',') {
        cur.push(field.trim());
        field = '';
      } else if (ch === '\n' || ch === '\r') {
        if (ch === '\r' && text[i + 1] === '\n') i++;
        cur.push(field.trim());
        if (cur.some((c) => c !== '')) rows.push(cur);
        cur = [];
        field = '';
      } else {
        field += ch;
      }
    }
    if (field !== '' || cur.length > 0) {
      cur.push(field.trim());
      if (cur.some((c) => c !== '')) rows.push(cur);
    }
    if (rows.length < 2) return [];

    const headers = rows[0].map((h) => h.replace(/^\uFEFF/, '').trim());
    return rows.slice(1).map((r) => {
      const obj = {};
      headers.forEach((h, idx) => {
        obj[h] = r[idx] !== undefined ? r[idx] : '';
      });
      return obj;
    });
  }

  function parseOccOption(symbol) {
    const m = symbol.match(/^([A-Z]+)\s+(\d{2})(\d{2})(\d{2})([CP])(\d{8})$/);
    if (!m) return null;
    return {
      underlying: m[1],
      expiry: `20${m[2]}-${m[3]}-${m[4]}`,
      right: m[5] === 'C' ? 'Call' : 'Put',
      strike: Number(m[6]) / 1000,
    };
  }

  function normalizePositions(rawRows) {
    const parsed = [];
    for (const r of rawRows) {
      const symbol = (r.Symbol || '').trim();
      if (!symbol) continue;

      const isFlex = r.PositionValue !== undefined || r.FifoPnlUnrealized !== undefined;
      const qty = Number(r.Quantity || 0);
      const value = Number(isFlex ? r.PositionValue : r.ValueUSD || 0);
      const pnl = Number(isFlex ? r.FifoPnlUnrealized : r.UnrealizedPnlUSD || 0);
      if (!Number.isFinite(value) || value === 0) continue;

      const rawClass = (r.AssetClass || '').trim();
      const isOption = rawClass === 'OPT' || rawClass.toLowerCase().includes('option') || Boolean(parseOccOption(symbol));
      const assetClass = isOption ? 'Options' : (rawClass === 'STK' ? 'Equities' : (rawClass || 'Equities'));
      const costBasis = isFlex && r.CostBasisMoney !== undefined ? Number(r.CostBasisMoney) : value - pnl;
      const mult = isOption ? 100 : 1;
      const mark = isFlex && r.MarkPrice !== undefined
        ? Number(r.MarkPrice)
        : (qty ? value / (qty * mult) : 0);
      const avgCost = isFlex && r.CostBasisPrice !== undefined
        ? Number(r.CostBasisPrice)
        : (qty ? costBasis / (qty * mult) : 0);
      const retPct = costBasis > 0 ? (pnl / costBasis) * 100 : 0;
      const occ = parseOccOption(symbol);
      const underlying = occ ? occ.underlying : symbol.split(/\s+/)[0];

      parsed.push({
        symbol,
        underlying,
        assetClass,
        isOption,
        occ,
        qty,
        mark,
        avgCost,
        value,
        costBasis,
        pnl,
        retPct,
      });
    }
    const totalVal = parsed.reduce((acc, p) => acc + p.value, 0);
    parsed.forEach((p) => {
      p.weightPct = totalVal > 0 ? (p.value / totalVal) * 100 : 0;
    });
    return parsed;
  }

  const fmtUsd = (n, signed = false) => {
    const abs = Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    if (signed) return `${n >= 0 ? '+' : '-'}$${abs}`;
    return `${n < 0 ? '-' : ''}$${abs}`;
  };

  function renderPortfolio() {
    const positions = state.positions;
    if (!positions.length) return;

    document.getElementById('portfolioResults').classList.remove('hidden');

    const totalVal = positions.reduce((a, p) => a + p.value, 0);
    const totalCost = positions.reduce((a, p) => a + p.costBasis, 0);
    const totalPnl = positions.reduce((a, p) => a + p.pnl, 0);
    const totalRet = totalCost > 0 ? (totalPnl / totalCost) * 100 : 0;

    // Group by underlying
    const undMap = new Map();
    for (const p of positions) {
      undMap.set(p.underlying, (undMap.get(p.underlying) || 0) + p.value);
    }
    const underlyings = [...undMap.entries()]
      .map(([sym, val]) => ({ sym, val, pct: (val / totalVal) * 100 }))
      .sort((a, b) => b.val - a.val);

    const hhi = underlyings.reduce((acc, u) => acc + Math.pow(u.pct / 100, 2), 0) * 10000;
    const effN = hhi > 0 ? 10000 / hhi : 0;

    const eqVal = positions.filter((p) => !p.isOption).reduce((a, p) => a + p.value, 0);
    const optVal = positions.filter((p) => p.isOption).reduce((a, p) => a + p.value, 0);
    const winners = positions.filter((p) => p.pnl >= 0).length;

    document.getElementById('portfolioKpis').innerHTML = `
      <div class="kpi-card">
        <div class="kpi-label">Total Market Value</div>
        <div class="kpi-value">${fmtUsd(totalVal)}</div>
        <div class="kpi-sub">${positions.length} positions · ${underlyings.length} underlyings</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Cost Basis</div>
        <div class="kpi-value">${fmtUsd(totalCost)}</div>
        <div class="kpi-sub">${winners} winners / ${positions.length - winners} losers</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Unrealized P&amp;L</div>
        <div class="kpi-value ${totalPnl >= 0 ? 'pos' : 'neg'}">${fmtUsd(totalPnl, true)}</div>
        <div class="kpi-sub ${totalRet >= 0 ? 'pos' : 'neg'}">${totalRet >= 0 ? '+' : ''}${totalRet.toFixed(2)}% vs cost</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Concentration (Underlying HHI)</div>
        <div class="kpi-value">${Math.round(hhi).toLocaleString()}</div>
        <div class="kpi-sub">Effective N = ${effN.toFixed(2)} · Top 1: ${underlyings[0]?.sym || '—'} (${underlyings[0]?.pct.toFixed(1) || 0}%)</div>
      </div>
    `;

    // Underlying bars
    document.getElementById('underlyingBars').innerHTML = underlyings
      .map(
        (u) => `
        <div class="bar-row">
          <div class="bar-meta">
            <strong>${escapeHtml(u.sym)}</strong>
            <span>${fmtUsd(u.val)} (${u.pct.toFixed(2)}%)</span>
          </div>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.min(100, u.pct)}%"></div></div>
        </div>`
      )
      .join('');

    // Asset mix box
    const top3Pct = underlyings.slice(0, 3).reduce((a, u) => a + u.pct, 0);
    document.getElementById('assetMixBox').innerHTML = `
      <div class="mix-item"><span>Equities</span><strong>${fmtUsd(eqVal)} (${((eqVal / totalVal) * 100).toFixed(1)}%)</strong></div>
      <div class="mix-item"><span>Options</span><strong>${fmtUsd(optVal)} (${((optVal / totalVal) * 100).toFixed(1)}%)</strong></div>
      <div class="mix-item"><span>Top 1 Underlying</span><strong>${escapeHtml(underlyings[0]?.sym || '—')} (${underlyings[0]?.pct.toFixed(1) || 0}%)</strong></div>
      <div class="mix-item"><span>Top 3 Underlyings</span><strong>${top3Pct.toFixed(1)}%</strong></div>
    `;

    // Holdings table
    const sorted = [...positions].sort((a, b) => {
      if (state.sortBy === 'pnl') return a.pnl - b.pnl;
      if (state.sortBy === 'ret') return a.retPct - b.retPct;
      if (state.sortBy === 'symbol') return a.symbol.localeCompare(b.symbol);
      return b.value - a.value;
    });

    const tbody = document.querySelector('#holdingsTable tbody');
    tbody.innerHTML = sorted
      .map(
        (p) => `
        <tr>
          <td><strong>${escapeHtml(p.symbol)}</strong></td>
          <td>${escapeHtml(p.assetClass)}</td>
          <td class="num">${p.qty.toLocaleString()}</td>
          <td class="num">$${p.mark.toFixed(2)}</td>
          <td class="num">$${p.avgCost.toFixed(2)}</td>
          <td class="num"><strong>${fmtUsd(p.value)}</strong></td>
          <td class="num">${p.weightPct.toFixed(2)}%</td>
          <td class="num ${p.pnl >= 0 ? 'pos' : 'neg'}">${fmtUsd(p.pnl, true)}</td>
          <td class="num ${p.retPct >= 0 ? 'pos' : 'neg'}">${p.retPct >= 0 ? '+' : ''}${p.retPct.toFixed(2)}%</td>
        </tr>`
      )
      .join('');

    // Options breakeven section
    const opts = positions.filter((p) => p.isOption && p.occ);
    const optSec = document.getElementById('optionsSection');
    if (opts.length) {
      optSec.classList.remove('hidden');
      const spotByUnd = new Map(positions.filter((p) => !p.isOption).map((p) => [p.underlying, p.mark]));
      document.getElementById('optionsList').innerHTML = opts
        .map((o) => {
          const spot = spotByUnd.get(o.underlying);
          const curBe = o.occ.right === 'Call' ? o.occ.strike + o.mark : o.occ.strike - o.mark;
          const entryBe = o.occ.right === 'Call' ? o.occ.strike + o.avgCost : o.occ.strike - o.avgCost;
          const notionalShares = Math.abs(o.qty) * 100;
          const spotInfo = spot
            ? `Spot $${spot.toFixed(2)} · To current breakeven: <strong>${(((curBe / spot) - 1) * 100).toFixed(1)}%</strong>`
            : '';
          return `
            <div class="option-card">
              <div><strong>${escapeHtml(o.symbol)}</strong> — ${o.qty}x ${o.occ.underlying} ${o.occ.expiry} $${o.occ.strike} ${o.occ.right}</div>
              <div class="muted small" style="margin-top:0.35rem;">
                Notional: <strong>${notionalShares.toLocaleString()} shares</strong> ·
                Current Breakeven: <strong>$${curBe.toFixed(2)}</strong> ·
                Entry Breakeven: <strong>$${entryBe.toFixed(2)}</strong>
                ${spotInfo ? ` · ${spotInfo}` : ''}
              </div>
            </div>`;
        })
        .join('');
    } else {
      optSec.classList.add('hidden');
    }
  }

  function handleCsvText(text) {
    const raw = parseCsv(text);
    const normalized = normalizePositions(raw);
    if (!normalized.length) {
      alert('Could not find valid IBKR position rows in that CSV file.');
      return;
    }
    state.positions = normalized;
    renderPortfolio();
  }

  document.getElementById('csvFileInput').addEventListener('change', (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => handleCsvText(String(reader.result || ''));
    reader.readAsText(file);
  });

  const dropZone = document.getElementById('dropZone');
  dropZone.addEventListener('dragover', (e) => {
    e.preventDefault();
    dropZone.classList.add('dragover');
  });
  dropZone.addEventListener('dragleave', () => dropZone.classList.remove('dragover'));
  dropZone.addEventListener('drop', (e) => {
    e.preventDefault();
    dropZone.classList.remove('dragover');
    const file = e.dataTransfer?.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => handleCsvText(String(reader.result || ''));
    reader.readAsText(file);
  });

  document.getElementById('sortSelect').addEventListener('change', (e) => {
    state.sortBy = e.target.value;
    renderPortfolio();
  });

  document.getElementById('loadDemoBtn').addEventListener('click', () => {
    const sampleCsv = [
      'Symbol,AssetClass,Quantity,MarkPrice,PositionValue,CostBasisPrice,CostBasisMoney,FifoPnlUnrealized',
      'NVDA,STK,400,140.00,56000,115.00,46000,10000',
      'MSFT,STK,120,440.00,52800,390.00,46800,6000',
      'VOO,STK,60,545.00,32700,490.00,29400,3300',
      'NVDA  271217C00180000,OPT,5,24.50,12250,31.00,15500,-3250',
      'SGOV,STK,150,100.40,15060,100.20,15030,30',
    ].join('\n');
    handleCsvText(sampleCsv);
  });

  // --- Copy for Gemini Skills buttons ---
  document.querySelectorAll('.brief-copy-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const hub = btn.dataset.hub;
      if (!hub) return;
      const origText = btn.textContent;
      btn.disabled = true;
      btn.textContent = '⏳ Fetching…';
      try {
        const res = await fetch(`/brief/${encodeURIComponent(hub)}.md`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const text = await res.text();
        await navigator.clipboard.writeText(text);
        btn.textContent = '✓ Copied!';
        btn.classList.add('copied');
      } catch (err) {
        btn.textContent = '⚠ Copy failed';
        console.error('[warn] Failed to copy briefing:', err);
      } finally {
        btn.disabled = false;
        setTimeout(() => {
          btn.textContent = origText;
          btn.classList.remove('copied');
        }, 1800);
      }
    });
  });

  // Initial load
  fetchMonitors(false);
})();
