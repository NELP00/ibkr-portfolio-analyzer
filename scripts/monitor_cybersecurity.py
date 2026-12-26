#!/usr/bin/env python3
"""Daily Institutional Cybersecurity Theme Monitor (v2).

Uses Python 3.12 standard library only (zero external pip dependencies).
Free official / public data sources:
  1. Finviz Custom Screener (v=152, 1 ETF call + 1 stock call) ->
       - Theme Relative Strength (CIBR, HACK, BUG vs. IGV Software & QQQ) + exact 20/50/200-DMA dollar triggers
       - 14-stock cyber universe: Sales growth, FCF margin (P/S / P/FCF), Rule of 40, EV/Sales / growth,
         consensus target gap, analyst recom, forward-EPS revision proxy (price / Fwd P/E tracked daily),
         breadth, dispersion, short float, RSI, earnings calendar (past vs. upcoming)
  2. CISA Known Exploited Vulnerabilities (KEV) JSON Catalog (cisa.gov) ->
       - Raw vs. batch-adjusted (vendor-day cluster) 30D velocity vs. trailing 12 completed months,
         fresh vs. backlog CVEs, edge-device share, ransomware-linked KEVs, covered-vendor attack-surface risk
  3. ransomware.live public API -> leak-site victim postings 30D velocity vs. 12M baseline, US share, groups, sectors
  4. SEC EDGAR EFTS API (efts.sec.gov) ->
       - Form 8-K Item 1.05 material cyber incidents (30D / 90D) + Item 8.01 voluntary cyber-incident candidates
  5. Local cross-links: data/fedwatch-history.csv (10Y real yield level & 4W change) and
     data/positioning-history.csv (systematic positioning regime / macro veto)
  6. Google News RSS -> Ticker-tagged cybersecurity earnings, M&A, breach & rating-change headlines
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import email.utils
import json
import math
import re
import statistics
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
SEC_USER_AGENT = "DailyMarketMonitors/1.0 (nelson@daily-market-monitors.local)"
API_USER_AGENT = "DailyMarketMonitors/1.0 (+https://github.com/NELP00/daily-market-monitors)"

CISA_KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
SEC_EFTS_URL = "https://efts.sec.gov/LATEST/search-index"
RANSOMWARE_MONTH_URL = "https://api.ransomware.live/v2/victims/{year}/{month:02d}"

# Finviz custom view (v=152) column indices (exact 23 fields; Finviz truncates >~35 columns).
# 144=enterpriseValue, 146=evSales.
FINVIZ_CUSTOM_COLUMNS = "1,6,8,10,13,23,30,39,40,42,43,47,51,52,53,54,59,62,65,68,69,144,146"
FINVIZ_LEGACY_STOCK_VIEWS = ("121", "161", "131", "141", "171")
FINVIZ_LEGACY_ETF_VIEWS = ("141", "171")

THEME_ETFS: list[tuple[str, str, str]] = [
    ("CIBR", "First Trust Cyber", "Core Cyber Benchmark"),
    ("HACK", "Amplify Cyber", "Broad Cyber Basket"),
    ("BUG", "Global X Cyber", "Pure-Play Growth Cyber"),
    ("IGV", "iShares Software", "Broad SaaS Benchmark"),
    ("QQQ", "Nasdaq-100", "Tech Beta Benchmark"),
]

# Active 14-stock institutional cybersecurity universe (CYBR omitted post-acquisition; SAIL & NTSK live-verified)
CYBER_UNIVERSE: list[tuple[str, str, str]] = [
    ("CRWD", "CrowdStrike", "Platform"),
    ("PANW", "Palo Alto Networks", "Platform"),
    ("FTNT", "Fortinet", "Platform"),
    ("CHKP", "Check Point", "Platform"),
    ("ZS", "Zscaler", "Zero-Trust / Edge"),
    ("NET", "Cloudflare", "Zero-Trust / Edge"),
    ("NTSK", "Netskope", "Zero-Trust / Edge"),
    ("OKTA", "Okta", "Identity & Data"),
    ("SAIL", "SailPoint", "Identity & Data"),
    ("RBRK", "Rubrik", "Identity & Data"),
    ("VRNS", "Varonis", "Identity & Data"),
    ("S", "SentinelOne", "Mid-Cap / Exposure"),
    ("QLYS", "Qualys", "Mid-Cap / Exposure"),
    ("TENB", "Tenable", "Mid-Cap / Exposure"),
]

# KEV vendorProject regex -> (ticker tag, is covered by the 14-stock universe)
TRACKED_VENDORS: list[tuple[str, str, bool]] = [
    (r"palo alto", "PANW", True),
    (r"fortinet", "FTNT", True),
    (r"check point", "CHKP", True),
    (r"crowdstrike", "CRWD", True),
    (r"zscaler", "ZS", True),
    (r"cloudflare", "NET", True),
    (r"netskope", "NTSK", True),
    (r"okta", "OKTA", True),
    (r"sailpoint", "SAIL", True),
    (r"rubrik", "RBRK", True),
    (r"varonis", "VRNS", True),
    (r"sentinelone", "S", True),
    (r"qualys", "QLYS", True),
    (r"tenable", "TENB", True),
    (r"cisco", "CSCO", False),
    (r"microsoft", "MSFT", False),
    (r"^f5\b", "FFIV", False),
    (r"juniper", "HPE (Juniper)", False),
    (r"ivanti", "Ivanti (Private)", False),
    (r"citrix", "Citrix (Private)", False),
    (r"sonicwall", "SonicWall (Private)", False),
    (r"vmware|broadcom", "AVGO (VMware)", False),
]

# Internet-facing perimeter vendors: exploitation waves here drive firewall-refresh / SASE-displacement narratives
EDGE_VENDOR_RE = re.compile(
    r"fortinet|palo alto|cisco|ivanti|citrix|sonicwall|^f5\b|juniper|check point|zyxel|watchguard|sophos|"
    r"barracuda|array networks|versa|netscaler|pulse secure|forcepoint|sangfor",
    re.I,
)

HISTORY_COLUMNS = [
    "date",
    "cibr_price",
    "cibr_1m_pct",
    "hack_1m_pct",
    "bug_1m_pct",
    "igv_1m_pct",
    "cibr_vs_igv_1m",
    "cibr_vs_igv_ytd",
    "med_ps",
    "med_fwd_pe",
    "med_gross_margin",
    "med_rsi",
    "kev_7d",
    "kev_30d",
    "kev_12m_avg",
    "sec_105_30d",
    "real_10y",
    "regime",
    # v2 columns (appended for backward compatibility)
    "kev_velocity_raw",
    "kev_velocity_adj",
    "kev_fresh_30d",
    "kev_edge_30d",
    "ransom_victims_30d",
    "ransom_velocity",
    "sec_801_30d",
    "med_sales_growth",
    "med_rule40",
    "med_evs_to_growth",
    "med_tgt_upside",
    "breadth_50d",
    "cibr_vs_sma50",
    "pm_score",
    "pm_call",
]

COMPS_HISTORY_COLUMNS = ["date", "ticker", "price", "fwd_pe", "fwd_eps", "ps", "ev_sales", "sales_qoq", "target", "recom"]
RANSOM_CACHE_COLUMNS = ["month", "victims", "us_victims", "fetched_at"]

NEWS_NOISE_RE = re.compile(
    r"\b(top \d+|career|careers|jobs?|salary|webinar|how to|guide|podcast|course|certification|"
    r"best .{0,30}tools|list of|explained|what is)\b",
    re.I,
)
NEWS_TICKER_MAP: dict[str, str] = {
    "crowdstrike": "CRWD", "palo alto": "PANW", "fortinet": "FTNT", "check point": "CHKP", "zscaler": "ZS",
    "cloudflare": "NET", "netskope": "NTSK", "okta": "OKTA", "sailpoint": "SAIL", "rubrik": "RBRK",
    "varonis": "VRNS", "sentinelone": "S", "qualys": "QLYS", "tenable": "TENB", "microsoft": "MSFT",
    "cisco": "CSCO", "wiz": "GOOGL (Wiz)",
}

MONTH_ABBR = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


# --------------------------------------------------------------------------------------
# Generic helpers
# --------------------------------------------------------------------------------------
def http_get(url: str, *, headers: dict[str, str] | None = None, timeout: int = 18) -> bytes:
    hdrs = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, application/xml, text/xml, text/html, */*",
    }
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _parse_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    s = str(val).strip().replace(",", "").replace("$", "").replace("%", "")
    if not s or s == "-":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _median(vals: list[float]) -> float | None:
    return round(statistics.median(vals), 2) if vals else None


def _f(v: float | None, spec: str = ".1f", suffix: str = "", dash: str = "—") -> str:
    return dash if v is None else f"{v:{spec}}{suffix}"


def _months_back(ref_date: dt.date, n: int) -> list[str]:
    """Return n YYYY-MM keys ending at ref_date's month (oldest first)."""
    out: list[str] = []
    y, m = ref_date.year, ref_date.month
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            m, y = 12, y - 1
    out.reverse()
    return out


