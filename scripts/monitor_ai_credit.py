#!/usr/bin/env python3
"""
Daily AI Credit Stress Monitor (ORCL, CRWV & AI Hyperscaler/Semi 5Y CDS)

Fetches daily 5-year CDS settlement spreads for Oracle (ORCL), CoreWeave (CRWV),
and AI/Tech credit peers from Gloom Data public credit pages, appends to a
historical CSV, generates a dual-axis SVG trend chart, pulls recent AI credit
news headlines via Google News RSS, and writes a Markdown briefing.

Zero external dependencies (Python 3.12 stdlib only).
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import math
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Optional, Tuple

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

GLOOM_URLS = {
    "ORCL": "https://gloom.sh/credit/oracle-cds",
    "CRWV": "https://gloom.sh/credit/coreweave-cds",
    "META": "https://gloom.sh/credit/meta-cds",
    "GOOG": "https://gloom.sh/credit/alphabet-cds",
    "MSFT": "https://gloom.sh/credit/microsoft-cds",
}

HISTORY_FIELDS = [
    "date",
    "orcl_5y_bp",
    "crwv_5y_bp",
    "sftby_5y_bp",
    "nvda_5y_bp",
    "avgo_5y_bp",
    "meta_5y_bp",
    "goog_5y_bp",
    "msft_5y_bp",
]

PEER_NAME_MAP = {
    "coreweave": ("CRWV", "CoreWeave", "Neocloud"),
    "softbank": ("SFTBY", "SoftBank", "AI HoldCo"),
    "oracle": ("ORCL", "Oracle", "AI Cloud / DB"),
    "broadcom": ("AVGO", "Broadcom", "AI Semis"),
    "intel": ("INTC", "Intel", "Semis"),
    "nvidia": ("NVDA", "NVIDIA", "AI Semis"),
    "meta": ("META", "Meta", "Hyperscaler"),
    "alphabet": ("GOOGL", "Alphabet", "Hyperscaler"),
    "amazon": ("AMZN", "Amazon", "Hyperscaler"),
    "apple": ("AAPL", "Apple", "Big Tech"),
    "microsoft": ("MSFT", "Microsoft", "Hyperscaler"),
}


class SimpleTableParser(HTMLParser):
    """Extract all HTML <table> elements as lists of rows of stripped strings."""

    def __init__(self) -> None:
        super().__init__()
        self._in_table = False
        self._in_row = False
        self._in_cell = False
        self.tables: List[List[List[str]]] = []
        self._cur_table: List[List[str]] = []
        self._cur_row: List[str] = []
        self._cur_cell: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t == "table":
            self._in_table = True
            self._cur_table = []
        elif t == "tr" and self._in_table:
            self._in_row = True
            self._cur_row = []
        elif t in ("td", "th") and self._in_row:
            self._in_cell = True
            self._cur_cell = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("td", "th") and self._in_cell:
            self._in_cell = False
            self._cur_row.append(" ".join("".join(self._cur_cell).split()))
        elif t == "tr" and self._in_row:
            self._in_row = False
            if self._cur_row:
                self._cur_table.append(self._cur_row)
        elif t == "table" and self._in_table:
            self._in_table = False
            if self._cur_table:
                self.tables.append(self._cur_table)

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cur_cell.append(data)


def http_get(url: str, timeout: int = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def parse_float(val: str) -> Optional[float]:
    if not val:
        return None
    cleaned = val.replace(",", "").replace("bp", "").replace("%", "").strip()
    m = re.search(r"[+-]?\d+(?:\.\d+)?", cleaned)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def parse_gloom_date(raw: str) -> Optional[str]:
    raw = raw.strip()
    for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def implied_5y_default_prob(spread_bp: float, recovery: float = 0.40) -> float:
    """Standard reduced-form 5Y cumulative default probability (40% recovery)."""
    if spread_bp <= 0:
        return 0.0
    hazard = (spread_bp / 10000.0) / (1.0 - recovery)
    return (1.0 - math.exp(-5.0 * hazard)) * 100.0


def fmt_bp(val: Optional[float]) -> str:
    if val is None:
        return "—"
    return f"{val:,.1f} bp"


def fmt_chg(val: Optional[float]) -> str:
    if val is None:
        return "—"
    sign = "+" if val > 0 else ""
    return f"{sign}{val:,.1f} bp"


def fetch_gloom_cds(ticker: str) -> Dict:
    """Fetch and parse daily history and peer comparison table from Gloom."""
    url = GLOOM_URLS[ticker]
    raw_html = http_get(url)
    parser = SimpleTableParser()
    parser.feed(raw_html)

    daily: Dict[str, Dict] = {}
    peers: List[Dict] = []

    for table in parser.tables:
        if not table or len(table) < 2:
            continue
        header = [h.lower() for h in table[0]]
        if len(header) >= 3 and "date" in header[0] and "spread" in header[1]:
            for row in table[1:]:
                if len(row) < 3:
                    continue
                iso = parse_gloom_date(row[0])
                spread = parse_float(row[1])
                chg = parse_float(row[2])
                trades = int(parse_float(row[3]) or 0) if len(row) > 3 else 0
                if iso and spread is not None:
                    daily[iso] = {
                        "date": iso,
                        "spread_bp": spread,
                        "change_bp": chg,
                        "trades": trades,
                    }
        elif len(header) >= 4 and "company" in header[0] and "5y cds" in header[1]:
            for row in table[1:]:
                if len(row) < 4:
                    continue
                name_raw = re.sub(r"\s+CDS\s*$", "", row[0], flags=re.I).strip()
                key = name_raw.lower().split("(")[0].strip()
                meta = PEER_NAME_MAP.get(key)
                if not meta:
                    continue
                tkr, display_name, sector = meta
                peers.append(
                    {
                        "ticker": tkr,
                        "name": display_name,
                        "sector": sector,
                        "spread_bp": parse_float(row[1]),
                        "chg_1w": parse_float(row[2]),
                        "chg_1m": parse_float(row[3]),
                    }
                )

    sorted_dates = sorted(daily.keys())
    latest = daily[sorted_dates[-1]] if sorted_dates else None
    return {
        "ticker": ticker,
        "url": url,
        "daily": daily,
        "sorted_dates": sorted_dates,
        "latest": latest,
        "peers": peers,
    }


def fetch_credit_news(limit: int = 6) -> List[Dict[str, str]]:
    """Fetch recent Oracle / CoreWeave AI credit headlines from Google News RSS."""
    query = '("Oracle" OR "CoreWeave") (CDS OR "credit default" OR bond OR debt OR Moody OR "S&P" OR SPV OR financing)'
    url = (
        "https://news.google.com/rss/search?"
        + urllib.parse.urlencode({"q": f"{query} when:7d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
    )
    items: List[Dict[str, str]] = []
    seen: set[str] = set()
    try:
        xml_text = http_get(url, timeout=15)
        root = ET.fromstring(xml_text)
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            source_el = item.find("source")
            source = (source_el.text or "").strip() if source_el is not None else ""
            if not title or not link:
                continue
            # Strip trailing " - Source" from Google News titles
            if source and title.endswith(f" - {source}"):
                title = title[: -(len(source) + 3)].strip()
            norm = re.sub(r"[^a-z0-9]+", "", title.lower())[:50]
            if norm in seen:
                continue
            seen.add(norm)
            pub_short = ""
            if pub:
                try:
                    dt_obj = dt.datetime.strptime(pub[:25].strip(), "%a, %d %b %Y %H:%M:%S")
                    pub_short = dt_obj.strftime("%b %d")
                except ValueError:
                    pub_short = pub[:16]
            items.append(
                {
                    "title": title,
                    "link": link,
                    "source": source or "News",
                    "date": pub_short,
                }
            )
            if len(items) >= limit:
                break
    except Exception as exc:
        print(f"[warn] Google News RSS fetch failed: {exc}", file=sys.stderr)
    return items


def load_history(path: Path) -> Dict[str, Dict[str, str]]:
    rows: Dict[str, Dict[str, str]] = {}
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            d = (r.get("date") or "").strip()
            if d:
                rows[d] = {k: (r.get(k) or "").strip() for k in HISTORY_FIELDS}
    return rows


def save_history(path: Path, rows: Dict[str, Dict[str, str]]) -> List[Dict[str, str]]:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = [rows[d] for d in sorted(rows.keys())]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HISTORY_FIELDS)
        writer.writeheader()
        for r in ordered:
            writer.writerow(r)
    return ordered


def generate_svg_chart(history: List[Dict[str, str]], out_path: Path) -> None:
    """Render a dual-axis SVG chart: CRWV (right axis) vs ORCL, META, GOOG, MSFT (left axis)."""
    pts = []
    for r in history[-60:]:
        o = parse_float(r.get("orcl_5y_bp", ""))
        c = parse_float(r.get("crwv_5y_bp", ""))
        m = parse_float(r.get("meta_5y_bp", ""))
        g = parse_float(r.get("goog_5y_bp", ""))
        ms = parse_float(r.get("msft_5y_bp", ""))
        if any(v is not None for v in (o, c, m, g, ms)):
            pts.append({"date": r["date"], "orcl": o, "crwv": c, "meta": m, "goog": g, "msft": ms})

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if len(pts) < 2:
        out_path.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="880" height="220">'
            '<rect width="880" height="220" rx="12" fill="#0f172a"/>'
            '<text x="440" y="115" text-anchor="middle" fill="#94a3b8" font-family="sans-serif" font-size="14">'
            'Collecting AI Credit CDS history (need >= 2 data points)</text></svg>',
            encoding="utf-8",
        )
        return

    W, H = 900, 405
    ml, mr, mt, mb = 60, 225, 74, 48
    pw = W - ml - mr
    ph = H - mt - mb

    left_vals = [
        p[k] for p in pts for k in ("orcl", "meta", "goog", "msft") if p[k] is not None
    ]
    crwv_vals = [p["crwv"] for p in pts if p["crwv"] is not None]

    l_min = 0.0
    l_max = math.ceil((max(left_vals) + 35) / 50.0) * 50.0 if left_vals else 450.0
    if l_max < 200.0:
        l_max = 200.0

    c_min = max(0.0, math.floor((min(crwv_vals) - 50) / 50.0) * 50.0) if crwv_vals else 900.0
    c_max = math.ceil((max(crwv_vals) + 60) / 50.0) * 50.0 if crwv_vals else 1500.0
    if c_max <= c_min:
        c_max = c_min + 100.0

    def x_at(i: int) -> float:
        return ml + (i / (len(pts) - 1)) * pw

    def y_left(v: float) -> float:
        return mt + ph - ((v - l_min) / (l_max - l_min)) * ph

    def y_crwv(v: float) -> float:
        return mt + ph - ((v - c_min) / (c_max - c_min)) * ph

    def build_path(key: str, y_fn) -> str:
        segs = []
        for i, p in enumerate(pts):
            if p[key] is None:
                continue
            cmd = "M" if not segs else "L"
            segs.append(f"{cmd}{x_at(i):.1f},{y_fn(p[key]):.1f}")
        return " ".join(segs)

    left_series = [
        ("orcl", "ORCL", "#38bdf8", 2.5),
        ("meta", "META", "#a78bfa", 2.2),
        ("goog", "GOOG", "#34d399", 2.2),
        ("msft", "MSFT", "#fbbf24", 2.2),
    ]

    latest_val = {
        k: next((p[k] for p in reversed(pts) if p[k] is not None), None)
        for k in ("crwv", "orcl", "meta", "goog", "msft")
    }
    peak_orcl = max((p for p in pts if p["orcl"] is not None), key=lambda x: x["orcl"], default=None)
    peak_crwv = max((p for p in pts if p["crwv"] is not None), key=lambda x: x["crwv"], default=None)

    plot_right = ml + pw
    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        '<defs>',
        '  <linearGradient id="bgGrad" x1="0" y1="0" x2="0" y2="1">',
        '    <stop offset="0%" stop-color="#0f172a"/>',
        '    <stop offset="100%" stop-color="#0b1220"/>',
        '  </linearGradient>',
        '</defs>',
        f'<rect width="{W}" height="{H}" rx="12" fill="url(#bgGrad)" stroke="#1e293b" stroke-width="1"/>',
        '<text x="24" y="26" fill="#f8fafc" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif" font-size="15" font-weight="700">AI Credit Stress — 5-Year CDS: Neocloud vs. ORCL vs. Hyperscalers</text>',
        f'<text x="24" y="43" fill="#94a3b8" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif" font-size="11">Window: {pts[0]["date"]} to {pts[-1]["date"]} ({len(pts)} sessions) · Dual Axis (bp)</text>',
    ]

    # Grid lines & dual Y-axis ticks
    ticks = 4
    for t in range(ticks + 1):
        frac = t / ticks
        y = mt + ph - frac * ph
        lv = l_min + frac * (l_max - l_min)
        cv = c_min + frac * (c_max - c_min)
        dash = "" if t == 0 else ' stroke-dasharray="3,4"'
        lines.append(f'<line x1="{ml}" y1="{y:.1f}" x2="{plot_right}" y2="{y:.1f}" stroke="#1e293b" stroke-width="1"{dash}/>')
        lines.append(f'<text x="{ml - 8}" y="{y + 4:.1f}" text-anchor="end" fill="#94a3b8" font-family="ui-monospace,SFMono-Regular,monospace" font-size="11">{lv:,.0f}</text>')
        lines.append(f'<text x="{plot_right + 8}" y="{y + 4:.1f}" text-anchor="start" fill="#f97316" font-family="ui-monospace,SFMono-Regular,monospace" font-size="11">{cv:,.0f}</text>')

    # Axis headers (aligned cleanly inside plot bounds, well below subtitle)
    lines.append(f'<text x="{ml}" y="{mt - 10}" text-anchor="start" fill="#94a3b8" font-family="sans-serif" font-size="10" font-weight="600">LEFT AXIS: ORCL / META / GOOG / MSFT (bp)</text>')
    lines.append(f'<text x="{plot_right}" y="{mt - 10}" text-anchor="end" fill="#f97316" font-family="sans-serif" font-size="10" font-weight="600">RIGHT AXIS: CRWV (bp)</text>')

    # X-axis labels
    step = max(1, len(pts) // 5)
    for i, p in enumerate(pts):
        if i % step == 0 or i == len(pts) - 1:
            lbl = dt.datetime.strptime(p["date"], "%Y-%m-%d").strftime("%b %d")
            lines.append(
                f'<text x="{x_at(i):.1f}" y="{H - 18}" text-anchor="middle" fill="#94a3b8" font-family="sans-serif" font-size="11">{lbl}</text>'
            )

    # Left-axis paths (ORCL, META, GOOG, MSFT)
    for key, _lbl, color, sw in left_series:
        dpath = build_path(key, y_left)
        if dpath:
            lines.append(f'<path d="{dpath}" fill="none" stroke="{color}" stroke-width="{sw}" stroke-linejoin="round" stroke-linecap="round"/>')
            last_pt = next((p for p in reversed(pts) if p[key] is not None), None)
            if last_pt:
                idx = pts.index(last_pt)
                lines.append(f'<circle cx="{x_at(idx):.1f}" cy="{y_left(last_pt[key]):.1f}" r="3.8" fill="{color}" stroke="#f8fafc" stroke-width="1.2"/>')

    # Right-axis path (CRWV, dashed orange so visually distinct from left-axis group)
    crwv_path = build_path("crwv", y_crwv)
    if crwv_path:
        lines.append(f'<path d="{crwv_path}" fill="none" stroke="#f97316" stroke-width="2.6" stroke-dasharray="6,3" stroke-linejoin="round" stroke-linecap="round"/>')
        last_c = next((p for p in reversed(pts) if p["crwv"] is not None), None)
        if last_c:
            idx = pts.index(last_c)
            lines.append(f'<circle cx="{x_at(idx):.1f}" cy="{y_crwv(last_c["crwv"]):.1f}" r="4.2" fill="#f97316" stroke="#f8fafc" stroke-width="1.3"/>')

    # Peak annotations for ORCL & CRWV (clamped cleanly inside plot area)
    for i, p in enumerate(pts):
        if peak_orcl and p["date"] == peak_orcl["date"] and p["orcl"] is not None:
            x, y = x_at(i), y_left(p["orcl"])
            ly_lbl = max(mt + 12, y - 9)
            lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.2" fill="#38bdf8" stroke="#0f172a" stroke-width="1.4"/>')
            lines.append(f'<text x="{x:.1f}" y="{ly_lbl:.1f}" text-anchor="middle" fill="#7dd3fc" font-family="ui-monospace,monospace" font-size="10" font-weight="700">ORCL {p["orcl"]:.1f}</text>')
        if peak_crwv and p["date"] == peak_crwv["date"] and p["crwv"] is not None:
            x, y = x_at(i), y_crwv(p["crwv"])
            ly_lbl = max(mt + 12, y - 9)
            lx_lbl = max(ml + 42, x + 12)
            lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.2" fill="#f97316" stroke="#0f172a" stroke-width="1.4"/>')
            lines.append(f'<text x="{lx_lbl:.1f}" y="{ly_lbl:.1f}" text-anchor="middle" fill="#fdba74" font-family="ui-monospace,monospace" font-size="10" font-weight="700">CRWV {p["crwv"]:,.1f}</text>')

    # Right-hand legend panel
    lx = plot_right + 62
    ly = mt + 12
    lines.append(f'<text x="{lx}" y="{ly}" fill="#f97316" font-family="sans-serif" font-size="10" font-weight="700">NEOCLOUD (RIGHT AXIS)</text>')
    lines.append(f'<line x1="{lx}" y1="{ly + 18}" x2="{lx + 18}" y2="{ly + 18}" stroke="#f97316" stroke-width="2.6" stroke-dasharray="5,3"/>')
    lines.append(f'<text x="{lx + 24}" y="{ly + 22}" fill="#f8fafc" font-family="sans-serif" font-size="12" font-weight="700">CRWV</text>')
    lines.append(f'<text x="{W - 18}" y="{ly + 22}" text-anchor="end" fill="#fdba74" font-family="ui-monospace,monospace" font-size="12" font-weight="700">{fmt_bp(latest_val["crwv"])}</text>')

    ly2 = ly + 56
    lines.append(f'<text x="{lx}" y="{ly2}" fill="#94a3b8" font-family="sans-serif" font-size="10" font-weight="700">ORCL &amp; HYPERSCALERS (LEFT)</text>')
    for idx, (key, lbl, color, _sw) in enumerate(left_series):
        row_y = ly2 + 22 + idx * 28
        lines.append(f'<line x1="{lx}" y1="{row_y}" x2="{lx + 18}" y2="{row_y}" stroke="{color}" stroke-width="2.6"/>')
        lines.append(f'<text x="{lx + 24}" y="{row_y + 4}" fill="#f8fafc" font-family="sans-serif" font-size="12" font-weight="600">{lbl}</text>')
        lines.append(f'<text x="{W - 18}" y="{row_y + 4}" text-anchor="end" fill="#cbd5e1" font-family="ui-monospace,monospace" font-size="12">{fmt_bp(latest_val[key])}</text>')

    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def classify_regime(orcl_bp: Optional[float], crwv_bp: Optional[float]) -> Tuple[str, str]:
    o = orcl_bp or 0.0
    c = crwv_bp or 0.0
    if o >= 400 or c >= 1300:
        return "ACUTE STRESS", "Both or either name is in acute AI debt-stress territory (ORCL >= 400 bp or CRWV >= 1,300 bp). Watch for neocloud multiple compression."
    if o >= 300 or c >= 1000:
        return "ELEVATED", "Credit spreads remain elevated vs. 2025 norms (ORCL 300–400 bp / CRWV 1,000–1,300 bp), though off peak stress if tightening."
    return "NORMALIZING", "AI credit spreads have cooled below key stress thresholds (ORCL < 300 bp and CRWV < 1,000 bp) — constructive for AI infrastructure multiples."


def build_markdown(
    series_map: Dict[str, Dict],
    peers: List[Dict],
    news: List[Dict[str, str]],
    chart_url: str,
) -> str:
    now_utc = dt.datetime.now(dt.timezone.utc)
    now_hkt = now_utc + dt.timedelta(hours=8)

    orcl_data = series_map["ORCL"]
    crwv_data = series_map["CRWV"]
    meta_data = series_map["META"]
    goog_data = series_map["GOOG"]
    msft_data = series_map["MSFT"]

    o_latest = orcl_data["latest"] or {}
    c_latest = crwv_data["latest"] or {}
    o_bp = o_latest.get("spread_bp")
    c_bp = c_latest.get("spread_bp")

    peer_by_tkr = {p["ticker"]: p for p in peers}
    o_peer = peer_by_tkr.get("ORCL", {})
    c_peer = peer_by_tkr.get("CRWV", {})

    regime, regime_note = classify_regime(o_bp, c_bp)

    o_pd = f"{implied_5y_default_prob(o_bp):.1f}%" if o_bp is not None else "—"
    c_pd = f"{implied_5y_default_prob(c_bp):.1f}%" if c_bp is not None else "—"

    lines: List[str] = [
        f"## AI Credit Stress Daily Monitor — {now_hkt.strftime('%Y-%m-%d')} (06:30 HKT)",
        "",
        f"> **Stress Regime: `{regime}`** — {regime_note}",
        "",
        "### Core AI Credit Barometers (5-Year CDS)",
        "",
        "| Issuer | Latest 5Y CDS | 1D Change | 1W Change | 1M Change | Implied 5Y Default* | Latest Print |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | :--- |",
        f"| **Oracle (`ORCL`)** | **{fmt_bp(o_bp)}** | {fmt_chg(o_latest.get('change_bp'))} | **{fmt_chg(o_peer.get('chg_1w'))}** | {fmt_chg(o_peer.get('chg_1m'))} | **{o_pd}** | {o_latest.get('date', '—')} |",
        f"| **CoreWeave (`CRWV`)** | **{fmt_bp(c_bp)}** | {fmt_chg(c_latest.get('change_bp'))} | **{fmt_chg(c_peer.get('chg_1w'))}** | {fmt_chg(c_peer.get('chg_1m'))} | **{c_pd}** | {c_latest.get('date', '—')} |",
        "",
        "_*Implied 5-year cumulative default probability from spread assuming standard 40% recovery rate._",
        "",
    ]

    if chart_url:
        lines += [
            "### 5-Year CDS Trend (CRWV vs. ORCL vs. Hyperscalers: META, GOOG, MSFT)",
            "",
            f"![AI Credit Stress 5Y CDS Trend]({chart_url})",
            "",
        ]

    # Peer comparison table
    if peers:
        lines += [
            "### AI & Tech Credit Peer Comparison (5Y CDS)",
            "",
            "| Issuer | Sector | 5Y CDS | 1W Change | 1M Change | Implied 5Y Default |",
            "| :--- | :--- | ---: | ---: | ---: | ---: |",
        ]
        for p in peers:
            pd_str = f"{implied_5y_default_prob(p['spread_bp']):.1f}%" if p["spread_bp"] is not None else "—"
            lines.append(
                f"| **{p['name']}** (`{p['ticker']}`) | {p['sector']} | **{fmt_bp(p['spread_bp'])}** | {fmt_chg(p['chg_1w'])} | {fmt_chg(p['chg_1m'])} | {pd_str} |"
            )
        lines.append("")

    # Last 7 trading sessions table across all 5 tracked issuers
    all_dates = sorted(
        set(orcl_data["sorted_dates"]) | set(crwv_data["sorted_dates"]),
        reverse=True,
    )[:7]
    if all_dates:
        lines += [
            "### Recent 7-Session Settlement Tape (5Y CDS, bp)",
            "",
            "| Date | CRWV | ORCL | META | GOOG | MSFT |",
            "| :--- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for d in all_dates:
            vals = []
            for ds in (crwv_data, orcl_data, meta_data, goog_data, msft_data):
                row = ds["daily"].get(d)
                vals.append(fmt_bp(row["spread_bp"]) if row else "—")
            lines.append(f"| {d} | {vals[0]} | {vals[1]} | {vals[2]} | {vals[3]} | {vals[4]} |")
        lines.append("")

    # Portfolio read-across
    lines += [
        "### Portfolio Read-Across (`NBIS`, `EROC`, `BE`)",
        "",
        "- **Neocloud vs. Hyperscaler Spread (`NBIS`):** `CRWV` (~1,150+ bp) trades >10x–25x wider than hyperscalers (`META`/`GOOG`/`MSFT` at 43–106 bp), showing credit stress is concentrated in leveraged balance sheets rather than AI demand itself. Tightening in `CRWV` below **1,000 bp** removes neocloud multiple overhang.",
        "- **AI Data Center & Power Offtakers (`BE`, `EROC`):** `ORCL` (~356 bp) trades 3x–8x wider than hyperscaler peers (`META`/`GOOG`/`MSFT`). Watch **300 bp** (normalization) vs. **400 bp** (acute fallen-angel stress).",
        "",
    ]

    # Credit News & Catalysts
    lines += ["### Recent AI Credit & Debt Headlines (7d)", ""]
    if news:
        for item in news:
            title_safe = item["title"].replace("[", "(").replace("]", ")")
            date_prefix = f"`{item['date']}` " if item["date"] else ""
            lines.append(f"- {date_prefix}[{title_safe}]({item['link']}) — _{item['source']}_")
    else:
        lines.append("- _No new AI credit headlines fetched in the last 7 days._")

    lines += [
        "",
        f"_Generated at {now_utc.strftime('%Y-%m-%d %H:%M UTC')} · Source: [Gloom Data]({GLOOM_URLS['ORCL']}) (ORCL, CRWV, META, GOOG, MSFT), Google News RSS._",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Daily AI Credit Stress Monitor")
    ap.add_argument("--output", default="ai-credit-digest.md", help="Output markdown path")
    ap.add_argument("--history", default="data/ai-credit-history.csv", help="History CSV path")
    ap.add_argument("--chart", default="data/ai-credit-trend.svg", help="Output SVG chart path")
    ap.add_argument("--chart-url", default="", help="Public URL to embed SVG chart in markdown")
    args = ap.parse_args()

    series_map = {tkr: fetch_gloom_cds(tkr) for tkr in ("ORCL", "CRWV", "META", "GOOG", "MSFT")}

    peers = series_map["CRWV"]["peers"] or series_map["ORCL"]["peers"]
    peer_by_tkr = {p["ticker"]: p for p in peers}

    # Merge all 5 daily histories into CSV
    history_path = Path(args.history)
    rows = load_history(history_path)

    all_dates = sorted(
        set().union(*(ds["sorted_dates"] for ds in series_map.values()))
    )
    field_map = {
        "ORCL": "orcl_5y_bp",
        "CRWV": "crwv_5y_bp",
        "META": "meta_5y_bp",
        "GOOG": "goog_5y_bp",
        "MSFT": "msft_5y_bp",
    }
    for d in all_dates:
        rec = rows.get(d, {k: "" for k in HISTORY_FIELDS})
        rec["date"] = d
        for tkr, col in field_map.items():
            if d in series_map[tkr]["daily"]:
                rec[col] = f"{series_map[tkr]['daily'][d]['spread_bp']:.1f}"
        rows[d] = rec

    # Attach latest peer snapshot for remaining non-charted peers onto the most recent date
    if all_dates:
        latest_d = all_dates[-1]
        rec = rows[latest_d]
        for tkr, field in [
            ("SFTBY", "sftby_5y_bp"),
            ("NVDA", "nvda_5y_bp"),
            ("AVGO", "avgo_5y_bp"),
        ]:
            if tkr in peer_by_tkr and peer_by_tkr[tkr]["spread_bp"] is not None:
                rec[field] = f"{peer_by_tkr[tkr]['spread_bp']:.1f}"
        rows[latest_d] = rec

    ordered_history = save_history(history_path, rows)
    generate_svg_chart(ordered_history, Path(args.chart))

    news = fetch_credit_news(limit=6)
    md = build_markdown(series_map, peers, news, args.chart_url)
    Path(args.output).write_text(md, encoding="utf-8")

    summary_str = " | ".join(
        f"{t}={fmt_bp(series_map[t]['latest']['spread_bp'] if series_map[t]['latest'] else None)}"
        for t in ("CRWV", "ORCL", "META", "GOOG", "MSFT")
    )
    print(f"OK: {summary_str} | history_rows={len(ordered_history)} | news={len(news)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
