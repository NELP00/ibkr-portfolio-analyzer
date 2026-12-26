#!/usr/bin/env python3
"""Daily Institutional Cybersecurity Theme Monitor.

Uses Python 3.12 standard library only (zero external pip dependencies).
Free official public data sources:
  1. Finviz Batch Screener (ETFs + 12-stock Cyber Universe across 4 sub-sectors) ->
       - Theme Relative Strength (CIBR, HACK, BUG vs. IGV Software & QQQ)
       - Sub-sector dispersion, P/S, Fwd P/E, P/FCF, Margins, Short Float, RSI, SMA50/200 & Earnings dates
  2. CISA Official Known Exploited Vulnerabilities (KEV) JSON Catalog (cisa.gov) ->
       - 7D / 30D actively exploited zero-day velocity vs. 12-month monthly baseline, ransomware KEVs & vendor alerts
  3. SEC EDGAR EFTS API (efts.sec.gov) ->
       - Form 8-K Item 1.05 Material Cybersecurity Incident disclosures (30D demand & breach telemetry)
  4. Local Macro Rates Cross-Link (data/fedwatch-history.csv) ->
       - 10Y Real Yield & 10Y Nominal context for high-multiple SaaS/Cyber valuation risk
  5. Google News RSS -> Curated Cybersecurity breaches, CISO spend, AI-security & M&A headlines
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import email.utils
import json
import math
import os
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

CISA_KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
SEC_EFTS_URL = "https://efts.sec.gov/LATEST/search-index"

THEME_ETFS: list[tuple[str, str, str]] = [
    ("CIBR", "First Trust Cyber", "Core Cyber Benchmark"),
    ("HACK", "Amplify Cyber", "Broad Cyber Basket"),
    ("BUG", "Global X Cyber", "Pure-Play Growth Cyber"),
    ("IGV", "iShares Software", "Broad SaaS Benchmark"),
    ("QQQ", "Nasdaq-100", "Tech Beta Benchmark"),
]

# Active 12-stock institutional cybersecurity universe (CYBR omitted post-acquisition)
CYBER_UNIVERSE: list[tuple[str, str, str]] = [
    ("CRWD", "CrowdStrike", "Platform"),
    ("PANW", "Palo Alto Networks", "Platform"),
    ("FTNT", "Fortinet", "Platform"),
    ("CHKP", "Check Point", "Platform"),
    ("ZS", "Zscaler", "Zero-Trust / Edge"),
    ("NET", "Cloudflare", "Zero-Trust / Edge"),
    ("OKTA", "Okta", "Identity & Data"),
    ("RBRK", "Rubrik", "Identity & Data"),
    ("VRNS", "Varonis", "Identity & Data"),
    ("S", "SentinelOne", "Mid-Cap / Exposure"),
    ("QLYS", "Qualys", "Mid-Cap / Exposure"),
    ("TENB", "Tenable", "Mid-Cap / Exposure"),
]

PUBLIC_VENDOR_KEYWORDS: dict[str, str] = {
    "palo alto": "PANW",
    "fortinet": "FTNT",
    "check point": "CHKP",
    "cisco": "CSCO",
    "crowdstrike": "CRWD",
    "zscaler": "ZS",
    "cloudflare": "NET",
    "okta": "OKTA",
    "microsoft": "MSFT",
    "ivanti": "Ivanti (Private)",
    "vmware": "AVGO (VMware)",
}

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
]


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


def _parse_finviz_view(view: str, tickers: list[str]) -> dict[str, dict[str, str]]:
    """Fetch a single Finviz screener view for a homogeneous list (all stocks or all ETFs)."""
    url = f"https://finviz.com/screener.ashx?v={view}&t={','.join(tickers)}"
    html = http_get(url, timeout=18).decode("utf-8", errors="replace")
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


def fetch_cyber_market_data() -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    """Fetch ETF benchmarks (2 calls) and 12 cyber stocks (5 calls) via Finviz batch screener."""
    etf_tickers = [t for t, _, _ in THEME_ETFS]
    stock_tickers = [t for t, _, _ in CYBER_UNIVERSE]

    etfs: dict[str, dict[str, str]] = {}
    for view in ("141", "171"):
        try:
            data = _parse_finviz_view(view, etf_tickers)
            for tk, rec in data.items():
                etfs.setdefault(tk, {}).update({k: v for k, v in rec.items() if v and v != "-"})
        except Exception as exc:
            print(f"[warn] Finviz ETF v={view} failed: {exc}", file=sys.stderr)
        time.sleep(0.35)

    stocks: dict[str, dict[str, str]] = {}
    for view in ("121", "161", "131", "141", "171"):
        try:
            data = _parse_finviz_view(view, stock_tickers)
            for tk, rec in data.items():
                stocks.setdefault(tk, {}).update({k: v for k, v in rec.items() if v and v != "-"})
        except Exception as exc:
            print(f"[warn] Finviz stocks v={view} failed: {exc}", file=sys.stderr)
        time.sleep(0.35)

    return etfs, stocks


def analyze_cisa_kev(vulns: list[dict[str, Any]], ref_date: dt.date) -> dict[str, Any]:
    """Compute 7D/30D KEV velocity, 12-month monthly average & series, ransomware count & vendor hits."""
    v7: list[dict[str, Any]] = []
    v30: list[dict[str, Any]] = []
    monthly_counts: dict[str, int] = {}

    # Prepare last 12 calendar months keys (YYYY-MM)
    months_order: list[str] = []
    y, m = ref_date.year, ref_date.month
    for _ in range(12):
        months_order.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    months_order.reverse()
    for mk in months_order:
        monthly_counts[mk] = 0

    for v in vulns:
        d_raw = str(v.get("dateAdded") or "")[:10]
        try:
            d_obj = dt.date.fromisoformat(d_raw)
        except ValueError:
            continue
        delta = (ref_date - d_obj).days
        if 0 <= delta <= 7:
            v7.append(v)
        if 0 <= delta <= 30:
            v30.append(v)
        mk = d_raw[:7]
        if mk in monthly_counts:
            monthly_counts[mk] += 1

    # Exclude current partial month from 11-month completed baseline if early in month; otherwise use 12m avg
    completed_vals = [monthly_counts[mk] for mk in months_order[:-1]] if ref_date.day < 20 else [monthly_counts[mk] for mk in months_order]
    avg_monthly = round(sum(completed_vals) / len(completed_vals), 1) if completed_vals else 0.0
    velocity_ratio = round(len(v30) / avg_monthly, 2) if avg_monthly > 0 else 1.0

    ransom_30d = sum(1 for v in v30 if str(v.get("knownRansomwareCampaignUse") or "").lower() == "known")

    # Vendor counts & public cyber-vendor exposure alerts over last 30 days
    vendor_counts: dict[str, int] = {}
    cyber_vendor_hits: list[dict[str, str]] = []
    for v in v30:
        vp = str(v.get("vendorProject") or "Unknown").strip()
        vendor_counts[vp] = vendor_counts.get(vp, 0) + 1
        vp_low = vp.lower()
        for kw, ticker_tag in PUBLIC_VENDOR_KEYWORDS.items():
            if kw in vp_low:
                cyber_vendor_hits.append(
                    {
                        "date": str(v.get("dateAdded") or "")[:10],
                        "cve": str(v.get("cveID") or ""),
                        "vendor": vp,
                        "product": str(v.get("product") or ""),
                        "ticker": ticker_tag,
                        "ransomware": str(v.get("knownRansomwareCampaignUse") or "Unknown"),
                    }
                )
                break

    top_vendors = sorted(vendor_counts.items(), key=lambda x: (-x[1], x[0]))[:6]
    recent_kevs = sorted(v30, key=lambda x: str(x.get("dateAdded") or ""), reverse=True)[:5]

    return {
        "total": len(vulns),
        "count_7d": len(v7),
        "count_30d": len(v30),
        "avg_monthly_12m": avg_monthly,
        "velocity_ratio": velocity_ratio,
        "ransom_30d": ransom_30d,
        "monthly_series": [(mk, monthly_counts[mk]) for mk in months_order],
        "top_vendors": top_vendors,
        "cyber_vendor_hits": cyber_vendor_hits,
        "recent_kevs": recent_kevs,
    }


def fetch_cisa_kev(ref_date: dt.date) -> dict[str, Any] | None:
    """Fetch official CISA KEV JSON catalog and compute threat velocity telemetry."""
    try:
        raw = json.loads(http_get(CISA_KEV_URL, timeout=20).decode("utf-8"))
        vulns = raw.get("vulnerabilities") or []
        res = analyze_cisa_kev(vulns, ref_date)
        res["released"] = str(raw.get("dateReleased") or "")[:10]
        return res
    except Exception as exc:
        print(f"[warn] CISA KEV catalog unavailable: {exc}", file=sys.stderr)
        return None


def fetch_sec_item_105_breaches(ref_date: dt.date, lookback_days: int = 30) -> list[dict[str, str]]:
    """Fetch true Form 8-K Item 1.05 Material Cybersecurity Incident filings from SEC EDGAR EFTS."""
    start_dt = (ref_date - dt.timedelta(days=lookback_days)).isoformat()
    q = urllib.parse.urlencode(
        {
            "q": '"Item 1.05"',
            "forms": "8-K",
            "dateRange": "custom",
            "startdt": start_dt,
            "enddt": ref_date.isoformat(),
        }
    )
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    try:
        raw = json.loads(
            http_get(
                f"{SEC_EFTS_URL}?{q}",
                headers={"User-Agent": SEC_USER_AGENT, "Accept": "application/json"},
                timeout=16,
            ).decode("utf-8")
        )
        for hit in (raw.get("hits") or {}).get("hits") or []:
            src = hit.get("_source") or {}
            items = [str(x).strip() for x in (src.get("items") or [])]
            if "1.05" not in items:
                continue
            names = src.get("display_names") or []
            company = str(names[0]).strip() if names else "Unknown Issuer"
            fdate = str(src.get("file_date") or "")[:10]
            adsh = str(src.get("adsh") or "")
            key = f"{fdate}:{company[:35]}"
            if key in seen:
                continue
            seen.add(key)
            ciks = src.get("ciks") or []
            cik_num = str(int(ciks[0])) if ciks and str(ciks[0]).isdigit() else ""
            adsh_clean = adsh.replace("-", "")
            link = (
                f"https://www.sec.gov/Archives/edgar/data/{cik_num}/{adsh_clean}/{adsh}-index.htm"
                if (cik_num and adsh)
                else "https://www.sec.gov/edgar/searchedgar/companysearch"
            )
            out.append({"date": fdate, "company": company, "form": str(src.get("form") or "8-K"), "url": link})
        out.sort(key=lambda x: x["date"], reverse=True)
    except Exception as exc:
        print(f"[warn] SEC EDGAR Item 1.05 query unavailable: {exc}", file=sys.stderr)
    return out


def read_latest_macro_rates(fedwatch_csv: Path) -> dict[str, float | None]:
    """Read latest 10Y Nominal and 10Y Real Yield from data/fedwatch-history.csv if present."""
    if not fedwatch_csv.exists():
        return {"us10y": None, "real_10y": None}
    try:
        with fedwatch_csv.open("r", encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        for r in reversed(rows):
            u10 = _parse_float(r.get("us10y"))
            r10 = _parse_float(r.get("real_10y"))
            if u10 is not None or r10 is not None:
                return {"us10y": u10, "real_10y": r10}
    except Exception:
        pass
    return {"us10y": None, "real_10y": None}


def fetch_cyber_news(limit: int = 7) -> list[dict[str, Any]]:
    """Fetch curated institutional Cybersecurity market, breach, AI-security & M&A headlines."""
    query = '("cybersecurity" OR "CrowdStrike" OR "Palo Alto Networks" OR "Zscaler" OR "Cloudflare") (AI OR breach OR ransomware OR CISO OR earnings OR acquisition OR zero-day) when:7d'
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
            pub_dt = None
            if pub_raw:
                try:
                    parsed = email.utils.parsedate_to_datetime(pub_raw)
                    pub_dt = parsed.astimezone(dt.timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)
                except Exception:
                    pub_dt = None
            norm = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()[:55]
            if title and link and norm not in seen:
                seen.add(norm)
                items.append({"title": title, "link": link, "source": source, "published": pub_dt})
    except Exception as exc:
        print(f"[warn] Cyber news RSS unavailable: {exc}", file=sys.stderr)
    items.sort(key=lambda x: x["published"] or dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc), reverse=True)
    return items[:limit]


def classify_cyber_regime(
    cibr_1m: float | None,
    cibr_vs_igv_1m: float | None,
    cibr_sma200: float | None,
    med_ps: float | None,
    med_rsi: float | None,
    kev_velocity: float | None,
    real_10y: float | None,
) -> tuple[str, str]:
    """Classify the institutional Cybersecurity theme regime & positioning playbook."""
    if (
        (cibr_1m is not None and cibr_1m >= 20.0)
        or (cibr_sma200 is not None and cibr_sma200 >= 20.0)
    ) and ((med_rsi is not None and med_rsi >= 65.0) or (med_ps is not None and med_ps >= 12.0)):
        rate_note = f" while 10Y Real Yield sits at **{real_10y:.2f}%**" if (real_10y is not None and real_10y >= 2.40) else ""
        return (
            "PARABOLIC / CROWDED BREAKOUT",
            f"Powerful institutional rotation into Cyber as an AI-proof software shelter, but short-term stretch is extreme (`CIBR` {cibr_1m:+.1f}% 1M){rate_note}. Avoid chasing extended breakouts; stage entries on 20-DMA pullbacks or pair **Long Cyber Platform Leaders vs. Short Legacy SaaS (`IGV`)**.",
        )
    if (cibr_sma200 is not None and cibr_sma200 < 0.0) or (cibr_vs_igv_1m is not None and cibr_vs_igv_1m <= -5.0):
        return (
            "MULTIPLE COMPRESSION / RISK-OFF",
            "Cyber breaking below 200-DMA or lagging broad software — valuation de-rating / seat-compression pressure active. Focus strictly on high-FCF profitable consolidators (`FTNT`, `CHKP`, `PANW`).",
        )
    if (cibr_vs_igv_1m is not None and cibr_vs_igv_1m >= 4.0) and (cibr_sma200 is None or cibr_sma200 >= 0.0):
        return (
            "AI-SAFE-HAVEN LEADERSHIP",
            "Cybersecurity cleanly outperforming broad software (`IGV`) without extreme overextension — constructive trend to press platform consolidators (`CRWD`, `PANW`, `ZS`, `NET`) and AI-data resilience (`RBRK`).",
        )
    if kev_velocity is not None and kev_velocity >= 1.35:
        return (
            "BREACH-DRIVEN DEMAND SPIKE",
            f"CISA KEV zero-day velocity running **{kev_velocity:.2f}x** 12M baseline — accelerating incident-response & emergency CISO budget catalyst.",
        )
    return (
        "SELECTIVE / PLATFORM DISPERSION",
        "Balanced theme tape without extreme crowding. Favor Rule-of-40 platform consolidators with accelerating gross margins over point-solution laggards.",
    )


def update_history_csv(history_path: Path, row: dict[str, Any]) -> list[dict[str, str]]:
    """Idempotently upsert today's row in data/cybersecurity-history.csv."""
    rows_by_date: dict[str, dict[str, str]] = {}
    if history_path.exists():
        with history_path.open("r", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                d = (r.get("date") or "").strip()
                if d:
                    rows_by_date[d] = {col: str(r.get(col, "")) for col in HISTORY_COLUMNS}

    key = str(row["date"])
    rows_by_date[key] = {col: str(row.get(col, "")) for col in HISTORY_COLUMNS}
    ordered = [rows_by_date[d] for d in sorted(rows_by_date.keys())]

    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HISTORY_COLUMNS)
        writer.writeheader()
        writer.writerows(ordered)
    return ordered