def _upsert_rows(path: Path, columns: list[str], rows_new: list[dict[str, Any]], key_cols: tuple[str, ...]) -> list[dict[str, str]]:
    """Generic idempotent CSV upsert keyed by key_cols; returns all rows sorted by key."""
    rows_by_key: dict[tuple[str, ...], dict[str, str]] = {}
    if path.exists():
        with path.open("r", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                k = tuple((r.get(c) or "").strip() for c in key_cols)
                if all(k):
                    rows_by_key[k] = {col: str(r.get(col) or "") for col in columns}
    for r in rows_new:
        k = tuple(str(r.get(c) or "").strip() for c in key_cols)
        rows_by_key[k] = {col: str(r.get(col, "") if r.get(col) is not None else "") for col in columns}
    ordered = [rows_by_key[k] for k in sorted(rows_by_key.keys())]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        writer.writerows(ordered)
    return ordered


# --------------------------------------------------------------------------------------
# 1. Finviz market data
# --------------------------------------------------------------------------------------
def _parse_finviz_html(html: str, tickers: list[str]) -> dict[str, dict[str, str]]:
    wanted = set(tickers)
    out: dict[str, dict[str, str]] = {}
    for chunk in html.split('role="row"')[1:]:
        cells = re.findall(r'data-column-id="([^"]+)"[^>]*>(.*?)</div>', chunk, re.S)
        if not cells:
            continue
        raw_map = dict(cells)
        spans = re.findall(r"<span>([A-Z0-9.\-]+)</span>", raw_map.get("ticker", ""))
        tk = next((s for s in reversed(spans) if s in wanted), None)
        if not tk:
            plain = re.sub(r"<[^>]+>", "", raw_map.get("ticker", "")).strip()
            for cand in tickers:
                if plain == cand or (len(plain) == len(cand) + 1 and plain.endswith(cand)):
                    tk = cand
                    break
        if not tk:
            continue
        cleaned = {cid: re.sub(r"<[^>]+>", "", val).strip() for cid, val in cells}
        cleaned["ticker"] = tk
        out[tk] = cleaned
    return out


def _parse_finviz_view(view: str, tickers: list[str], columns: str = "") -> dict[str, dict[str, str]]:
    """Fetch a single Finviz screener view for a homogeneous list (all stocks or all ETFs)."""
    url = f"https://finviz.com/screener.ashx?v={view}&t={','.join(tickers)}"
    if columns:
        url += f"&c={columns}"
    html = http_get(url, timeout=18).decode("utf-8", errors="replace")
    return _parse_finviz_html(html, tickers)


def _fetch_finviz_group(tickers: list[str], legacy_views: tuple[str, ...], label: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    try:
        out = {tk: {k: v for k, v in rec.items() if v and v != "-"} for tk, rec in _parse_finviz_view("152", tickers, FINVIZ_CUSTOM_COLUMNS).items()}
    except Exception as exc:
        print(f"[warn] Finviz custom {label} view failed: {exc}", file=sys.stderr)
    time.sleep(0.4)
    if len(out) >= max(1, len(tickers) // 2):
        return out
    print(f"[warn] Finviz custom {label} view parsed {len(out)}/{len(tickers)}; falling back to legacy views", file=sys.stderr)
    for view in legacy_views:
        try:
            for tk, rec in _parse_finviz_view(view, tickers).items():
                out.setdefault(tk, {}).update({k: v for k, v in rec.items() if v and v != "-"})
        except Exception as exc:
            print(f"[warn] Finviz {label} v={view} failed: {exc}", file=sys.stderr)
        time.sleep(0.4)
    return out


def fetch_cyber_market_data() -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    """Fetch ETF benchmarks and the cyber universe (1 custom call each; legacy multi-view fallback)."""
    etfs = _fetch_finviz_group([t for t, _, _ in THEME_ETFS], FINVIZ_LEGACY_ETF_VIEWS, "ETF")
    stocks = _fetch_finviz_group([t for t, _, _ in CYBER_UNIVERSE], FINVIZ_LEGACY_STOCK_VIEWS, "stocks")
    return etfs, stocks


def parse_earnings_date(raw: str | None, ref_date: dt.date) -> tuple[dt.date | None, str]:
    """Parse Finviz 'Nov 23/b' into a dated label flagged as past (with next-print estimate) or upcoming."""
    if not raw:
        return None, "—"
    m = re.match(r"([A-Z][a-z]{2})\s+(\d{1,2})", raw.strip())
    if not m or m.group(1) not in MONTH_ABBR:
        return None, raw
    try:
        d = dt.date(ref_date.year, MONTH_ABBR[m.group(1)], int(m.group(2)))
    except ValueError:
        return None, raw
    if (d - ref_date).days > 180:
        d = d.replace(year=d.year - 1)
    elif (ref_date - d).days > 180:
        d = d.replace(year=d.year + 1)
    if d < ref_date:
        nxt = d + dt.timedelta(days=91)
        return d, f"{raw} (past · next ≈ {nxt.strftime('%b %d')})"
    days = (d - ref_date).days
    flag = "⏰ " if days <= 14 else ""
    return d, f"{flag}**{raw}** (in {days}d)"


def derive_stock_metrics(rec: dict[str, str], ref_date: dt.date) -> dict[str, Any]:
    """Derive growth-adjusted valuation, FCF margin, Rule of 40, target gap and data-quality flags."""
    price = _parse_float(rec.get("price"))
    ps = _parse_float(rec.get("PS"))
    pfcf = _parse_float(rec.get("PFCF"))
    evs = _parse_float(rec.get("evSales"))
    growth = _parse_float(rec.get("salesQoQ"))
    fpe = _parse_float(rec.get("forwardPE"))
    tgt = _parse_float(rec.get("targetPrice"))
    om = _parse_float(rec.get("operMargin"))
    p1m = _parse_float(rec.get("perf4w"))
    pytd = _parse_float(rec.get("perfYtd"))

    fcf_margin = round(ps / pfcf * 100.0, 1) if (ps and pfcf and ps > 0 and pfcf > 0) else None
    profit_leg = fcf_margin if fcf_margin is not None else om
    rule40 = round(growth + profit_leg, 1) if (growth is not None and profit_leg is not None) else None
    mult = evs if evs is not None else ps
    evs_to_growth = round(mult / growth, 2) if (mult and growth and growth > 0) else None
    tgt_upside = round((tgt / price - 1.0) * 100.0, 1) if (tgt and price) else None
    fwd_eps = round(price / fpe, 4) if (price and fpe and fpe > 0) else None
    ytd_suspect = bool(pytd is not None and abs(pytd) < 0.005 and p1m is not None and abs(p1m) >= 2.0)
    e_date, e_label = parse_earnings_date(rec.get("earningsDate"), ref_date)
    return {
        "price": price,
        "growth": growth,
        "fcf_margin": fcf_margin,
        "rule40": rule40,
        "rule40_basis": "FCF" if fcf_margin is not None else ("OM" if om is not None else ""),
        "mult": mult,
        "evs_to_growth": evs_to_growth,
        "tgt_upside": tgt_upside,
        "fwd_eps": fwd_eps,
        "ytd_suspect": ytd_suspect,
        "earnings_date": e_date,
        "earnings_label": e_label,
    }


def compute_universe_stats(stocks: dict[str, dict[str, str]], ref_date: dt.date) -> dict[str, Any]:
    """Universe medians, breadth, dispersion and data-quality flags."""
    derived: dict[str, dict[str, Any]] = {}
    for tk, _n, _s in CYBER_UNIVERSE:
        if tk in stocks:
            derived[tk] = derive_stock_metrics(stocks[tk], ref_date)

    def col(field: str) -> list[float]:
        return [v for tk, _, _ in CYBER_UNIVERSE if (v := _parse_float((stocks.get(tk) or {}).get(field))) is not None]

    def dcol(field: str) -> list[float]:
        return [d[field] for d in derived.values() if d.get(field) is not None]

    p1m_vals = col("perf4w")
    sma50 = col("sma50")
    sma200 = col("sma200")
    rsi = col("rsi")
    n = len(derived)
    tgt_vals = dcol("tgt_upside")
    upcoming = sorted(
        ((tk, d["earnings_date"]) for tk, d in derived.items() if d.get("earnings_date") and d["earnings_date"] >= ref_date),
        key=lambda x: x[1],
    )
    return {
        "derived": derived,
        "n": n,
        "n_total": len(CYBER_UNIVERSE),
        "med_ps": round(statistics.median(col("PS")), 1) if col("PS") else None,
        "med_fpe": round(statistics.median(col("forwardPE")), 1) if col("forwardPE") else None,
        "med_gm": round(statistics.median(col("grossMargin")), 1) if col("grossMargin") else None,
        "med_rsi": round(statistics.median(rsi), 1) if rsi else None,
        "med_sf": round(statistics.median(col("shortInterestShare")), 1) if col("shortInterestShare") else None,
        "med_growth": _median(dcol("growth")),
        "med_fcf_margin": _median(dcol("fcf_margin")),
        "med_rule40": _median(dcol("rule40")),
        "med_evs_to_growth": _median(dcol("evs_to_growth")),
        "med_tgt_upside": _median(tgt_vals),
        "n_above_target": sum(1 for v in tgt_vals if v < 0),
        "n_with_target": len(tgt_vals),
        "breadth_50": round(100.0 * sum(1 for v in sma50 if v > 0) / len(sma50), 0) if sma50 else None,
        "breadth_200": round(100.0 * sum(1 for v in sma200 if v > 0) / len(sma200), 0) if sma200 else None,
        "pct_rsi_70": round(100.0 * sum(1 for v in rsi if v >= 70) / len(rsi), 0) if rsi else None,
        "dispersion_1m": round(statistics.pstdev(p1m_vals), 1) if len(p1m_vals) >= 3 else None,
        "ytd_suspect": [tk for tk, d in derived.items() if d["ytd_suspect"]],
        "missing": [tk for tk, _, _ in CYBER_UNIVERSE if tk not in stocks],
        "upcoming_earnings": upcoming[:3],
    }


def etf_trigger_levels(rec: dict[str, str]) -> dict[str, float | None]:
    """Back out 20/50/200-DMA dollar levels from Finviz % distances and a Parkinson-approx weekly 1σ move."""
    price = _parse_float(rec.get("price"))
    out: dict[str, float | None] = {"price": price}
    for k in ("sma20", "sma50", "sma200"):
        pct = _parse_float(rec.get(k))
        out[k] = round(price / (1.0 + pct / 100.0), 2) if (price and pct is not None and pct > -100) else None
        out[f"{k}_pct"] = pct
    rng = _parse_float(rec.get("volatility4w"))
    if price and rng:
        daily_sigma = rng / 1.665  # Parkinson: sigma ~ (high-low range) / (2*sqrt(ln 2))
        wk = daily_sigma * math.sqrt(5)
        out["wk_sigma_pct"] = round(wk, 1)
        out["wk_sigma_usd"] = round(price * wk / 100.0, 2)
    else:
        out["wk_sigma_pct"] = out["wk_sigma_usd"] = None
    return out


# --------------------------------------------------------------------------------------
# 2. CISA KEV
# --------------------------------------------------------------------------------------
def _tracked_vendor(vendor: str) -> tuple[str, bool] | None:
    vl = vendor.lower().strip()
    for pattern, tag, covered in TRACKED_VENDORS:
        if re.search(pattern, vl):
            return tag, covered
    return None


def analyze_cisa_kev(vulns: list[dict[str, Any]], ref_date: dt.date) -> dict[str, Any]:
    """KEV velocity (raw & batch-adjusted), fresh vs. backlog, edge share, ransomware & vendor attack surface.

    Windows: 7D = last 7 days, 30D = last 30 days (inclusive of today). Baseline = trailing 12 *completed*
    calendar months (current partial month excluded), scaled to a 30-day window.
    """
    months = _months_back(ref_date, 13)  # 12 completed + current
    baseline_months = months[:-1]
    monthly_counts = {mk: 0 for mk in months}
    monthly_clusters: dict[str, set[tuple[str, str]]] = {mk: set() for mk in months}

    v7: list[dict[str, Any]] = []
    v30: list[dict[str, Any]] = []
    surface: dict[str, dict[str, Any]] = {}

    for v in vulns:
        d_raw = str(v.get("dateAdded") or "")[:10]
        try:
            d_obj = dt.date.fromisoformat(d_raw)
        except ValueError:
            continue
        delta = (ref_date - d_obj).days
        vendor = str(v.get("vendorProject") or "Unknown").strip()
        if 0 <= delta < 7:
            v7.append(v)
        if 0 <= delta < 30:
            v30.append(v)
        mk = d_raw[:7]
        if mk in monthly_counts:
            monthly_counts[mk] += 1
            monthly_clusters[mk].add((d_raw, vendor.lower()))
        tv = _tracked_vendor(vendor)
        if tv and 0 <= delta < 365:
            tag, covered = tv
            s = surface.setdefault(tag, {"ticker": tag, "covered": covered, "c30": 0, "c90": 0, "c365": 0, "last_date": "", "last_cve": "", "last_product": ""})
            s["c365"] += 1
            if delta < 90:
                s["c90"] += 1
            if delta < 30:
                s["c30"] += 1
            if d_raw > s["last_date"]:
                s["last_date"], s["last_cve"], s["last_product"] = d_raw, str(v.get("cveID") or ""), str(v.get("product") or "")

    base_counts = [monthly_counts[mk] for mk in baseline_months]
    avg_monthly = round(sum(base_counts) / len(base_counts), 1) if base_counts else 0.0
    window_scale = 30.0 / 30.44
    velocity_ratio = round(len(v30) / (avg_monthly * window_scale), 2) if avg_monthly > 0 else 1.0

    clusters_30 = {(str(v.get("dateAdded") or "")[:10], str(v.get("vendorProject") or "").strip().lower()) for v in v30}
    base_clusters = [len(monthly_clusters[mk]) for mk in baseline_months]
    avg_clusters = round(sum(base_clusters) / len(base_clusters), 1) if base_clusters else 0.0
    cluster_velocity = round(len(clusters_30) / (avg_clusters * window_scale), 2) if avg_clusters > 0 else 1.0

    def cve_year(v: dict[str, Any]) -> int | None:
        m = re.match(r"CVE-(\d{4})-", str(v.get("cveID") or ""))
        return int(m.group(1)) if m else None

    fresh_30d = sum(1 for v in v30 if (y := cve_year(v)) is not None and y >= ref_date.year - 1)
    edge_30d = sum(1 for v in v30 if EDGE_VENDOR_RE.search(str(v.get("vendorProject") or "")))
    ransom_30d = sum(1 for v in v30 if str(v.get("knownRansomwareCampaignUse") or "").lower() == "known")

    vendor_counts: dict[str, int] = {}
    cyber_vendor_hits: list[dict[str, str]] = []
    for v in v30:
        vp = str(v.get("vendorProject") or "Unknown").strip()
        vendor_counts[vp] = vendor_counts.get(vp, 0) + 1
        tv = _tracked_vendor(vp)
        if tv:
            cyber_vendor_hits.append(
                {
                    "date": str(v.get("dateAdded") or "")[:10],
                    "cve": str(v.get("cveID") or ""),
                    "vendor": vp,
                    "product": str(v.get("product") or ""),
                    "ticker": tv[0],
                    "covered": "yes" if tv[1] else "no",
                    "ransomware": str(v.get("knownRansomwareCampaignUse") or "Unknown"),
                }
            )
    cyber_vendor_hits.sort(key=lambda h: h["date"], reverse=True)

    return {
        "total": len(vulns),
        "count_7d": len(v7),
        "count_30d": len(v30),
        "avg_monthly_12m": avg_monthly,
        "velocity_ratio": velocity_ratio,
        "clusters_30d": len(clusters_30),
        "avg_clusters_12m": avg_clusters,
        "cluster_velocity": cluster_velocity,
        "fresh_30d": fresh_30d,
        "backlog_30d": len(v30) - fresh_30d,
        "edge_30d": edge_30d,
        "ransom_30d": ransom_30d,
        "monthly_series": [(mk, monthly_counts[mk]) for mk in months[1:]],
        "top_vendors": sorted(vendor_counts.items(), key=lambda x: (-x[1], x[0]))[:6],
        "cyber_vendor_hits": cyber_vendor_hits,
        "vendor_surface": sorted(surface.values(), key=lambda s: (-s["c90"], -s["c365"], s["ticker"])),
        "recent_kevs": sorted(v30, key=lambda x: str(x.get("dateAdded") or ""), reverse=True)[:5],
    }


def fetch_cisa_kev(ref_date: dt.date) -> dict[str, Any] | None:
    """Fetch official CISA KEV JSON catalog and compute threat velocity telemetry."""
    try:
        raw = json.loads(http_get(CISA_KEV_URL, timeout=25).decode("utf-8"))
        res = analyze_cisa_kev(raw.get("vulnerabilities") or [], ref_date)
        res["released"] = str(raw.get("dateReleased") or "")[:10]
        return res
    except Exception as exc:
        print(f"[warn] CISA KEV catalog unavailable: {exc}", file=sys.stderr)
        return None


# --------------------------------------------------------------------------------------
# 3. Ransomware leak-site telemetry (ransomware.live)
# --------------------------------------------------------------------------------------
def _dedupe_victims(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, Any]] = []
    for r in records:
        k = (str(r.get("victim") or "").strip().lower(), str(r.get("group") or "").strip().lower())
        if not k[0] or k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def analyze_ransomware(records: list[dict[str, Any]], monthly_counts: dict[str, int], ref_date: dt.date) -> dict[str, Any]:
    """30D/7D leak-site victim postings (by `discovered`) vs. trailing 12 completed attack-months baseline."""
    recs = _dedupe_victims(records)
    v30: list[dict[str, Any]] = []
    v7 = 0
    for r in recs:
        try:
            d = dt.date.fromisoformat(str(r.get("discovered") or r.get("attackdate") or "")[:10])
        except ValueError:
            continue
        delta = (ref_date - d).days
        if 0 <= delta < 30:
            v30.append(r)
            if delta < 7:
                v7 += 1
    months = _months_back(ref_date, 13)
    base = [monthly_counts[mk] for mk in months[:-1] if monthly_counts.get(mk)]
    avg = round(sum(base) / len(base), 1) if base else 0.0
    velocity = round(len(v30) / (avg * 30.0 / 30.44), 2) if avg > 0 else None
    us = sum(1 for r in v30 if str(r.get("country") or "").upper() == "US")

    def top(field: str, k: int = 4) -> list[tuple[str, int]]:
        c: dict[str, int] = {}
        for r in v30:
            val = str(r.get(field) or "").strip()
            if val and val.lower() not in ("not found", "unknown", "n/a"):
                c[val] = c.get(val, 0) + 1
        return sorted(c.items(), key=lambda x: (-x[1], x[0]))[:k]

    return {
        "count_30d": len(v30),
        "count_7d": v7,
        "avg_monthly_12m": avg,
        "baseline_months": len(base),
        "velocity": velocity,
        "us_share": round(100.0 * us / len(v30), 0) if v30 else None,
        "top_groups": top("group"),
        "top_sectors": top("activity"),
        "monthly_series": [(mk, monthly_counts.get(mk, 0)) for mk in months[1:]],
    }


def _read_ransom_cache(path: Path) -> dict[str, dict[str, str]]:
    if not path or not path.exists():
        return {}
    with path.open("r", encoding="utf-8", newline="") as f:
        return {r["month"]: r for r in csv.DictReader(f) if r.get("month")}


def fetch_ransomware(ref_date: dt.date, cache_path: Path | None) -> dict[str, Any] | None:
    """Fetch monthly leak-site victims; completed months >3 back are cached in CSV to stay polite to the API."""
    months = _months_back(ref_date, 13)
    refresh = set(months[-3:])
    cache = _read_ransom_cache(cache_path) if cache_path else {}
    recent: list[dict[str, Any]] = []
    for mk in months:
        if mk in cache and mk not in refresh:
            continue
        y, m = int(mk[:4]), int(mk[5:7])
        try:
            data = json.loads(http_get(RANSOMWARE_MONTH_URL.format(year=y, month=m), headers={"User-Agent": API_USER_AGENT}, timeout=40).decode("utf-8"))
            if not isinstance(data, list):
                raise ValueError("unexpected payload")
            uniq = _dedupe_victims(data)
            cache[mk] = {
                "month": mk,
                "victims": str(len(uniq)),
                "us_victims": str(sum(1 for r in uniq if str(r.get("country") or "").upper() == "US")),
                "fetched_at": ref_date.isoformat(),
            }
            if mk in refresh:
                recent.extend(data)
        except Exception as exc:
            print(f"[warn] ransomware.live {mk} unavailable: {exc}", file=sys.stderr)
        time.sleep(1.0)
    if not recent:
        return None
    if cache_path:
        keep = sorted(cache.keys())[-36:]
        _upsert_rows(cache_path, RANSOM_CACHE_COLUMNS, [cache[k] for k in keep], ("month",))
    counts = {mk: int(r.get("victims") or 0) for mk, r in cache.items()}
    return analyze_ransomware(recent, counts, ref_date)


# --------------------------------------------------------------------------------------
# 4. SEC EDGAR cyber disclosures
# --------------------------------------------------------------------------------------
def _efts_hits(query: str, forms: str, start: dt.date, end: dt.date) -> list[dict[str, Any]]:
    q = urllib.parse.urlencode({"q": query, "forms": forms, "dateRange": "custom", "startdt": start.isoformat(), "enddt": end.isoformat()})
    raw = json.loads(
        http_get(f"{SEC_EFTS_URL}?{q}", headers={"User-Agent": SEC_USER_AGENT, "Accept": "application/json"}, timeout=18).decode("utf-8")
    )
    return (raw.get("hits") or {}).get("hits") or []


def parse_sec_hits(hits: list[dict[str, Any]], item: str) -> list[dict[str, str]]:
    """Normalize EFTS hits to filings with the requested Item; 8.01 matches must be in the primary 8-K document."""
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for hit in hits:
        src = hit.get("_source") or {}
        items = [str(x).strip() for x in (src.get("items") or [])]
        if item not in items:
            continue
        filename = str(hit.get("_id") or "").split(":", 1)[-1].lower()
        if item == "8.01":
            if "1.05" in items or re.search(r"(?:^|[^a-z])d?ex[-_]?\d|ex99|exhibit", filename):
                continue
        names = src.get("display_names") or []
        company = str(names[0]).strip() if names else "Unknown Issuer"
        adsh = str(src.get("adsh") or "")
        key = adsh or f"{src.get('file_date')}:{company[:35]}"
        if key in seen:
            continue
        seen.add(key)
        tk_m = re.search(r"\(([A-Z.\-]{1,6})(?:,|\))", company)
        ciks = src.get("ciks") or []
        cik_num = str(int(ciks[0])) if ciks and str(ciks[0]).isdigit() else ""
        link = (
            f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{adsh.replace('-', '')}/{adsh}-index.htm"
            if (cik_num and adsh)
            else "https://www.sec.gov/edgar/searchedgar/companysearch"
        )
        out.append(
            {
                "date": str(src.get("file_date") or "")[:10],
                "company": re.sub(r"\s+\(CIK.*$", "", company).strip(),
                "ticker": tk_m.group(1) if tk_m else "",
                "form": str(src.get("form") or "8-K"),
                "item": item,
                "url": link,
            }
        )
    out.sort(key=lambda x: x["date"], reverse=True)
    return out


def fetch_sec_cyber_filings(ref_date: dt.date, lookback_days: int = 90) -> dict[str, list[dict[str, str]]]:
    """Item 1.05 material incidents (incl. 8-K/A updates) + Item 8.01 voluntary cyber-incident candidates."""
    start = ref_date - dt.timedelta(days=lookback_days)
    res: dict[str, list[dict[str, str]]] = {"item105": [], "item801": []}
    try:
        res["item105"] = parse_sec_hits(_efts_hits('"Item 1.05"', "8-K", start, ref_date), "1.05")
    except Exception as exc:
        print(f"[warn] SEC EDGAR Item 1.05 query unavailable: {exc}", file=sys.stderr)
    time.sleep(0.3)
    try:
        res["item801"] = parse_sec_hits(_efts_hits('"cybersecurity incident" "unauthorized"', "8-K", start, ref_date), "8.01")
    except Exception as exc:
        print(f"[warn] SEC EDGAR Item 8.01 cyber query unavailable: {exc}", file=sys.stderr)
    return res


def _normalize_sec(sec: Any) -> dict[str, list[dict[str, str]]]:
    if isinstance(sec, dict):
        return {"item105": list(sec.get("item105") or []), "item801": list(sec.get("item801") or [])}
    return {"item105": list(sec or []), "item801": []}


def _within(rows: list[dict[str, str]], ref_date: dt.date, days: int) -> list[dict[str, str]]:
    cutoff = (ref_date - dt.timedelta(days=days)).isoformat()
    return [r for r in rows if r.get("date", "") >= cutoff]


# --------------------------------------------------------------------------------------
# 5. Local cross-links
# --------------------------------------------------------------------------------------
def read_latest_macro_rates(fedwatch_csv: Path) -> dict[str, float | None]:
    """Latest 10Y Nominal / Real Yield and ~4W change in real yield from data/fedwatch-history.csv."""
    empty = {"us10y": None, "real_10y": None, "real_10y_chg_4w": None}
    if not fedwatch_csv.exists():
        return empty
    try:
        with fedwatch_csv.open("r", encoding="utf-8", newline="") as f:
            rows = [r for r in csv.DictReader(f) if _parse_float(r.get("real_10y")) is not None or _parse_float(r.get("us10y")) is not None]
        if not rows:
            return empty
        last = rows[-1]
        r10 = _parse_float(last.get("real_10y"))
        chg = None
        try:
            last_d = dt.date.fromisoformat(last["date"][:10])
            base = [r for r in rows if dt.date.fromisoformat(r["date"][:10]) <= last_d - dt.timedelta(days=28) and _parse_float(r.get("real_10y")) is not None]
            if base and r10 is not None:
                chg = round(r10 - float(_parse_float(base[-1]["real_10y"]) or 0.0), 2)
        except (KeyError, ValueError):
            chg = None
        return {"us10y": _parse_float(last.get("us10y")), "real_10y": r10, "real_10y_chg_4w": chg}
    except Exception:
        return empty


def read_latest_positioning(positioning_csv: Path) -> dict[str, Any]:
    """Latest systematic positioning regime from data/positioning-history.csv (macro veto cross-link)."""
    if not positioning_csv.exists():
        return {}
    try:
        with positioning_csv.open("r", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        for r in reversed(rows):
            if (r.get("regime") or "").strip():
                return {"date": r.get("date", ""), "regime": r["regime"].strip(), "vix": _parse_float(r.get("vix")), "cta_score": _parse_float(r.get("cta_score"))}
    except Exception:
        pass
    return {}


def update_comps_history(path: Path, date_str: str, stocks: dict[str, dict[str, str]]) -> list[dict[str, str]]:
    """Upsert today's per-ticker snapshot (implied forward EPS = price / Fwd P/E) for revision tracking."""
    new_rows = []
    for tk, _n, _s in CYBER_UNIVERSE:
        rec = stocks.get(tk)
        if not rec:
            continue
        price = _parse_float(rec.get("price"))
        fpe = _parse_float(rec.get("forwardPE"))
        new_rows.append(
            {
                "date": date_str,
                "ticker": tk,
                "price": rec.get("price", ""),
                "fwd_pe": rec.get("forwardPE", ""),
                "fwd_eps": f"{price / fpe:.4f}" if (price and fpe and fpe > 0) else "",
                "ps": rec.get("PS", ""),
                "ev_sales": rec.get("evSales", ""),
                "sales_qoq": rec.get("salesQoQ", ""),
                "target": rec.get("targetPrice", ""),
                "recom": rec.get("recom", ""),
            }
        )
    return _upsert_rows(path, COMPS_HISTORY_COLUMNS, new_rows, ("date", "ticker"))


def compute_revisions(rows: list[dict[str, str]], ref_date: dt.date, lookback_days: int = 28) -> dict[str, dict[str, Any]]:
    """Per-ticker % change in implied forward EPS and consensus target vs. the latest snapshot >= lookback_days old."""
    by_tk: dict[str, list[dict[str, str]]] = {}
    for r in rows:
        by_tk.setdefault(r["ticker"], []).append(r)
    cutoff = (ref_date - dt.timedelta(days=lookback_days)).isoformat()
    today = ref_date.isoformat()
    out: dict[str, dict[str, Any]] = {}
    for tk, rs in by_tk.items():
        rs.sort(key=lambda r: r["date"])
        cur = next((r for r in reversed(rs) if r["date"] <= today), None)
        base = next((r for r in reversed(rs) if r["date"] <= cutoff), None)
        if not cur or not base:
            continue
        e0, e1 = _parse_float(base.get("fwd_eps")), _parse_float(cur.get("fwd_eps"))
        t0, t1 = _parse_float(base.get("target")), _parse_float(cur.get("target"))
        out[tk] = {
            "base_date": base["date"],
            "fwd_eps_chg": round((e1 / e0 - 1.0) * 100.0, 1) if (e0 and e1 and e0 > 0) else None,
            "target_chg": round((t1 / t0 - 1.0) * 100.0, 1) if (t0 and t1) else None,
        }
    return out


# --------------------------------------------------------------------------------------
# 6. News
# --------------------------------------------------------------------------------------
def tag_news_tickers(title: str) -> list[str]:
    tl = title.lower()
    return sorted({tk for kw, tk in NEWS_TICKER_MAP.items() if re.search(rf"\b{re.escape(kw)}\b", tl)})


def fetch_cyber_news(limit: int = 7) -> list[dict[str, Any]]:
    """Ticker-tagged cybersecurity earnings, guidance, M&A, rating-change and breach headlines (noise-filtered)."""
    query = (
        '("CrowdStrike" OR "Palo Alto Networks" OR "Zscaler" OR "Fortinet" OR "SentinelOne" OR "Okta" OR "Cloudflare" '
        'OR "Netskope" OR "SailPoint" OR "cybersecurity stocks") (earnings OR guidance OR acquisition OR acquire OR breach '
        'OR outage OR downgrade OR upgrade OR "price target" OR ransomware OR "zero-day" OR exploited) when:7d'
    )
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=en-US&gl=US&ceid=US:en"
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        root = ET.fromstring(http_get(url, timeout=16))
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_raw = (item.findtext("pubDate") or "").strip()
            source_el = item.find("source")
            source = source_el.text.strip() if source_el is not None and source_el.text else "News"
            if source and title.endswith(f" - {source}"):
                title = title[: -(len(source) + 3)].strip()
            if not title or not link or NEWS_NOISE_RE.search(title):
                continue
            pub_dt = None
            if pub_raw:
                try:
                    parsed = email.utils.parsedate_to_datetime(pub_raw)
                    pub_dt = parsed.astimezone(dt.timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)
                except Exception:
                    pub_dt = None
            norm = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()[:55]
            if norm in seen:
                continue
            seen.add(norm)
            items.append({"title": title, "link": link, "source": source, "published": pub_dt, "tickers": tag_news_tickers(title)})
    except Exception as exc:
        print(f"[warn] Cyber news RSS unavailable: {exc}", file=sys.stderr)
    # Ticker-tagged headlines first, then recency
    items.sort(key=lambda x: (bool(x["tickers"]), x["published"] or dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)), reverse=True)
    return items[:limit]


# --------------------------------------------------------------------------------------
# 7. Regime & PM scorecard
# --------------------------------------------------------------------------------------
def classify_cyber_regime(
    cibr_1m: float | None,
    cibr_vs_igv_1m: float | None,
    cibr_sma200: float | None,
    med_ps: float | None,
    med_rsi: float | None,
    kev_velocity: float | None,
    real_10y: float | None,
    *,
    breadth_50: float | None = None,
    med_tgt_upside: float | None = None,
) -> tuple[str, str]:
    """Classify the institutional Cybersecurity theme regime & positioning playbook.

    `kev_velocity` should be the batch-adjusted (vendor-day cluster) KEV velocity to avoid single-vendor dumps.
    """
    tape_bits = []
    if breadth_50 is not None:
        tape_bits.append(f"{breadth_50:.0f}% of names above 50-DMA")
    if med_tgt_upside is not None:
        tape_bits.append(f"median name {med_tgt_upside:+.1f}% vs. consensus target")
    tape = f" ({'; '.join(tape_bits)})" if tape_bits else ""
    if (
        (cibr_1m is not None and cibr_1m >= 20.0)
        or (cibr_sma200 is not None and cibr_sma200 >= 20.0)
    ) and ((med_rsi is not None and med_rsi >= 65.0) or (med_ps is not None and med_ps >= 12.0)):
        rate_note = f" while 10Y Real Yield sits at **{real_10y:.2f}%**" if (real_10y is not None and real_10y >= 2.40) else ""
        one_m = f"`CIBR` {cibr_1m:+.1f}% 1M" if cibr_1m is not None else "`CIBR` far above 200-DMA"
        return (
            "PARABOLIC / CROWDED BREAKOUT",
            f"Powerful institutional rotation into Cyber as an AI-proof software shelter, but short-term stretch is extreme ({one_m}){rate_note}{tape}. Avoid chasing extended breakouts; stage entries on 20-DMA pullbacks or pair **Long Cyber Platform Leaders vs. Short Legacy SaaS (`IGV`)**.",
        )
    if (cibr_sma200 is not None and cibr_sma200 < 0.0) or (cibr_vs_igv_1m is not None and cibr_vs_igv_1m <= -5.0):
        return (
            "MULTIPLE COMPRESSION / RISK-OFF",
            f"Cyber breaking below 200-DMA or lagging broad software{tape} — valuation de-rating / seat-compression pressure active. Focus strictly on high-FCF profitable consolidators (`FTNT`, `CHKP`, `PANW`).",
        )
    if (cibr_vs_igv_1m is not None and cibr_vs_igv_1m >= 4.0) and (cibr_sma200 is None or cibr_sma200 >= 0.0):
        return (
            "AI-SAFE-HAVEN LEADERSHIP",
            f"Cybersecurity cleanly outperforming broad software (`IGV`) without extreme overextension{tape} — constructive trend to press platform consolidators (`CRWD`, `PANW`, `ZS`, `NET`) and AI-data resilience (`RBRK`).",
        )
    if kev_velocity is not None and kev_velocity >= 1.35:
        return (
            "BREACH-DRIVEN DEMAND SPIKE",
            f"CISA KEV exploitation velocity running **{kev_velocity:.2f}x** 12M baseline (batch-adjusted){tape} — incident-response & emergency CISO budget catalyst (typically transmits to bookings with a 1-3 quarter lag).",
        )
    return (
        "SELECTIVE / PLATFORM DISPERSION",
        f"Balanced theme tape without extreme crowding{tape}. Favor Rule-of-40 platform consolidators with accelerating growth over point-solution laggards.",
    )


def build_pm_scorecard(ctx: dict[str, Any]) -> dict[str, Any]:
    """Nine-signal buy-side sizing scorecard. Each signal scores -2..+2 (threat telemetry capped at ±1)."""
    rows: list[tuple[str, str, int, str]] = []

    def add(name: str, live: str, score: int, why: str) -> None:
        rows.append((name, live, score, why))

    vs_igv, s200, s50 = ctx.get("cibr_vs_igv_1m"), ctx.get("cibr_sma200"), ctx.get("cibr_sma50")
    if s200 is not None and s200 < 0:
        sc = -2
    elif vs_igv is None:
        sc = 0
    else:
        sc = 2 if vs_igv >= 4 else (1 if vs_igv > 0 else (-1 if vs_igv > -5 else -2))
    add("Relative Strength & Trend", f"`CIBR` vs `IGV` {_f(vs_igv, '+.1f', '%')} 1M · {_f(s200, '+.1f', '%')} vs 200-DMA", sc, "Theme beta vs. software; trend filter")

    b50 = ctx.get("breadth_50")
    sc = 0 if b50 is None else (1 if b50 >= 75 else (-1 if b50 <= 40 else 0))
    add("Breadth", f"{_f(b50, '.0f', '%')} > 50-DMA · {_f(ctx.get('breadth_200'), '.0f', '%')} > 200-DMA", sc, "Narrow rallies fail first")

    g, r40 = ctx.get("med_growth"), ctx.get("med_rule40")
    if r40 is None:
        sc = 0
    elif r40 >= 40 and (g or 0) >= 15:
        sc = 2
    elif r40 >= 30:
        sc = 1
    elif r40 < 20:
        sc = -1
    else:
        sc = 0
    add("Fundamental Momentum", f"Med Sales Growth {_f(g, '.1f', '%')} · Med Rule of 40 {_f(r40, '.0f')}", sc, "Multiples follow growth durability")

    eg = ctx.get("med_evs_to_growth")
    sc = 0 if eg is None else (1 if eg <= 0.5 else (0 if eg <= 1.0 else (-1 if eg <= 1.5 else -2)))
    add("Valuation vs. Growth", f"Med EV/Sales ÷ Growth {_f(eg, '.2f', 'x')} · Med P/S {_f(ctx.get('med_ps'), '.1f', 'x')}", sc, "Growth-adjusted multiple; >1.0x = paying up")

    tu = ctx.get("med_tgt_upside")
    sc = 0 if tu is None else (1 if tu >= 15 else (0 if tu >= 0 else (-1 if tu >= -5 else -2)))
    add("Price vs. Sell-Side Targets", f"Median {_f(tu, '+.1f', '%')} to mean target · {ctx.get('n_above_target', 0)}/{ctx.get('n_with_target', 0)} above target", sc, "Price running ahead of estimates")

    rsi = ctx.get("med_rsi")
    if (s50 is not None and s50 >= 15) or (rsi is not None and rsi >= 70):
        sc = -2
    elif (s50 is not None and s50 >= 8) or (rsi is not None and rsi >= 65):
        sc = -1
    elif s50 is not None and s50 < 0 and (s200 or 0) > 0:
        sc = 1
    else:
        sc = 0
    add("Extension / Crowding", f"`CIBR` {_f(s50, '+.1f', '%')} vs 50-DMA · Med RSI {_f(rsi, '.0f')} · {_f(ctx.get('pct_rsi_70'), '.0f', '%')} RSI≥70", sc, "Mean-reversion risk on adds")

    kv, rv = ctx.get("kev_cluster_velocity"), ctx.get("ransom_velocity")
    hot = sum(1 for v in (kv, rv) if v is not None and v >= 1.25)
    cold = sum(1 for v in (kv, rv) if v is not None and v < 0.8)
    sc = 1 if hot >= 1 else (-1 if cold >= 2 else 0)
    add("Threat Demand (lagging)", f"KEV batch-adj {_f(kv, '.2f', 'x')} · Ransomware victims {_f(rv, '.2f', 'x')}", sc, "Budget tailwind, 1-3Q lag; low weight")

    rev = ctx.get("med_rev_chg")
    if rev is None:
        sc, live = 0, "Building history (needs ≥28D of comps snapshots)"
    else:
        sc = 2 if rev >= 2 else (1 if rev > 0 else (-2 if rev <= -2 else -1))
        live = f"Med implied Fwd EPS 4W Δ {rev:+.1f}%"
    add("Estimate Revisions (proxy)", live, sc, "Revisions drive multiple sustainability")

    r10, r10c, pos = ctx.get("real_10y"), ctx.get("real_10y_chg_4w"), str(ctx.get("positioning_regime") or "")
    sc = 0
    if r10 is not None and r10 >= 2.5:
        sc -= 1
    if r10c is not None and r10c >= 0.20:
        sc -= 1
    if re.search(r"FRAGILE|CLIFF|RISK-OFF|DELEVER|LIQUIDATION", pos, re.I):
        sc -= 1
    if r10 is not None and r10 < 1.75 and (r10c or 0) < 0:
        sc += 1
    sc = max(-2, min(2, sc))
    add("Macro Discount Rate & Positioning", f"10Y Real {_f(r10, '.2f', '%')} ({_f(r10c, '+.2f', 'pp')} 4W) · Positioning `{pos or 'n/a'}`", sc, "Long-duration equity sensitivity / macro veto")

    total = sum(r[2] for r in rows)
    if total >= 5:
        call = "OVERWEIGHT / PRESS"
    elif total >= 2:
        call = "CONSTRUCTIVE / HOLD CORE, ADD ON DIPS"
    elif total >= -1:
        call = "NEUTRAL / NO NEW GROSS — TRIM EXTENDED"
    else:
        call = "UNDERWEIGHT / DE-GROSS"
    return {"rows": rows, "total": total, "max": 14, "call": call}


# --------------------------------------------------------------------------------------
# 8. History & SVG
# --------------------------------------------------------------------------------------
def update_history_csv(history_path: Path, row: dict[str, Any]) -> list[dict[str, str]]:
    """Idempotently upsert today's row in data/cybersecurity-history.csv."""
    return _upsert_rows(history_path, HISTORY_COLUMNS, [row], ("date",))


def render_cyber_svg(
    kev: dict[str, Any] | None,
    etfs: dict[str, dict[str, str]],
    out_path: Path,
    ransomware: dict[str, Any] | None = None,
) -> None:
    """Dual-panel dark SVG: Top = 12M KEV adds (bars) + ransomware leak-site victims (line); Bottom = Cyber vs IGV/QQQ."""
    w, h = 840, 440
    pad_l, pad_r = 56, 56
    pw = w - pad_l - pad_r

    els: list[str] = [
        f'<rect width="{w}" height="{h}" rx="12" fill="#0f172a" />',
        f'<line x1="{pad_l}" y1="216" x2="{w - pad_r}" y2="216" stroke="#1e293b" stroke-width="1" />',
    ]

    if kev and kev.get("monthly_series"):
        ms = kev["monthly_series"]
        avg_m = kev.get("avg_monthly_12m") or 0.0
        max_v = max([c for _, c in ms] + [avg_m, 10.0])
        y_max = math.ceil((max_v + 5) / 10.0) * 10.0
        y_top, ph = 44, 140
        els.append(
            f'<text x="{pad_l}" y="26" fill="#f8fafc" font-family="system-ui, sans-serif" font-size="13" font-weight="700">'
            f'CISA KEV Known-Exploited CVEs (12M): 30D={kev["count_30d"]} ({kev["velocity_ratio"]:.2f}x raw · '
            f'{kev.get("cluster_velocity", kev["velocity_ratio"]):.2f}x batch-adj) vs Avg={avg_m:.1f}/mo</text>'
        )
        for step in range(4):
            val = y_max * (step / 3.0)
            yy = y_top + ph - (val / y_max) * ph
            els.append(f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{w - pad_r}" y2="{yy:.1f}" stroke="#1e293b" stroke-width="1" />')
            els.append(f'<text x="{pad_l - 8}" y="{yy + 4:.1f}" fill="#94a3b8" font-size="10.5" text-anchor="end">{val:.0f}</text>')

        slot_w = pw / len(ms)
        bar_w = max(14.0, slot_w * 0.56)
        for i, (mk, cnt) in enumerate(ms):
            bx = pad_l + i * slot_w + (slot_w - bar_w) / 2.0
            bh = (cnt / y_max) * ph
            by = y_top + ph - bh
            col = "#f97316" if (avg_m > 0 and cnt >= avg_m * 1.3) else ("#38bdf8" if i == len(ms) - 1 else "#334155")
            els.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="3" fill="{col}" />')
            els.append(f'<text x="{bx + bar_w / 2:.1f}" y="{by - 4:.1f}" fill="#cbd5e1" font-size="10" text-anchor="middle">{cnt}</text>')
            els.append(f'<text x="{bx + bar_w / 2:.1f}" y="{y_top + ph + 16}" fill="#94a3b8" font-size="10" text-anchor="middle">{mk[2:]}</text>')

        if avg_m > 0:
            avg_y = y_top + ph - (avg_m / y_max) * ph
            els.append(f'<line x1="{pad_l}" y1="{avg_y:.1f}" x2="{w - pad_r}" y2="{avg_y:.1f}" stroke="#fbbf24" stroke-width="1.6" stroke-dasharray="5,4" />')
            els.append(f'<text x="{pad_l + 4}" y="{avg_y - 5:.1f}" fill="#fbbf24" font-size="10">KEV 12M Avg ({avg_m:.1f})</text>')

        # Ransomware leak-site victims overlay (right axis)
        rs = (ransomware or {}).get("monthly_series") or []
        rs_map = dict(rs)
        pts_vals = [(i, rs_map.get(mk)) for i, (mk, _) in enumerate(ms)]
        pts_vals = [(i, v) for i, v in pts_vals if v]
        if len(pts_vals) >= 2:
            r_max = math.ceil(max(v for _, v in pts_vals) * 1.15 / 100.0) * 100.0
            pts = []
            for i, v in pts_vals:
                cx = pad_l + i * slot_w + slot_w / 2.0
                cy = y_top + ph - (v / r_max) * ph
                pts.append(f"{cx:.1f},{cy:.1f}")
                els.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.6" fill="#f472b6" />')
            els.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="#f472b6" stroke-width="1.8" />')
            for step in range(4):
                val = r_max * (step / 3.0)
                yy = y_top + ph - (val / r_max) * ph
                els.append(f'<text x="{w - pad_r + 6}" y="{yy + 4:.1f}" fill="#f9a8d4" font-size="10">{val:.0f}</text>')
            els.append(f'<text x="{w - pad_r}" y="{y_top - 6}" fill="#f9a8d4" font-size="10" text-anchor="end">● Ransomware leak-site victims / mo (right)</text>')

    etf_order = [("BUG", "BUG (Pure Cyber)"), ("HACK", "HACK (Broad)"), ("CIBR", "CIBR (Core)"), ("QQQ", "QQQ (Tech)"), ("IGV", "IGV (Software)")]
    bars: list[tuple[str, float, float]] = []
    for tk, lbl in etf_order:
        rec = etfs.get(tk) or {}
        p1m = _parse_float(rec.get("perf4w"))
        pytd = _parse_float(rec.get("perfYtd"))
        if p1m is not None or pytd is not None:
            bars.append((lbl, p1m or 0.0, pytd or 0.0))

    if bars:
        y_top2, ph2 = 252, 148
        els.append(
            f'<text x="{pad_l}" y="238" fill="#f8fafc" font-family="system-ui, sans-serif" font-size="13.5" font-weight="700">'
            f'Theme Relative Strength: Cyber ETFs vs. Software (IGV) &amp; Nasdaq (QQQ)</text>'
        )
        els.append(f'<rect x="{w - 205}" y="227" width="10" height="10" rx="2" fill="#38bdf8" />')
        els.append(f'<text x="{w - 190}" y="236" fill="#cbd5e1" font-size="11">1M %</text>')
        els.append(f'<rect x="{w - 130}" y="227" width="10" height="10" rx="2" fill="#34d399" />')
        els.append(f'<text x="{w - 115}" y="236" fill="#cbd5e1" font-size="11">YTD %</text>')

        all_p = [v for _, a, b in bars for v in (a, b)] + [0.0]
        p_min = min(-5.0, math.floor(min(all_p) / 10.0) * 10.0)
        p_max = max(20.0, math.ceil((max(all_p) + 8.0) / 10.0) * 10.0)
        zero_y = y_top2 + ph2 - ((0.0 - p_min) / (p_max - p_min)) * ph2

        els.append(f'<line x1="{pad_l}" y1="{zero_y:.1f}" x2="{w - pad_r}" y2="{zero_y:.1f}" stroke="#475569" stroke-width="1.2" />')
        slot_w = pw / len(bars)
        bw = min(38.0, slot_w * 0.28)
        for i, (lbl, p1m, pytd) in enumerate(bars):
            cx = pad_l + i * slot_w + slot_w / 2.0
            for offset, val, col in ((-bw - 2, p1m, "#38bdf8"), (2, pytd, "#34d399")):
                y_val = y_top2 + ph2 - ((val - p_min) / (p_max - p_min)) * ph2
                ry = min(y_val, zero_y)
                rh = max(2.0, abs(zero_y - y_val))
                els.append(f'<rect x="{cx + offset:.1f}" y="{ry:.1f}" width="{bw:.1f}" height="{rh:.1f}" rx="3" fill="{col}" />')
                ty = ry - 4 if val >= 0 else ry + rh + 11
                els.append(f'<text x="{cx + offset + bw / 2:.1f}" y="{ty:.1f}" fill="#e2e8f0" font-size="9.5" text-anchor="middle">{val:+.0f}%</text>')
            els.append(f'<text x="{cx:.1f}" y="{h - 14}" fill="#cbd5e1" font-size="10.5" text-anchor="middle">{lbl}</text>')

    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">\n  ' + "\n  ".join(els) + "\n</svg>\n"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")


# --------------------------------------------------------------------------------------
# 9. Markdown
# --------------------------------------------------------------------------------------
COVERAGE_BOUNDARY = [
    "**Bookings quality:** billings, cRPO, ARR net-new, NRR and gross retention only surface quarterly in earnings — the single biggest driver of cyber multiples is invisible day-to-day.",
    "**Consensus revisions:** FactSet/Visible Alpha revenue & FCF revisions are paywalled; the implied Fwd EPS (price ÷ Fwd P/E) series here is a proxy that also moves with price when Finviz refreshes estimates late.",
    "**CISO budgets & pricing:** Gartner/IDC spend surveys, channel checks, discounting and Microsoft E5 / Google-Wiz bundling pressure are not observable in free feeds.",
    "**Crowding & flows:** prime-brokerage hedge-fund crowding (GS/MS VIP baskets), ETF creation/redemption flows, stock borrow fees and options skew/0DTE dealer gamma are not captured.",
    "**Threat telemetry limits:** KEV adds reflect CISA triage cadence (batch dumps, backlog CVEs) and leak-site postings include re-posts and fake claims; neither maps one-for-one to vendor bookings.",
]


def build_markdown(
    etfs: dict[str, dict[str, str]],
    stocks: dict[str, dict[str, str]],
    kev: dict[str, Any] | None,
    sec: Any,
    macro_rates: dict[str, float | None],
    news: list[dict[str, Any]],
    now_utc: dt.datetime,
    chart_url: str = "",
    ransomware: dict[str, Any] | None = None,
    revisions: dict[str, dict[str, Any]] | None = None,
    positioning: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    hkt = dt.timezone(dt.timedelta(hours=8))
    now_hkt = now_utc.astimezone(hkt)
    ref_date = now_hkt.date()
    sec_n = _normalize_sec(sec)
    revisions = revisions or {}
    positioning = positioning or {}

    cibr = etfs.get("CIBR") or {}
    hack = etfs.get("HACK") or {}
    bug = etfs.get("BUG") or {}
    igv = etfs.get("IGV") or {}
    qqq = etfs.get("QQQ") or {}

    cibr_1m = _parse_float(cibr.get("perf4w"))
    cibr_ytd = _parse_float(cibr.get("perfYtd"))
    cibr_sma200 = _parse_float(cibr.get("sma200"))
    cibr_sma50 = _parse_float(cibr.get("sma50"))
    hack_1m = _parse_float(hack.get("perf4w"))
    bug_1m = _parse_float(bug.get("perf4w"))
    igv_1m = _parse_float(igv.get("perf4w"))
    igv_ytd = _parse_float(igv.get("perfYtd"))
    qqq_1m = _parse_float(qqq.get("perf4w"))

    cibr_vs_igv_1m = round(cibr_1m - igv_1m, 2) if (cibr_1m is not None and igv_1m is not None) else None
    cibr_vs_igv_ytd = round(cibr_ytd - igv_ytd, 2) if (cibr_ytd is not None and igv_ytd is not None) else None
    cibr_vs_qqq_1m = round(cibr_1m - qqq_1m, 2) if (cibr_1m is not None and qqq_1m is not None) else None

    u = compute_universe_stats(stocks, ref_date)
    derived = u["derived"]
    med_ps, med_fpe, med_gm, med_rsi, med_sf = u["med_ps"], u["med_fpe"], u["med_gm"], u["med_rsi"], u["med_sf"]
    rev_vals = [r["fwd_eps_chg"] for r in revisions.values() if r.get("fwd_eps_chg") is not None]
    med_rev = _median(rev_vals)
    trig = etf_trigger_levels(cibr)

    real_10y = macro_rates.get("real_10y")
    us10y = macro_rates.get("us10y")
    real_chg = macro_rates.get("real_10y_chg_4w")

    sec105_30 = _within(sec_n["item105"], ref_date, 30)
    sec105_90 = sec_n["item105"]
    sec801_30 = _within(sec_n["item801"], ref_date, 30)

    kev_adj = kev.get("cluster_velocity", kev["velocity_ratio"]) if kev else None
    regime, stance = classify_cyber_regime(
        cibr_1m, cibr_vs_igv_1m, cibr_sma200, med_ps, med_rsi, kev_adj, real_10y,
        breadth_50=u["breadth_50"], med_tgt_upside=u["med_tgt_upside"],
    )
    score = build_pm_scorecard(
        {
            "cibr_vs_igv_1m": cibr_vs_igv_1m, "cibr_sma200": cibr_sma200, "cibr_sma50": cibr_sma50,
            "breadth_50": u["breadth_50"], "breadth_200": u["breadth_200"], "med_growth": u["med_growth"],
            "med_rule40": u["med_rule40"], "med_evs_to_growth": u["med_evs_to_growth"], "med_ps": med_ps,
            "med_tgt_upside": u["med_tgt_upside"], "n_above_target": u["n_above_target"], "n_with_target": u["n_with_target"],
            "med_rsi": med_rsi, "pct_rsi_70": u["pct_rsi_70"], "kev_cluster_velocity": kev_adj,
            "ransom_velocity": (ransomware or {}).get("velocity"), "med_rev_chg": med_rev, "real_10y": real_10y,
            "real_10y_chg_4w": real_chg, "positioning_regime": positioning.get("regime"),
        }
    )

    trigger_txt = ""
    if trig.get("sma20") and trig.get("sma50"):
        trigger_txt = f" · Add zone `CIBR` ≤ **${trig['sma20']:.2f}** (20-DMA) · Risk-off trigger close < **${trig['sma50']:.2f}** (50-DMA)"
        if trig.get("wk_sigma_usd"):
            trigger_txt += f" · 1σ week ≈ ±${trig['wk_sigma_usd']:.2f} ({trig['wk_sigma_pct']:.1f}%)"

    lines: list[str] = [
        f"## Cybersecurity Theme Daily Briefing — {now_hkt.strftime('%Y-%m-%d %H:%M HKT')}",
        "",
        f"**Theme Regime: `{regime}`**",
        f"> **Desk Stance:** {stance}",
        ">",
        f"> **PM Sizing Call: `{score['call']}`** (Scorecard **{score['total']:+d}** of ±{score['max']}){trigger_txt}",
        "",
        "### Executive Theme Snapshot",
        "| Pillar | Live Signal | Institutional Read |",
        "| :--- | :--- | :--- |",
    ]

    if cibr_1m is not None:
        vs_igv_s = f" · vs `IGV` **{cibr_vs_igv_1m:+.1f}%** 1M (**{cibr_vs_igv_ytd:+.1f}%** YTD)" if (cibr_vs_igv_1m is not None and cibr_vs_igv_ytd is not None) else ""
        vs_qqq_s = f" · vs `QQQ` **{cibr_vs_qqq_1m:+.1f}%** 1M" if cibr_vs_qqq_1m is not None else ""
        read = "**AI-safe-haven software rotation active**" if (cibr_vs_igv_1m is not None and cibr_vs_igv_1m >= 5.0) else ("Outperforming broad software" if (cibr_vs_igv_1m or 0) > 0 else "Lagging broad SaaS")
        lines.append(
            f"| **Theme Leadership** | `CIBR` **{cibr_1m:+.1f}%** 1M (`HACK` {hack.get('perf4w', '—')}, `BUG` {bug.get('perf4w', '—')}){vs_igv_s}{vs_qqq_s} | {read} |"
        )
    if med_ps is not None:
        rate_txt = f" · 10Y Real **{real_10y:.2f}%** (UST {us10y:.2f}%)" if (real_10y is not None and us10y is not None) else ""
        eg = u["med_evs_to_growth"]
        eg_txt = f" · EV/S÷Growth **{eg:.2f}x**" if eg is not None else ""
        val_read = (
            "**Rich multiples vs. high real rates — selective entry / pullback discipline**"
            if (med_ps >= 12.0 or (real_10y is not None and real_10y >= 2.50))
            else "Reasonable valuation vs. SaaS growth"
        )
        if med_fpe is not None and med_gm is not None and med_rsi is not None and med_sf is not None:
            lines.append(f"| **Valuation & Crowding** | Median P/S **{med_ps:.1f}x**{eg_txt} · Fwd P/E **{med_fpe:.1f}x** · GM **{med_gm:.1f}%** · RSI **{med_rsi:.0f}** · SI **{med_sf:.1f}%**{rate_txt} | {val_read} |")
        else:
            lines.append(f"| **Valuation & Crowding** | Median P/S **{med_ps:.1f}x**{eg_txt}{rate_txt} | {val_read} |")
    if u["med_growth"] is not None or u["med_tgt_upside"] is not None:
        tu = u["med_tgt_upside"]
        rev_txt = f" · Fwd EPS 4W Δ **{med_rev:+.1f}%**" if med_rev is not None else " · Fwd EPS revisions: _building history_"
        f_read = (
            "**Price running ahead of sell-side — rerating, not estimate-driven**"
            if (tu is not None and tu < 0)
            else ("Fundamentals support multiples" if (u["med_rule40"] or 0) >= 40 else "Growth-adjusted upside intact")
        )
        lines.append(
            f"| **Fundamentals & Sell-Side** | Med Sales Growth **{_f(u['med_growth'], '.1f', '%')}** · Med FCF Mgn **{_f(u['med_fcf_margin'], '.1f', '%')}** · Med Rule of 40 **{_f(u['med_rule40'], '.0f')}** · Med vs Target **{_f(tu, '+.1f', '%')}** ({u['n_above_target']}/{u['n_with_target']} above target){rev_txt} | {f_read} |"
        )
    if u["breadth_50"] is not None:
        b_read = (
            "**Broad, stretched advance — adds only on pullbacks**"
            if (u["breadth_50"] >= 75 and (cibr_sma50 or 0) >= 10)
            else ("Healthy participation" if u["breadth_50"] >= 60 else "**Narrowing leadership — watch for failure**")
        )
        lines.append(
            f"| **Breadth & Extension** | **{u['breadth_50']:.0f}%** > 50-DMA · **{_f(u['breadth_200'], '.0f', '%')}** > 200-DMA · {_f(u['pct_rsi_70'], '.0f', '%')} RSI≥70 · 1M dispersion σ **{_f(u['dispersion_1m'], '.1f', 'pp')}** · `CIBR` **{_f(cibr_sma50, '+.1f', '%')}** vs 50-DMA | {b_read} |"
        )
    if kev:
        v_read = (
            "**Elevated exploitation wave — CISO budget & IR tailwind (lagging)**"
            if kev.get("cluster_velocity", kev["velocity_ratio"]) >= 1.25
            else ("Raw spike is batch-driven — steady underlying tempo" if kev["velocity_ratio"] >= 1.25 else "Steady baseline federal KEV tempo")
        )
        lines.append(
            f"| **CISA KEV Threat Velocity** | **30D: {kev['count_30d']}** (7D: {kev['count_7d']}) vs. 12M Avg **{kev['avg_monthly_12m']:.1f}/mo** (**{kev['velocity_ratio']:.2f}x** raw · **{kev.get('cluster_velocity', 0):.2f}x** batch-adj) · Fresh {kev.get('fresh_30d', 0)} / Backlog {kev.get('backlog_30d', 0)} · Edge {kev.get('edge_30d', 0)} · Ransomware: {kev['ransom_30d']} | {v_read} |"
        )
    if ransomware:
        rv = ransomware.get("velocity")
        r_read = (
            "**Extortion volume surging — MDR / IR / backup demand tailwind**" if (rv or 0) >= 1.25
            else ("Extortion tempo normalizing" if (rv or 1.0) < 0.8 else "Extortion tempo near baseline")
        )
        lines.append(
            f"| **Ransomware Leak-Site Victims** | **{ransomware['count_30d']}** posted 30D (7D: {ransomware['count_7d']}) vs. 12M Avg **{ransomware['avg_monthly_12m']:.0f}/mo** (**{_f(rv, '.2f', 'x')}**) · US share {_f(ransomware.get('us_share'), '.0f', '%')} | {r_read} |"
        )
    breach_names = ", ".join(b["company"].split("(")[0].strip()[:22] for b in sec105_30[:3]) if sec105_30 else "None"
    lines.append(
        f"| **SEC 8-K Item 1.05 Breaches** | **{len(sec105_30)}** material public-company breach filing(s) (30D) · 90D: {len(sec105_90)} · Item 8.01 voluntary cyber: {len(sec801_30)} (30D) | {breach_names} |"
    )
    pos_txt = f" · Positioning `{positioning['regime']}`" if positioning.get("regime") else ""
    if real_10y is not None or pos_txt:
        m_read = "**Macro veto on adding long-duration beta**" if (score["rows"][-1][2] <= -2) else ("Macro headwind — size down" if score["rows"][-1][2] < 0 else "Macro neutral")
        lines.append(f"| **Macro & Positioning** | 10Y Real **{_f(real_10y, '.2f', '%')}** ({_f(real_chg, '+.2f', 'pp')} 4W){pos_txt} | {m_read} |")
    dq_bits = [f"Coverage **{u['n']}/{u['n_total']}** names"]
    if u["missing"]:
        dq_bits.append("missing " + ", ".join(f"`{t}`" for t in u["missing"]))
    if u["ytd_suspect"]:
        dq_bits.append("⚠️ YTD 0.00% stale field: " + ", ".join(f"`{t}`" for t in u["ytd_suspect"]) + " (excluded from YTD aggregates)")
    if u["upcoming_earnings"]:
        dq_bits.append("Next prints: " + ", ".join(f"`{tk}` {d.strftime('%b %d')}" for tk, d in u["upcoming_earnings"]))
    lines.append(f"| **Data Quality & Calendar** | {' · '.join(dq_bits)} | {'Clean' if not (u['missing'] or u['ytd_suspect']) else 'Review flagged fields'} |")
    lines.append("")

    if chart_url:
        lines.append(f"![Cybersecurity Threat Velocity & Theme Strength]({chart_url})")
        lines.append("")

    # PM Scorecard
    lines.append("### PM Decision Scorecard (Sizing Transmission)")
    lines.append("| Signal | Live Read | Score | Why It Matters |")
    lines.append("| :--- | :--- | :---: | :--- |")
    for name, live, sc, why in score["rows"]:
        icon = "🟢" if sc > 0 else ("🔴" if sc < 0 else "⚪")
        lines.append(f"| **{name}** | {live} | {icon} **{sc:+d}** | {why} |")
    lines.append(f"| **Net** | **`{score['call']}`** | **{score['total']:+d}** | ≥+5 press · +2..+4 hold/add dips · −1..+1 no new gross · ≤−2 de-gross |")
    lines.append("")

    # Section 1: ETFs
    lines.append("### 1. Theme ETF Benchmarks vs. Broad Software (`IGV`) & Tech (`QQQ`)")
    lines.append("| ETF | Focus | Price | 1W | 1M | YTD | vs 50 / 200-DMA | RSI (14) | Excess vs `IGV` (1M / YTD) |")
    lines.append("| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for tk, name, role in THEME_ETFS:
        r = etfs.get(tk) or {}
        p1m = _parse_float(r.get("perf4w"))
        pytd = _parse_float(r.get("perfYtd"))
        ex_1m = f"{p1m - igv_1m:+.1f}%" if (p1m is not None and igv_1m is not None and tk != "IGV") else "—"
        ex_ytd = f"{pytd - igv_ytd:+.1f}%" if (pytd is not None and igv_ytd is not None and tk != "IGV") else "—"
        lines.append(
            f"| **`{tk}`** | {name} ({role}) | **${r.get('price', '—')}** | {r.get('perf1w', '—')} | **{r.get('perf4w', '—')}** | **{r.get('perfYtd', '—')}** | {r.get('sma50', '—')} / {r.get('sma200', '—')} | {r.get('rsi', '—')} | {ex_1m} / {ex_ytd} |"
        )
    if trig.get("price"):
        lines.append("")
        lines.append(
            f"**`CIBR` Trigger Map:** Spot **${trig['price']:.2f}** · 20-DMA **${_f(trig.get('sma20'), '.2f')}** ({_f(trig.get('sma20_pct'), '+.1f', '%')}) · "
            f"50-DMA **${_f(trig.get('sma50'), '.2f')}** ({_f(trig.get('sma50_pct'), '+.1f', '%')}) · 200-DMA **${_f(trig.get('sma200'), '.2f')}** ({_f(trig.get('sma200_pct'), '+.1f', '%')}) · "
            f"Weekly 1σ ≈ **±{_f(trig.get('wk_sigma_pct'), '.1f', '%')}** (Parkinson approx. from avg daily range)"
        )
    lines.append("")

    # Section 2: Sub-sectors
    sub_groups: dict[str, list[tuple[str, dict[str, str]]]] = {}
    for tk, _name, sub in CYBER_UNIVERSE:
        if tk in stocks:
            sub_groups.setdefault(sub, []).append((tk, stocks[tk]))
    if sub_groups:
        lines.append("### 2. Sub-Sector Dispersion (Platformization vs. Point Solutions)")
        lines.append("| Sub-Sector | Tickers | Med 1M | Med YTD | Med P/S | Med Sales Growth | Med Rule of 40 | Med vs Target | Sub-Sector Read |")
        lines.append("| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |")
        for sub, members in sub_groups.items():
            m1s = [v for _, r in members if (v := _parse_float(r.get("perf4w"))) is not None]
            ytds = [v for tk, r in members if (v := _parse_float(r.get("perfYtd"))) is not None and tk not in u["ytd_suspect"]]
            pss = [v for _, r in members if (v := _parse_float(r.get("PS"))) is not None]
            grs = [derived[tk]["growth"] for tk, _ in members if derived.get(tk, {}).get("growth") is not None]
            r40s = [derived[tk]["rule40"] for tk, _ in members if derived.get(tk, {}).get("rule40") is not None]
            tus = [derived[tk]["tgt_upside"] for tk, _ in members if derived.get(tk, {}).get("tgt_upside") is not None]
            a1m = statistics.median(m1s) if m1s else 0.0
            aytd = statistics.median(ytds) if ytds else None
            mps = statistics.median(pss) if pss else None
            mg = statistics.median(grs) if grs else None
            mr = statistics.median(r40s) if r40s else None
            mt = statistics.median(tus) if tus else None
            if a1m >= 20.0 and mt is not None and mt < 0:
                read = "Leading breakout — through targets"
            elif a1m >= 20.0:
                read = "Leading breakout"
            elif a1m >= 5.0:
                read = "Solid momentum"
            else:
                read = "Lagging / value dispersion"
            tks_str = ", ".join(f"`{t}`" for t, _ in members)
            lines.append(
                f"| **{sub}** | {tks_str} | **{a1m:+.1f}%** | **{_f(aytd, '+.1f', '%')}** | {_f(mps, '.1f', 'x')} | {_f(mg, '.1f', '%')} | {_f(mr, '.0f')} | {_f(mt, '+.1f', '%')} | {read} |"
            )
        lines.append("")

    # Section 3: Comps
    lines.append("### 3. Institutional Cybersecurity Comps — Growth-Adjusted Valuation & Positioning")
    lines.append("| Ticker | Sub-Sector | Mkt Cap | Price (1M / YTD) | vs 50D / 200D | EV/S | Sales Gr | FCF Mgn | Rule of 40 | EV/S÷Gr | Fwd P/E | vs Target | Fwd EPS 4W Δ | Short Flt | RSI | Earnings |")
    lines.append("| :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |")
    for tk, _name, sub in CYBER_UNIVERSE:
        r = stocks.get(tk)
        if not r:
            continue
        d = derived[tk]
        ytd_s = f"{r.get('perfYtd', '—')}{' ⚠️' if d['ytd_suspect'] else ''}"
        rev = revisions.get(tk, {}).get("fwd_eps_chg")
        r40_s = f"{d['rule40']:.0f}{'ᴼᴹ' if d['rule40_basis'] == 'OM' else ''}" if d["rule40"] is not None else "—"
        mult_s = r.get("evSales") or (f"{r.get('PS')} (P/S)" if r.get("PS") else "—")
        lines.append(
            f"| **`{tk}`** | {sub} | {r.get('marketCap', '—')} | **${r.get('price', '—')}** ({r.get('perf4w', '—')} / {ytd_s}) | {r.get('sma50', '—')} / {r.get('sma200', '—')} | **{mult_s}** | {r.get('salesQoQ', '—')} | {_f(d['fcf_margin'], '.1f', '%')} | **{r40_s}** | {_f(d['evs_to_growth'], '.2f', 'x')} | {r.get('forwardPE', '—')} | {_f(d['tgt_upside'], '+.1f', '%')} | {_f(rev, '+.1f', '%')} | {r.get('shortInterestShare', '—')} | {r.get('rsi', '—')} | {d['earnings_label']} |"
        )
    lines.append("")
    lines.append("_Notes: Sales Gr = latest quarter YoY (Finviz `Sales Q/Q`). FCF Mgn = P/S ÷ P/FCF. Rule of 40 = Sales Gr + FCF Mgn (ᴼᴹ = operating-margin fallback). EV/S÷Gr > 1.0x = paying more than 1 turn of sales per point of growth. vs Target < 0 = trading above mean consensus target. `CYBR` omitted post-acquisition; `RBRK` = AI data-security / cyber resilience._")
    lines.append("")

    # Section 4: Threat telemetry
    lines.append("### 4. Real-World Threat & Breach Demand Telemetry (CISA KEV · Ransomware Leak Sites · SEC)")
    if kev:
        top_v_str = ", ".join(f"**{v}** ({c})" for v, c in kev["top_vendors"]) if kev["top_vendors"] else "—"
        lines.append(
            f"- **CISA KEV Catalog (`{kev.get('released', '')}`):** **{kev['count_30d']}** known-exploited CVEs added in last 30D (**{kev['count_7d']}** in 7D) vs. 12M baseline **{kev['avg_monthly_12m']:.1f}/mo** → **{kev['velocity_ratio']:.2f}x** raw. "
            f"Collapsing same-day single-vendor batches: **{kev.get('clusters_30d', 0)}** vendor-day clusters vs. **{kev.get('avg_clusters_12m', 0):.1f}/mo** → **{kev.get('cluster_velocity', 0):.2f}x** batch-adjusted. "
            f"Fresh (CVE ≥ {ref_date.year - 1}) **{kev.get('fresh_30d', 0)}** vs. backlog **{kev.get('backlog_30d', 0)}** · Edge-device **{kev.get('edge_30d', 0)}** · Ransomware-linked **{kev['ransom_30d']}** _(CISA updates ransomware attribution with a lag)_. Top vendors (30D): {top_v_str}."
        )
        if kev["recent_kevs"]:
            lines.append("- **Latest CISA KEV Additions:**")
            for v in kev["recent_kevs"][:4]:
                lines.append(f"  - `{v.get('dateAdded')}` **`{v.get('cveID')}`** — {v.get('vendorProject')} {v.get('product')}: {str(v.get('vulnerabilityName') or '')[:95]}")
    else:
        lines.append("- _CISA KEV catalog temporarily unavailable._")
    if ransomware:
        grp = ", ".join(f"**{g}** ({c})" for g, c in ransomware["top_groups"]) or "—"
        sect = ", ".join(f"{s} ({c})" for s, c in ransomware["top_sectors"]) or "—"
        lines.append(
            f"- **Ransomware Leak-Site Postings (ransomware.live):** **{ransomware['count_30d']}** victims posted in 30D (**{ransomware['count_7d']}** in 7D) vs. **{ransomware['avg_monthly_12m']:.0f}/mo** over {ransomware['baseline_months']} completed months → **{_f(ransomware.get('velocity'), '.2f', 'x')}**; US share **{_f(ransomware.get('us_share'), '.0f', '%')}**. Top groups: {grp}. Top sectors: {sect}."
        )
    else:
        lines.append("- _Ransomware leak-site telemetry temporarily unavailable._")
    if sec105_90:
        lines.append(f"- **SEC Form 8-K Item 1.05 Material Cyber Incidents — 30D: {len(sec105_30)} · 90D: {len(sec105_90)} (incl. 8-K/A updates):**")
        for b in sec105_90[:5]:
            lines.append(f"  - `{b['date']}` [{b['company']}]({b['url']}) — `{b['form']}` Item 1.05")
    else:
        lines.append("- **SEC Form 8-K Item 1.05 (90D):** 0 material public-company breach disclosures found.")
    if sec_n["item801"]:
        lines.append(f"- **Item 8.01 Voluntary Cyber-Incident Candidates (keyword-matched primary 8-K, verify) — 30D: {len(sec801_30)} · 90D: {len(sec_n['item801'])}:** _Post-2024 SEC guidance pushed non-material incidents to 8.01, so 1.05 alone undercounts._")
        for b in sec_n["item801"][:4]:
            lines.append(f"  - `{b['date']}` [{b['company']}]({b['url']}) — `{b['form']}` Item 8.01")
    lines.append("")

    # Section 5: Vendor attack surface
    if kev and kev.get("vendor_surface"):
        lines.append("### 5. Vendor Attack-Surface Risk (Security Vendors' Own Products in KEV)")
        lines.append("_A KEV on a security vendor's own product is a **negative** idiosyncratic signal (patch fatigue, displacement risk, headline risk), not a demand tailwind._")
        lines.append("")
        lines.append("| Vendor | In Universe | KEVs 30D | 90D | 12M | Latest CVE | Latest Product | PM Read |")
        lines.append("| :--- | :---: | ---: | ---: | ---: | :--- | :--- | :--- |")
        for s in kev["vendor_surface"][:8]:
            p_read = "**Elevated — watch for churn / SASE displacement**" if s["c90"] >= 3 else ("Monitor" if s["c90"] >= 1 else "Quiet")
            lines.append(
                f"| **`{s['ticker']}`** | {'✅' if s['covered'] else '—'} | **{s['c30']}** | {s['c90']} | {s['c365']} | `{s['last_cve']}` ({s['last_date']}) | {s['last_product'][:60]} | {p_read} |"
            )
        lines.append("")

    # Section 6: Headlines
    lines.append("### 6. Ticker-Tagged Cybersecurity Earnings, M&A, Rating & Breach Headlines (7d)")
    if news:
        for item in news:
            ts = item["published"].astimezone(hkt).strftime("%b %d") if item["published"] else ""
            title_safe = item["title"].replace("[", "(").replace("]", ")")
            tags = " ".join(f"`{t}`" for t in item.get("tickers") or [])
            lines.append(f"- `{ts}` {tags + ' ' if tags else ''}[{title_safe}]({item['link']}) — _{item['source']}_")
    else:
        lines.append("_No recent cybersecurity headlines found._")
    lines.append("")

    # Section 7: Coverage boundary
    lines.append("### 7. Coverage Boundary — What Free Data Cannot See")
    for b in COVERAGE_BOUNDARY:
        lines.append(f"- {b}")

    lines.append("")
    lines.append("---")
    lines.append("_Automated daily monitor via GitHub Actions (`scripts/monitor_cybersecurity.py`). Sources: Finviz Custom Screener (ETFs & 14-stock comps), CISA Official KEV Catalog (`cisa.gov`), ransomware.live public API, SEC EDGAR EFTS (`8-K Items 1.05 / 8.01`), `data/fedwatch-history.csv`, `data/positioning-history.csv`, Google News RSS. Not investment advice._")

    hist_row = {
        "date": now_hkt.strftime("%Y-%m-%d"),
        "cibr_price": cibr.get("price", ""),
        "cibr_1m_pct": f"{cibr_1m:.2f}" if cibr_1m is not None else "",
        "hack_1m_pct": f"{hack_1m:.2f}" if hack_1m is not None else "",
        "bug_1m_pct": f"{bug_1m:.2f}" if bug_1m is not None else "",
        "igv_1m_pct": f"{igv_1m:.2f}" if igv_1m is not None else "",
        "cibr_vs_igv_1m": f"{cibr_vs_igv_1m:.2f}" if cibr_vs_igv_1m is not None else "",
        "cibr_vs_igv_ytd": f"{cibr_vs_igv_ytd:.2f}" if cibr_vs_igv_ytd is not None else "",
        "med_ps": f"{med_ps:.1f}" if med_ps is not None else "",
        "med_fwd_pe": f"{med_fpe:.1f}" if med_fpe is not None else "",
        "med_gross_margin": f"{med_gm:.1f}" if med_gm is not None else "",
        "med_rsi": f"{med_rsi:.1f}" if med_rsi is not None else "",
        "kev_7d": str(kev["count_7d"]) if kev else "",
        "kev_30d": str(kev["count_30d"]) if kev else "",
        "kev_12m_avg": f"{kev['avg_monthly_12m']:.1f}" if kev else "",
        "sec_105_30d": str(len(sec105_30)),
        "real_10y": f"{real_10y:.2f}" if real_10y is not None else "",
        "regime": regime,
        "kev_velocity_raw": f"{kev['velocity_ratio']:.2f}" if kev else "",
        "kev_velocity_adj": f"{kev.get('cluster_velocity', 0):.2f}" if kev else "",
        "kev_fresh_30d": str(kev.get("fresh_30d", "")) if kev else "",
        "kev_edge_30d": str(kev.get("edge_30d", "")) if kev else "",
        "ransom_victims_30d": str(ransomware["count_30d"]) if ransomware else "",
        "ransom_velocity": _f((ransomware or {}).get("velocity"), ".2f", dash=""),
        "sec_801_30d": str(len(sec801_30)),
        "med_sales_growth": _f(u["med_growth"], ".1f", dash=""),
        "med_rule40": _f(u["med_rule40"], ".1f", dash=""),
        "med_evs_to_growth": _f(u["med_evs_to_growth"], ".2f", dash=""),
        "med_tgt_upside": _f(u["med_tgt_upside"], ".1f", dash=""),
        "breadth_50d": _f(u["breadth_50"], ".0f", dash=""),
        "cibr_vs_sma50": _f(cibr_sma50, ".2f", dash=""),
        "pm_score": str(score["total"]),
        "pm_call": score["call"],
    }
    return "\n".join(lines) + "\n", hist_row


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily Institutional Cybersecurity Theme Monitor")
    parser.add_argument("--output", "-o", help="Write Markdown report to file")
    parser.add_argument("--history", default="", help="Optional CSV history path (e.g. data/cybersecurity-history.csv)")
    parser.add_argument("--comps-history", default="", help="Optional per-ticker comps snapshot CSV for revision tracking (e.g. data/cybersecurity-comps-history.csv)")
    parser.add_argument("--ransomware-cache", default="", help="Optional monthly ransomware victim count cache CSV (e.g. data/cybersecurity-ransomware-monthly.csv)")
    parser.add_argument("--chart", default="", help="Optional SVG trend chart path (e.g. data/cybersecurity-trend.svg)")
    parser.add_argument("--chart-url", default="", help="Public SVG URL to embed in Markdown")
    parser.add_argument("--fedwatch-csv", default="data/fedwatch-history.csv", help="Path to fedwatch history CSV for 10Y real yield cross-link")
    parser.add_argument("--positioning-csv", default="data/positioning-history.csv", help="Path to positioning history CSV for macro-veto cross-link")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    hkt_today = (now_utc + dt.timedelta(hours=8)).date()

    etfs, stocks = fetch_cyber_market_data()
    kev = fetch_cisa_kev(hkt_today)
    ransomware = fetch_ransomware(hkt_today, Path(args.ransomware_cache) if args.ransomware_cache else None)
    sec = fetch_sec_cyber_filings(hkt_today, lookback_days=90)
    macro_rates = read_latest_macro_rates(Path(args.fedwatch_csv))
    positioning = read_latest_positioning(Path(args.positioning_csv))
    news = fetch_cyber_news(limit=7)

    revisions: dict[str, dict[str, Any]] = {}
    if args.comps_history and stocks:
        rows = update_comps_history(Path(args.comps_history), hkt_today.isoformat(), stocks)
        revisions = compute_revisions(rows, hkt_today)

    if args.chart:
        render_cyber_svg(kev, etfs, Path(args.chart), ransomware=ransomware)

    md, hist_row = build_markdown(
        etfs=etfs,
        stocks=stocks,
        kev=kev,
        sec=sec,
        macro_rates=macro_rates,
        news=news,
        now_utc=now_utc,
        chart_url=args.chart_url,
        ransomware=ransomware,
        revisions=revisions,
        positioning=positioning,
    )

    if args.history:
        update_history_csv(Path(args.history), hist_row)

    if args.output:
        Path(args.output).write_text(md, encoding="utf-8")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
