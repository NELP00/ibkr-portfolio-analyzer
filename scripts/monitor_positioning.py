#!/usr/bin/env python3
"""Daily Systematic Flows & Institutional Positioning Monitor (CTAs, Vol-Control & Hedge Funds).

Uses Python 3.12 standard library only (zero external pip dependencies).
Free public data sources:
  1. CBOE Official Daily CSVs (VIX & VIX3M) -> Vol-Control term structure & 60-session trend SVG
  2. Finviz Quote Pages (SPY, QQQ, IWM, TLT, DBMF) -> CTA 20/50/200-DMA trigger prices & trend scores
  3. CFTC Public Reporting API (TFF Financial Futures, gpe5-46if) -> Weekly Leveraged Funds & Asset Mgr COT
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

CBOE_VIX_URL = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
CBOE_VIX3M_URL = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX3M_History.csv"
CFTC_TFF_URL = "https://publicreporting.cftc.gov/resource/gpe5-46if.json"

CTA_BENCHMARKS: list[tuple[str, str]] = [
    ("SPY", "S&P 500"),
    ("QQQ", "Nasdaq-100"),
    ("IWM", "Russell 2000"),
    ("TLT", "20Y Treasury"),
    ("DBMF", "Managed Futures (CTA ETF)"),
]

COT_CONTRACTS: list[tuple[str, str, str]] = [
    ("13874A", "ES", "S&P 500 E-Mini"),
    ("209742", "NQ", "Nasdaq-100 E-Mini"),
    ("239742", "RTY", "Russell 2000 E-Mini"),
    ("043602", "ZN", "10Y US Treasury"),
]

HISTORY_COLUMNS = [
    "date",
    "vix",
    "vix3m",
    "vix_ratio",
    "spy_price",
    "qqq_price",
    "cta_score",
    "vol_ctrl_alloc_pct",
    "es_lev_net",
    "nq_lev_net",
    "regime",
]


def http_get(url: str, timeout: int = 18) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/csv, text/html, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _parse_float(val: str | None) -> float | None:
    if not val:
        return None
    s = str(val).strip().replace(",", "").replace("$", "").replace("%", "")
    if not s or s == "-":
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _parse_cboe_date(raw: str) -> str:
    raw = raw.strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return raw


def fetch_cboe_series(url: str, tail: int = 260) -> list[tuple[str, float]]:
    """Fetch CBOE official daily index CSV and return last `tail` (YYYY-MM-DD, close) pairs."""
    try:
        text = http_get(url, timeout=18).decode("utf-8", errors="replace")
        reader = csv.DictReader(text.splitlines())
        rows: list[tuple[str, float]] = []
        for row in reader:
            d_raw = row.get("DATE") or row.get("Date") or ""
            c_raw = row.get("CLOSE") or row.get("Close") or ""
            close = _parse_float(c_raw)
            if d_raw and close is not None:
                rows.append((_parse_cboe_date(d_raw), close))
        return rows[-tail:]
    except Exception as exc:
        print(f"[warn] CBOE series unavailable ({url}): {exc}", file=sys.stderr)
        return []


def compute_percentile(value: float, series: list[float]) -> float:
    if not series:
        return 50.0
    below = sum(1 for x in series if x <= value)
    return round((below / len(series)) * 100.0, 1)


def fetch_finviz_etf(ticker: str) -> dict[str, str]:
    """Fetch price, SMA distances, realized volatility range, RSI, and performance from Finviz."""
    url = f"https://finviz.com/quote.ashx?t={urllib.parse.quote(ticker)}"
    fields = [
        "Price",
        "Change",
        "SMA20",
        "SMA50",
        "SMA200",
        "Volatility",
        "RSI (14)",
        "Perf Week",
        "Perf Month",
        "Perf YTD",
    ]
    out: dict[str, str] = {}
    try:
        html = http_get(url, timeout=12).decode("utf-8", errors="replace")
        tds = re.findall(r"<td[^>]*>(.*?)</td>", html, re.S)
        clean = [re.sub(r"<[^>]+>", "", t).strip() for t in tds]
        for label in fields:
            if label in clean:
                idx = clean.index(label)
                if idx + 1 < len(clean) and clean[idx + 1] and clean[idx + 1] != "-":
                    out[label] = clean[idx + 1]
    except Exception as exc:
        print(f"[warn] Finviz ETF unavailable ({ticker}): {exc}", file=sys.stderr)
    return out


def compute_cta_metrics(pos: dict[str, str]) -> dict[str, Any]:
    """Compute implied 20/50/200-DMA trigger levels and composite CTA trend score (-100 to +100)."""
    px = _parse_float(pos.get("Price"))
    sma20 = _parse_float(pos.get("SMA20"))
    sma50 = _parse_float(pos.get("SMA50"))
    sma200 = _parse_float(pos.get("SMA200"))

    triggers: dict[str, float | None] = {"dma20": None, "dma50": None, "dma200": None}
    if px:
        if sma20 is not None and (1.0 + sma20 / 100.0) > 0:
            triggers["dma20"] = px / (1.0 + sma20 / 100.0)
        if sma50 is not None and (1.0 + sma50 / 100.0) > 0:
            triggers["dma50"] = px / (1.0 + sma50 / 100.0)
        if sma200 is not None and (1.0 + sma200 / 100.0) > 0:
            triggers["dma200"] = px / (1.0 + sma200 / 100.0)

    # Weighted CTA trend score: 25% 20-DMA, 35% 50-DMA, 40% 200-DMA
    score = 0.0
    weight_sum = 0.0
    for pct, w in ((sma20, 25.0), (sma50, 35.0), (sma200, 40.0)):
        if pct is not None:
            # Smooth saturation at +/-5% distance from MA
            sig = max(-1.0, min(1.0, pct / 5.0))
            score += sig * w
            weight_sum += w
    norm_score = round((score / weight_sum) * 100.0, 0) if weight_sum > 0 else 0.0

    # Finviz Volatility is "weekly_range% monthly_range%" (daily high-low range);
    # approximate annualized close-to-close realized vol via Parkinson factor (~0.60 * range * sqrt(252))
    vol_raw = (pos.get("Volatility") or "").split()
    rv_1w = rv_1m = None
    if len(vol_raw) >= 1:
        v1 = _parse_float(vol_raw[0])
        if v1 is not None:
            rv_1w = round(v1 * 0.60 * math.sqrt(252), 1)
    if len(vol_raw) >= 2:
        v2 = _parse_float(vol_raw[1])
        if v2 is not None:
            rv_1m = round(v2 * 0.60 * math.sqrt(252), 1)

    return {
        "price": px,
        "sma20": sma20,
        "sma50": sma50,
        "sma200": sma200,
        "triggers": triggers,
        "cta_score": int(norm_score),
        "rv_1w_est": rv_1w,
        "rv_1m_est": rv_1m,
    }


def compute_vol_control_allocation(vix: float | None, rv_1m_est: float | None, target_vol: float = 10.0) -> float | None:
    """Estimate 10%-target Vol-Control fund equity allocation % (capped at 150%)."""
    eff_vol = rv_1m_est if (rv_1m_est and rv_1m_est > 0) else vix
    if not eff_vol or eff_vol <= 0:
        return None
    # Blend realized vol estimate (70%) + VIX (30%) when both available
    if rv_1m_est and vix:
        eff_vol = 0.70 * rv_1m_est + 0.30 * vix
    return round(min(150.0, (target_vol / eff_vol) * 100.0), 1)


def fetch_cftc_cot() -> list[dict[str, Any]]:
    """Fetch 52-week CFTC TFF Financial Futures COT for ES, NQ, RTY, and ZN."""
    codes = ",".join(f"'{c}'" for c, _, _ in COT_CONTRACTS)
    query = urllib.parse.urlencode(
        {
            "$limit": "300",
            "$order": "report_date_as_yyyy_mm_dd DESC",
            "$where": f"cftc_contract_market_code in ({codes})",
        }
    )
    try:
        rows = json.loads(http_get(f"{CFTC_TFF_URL}?{query}", timeout=18).decode("utf-8"))
        if not isinstance(rows, list):
            return []
    except Exception as exc:
        print(f"[warn] CFTC TFF API unavailable: {exc}", file=sys.stderr)
        return []

    by_code: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        code = str(r.get("cftc_contract_market_code") or "").strip()
        if code:
            by_code.setdefault(code, []).append(r)

    out: list[dict[str, Any]] = []
    for code, sym, label in COT_CONTRACTS:
        series = by_code.get(code, [])
        if not series:
            continue
        # Ensure newest first and deduplicated by date
        seen_dates: set[str] = set()
        deduped: list[dict[str, Any]] = []
        for r in series:
            d = str(r.get("report_date_as_yyyy_mm_dd") or "")[:10]
            if d and d not in seen_dates:
                seen_dates.add(d)
                deduped.append(r)
        if not deduped:
            continue

        def _net(r: dict[str, Any], l_key: str, s_key: str) -> int:
            return int(float(r.get(l_key) or 0)) - int(float(r.get(s_key) or 0))

        latest = deduped[0]
        prev = deduped[1] if len(deduped) > 1 else None
        lev_net = _net(latest, "lev_money_positions_long", "lev_money_positions_short")
        am_net = _net(latest, "asset_mgr_positions_long", "asset_mgr_positions_short")
        oi = int(float(latest.get("open_interest_all") or 0))
        lev_wow = lev_net - _net(prev, "lev_money_positions_long", "lev_money_positions_short") if prev else None

        hist_nets = [_net(r, "lev_money_positions_long", "lev_money_positions_short") for r in deduped[:52]]
        pct_52w = compute_percentile(float(lev_net), [float(x) for x in hist_nets])
        net_pct_oi = round((lev_net / oi) * 100.0, 1) if oi > 0 else 0.0

        out.append(
            {
                "code": code,
                "symbol": sym,
                "name": label,
                "date": str(latest.get("report_date_as_yyyy_mm_dd") or "")[:10],
                "lev_net": lev_net,
                "lev_wow": lev_wow,
                "lev_pct_oi": net_pct_oi,
                "lev_52w_pct": pct_52w,
                "am_net": am_net,
                "oi": oi,
            }
        )
    return out


def classify_positioning_regime(
    vix: float | None,
    vix_ratio: float | None,
    cta_score: int,
    vol_ctrl_alloc: float | None,
    es_pct: float | None,
) -> tuple[str, str]:
    """Classify the systematic flow traffic-light regime and actionable desk stance."""
    if (vix_ratio is not None and vix_ratio >= 1.02) or (vix is not None and vix >= 25.0) or cta_score <= -35:
        return (
            "MECHANICAL FLUSH",
            "Forced CTA / Vol-Control de-leveraging active. Wait for VIX/VIX3M to peak and drop back < 0.98 before adding high-beta size (`NBIS`, `BE`, `EROC`).",
        )
    if (
        (vix is not None and vix <= 13.0)
        and (vol_ctrl_alloc is not None and vol_ctrl_alloc >= 115.0)
        and cta_score >= 60
        and (es_pct is None or es_pct >= 80.0)
    ):
        return (
            "CROWDED / AIR-POCKET",
            "Vol-Control & CTAs near max long with compressed vol. Limited marginal mechanical buyer—tighten stops or buy cheap downside protection (`IV Rank` low).",
        )
    if (
        (vix_ratio is not None and vix_ratio <= 0.93)
        and cta_score >= 10
        and (es_pct is not None and es_pct <= 40.0)
    ):
        return (
            "ASYMMETRIC LONG",
            "Contango vol curve + positive CTA momentum while Leveraged Funds remain under-positioned (low 52W COT pct)—favorable tailwind to press high-conviction longs (`NBIS`, `BE`, `RKT`).",
        )
    return (
        "STOCK-PICKER GRIND",
        "Balanced systematic flows without acute forced selling or extreme crowding. Let idiosyncratic catalysts (GPU rent spreads, CDS thresholds, earnings) drive sizing.",
    )


def update_history_csv(history_path: Path, row: dict[str, Any]) -> list[dict[str, str]]:
    """Idempotently upsert today's row in data/positioning-history.csv."""
    rows_by_date: dict[str, dict[str, str]] = {}
    if history_path.exists():
        with history_path.open("r", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                d = (r.get("date") or "").strip()
                if d:
                    rows_by_date[d] = r

    today_key = str(row["date"])
    rows_by_date[today_key] = {col: str(row.get(col, "")) for col in HISTORY_COLUMNS}
    ordered = [rows_by_date[d] for d in sorted(rows_by_date.keys())]

    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HISTORY_COLUMNS)
        writer.writeheader()
        writer.writerows(ordered)
    return ordered