def render_cyber_svg(
    kev: dict[str, Any] | None,
    etfs: dict[str, dict[str, str]],
    out_path: Path,
) -> None:
    """Render a dual-panel dark-theme SVG: Top = 12M CISA KEV Velocity, Bottom = Cyber vs IGV/QQQ 1M & YTD."""
    w, h = 840, 440
    pad_l, pad_r = 56, 28
    pw = w - pad_l - pad_r

    els: list[str] = [
        f'<rect width="{w}" height="{h}" rx="12" fill="#0f172a" />',
        f'<line x1="{pad_l}" y1="216" x2="{w - pad_r}" y2="216" stroke="#1e293b" stroke-width="1" />',
    ]

    # Top Panel: 12-Month CISA KEV Monthly Actively Exploited Zero-Days
    if kev and kev.get("monthly_series"):
        ms = kev["monthly_series"]
        avg_m = kev.get("avg_monthly_12m") or 0.0
        max_v = max([c for _, c in ms] + [avg_m, 10.0])
        y_max = math.ceil((max_v + 5) / 10.0) * 10.0
        y_top, ph = 44, 140
        els.append(
            f'<text x="{pad_l}" y="26" fill="#f8fafc" font-family="system-ui, sans-serif" font-size="13.5" font-weight="700">'
            f'CISA KEV Actively Exploited Zero-Days (12M): 30D={kev["count_30d"]} vs Avg={avg_m:.1f}/mo ({kev["velocity_ratio"]:.2f}x)</text>'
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
            els.append(f'<text x="{w - pad_r}" y="{avg_y - 5:.1f}" fill="#fbbf24" font-size="10" text-anchor="end">12M Avg ({avg_m:.1f})</text>')

    # Bottom Panel: Theme ETF 1M vs YTD Relative Performance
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


def build_markdown(
    etfs: dict[str, dict[str, str]],
    stocks: dict[str, dict[str, str]],
    kev: dict[str, Any] | None,
    sec_breaches: list[dict[str, str]],
    macro_rates: dict[str, float | None],
    news: list[dict[str, Any]],
    now_utc: dt.datetime,
    chart_url: str = "",
) -> tuple[str, dict[str, Any]]:
    hkt = dt.timezone(dt.timedelta(hours=8))
    now_hkt = now_utc.astimezone(hkt)

    cibr = etfs.get("CIBR") or {}
    hack = etfs.get("HACK") or {}
    bug = etfs.get("BUG") or {}
    igv = etfs.get("IGV") or {}
    qqq = etfs.get("QQQ") or {}

    cibr_1m = _parse_float(cibr.get("perf4w"))
    cibr_ytd = _parse_float(cibr.get("perfYtd"))
    cibr_sma200 = _parse_float(cibr.get("sma200"))
    hack_1m = _parse_float(hack.get("perf4w"))
    bug_1m = _parse_float(bug.get("perf4w"))
    igv_1m = _parse_float(igv.get("perf4w"))
    igv_ytd = _parse_float(igv.get("perfYtd"))
    qqq_1m = _parse_float(qqq.get("perf4w"))

    cibr_vs_igv_1m = round(cibr_1m - igv_1m, 2) if (cibr_1m is not None and igv_1m is not None) else None
    cibr_vs_igv_ytd = round(cibr_ytd - igv_ytd, 2) if (cibr_ytd is not None and igv_ytd is not None) else None
    cibr_vs_qqq_1m = round(cibr_1m - qqq_1m, 2) if (cibr_1m is not None and qqq_1m is not None) else None

    # Universe valuation & positioning medians
    ps_vals = [v for tk, _, _ in CYBER_UNIVERSE if (v := _parse_float((stocks.get(tk) or {}).get("PS"))) is not None]
    fpe_vals = [v for tk, _, _ in CYBER_UNIVERSE if (v := _parse_float((stocks.get(tk) or {}).get("forwardPE"))) is not None]
    gm_vals = [v for tk, _, _ in CYBER_UNIVERSE if (v := _parse_float((stocks.get(tk) or {}).get("grossMargin"))) is not None]
    rsi_vals = [v for tk, _, _ in CYBER_UNIVERSE if (v := _parse_float((stocks.get(tk) or {}).get("rsi"))) is not None]
    sf_vals = [v for tk, _, _ in CYBER_UNIVERSE if (v := _parse_float((stocks.get(tk) or {}).get("shortInterestShare"))) is not None]

    med_ps = round(statistics.median(ps_vals), 1) if ps_vals else None
    med_fpe = round(statistics.median(fpe_vals), 1) if fpe_vals else None
    med_gm = round(statistics.median(gm_vals), 1) if gm_vals else None
    med_rsi = round(statistics.median(rsi_vals), 1) if rsi_vals else None
    med_sf = round(statistics.median(sf_vals), 1) if sf_vals else None

    kev_vel = kev["velocity_ratio"] if kev else None
    real_10y = macro_rates.get("real_10y")
    us10y = macro_rates.get("us10y")

    regime, stance = classify_cyber_regime(cibr_1m, cibr_vs_igv_1m, cibr_sma200, med_ps, med_rsi, kev_vel, real_10y)

    lines: list[str] = [
        f"## Cybersecurity Theme Daily Briefing — {now_hkt.strftime('%Y-%m-%d %H:%M HKT')}",
        "",
        f"**Theme Regime: `{regime}`**",
        f"> **Desk Stance:** {stance}",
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
        val_read = (
            "**Rich multiples vs. high real rates — selective entry / pullback discipline**"
            if (med_ps >= 12.0 or (real_10y is not None and real_10y >= 2.50))
            else "Reasonable valuation vs. SaaS growth"
        )
        lines.append(
            f"| **Valuation & Crowding** | Median P/S **{med_ps:.1f}x** · Fwd P/E **{med_fpe:.1f}x** · GM **{med_gm:.1f}%** · RSI **{med_rsi:.0f}** · SI **{med_sf:.1f}%**{rate_txt} | {val_read} |"
            if (med_fpe is not None and med_gm is not None and med_rsi is not None and med_sf is not None)
            else f"| **Valuation & Crowding** | Median P/S **{med_ps:.1f}x**{rate_txt} | {val_read} |"
        )
    if kev:
        v_read = (
            "**Elevated zero-day attack wave — strong CISO budget & IR tailwind**"
            if kev["velocity_ratio"] >= 1.25
            else "Steady baseline federal KEV tempo"
        )
        vendor_hit_note = f" · **{len(kev['cyber_vendor_hits'])} tracked vendor KEV(s)**" if kev["cyber_vendor_hits"] else " · Zero tracked public cyber-vendor KEVs (30D)"
        lines.append(
            f"| **CISA KEV Threat Velocity** | **30D: {kev['count_30d']}** (7D: {kev['count_7d']}) vs. 12M Avg **{kev['avg_monthly_12m']:.1f}/mo** (**{kev['velocity_ratio']:.2f}x**) · Ransomware: {kev['ransom_30d']} | {v_read}{vendor_hit_note} |"
        )
    breach_names = ", ".join(b["company"].split("(")[0].strip()[:22] for b in sec_breaches[:3]) if sec_breaches else "None"
    lines.append(
        f"| **SEC 8-K Item 1.05 Breaches** | **{len(sec_breaches)}** material public-company breach filing(s) (30D) | {breach_names} |"
    )
    lines.append("")

    if chart_url:
        lines.append(f"![Cybersecurity Threat Velocity & Theme Strength]({chart_url})")
        lines.append("")

    # Section 1: Theme ETF Benchmarks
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
    lines.append("")

    # Section 2: Sub-Sector Platformization Summary
    sub_groups: dict[str, list[tuple[str, dict[str, str]]]] = {}
    for tk, _name, sub in CYBER_UNIVERSE:
        if tk in stocks:
            sub_groups.setdefault(sub, []).append((tk, stocks[tk]))

    if sub_groups:
        lines.append("### 2. Sub-Sector Dispersion (Platformization vs. Point Solutions)")
        lines.append("| Sub-Sector | Tickers | Avg 1M | Avg YTD | Med P/S | Med Gross Margin | Med Oper Margin | Sub-Sector Read |")
        lines.append("| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |")
        for sub, members in sub_groups.items():
            m1s = [v for _, r in members if (v := _parse_float(r.get("perf4w"))) is not None]
            ytds = [v for _, r in members if (v := _parse_float(r.get("perfYtd"))) is not None]
            pss = [v for _, r in members if (v := _parse_float(r.get("PS"))) is not None]
            gms = [v for _, r in members if (v := _parse_float(r.get("grossMargin"))) is not None]
            oms = [v for _, r in members if (v := _parse_float(r.get("operMargin"))) is not None]
            a1m = sum(m1s) / len(m1s) if m1s else 0.0
            aytd = sum(ytds) / len(ytds) if ytds else 0.0
            mps = statistics.median(pss) if pss else None
            mgm = statistics.median(gms) if gms else None
            mom = statistics.median(oms) if oms else None
            read = "Leading breakout" if a1m >= 20.0 else ("Solid momentum" if a1m >= 5.0 else "Lagging / value dispersion")
            tks_str = ", ".join(f"`{t}`" for t, _ in members)
            lines.append(
                f"| **{sub}** | {tks_str} | **{a1m:+.1f}%** | **{aytd:+.1f}%** | {f'{mps:.1f}x' if mps else '—'} | {f'{mgm:.1f}%' if mgm else '—'} | {f'{mom:+.1f}%' if mom is not None else '—'} | {read} |"
            )
        lines.append("")

    # Section 3: Full 12-Stock Institutional Comps & Positioning Sheet
    lines.append("### 3. Institutional Cybersecurity Comps, Valuation & Positioning Sheet")
    lines.append("| Ticker | Sub-Sector | Mkt Cap | Price (1M / YTD) | vs 200D | P/S | Fwd P/E | P/FCF | GM / OM | Short Flt | RSI | Earnings |")
    lines.append("| :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |")
    for tk, name, sub in CYBER_UNIVERSE:
        r = stocks.get(tk)
        if not r:
            continue
        gm_s = r.get("grossMargin", "—")
        om_s = r.get("operMargin", "—")
        lines.append(
            f"| **`{tk}`** | {sub} | {r.get('marketCap', '—')} | **${r.get('price', '—')}** ({r.get('perf4w', '—')} / {r.get('perfYtd', '—')}) | {r.get('sma200', '—')} | **{r.get('PS', '—')}** | {r.get('forwardPE', '—')} | {r.get('PFCF', '—')} | {gm_s} / {om_s} | {r.get('shortInterestShare', '—')} | {r.get('rsi', '—')} | {r.get('earningsDate', '—')} |"
        )
    lines.append("")
    lines.append("_Note: `CYBR` (CyberArk) omitted following acquisition consolidation; `RBRK` (Rubrik) tracks AI data-security / cyber resilience._")
    lines.append("")

    # Section 4: Real-World Threat & Demand Telemetry (CISA KEV + SEC Item 1.05)
    lines.append("### 4. Real-World Cyber Threat & Breach Demand Telemetry (CISA KEV & SEC Item 1.05)")
    if kev:
        top_v_str = ", ".join(f"**{v}** ({c})" for v, c in kev["top_vendors"]) if kev["top_vendors"] else "—"
        lines.append(f"- **CISA KEV Catalog (`{kev.get('released', '')}`):** **{kev['count_30d']}** actively exploited zero-days in last 30D (**{kev['count_7d']}** in 7D) vs. 12M baseline **{kev['avg_monthly_12m']:.1f}/mo** (**{kev['velocity_ratio']:.2f}x**). Top targeted vendors (30D): {top_v_str}.")
        if kev["cyber_vendor_hits"]:
            lines.append("- **Tracked Enterprise / Cyber Vendor KEV Exposure (30D):**")
            for h in kev["cyber_vendor_hits"][:6]:
                lines.append(f"  - `{h['date']}` **{h['ticker']}** (`{h['cve']}`): {h['vendor']} {h['product']} _(Ransomware: {h['ransomware']})_")
        if kev["recent_kevs"]:
            lines.append("- **Latest CISA KEV Additions:**")
            for v in kev["recent_kevs"][:4]:
                lines.append(f"  - `{v.get('dateAdded')}` **`{v.get('cveID')}`** — {v.get('vendorProject')} {v.get('product')}: {str(v.get('vulnerabilityName') or '')[:95]}")
    else:
        lines.append("- _CISA KEV catalog temporarily unavailable._")

    if sec_breaches:
        lines.append(f"- **SEC Form 8-K Item 1.05 Material Cyber Incident Disclosures (30D — {len(sec_breaches)} filings):**")
        for b in sec_breaches[:5]:
            lines.append(f"  - `{b['date']}` [{b['company']}]({b['url']}) — `{b['form']}` Item 1.05")
    else:
        lines.append("- **SEC Form 8-K Item 1.05 (30D):** 0 material public-company breach disclosures found.")
    lines.append("")

    # Section 5: Curated Headlines
    lines.append("### 5. Top Cybersecurity Market, AI-Security & Breach Headlines (7d)")
    if news:
        for item in news:
            ts = item["published"].astimezone(hkt).strftime("%b %d") if item["published"] else ""
            title_safe = item["title"].replace("[", "(").replace("]", ")")
            lines.append(f"- `{ts}` [{title_safe}]({item['link']}) — _{item['source']}_")
    else:
        lines.append("_No recent cybersecurity headlines found._")

    lines.append("")
    lines.append("---")
    lines.append("_Automated daily monitor via GitHub Actions (`scripts/monitor_cybersecurity.py`). Sources: Finviz Batch Screener (ETFs & 12-stock comps), CISA Official KEV Catalog (`cisa.gov`), SEC EDGAR EFTS (`8-K Item 1.05`), `data/fedwatch-history.csv`, Google News RSS._")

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
        "sec_105_30d": str(len(sec_breaches)),
        "real_10y": f"{real_10y:.2f}" if real_10y is not None else "",
        "regime": regime,
    }
    return "\n".join(lines) + "\n", hist_row


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily Institutional Cybersecurity Theme Monitor")
    parser.add_argument("--output", "-o", help="Write Markdown report to file")
    parser.add_argument("--history", default="", help="Optional CSV history path (e.g. data/cybersecurity-history.csv)")
    parser.add_argument("--chart", default="", help="Optional SVG trend chart path (e.g. data/cybersecurity-trend.svg)")
    parser.add_argument("--chart-url", default="", help="Public SVG URL to embed in Markdown")
    parser.add_argument("--fedwatch-csv", default="data/fedwatch-history.csv", help="Path to fedwatch history CSV for 10Y real yield cross-link")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    hkt_today = (now_utc + dt.timedelta(hours=8)).date()

    etfs, stocks = fetch_cyber_market_data()
    kev = fetch_cisa_kev(hkt_today)
    sec_breaches = fetch_sec_item_105_breaches(hkt_today, lookback_days=30)
    macro_rates = read_latest_macro_rates(Path(args.fedwatch_csv))
    news = fetch_cyber_news(limit=7)

    if args.chart:
        render_cyber_svg(kev, etfs, Path(args.chart))

    md, hist_row = build_markdown(
        etfs=etfs,
        stocks=stocks,
        kev=kev,
        sec_breaches=sec_breaches,
        macro_rates=macro_rates,
        news=news,
        now_utc=now_utc,
        chart_url=args.chart_url,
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