def render_vix_term_svg(
    vix_series: list[tuple[str, float]],
    vix3m_series: list[tuple[str, float]],
    out_path: Path,
) -> None:
    """Render a clean dark-theme SVG plotting 60-session VIX, VIX3M, and Contango/Backwardation."""
    v3_map = dict(vix3m_series)
    paired = [(d, v, v3_map[d]) for d, v in vix_series if d in v3_map][-60:]
    if len(paired) < 2:
        return

    w, h = 820, 300
    pad_l, pad_r, pad_t, pad_b = 54, 24, 42, 40
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b

    all_vals = [v for _, v, _ in paired] + [v3 for _, _, v3 in paired]
    y_min = max(0.0, math.floor(min(all_vals) - 2.0))
    y_max = math.ceil(max(all_vals) + 2.0)
    if y_max <= y_min:
        y_max = y_min + 10.0

    def sx(i: int) -> float:
        return pad_l + (i / (len(paired) - 1)) * pw

    def sy(val: float) -> float:
        return pad_t + ph - ((val - y_min) / (y_max - y_min)) * ph

    vix_pts = " ".join(f"{sx(i):.1f},{sy(v):.1f}" for i, (_, v, _) in enumerate(paired))
    v3_pts = " ".join(f"{sx(i):.1f},{sy(v3):.1f}" for i, (_, _, v3) in enumerate(paired))

    grid_lines: list[str] = []
    for step in range(5):
        val = y_min + (y_max - y_min) * (step / 4.0)
        yy = sy(val)
        grid_lines.append(
            f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{w - pad_r}" y2="{yy:.1f}" stroke="#1e293b" stroke-width="1" />'
            f'<text x="{pad_l - 8}" y="{yy + 4:.1f}" fill="#94a3b8" font-size="11" text-anchor="end">{val:.0f}</text>'
        )

    x_ticks: list[str] = []
    for idx in sorted({0, len(paired) // 3, (2 * len(paired)) // 3, len(paired) - 1}):
        xx = sx(idx)
        x_ticks.append(
            f'<text x="{xx:.1f}" y="{h - 14}" fill="#94a3b8" font-size="11" text-anchor="middle">{paired[idx][0][5:]}</text>'
        )

    last_d, last_v, last_v3 = paired[-1]
    ratio = last_v / last_v3 if last_v3 else 0.0
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">
  <rect width="{w}" height="{h}" rx="12" fill="#0f172a" />
  <text x="{pad_l}" y="24" fill="#f8fafc" font-family="system-ui, sans-serif" font-size="14" font-weight="700">Volatility Term Structure (60 Sessions): VIX vs. VIX3M — Ratio {ratio:.3f} ({last_d})</text>
  <circle cx="{w - 205}" cy="20" r="4" fill="#38bdf8" />
  <text x="{w - 195}" y="24" fill="#cbd5e1" font-family="system-ui, sans-serif" font-size="12">VIX ({last_v:.2f})</text>
  <circle cx="{w - 110}" cy="20" r="4" fill="#a78bfa" />
  <text x="{w - 100}" y="24" fill="#cbd5e1" font-family="system-ui, sans-serif" font-size="12">VIX3M ({last_v3:.2f})</text>
  {''.join(grid_lines)}
  {''.join(x_ticks)}
  <polyline fill="none" stroke="#a78bfa" stroke-width="2.2" stroke-dasharray="5,4" points="{v3_pts}" />
  <polyline fill="none" stroke="#38bdf8" stroke-width="2.6" points="{vix_pts}" />
</svg>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")


def build_markdown(
    vix_series: list[tuple[str, float]],
    vix3m_series: list[tuple[str, float]],
    cta_rows: list[dict[str, Any]],
    cot_rows: list[dict[str, Any]],
    now_utc: dt.datetime,
    chart_url: str = "",
) -> tuple[str, dict[str, Any]]:
    hkt = dt.timezone(dt.timedelta(hours=8))
    now_hkt = now_utc.astimezone(hkt)

    vix = vix_series[-1][1] if vix_series else None
    vix_date = vix_series[-1][0] if vix_series else now_hkt.strftime("%Y-%m-%d")
    vix_5d = vix_series[-6][1] if len(vix_series) >= 6 else None
    vix_pct_1y = compute_percentile(vix, [x for _, x in vix_series]) if vix is not None else None

    vix3m = vix3m_series[-1][1] if vix3m_series else None
    vix_ratio = round(vix / vix3m, 3) if (vix is not None and vix3m and vix3m > 0) else None
    term_label = (
        "Backwardation (Stress)" if (vix_ratio is not None and vix_ratio >= 1.0)
        else ("Flat / Watch" if (vix_ratio is not None and vix_ratio >= 0.94) else "Contango (Calm)")
    )

    spy_row = next((r for r in cta_rows if r["ticker"] == "SPY"), None)
    qqq_row = next((r for r in cta_rows if r["ticker"] == "QQQ"), None)
    eq_scores = [r["metrics"]["cta_score"] for r in cta_rows if r["ticker"] in ("SPY", "QQQ", "IWM")]
    composite_cta = int(round(sum(eq_scores) / len(eq_scores))) if eq_scores else 0

    spy_rv1m = spy_row["metrics"]["rv_1m_est"] if spy_row else None
    vol_ctrl_alloc = compute_vol_control_allocation(vix, spy_rv1m, target_vol=10.0)

    es_cot = next((c for c in cot_rows if c["symbol"] == "ES"), None)
    nq_cot = next((c for c in cot_rows if c["symbol"] == "NQ"), None)
    es_pct = es_cot["lev_52w_pct"] if es_cot else None

    regime, stance = classify_positioning_regime(vix, vix_ratio, composite_cta, vol_ctrl_alloc, es_pct)

    lines: list[str] = [
        f"## Systematic Flows & Positioning Daily Briefing — {now_hkt.strftime('%Y-%m-%d %H:%M HKT')}",
        "",
        f"**Positioning Regime: `{regime}`**",
        f"> **Desk Stance:** {stance}",
        "",
        "### Executive Positioning Snapshot",
        "| Pillar | Live Signal | Interpretation |",
        "| :--- | :--- | :--- |",
    ]

    vix_delta_str = f" ({vix - vix_5d:+.2f} 5D)" if (vix is not None and vix_5d is not None) else ""
    if vix is not None and vix3m is not None and vix_ratio is not None:
        lines.append(
            f"| **VIX Term Structure** | VIX **{vix:.2f}**{vix_delta_str} · VIX3M **{vix3m:.2f}** · Ratio **{vix_ratio:.3f}** | **{term_label}** (1Y VIX pct: {vix_pct_1y:.0f}th) |"
        )
    if vol_ctrl_alloc is not None:
        rv_str = f"SPY ~{spy_rv1m:.1f}% est. 1M RV" if spy_rv1m else "VIX-implied"
        vc_note = "Near max long (air-pocket risk)" if vol_ctrl_alloc >= 115 else ("De-leveraged (re-buy fuel)" if vol_ctrl_alloc <= 65 else "Balanced allocation")
        lines.append(
            f"| **Vol-Control (10% Target)** | Implied Equity Alloc **{vol_ctrl_alloc:.0f}%** ({rv_str}) | {vc_note} |"
        )
    cta_label = "Max Long" if composite_cta >= 60 else ("Long" if composite_cta >= 15 else ("Neutral / Mixed" if composite_cta > -15 else "Short / De-risking"))
    lines.append(
        f"| **CTA Equity Trend** | Composite Score **{composite_cta:+d} / 100** (SPY/QQQ/IWM) | **{cta_label}** |"
    )
    if es_cot:
        lines.append(
            f"| **CFTC COT (Leveraged Funds)** | ES Net **{es_cot['lev_net']:+,}** ({es_cot['lev_52w_pct']:.0f}th 52W pct) · NQ **{nq_cot['lev_net']:+,}** | Report as of `{es_cot['date']}` |"
            if nq_cot
            else f"| **CFTC COT (Leveraged Funds)** | ES Net **{es_cot['lev_net']:+,}** ({es_cot['lev_52w_pct']:.0f}th 52W pct) | Report as of `{es_cot['date']}` |"
        )
    lines.append("")

    if chart_url:
        lines.append(f"![VIX vs VIX3M Term Structure Trend]({chart_url})")
        lines.append("")

    # 1. CTA Trend Triggers
    lines.append("### 1. CTA Trend Signals & Flip Trigger Levels")
    if cta_rows:
        lines.append("| Ticker | Asset | Price (1W / 1M / YTD) | vs 20 / 50 / 200-DMA | Flip Triggers (20D / 50D / 200D) | Est. 1M RV | CTA Score |")
        lines.append("| :--- | :--- | :--- | :--- | :--- | ---: | ---: |")
        for r in cta_rows:
            pos = r["pos"]
            m = r["metrics"]
            px = f"${pos['Price']}" if pos.get("Price") else "—"
            perf = " / ".join(pos.get(k, "—") for k in ("Perf Week", "Perf Month", "Perf YTD"))
            smas = " / ".join(pos.get(k, "—") for k in ("SMA20", "SMA50", "SMA200"))
            tr = m["triggers"]
            trig_str = " / ".join(f"${tr[k]:.2f}" if tr[k] else "—" for k in ("dma20", "dma50", "dma200"))
            rv_str = f"{m['rv_1m_est']:.1f}%" if m["rv_1m_est"] is not None else "—"
            lines.append(
                f"| **`{r['ticker']}`** | {r['label']} | **{px}** ({perf}) | {smas} | {trig_str} | {rv_str} | **{m['cta_score']:+d}** |"
            )
    else:
        lines.append("_CTA benchmark data temporarily unavailable._")
    lines.append("")

    # 2. CFTC COT Leveraged Funds & Asset Managers
    lines.append("### 2. CFTC Commitment of Traders (TFF — Leveraged Funds vs. Asset Managers)")
    if cot_rows:
        lines.append("| Contract | Market | Report Date | Lev Funds Net | WoW Chg | % of OI | 52W Pct | Asset Mgrs Net |")
        lines.append("| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: |")
        for c in cot_rows:
            wow = f"{c['lev_wow']:+,}" if c["lev_wow"] is not None else "—"
            lines.append(
                f"| **`{c['symbol']}`** | {c['name']} | {c['date']} | **{c['lev_net']:+,}** | {wow} | {c['lev_pct_oi']:+.1f}% | **{c['lev_52w_pct']:.0f}%** | {c['am_net']:+,} |"
            )
        lines.append("")
        lines.append("_Note: CFTC Leveraged Funds = hedge funds, CTAs & commodity pools; 52W Pct < 20% indicates washed-out/short positioning (contrarian fuel), > 85% indicates crowded longs._")
    else:
        lines.append("_CFTC COT data temporarily unavailable._")
    lines.append("")
    lines.append("---")
    lines.append("_Automated daily monitor via GitHub Actions (`scripts/monitor_positioning.py`)._")

    hist_row = {
        "date": vix_date,
        "vix": f"{vix:.2f}" if vix is not None else "",
        "vix3m": f"{vix3m:.2f}" if vix3m is not None else "",
        "vix_ratio": f"{vix_ratio:.3f}" if vix_ratio is not None else "",
        "spy_price": spy_row["pos"].get("Price", "") if spy_row else "",
        "qqq_price": qqq_row["pos"].get("Price", "") if qqq_row else "",
        "cta_score": str(composite_cta),
        "vol_ctrl_alloc_pct": f"{vol_ctrl_alloc:.1f}" if vol_ctrl_alloc is not None else "",
        "es_lev_net": str(es_cot["lev_net"]) if es_cot else "",
        "nq_lev_net": str(nq_cot["lev_net"]) if nq_cot else "",
        "regime": regime,
    }
    return "\n".join(lines) + "\n", hist_row


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily Systematic Flows & Institutional Positioning Monitor")
    parser.add_argument("--output", "-o", help="Write Markdown report to file")
    parser.add_argument("--history", default="", help="Optional CSV history path (e.g. data/positioning-history.csv)")
    parser.add_argument("--chart", default="", help="Optional SVG chart output path (e.g. data/positioning-trend.svg)")
    parser.add_argument("--chart-url", default="", help="Public SVG URL to embed in Markdown")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    vix_series = fetch_cboe_series(CBOE_VIX_URL, tail=260)
    vix3m_series = fetch_cboe_series(CBOE_VIX3M_URL, tail=260)

    cta_rows: list[dict[str, Any]] = []
    for sym, label in CTA_BENCHMARKS:
        pos = fetch_finviz_etf(sym)
        if pos:
            cta_rows.append({"ticker": sym, "label": label, "pos": pos, "metrics": compute_cta_metrics(pos)})

    cot_rows = fetch_cftc_cot()

    if args.chart:
        render_vix_term_svg(vix_series, vix3m_series, Path(args.chart))

    md, hist_row = build_markdown(
        vix_series=vix_series,
        vix3m_series=vix3m_series,
        cta_rows=cta_rows,
        cot_rows=cot_rows,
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
