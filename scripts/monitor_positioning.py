#!/usr/bin/env python3
"""Daily Systematic Flows & Institutional Positioning Monitor (CTAs, Vol-Control, Tail Skew, Factors & COT).

Uses Python 3.12 standard library only (zero external pip dependencies).
Free public data sources:
  1. CBOE Official Daily CSVs (VIX, VIX3M, VIX9D, VVIX, SKEW) -> Vol term structure, dealer/tail stress & 60-session SVG
  2. Finviz Batch ETF Screener (v=171 Technical & v=141 Performance; fallback to quote.ashx) ->
       - Core CTA benchmarks (SPY, QQQ, IWM, TLT, DBMF): 20/50/200-DMA triggers, cliff alerts, 1W shock matrix, 1W vs 1M RV
       - Factor, Breadth & Macro Liquidity tape (RSP, MTUM, SMH, HYG, IEF, UUP): breadth, momentum/AI-beta crowding, credit & USD
  3. CFTC Public Reporting API (TFF Financial Futures, gpe5-46if) -> Weekly Leveraged Funds & Asset Mgr COT with 4W trend,
       basis-trade distortion flags, and quarterly roll-week detection
  4. Deterministic Mechanical Flow Calendar -> OpEx, Quad Witching, Month-End Rebalance, Buyback Blackout & Holiday tape
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

CBOE_URLS = {
    "VIX": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv", "CLOSE"),
    "VIX3M": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX3M_History.csv", "CLOSE"),
    "VIX9D": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX9D_History.csv", "CLOSE"),
    "VVIX": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/VVIX_History.csv", "VVIX"),
    "SKEW": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/SKEW_History.csv", "SKEW"),
}
CBOE_VIX_URL = CBOE_URLS["VIX"][0]
CBOE_VIX3M_URL = CBOE_URLS["VIX3M"][0]
CFTC_TFF_URL = "https://publicreporting.cftc.gov/resource/gpe5-46if.json"

CTA_BENCHMARKS: list[tuple[str, str]] = [
    ("SPY", "S&P 500"),
    ("QQQ", "Nasdaq-100"),
    ("IWM", "Russell 2000"),
    ("TLT", "20Y Treasury"),
    ("DBMF", "Managed Futures (CTA ETF)"),
]

FACTOR_BENCHMARKS: list[tuple[str, str, str]] = [
    ("RSP", "Equal-Weight S&P", "Market Breadth"),
    ("MTUM", "Momentum Factor", "HF / Pod Crowding"),
    ("SMH", "Semiconductors", "AI / Neocloud Beta (NBIS/BE)"),
    ("HYG", "High-Yield Credit", "Credit Risk Appetite"),
    ("IEF", "7-10Y Treasury", "Credit Benchmark"),
    ("UUP", "US Dollar Index", "Global USD Liquidity"),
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
    "vix9d",
    "vvix",
    "skew",
    "spy_price",
    "qqq_price",
    "cta_score",
    "rv_1w",
    "rv_1m",
    "vol_ctrl_alloc_pct",
    "vol_ctrl_flow",
    "smh_sma200",
    "mtum_sma200",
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
    if val is None:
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


def fetch_cboe_series(url: str, value_col: str = "CLOSE", tail: int = 260) -> list[tuple[str, float]]:
    """Fetch a CBOE official daily index CSV and return last `tail` (YYYY-MM-DD, close) pairs."""
    try:
        text = http_get(url, timeout=18).decode("utf-8", errors="replace")
        reader = csv.DictReader(text.splitlines())
        rows: list[tuple[str, float]] = []
        for row in reader:
            d_raw = row.get("DATE") or row.get("Date") or ""
            c_raw = (
                row.get(value_col)
                or row.get(value_col.upper())
                or row.get("CLOSE")
                or row.get("Close")
                or ""
            )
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


def _parse_finviz_screener_view(view: str, tickers: list[str]) -> dict[str, dict[str, str]]:
    """Fetch a Finviz screener view (171=Technical, 141=Performance) for multiple tickers in one request."""
    url = f"https://finviz.com/screener.ashx?v={view}&t={','.join(tickers)}"
    html = http_get(url, timeout=18).decode("utf-8", errors="replace")
    wanted = set(tickers)
    out: dict[str, dict[str, str]] = {}
    for chunk in html.split('role="row"')[1:]:
        cells = re.findall(r'data-column-id="([^"]+)"[^>]*>(.*?)</div>', chunk, re.S)
        if not cells:
            continue
        raw_map = dict(cells)
        tk_html = raw_map.get("ticker", "")
        spans = re.findall(r"<span>([A-Z0-9.\-]+)</span>", tk_html)
        tk = next((s for s in reversed(spans) if s in wanted), None)
        if not tk:
            plain_tk = re.sub(r"<[^>]+>", "", tk_html).strip()
            for candidate in tickers:
                if plain_tk == candidate or (len(plain_tk) == len(candidate) + 1 and plain_tk.endswith(candidate)):
                    tk = candidate
                    break
        if not tk:
            continue
        cleaned = {cid: re.sub(r"<[^>]+>", "", val).strip() for cid, val in cells}
        cleaned["ticker"] = tk
        out[tk] = cleaned
    return out


def fetch_finviz_etf(ticker: str) -> dict[str, str]:
    """Single-ticker fallback via Finviz quote page."""
    url = f"https://finviz.com/quote.ashx?t={urllib.parse.quote(ticker)}"
    fields = [
        "Price",
        "Change",
        "SMA20",
        "SMA50",
        "SMA200",
        "Volatility",
        "RSI (14)",
        "Rel Volume",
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


def fetch_finviz_etf_batch(tickers: list[str]) -> dict[str, dict[str, str]]:
    """Fetch technical + performance fields for all ETFs in 2 batch requests (avoids HTTP 429)."""
    out: dict[str, dict[str, str]] = {}
    try:
        tech = _parse_finviz_screener_view("171", tickers)
        time.sleep(0.5)
        perf = _parse_finviz_screener_view("141", tickers)
        for tk in tickers:
            t_row = tech.get(tk, {})
            p_row = perf.get(tk, {})
            if not t_row and not p_row:
                continue
            v1w = p_row.get("volatility1w", "")
            v4w = p_row.get("volatility4w", "")
            vol_str = f"{v1w} {v4w}".strip()
            entry: dict[str, str] = {}
            mapping = {
                "Price": t_row.get("price") or p_row.get("price"),
                "Change": t_row.get("change") or p_row.get("change"),
                "SMA20": t_row.get("sma20"),
                "SMA50": t_row.get("sma50"),
                "SMA200": t_row.get("sma200"),
                "RSI (14)": t_row.get("rsi"),
                "Rel Volume": p_row.get("relativeVolume"),
                "Perf Week": p_row.get("perf1w"),
                "Perf Month": p_row.get("perf4w"),
                "Perf YTD": p_row.get("perfYtd"),
                "Volatility": vol_str or None,
            }
            for k, v in mapping.items():
                if v and v != "-":
                    entry[k] = v
            if entry:
                out[tk] = entry
    except Exception as exc:
        print(f"[warn] Finviz batch screener failed ({exc}); falling back to individual quotes", file=sys.stderr)

    # Fill any missing ticker gently via quote fallback
    for tk in tickers:
        if tk not in out:
            time.sleep(0.9)
            pos = fetch_finviz_etf(tk)
            if pos:
                out[tk] = pos
    return out


def compute_cta_metrics(pos: dict[str, str]) -> dict[str, Any]:
    """Compute implied 20/50/200-DMA trigger levels, cliff proximity, 1W/1M RV, and CTA score (-100 to +100)."""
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

    # Detect trigger cliff: within +/-1.5% of 50-DMA or 200-DMA
    cliff_flags: list[str] = []
    if sma50 is not None and abs(sma50) <= 1.5:
        cliff_flags.append(f"50D ({sma50:+.2f}%)")
    if sma200 is not None and abs(sma200) <= 1.5:
        cliff_flags.append(f"200D ({sma200:+.2f}%)")

    return {
        "price": px,
        "sma20": sma20,
        "sma50": sma50,
        "sma200": sma200,
        "triggers": triggers,
        "cta_score": int(norm_score),
        "rv_1w_est": rv_1w,
        "rv_1m_est": rv_1m,
        "rel_vol": _parse_float(pos.get("Rel Volume")),
        "perf_1w": _parse_float(pos.get("Perf Week")),
        "perf_1m": _parse_float(pos.get("Perf Month")),
        "perf_ytd": _parse_float(pos.get("Perf YTD")),
        "cliff_flags": cliff_flags,
    }


def compute_vol_control_allocation(vix: float | None, rv_1m_est: float | None, target_vol: float = 10.0) -> float | None:
    """Estimate 10%-target Vol-Control fund equity allocation % (capped at 150%)."""
    eff_vol = rv_1m_est if (rv_1m_est and rv_1m_est > 0) else vix
    if not eff_vol or eff_vol <= 0:
        return None
    if rv_1m_est and vix:
        eff_vol = 0.70 * rv_1m_est + 0.30 * vix
    return round(min(150.0, (target_vol / eff_vol) * 100.0), 1)


def compute_vol_control_flow(
    rv_1w: float | None,
    rv_1m: float | None,
    vix_ratio: float | None,
) -> tuple[str, str]:
    """Infer next 5-10 session Vol-Control marginal flow direction from 1W vs 1M RV compression/expansion."""
    if vix_ratio is not None and vix_ratio >= 1.0:
        return "FORCED SELLING", "VIX backwardation active; Vol-Control funds de-risking mechanically."
    if rv_1w is not None and rv_1m is not None and rv_1m > 0:
        ratio = rv_1w / rv_1m
        if ratio <= 0.85:
            return (
                "MECHANICAL BUYING",
                f"1W RV ({rv_1w:.1f}%) well below 1M RV ({rv_1m:.1f}%) — shock days rolling off creates steady re-leveraging bid.",
            )
        if ratio >= 1.15:
            return (
                "FORCED SELLING",
                f"1W RV ({rv_1w:.1f}%) outrunning 1M RV ({rv_1m:.1f}%) — rising realized vol forces allocation cuts.",
            )
        return (
            "NEUTRAL",
            f"1W RV ({rv_1w:.1f}%) aligned with 1M RV ({rv_1m:.1f}%) — minimal mechanical vol-control turnover.",
        )
    return "NEUTRAL", "Insufficient realized-vol split for flow direction."


def compute_cta_shock_matrix(cta_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Simulate 1-week equity shock scenarios (+2%, Flat, -1.5%, -3%) across SPY/QQQ/IWM CTA triggers."""
    eq_rows = [r for r in cta_rows if r["ticker"] in ("SPY", "QQQ", "IWM")]
    if not eq_rows:
        return []

    scenarios = [
        ("+2.0% Rally", 0.020),
        ("Flat (0.0%)", 0.0),
        ("-1.5% Pullback", -0.015),
        ("-3.0% Air-Pocket", -0.030),
    ]
    results: list[dict[str, Any]] = []
    for label, shock in scenarios:
        above_cnt = 0
        total_cnt = 0
        scores: list[float] = []
        notable: list[str] = []
        for r in eq_rows:
            m = r["metrics"]
            px = m.get("price")
            if not px:
                continue
            sim_px = px * (1.0 + shock)
            tr = m["triggers"]
            s_sum = 0.0
            w_sum = 0.0
            for key, dma_label, w in (("dma20", "20D", 25.0), ("dma50", "50D", 35.0), ("dma200", "200D", 40.0)):
                lvl = tr.get(key)
                if not lvl:
                    continue
                total_cnt += 1
                dist_pct = ((sim_px / lvl) - 1.0) * 100.0
                if dist_pct >= 0:
                    above_cnt += 1
                # Highlight fresh flips vs current spot on SPY/QQQ 50D & 200D
                cur_dist = m.get(f"sma{dma_label[:-1]}")
                if shock != 0.0 and r["ticker"] in ("SPY", "QQQ") and key in ("dma50", "dma200") and cur_dist is not None:
                    if cur_dist >= 0 and dist_pct < 0:
                        notable.append(f"{r['ticker']} breaks {dma_label}")
                    elif cur_dist < 0 and dist_pct >= 0:
                        notable.append(f"{r['ticker']} reclaims {dma_label}")
                s_sum += max(-1.0, min(1.0, dist_pct / 5.0)) * w
                w_sum += w
            if w_sum > 0:
                scores.append((s_sum / w_sum) * 100.0)
        comp = int(round(sum(scores) / len(scores))) if scores else 0
        if comp >= 35:
            flow = "CTA Buying / Pressing Longs"
        elif comp <= -30:
            flow = "Broad CTA Selling / De-risking"
        elif comp < 0:
            flow = "Net Supply on Rallies"
        else:
            flow = "Mixed / Two-Way"
        results.append(
            {
                "scenario": label,
                "above": above_cnt,
                "total": total_cnt,
                "cta_score": comp,
                "flow": flow,
                "flips": ", ".join(notable) if notable else "No major SPY/QQQ 50D/200D flips",
            }
        )
    return results


def _third_friday(year: int, month: int) -> dt.date:
    first = dt.date(year, month, 1)
    # weekday(): Mon=0 .. Fri=4
    days_to_fri = (4 - first.weekday()) % 7
    return first + dt.timedelta(days=days_to_fri + 14)


def is_quarterly_roll_date(date_str: str) -> bool:
    """Return True if a COT date falls within +/-7 calendar days of Mar/Jun/Sep/Dec Quad Witching."""
    try:
        d = dt.date.fromisoformat(date_str[:10])
    except ValueError:
        return False
    if d.month not in (3, 6, 9, 12):
        return False
    qw = _third_friday(d.year, d.month)
    return abs((d - qw).days) <= 7


def compute_mechanical_calendar(ref_date: dt.date, spy_rel_vol: float | None = None) -> list[tuple[str, str]]:
    """Compute deterministic mechanical equity flow windows (OpEx, Quarter-End, Buyback Blackout, Holiday Tape)."""
    flags: list[tuple[str, str]] = []

    opex = _third_friday(ref_date.year, ref_date.month)
    days_to_opex = (opex - ref_date).days
    is_quad = ref_date.month in (3, 6, 9, 12)
    if -2 <= days_to_opex <= 5:
        label = "Quad Witching OpEx" if is_quad else "Monthly OpEx"
        flags.append((label, f"3rd Friday `{opex.isoformat()}` ({days_to_opex:+d}d) — dealer gamma pin/unclench window."))

    # Month-end / quarter-end rebalance (last 5 calendar days of month)
    next_month = dt.date(ref_date.year + (1 if ref_date.month == 12 else 0), 1 if ref_date.month == 12 else ref_date.month + 1, 1)
    month_end = next_month - dt.timedelta(days=1)
    days_to_me = (month_end - ref_date).days
    if 0 <= days_to_me <= 5:
        me_label = "Quarter/Year-End Rebalance" if ref_date.month in (3, 6, 9, 12) else "Month-End Rebalance"
        flags.append((me_label, f"{days_to_me}d to `{month_end.isoformat()}` — pension/target-date equity-vs-bond rebalance flows."))

    # Corporate buyback blackout window (~2w pre-quarter-end through ~3w post-quarter-end)
    md_tuple = (ref_date.month, ref_date.day)
    in_blackout = (
        (3, 15) <= md_tuple <= (4, 22)
        or (6, 15) <= md_tuple <= (7, 22)
        or (9, 15) <= md_tuple <= (10, 22)
        or md_tuple >= (12, 15)
        or md_tuple <= (1, 22)
    )
    if in_blackout:
        flags.append(("Buyback Blackout Window", "Discretionary corporate buyback bid reduced ahead of quarterly earnings (10b5-1 plans only)."))

    # Holiday / Thin liquidity tape
    is_year_end_holiday = md_tuple >= (12, 22) or md_tuple <= (1, 3)
    if is_year_end_holiday or (spy_rel_vol is not None and spy_rel_vol < 0.65):
        rv_note = f"SPY RelVol **{spy_rel_vol:.2f}x** avg" if spy_rel_vol is not None else "year-end holiday week"
        flags.append(("Thin Liquidity Tape", f"{rv_note} — compressed headline VIX can mask sharp air-pocket gap risk."))

    if not flags:
        flags.append(("Clean Flow Window", "No OpEx, quarter-end rebalance, or peak buyback blackout overlap today."))
    return flags


def fetch_cftc_cot() -> list[dict[str, Any]]:
    """Fetch 52-week CFTC TFF Financial Futures COT for ES, NQ, RTY, and ZN with 4W trend & basis/roll flags."""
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
        prev_1w = deduped[1] if len(deduped) > 1 else None
        prev_4w = deduped[4] if len(deduped) > 4 else None
        report_date = str(latest.get("report_date_as_yyyy_mm_dd") or "")[:10]

        lev_net = _net(latest, "lev_money_positions_long", "lev_money_positions_short")
        am_net = _net(latest, "asset_mgr_positions_long", "asset_mgr_positions_short")
        oi = int(float(latest.get("open_interest_all") or 0))
        lev_wow = lev_net - _net(prev_1w, "lev_money_positions_long", "lev_money_positions_short") if prev_1w else None
        lev_4w = lev_net - _net(prev_4w, "lev_money_positions_long", "lev_money_positions_short") if prev_4w else None

        hist_nets = [_net(r, "lev_money_positions_long", "lev_money_positions_short") for r in deduped[:52]]
        pct_52w = compute_percentile(float(lev_net), [float(x) for x in hist_nets])
        net_pct_oi = round((lev_net / oi) * 100.0, 1) if oi > 0 else 0.0

        caveats: list[str] = []
        if sym == "ZN" and lev_net < 0 and am_net > 0 and abs(net_pct_oi) >= 20.0:
            caveats.append("Basis trade (NOT directional)")
        elif sym == "ES" and lev_net < 0 and am_net > 0:
            caveats.append("Index hedge/arb vs Asset Mgr long")
        if is_quarterly_roll_date(report_date):
            caveats.append("Roll-week WoW noise")
        if not caveats:
            caveats.append("Directional fast-money read")

        out.append(
            {
                "code": code,
                "symbol": sym,
                "name": label,
                "date": report_date,
                "lev_net": lev_net,
                "lev_wow": lev_wow,
                "lev_4w": lev_4w,
                "lev_pct_oi": net_pct_oi,
                "lev_52w_pct": pct_52w,
                "am_net": am_net,
                "oi": oi,
                "caveat": "; ".join(caveats),
            }
        )
    return out


def classify_positioning_regime(
    vix: float | None,
    vix_ratio: float | None,
    cta_score: int,
    vol_ctrl_alloc: float | None,
    es_pct: float | None,
    *,
    vix9d_ratio: float | None = None,
    vvix: float | None = None,
    skew: float | None = None,
    has_trigger_cliff: bool = False,
    factor_stress: bool = False,
) -> tuple[str, str]:
    """Classify the institutional systematic-flow regime and actionable desk stance."""
    if (
        (vix_ratio is not None and vix_ratio >= 1.02)
        or (vix9d_ratio is not None and vix9d_ratio >= 1.08)
        or (vix is not None and vix >= 25.0)
        or cta_score <= -35
    ):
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
            "Vol-Control & CTAs near max long with compressed vol. Limited marginal mechanical buyer — tighten stops or buy cheap downside protection.",
        )
    if (has_trigger_cliff and (factor_stress or (skew is not None and skew >= 145.0) or (vvix is not None and vvix >= 110.0))) or (
        factor_stress and (skew is not None and skew >= 145.0)
    ):
        return (
            "FRAGILE / TRIGGER CLIFF",
            "Headline VIX looks calm, but `SPY`/`QQQ` sit near 50D/200D CTA flip levels with elevated tail hedging (`SKEW`) and/or AI-beta (`SMH`/`MTUM`) drawdown. Avoid chasing breakouts; scale only on confirmed support holds or buy cheap puts.",
        )
    if (
        (vix_ratio is not None and vix_ratio <= 0.93)
        and cta_score >= 10
        and not factor_stress
        and (es_pct is not None and es_pct <= 40.0)
    ):
        return (
            "ASYMMETRIC LONG",
            "Contango vol curve + positive CTA momentum + clean factor tape while Leveraged Funds remain under-positioned — favorable tailwind to press high-conviction longs (`NBIS`, `BE`, `RKT`).",
        )
    return (
        "STOCK-PICKER GRIND",
        "Balanced systematic flows without acute forced selling or extreme crowding. Let idiosyncratic catalysts (GPU rent spreads, CDS thresholds, earnings) drive sizing.",
    )


def update_history_csv(history_path: Path, row: dict[str, Any]) -> list[dict[str, str]]:
    """Idempotently upsert today's row in data/positioning-history.csv (preserving older rows across schema upgrades)."""
    rows_by_date: dict[str, dict[str, str]] = {}
    if history_path.exists():
        with history_path.open("r", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                d = (r.get("date") or "").strip()
                if d:
                    rows_by_date[d] = {col: str(r.get(col, "")) for col in HISTORY_COLUMNS}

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
    vix9d_series: list[tuple[str, float]] | None = None,
) -> None:
    """Render a clean dark-theme SVG plotting 60-session VIX9D, VIX, and VIX3M term structure."""
    v3_map = dict(vix3m_series)
    v9_map = dict(vix9d_series or [])
    paired = [(d, v, v3_map[d], v9_map.get(d)) for d, v in vix_series if d in v3_map][-60:]
    if len(paired) < 2:
        return

    w, h = 820, 300
    pad_l, pad_r, pad_t, pad_b = 54, 24, 44, 40
    pw, ph = w - pad_l - pad_r, h - pad_t - pad_b

    all_vals = [v for _, v, _, _ in paired] + [v3 for _, _, v3, _ in paired] + [v9 for _, _, _, v9 in paired if v9 is not None]
    y_min = max(0.0, math.floor(min(all_vals) - 2.0))
    y_max = math.ceil(max(all_vals) + 2.0)
    if y_max <= y_min:
        y_max = y_min + 10.0

    def sx(i: int) -> float:
        return pad_l + (i / (len(paired) - 1)) * pw

    def sy(val: float) -> float:
        return pad_t + ph - ((val - y_min) / (y_max - y_min)) * ph

    vix_pts = " ".join(f"{sx(i):.1f},{sy(v):.1f}" for i, (_, v, _, _) in enumerate(paired))
    v3_pts = " ".join(f"{sx(i):.1f},{sy(v3):.1f}" for i, (_, _, v3, _) in enumerate(paired))
    v9_pts = " ".join(f"{sx(i):.1f},{sy(v9):.1f}" for i, (_, _, _, v9) in enumerate(paired) if v9 is not None)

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

    last_d, last_v, last_v3, last_v9 = paired[-1]
    ratio = last_v / last_v3 if last_v3 else 0.0
    v9_legend = ""
    v9_poly = ""
    if last_v9 is not None and v9_pts:
        v9_legend = (
            f'<circle cx="{w - 312}" cy="20" r="4" fill="#fbbf24" />'
            f'<text x="{w - 302}" y="24" fill="#cbd5e1" font-family="system-ui, sans-serif" font-size="12">VIX9D ({last_v9:.2f})</text>'
        )
        v9_poly = f'  <polyline fill="none" stroke="#fbbf24" stroke-width="1.6" stroke-opacity="0.85" points="{v9_pts}" />\n'

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">
  <rect width="{w}" height="{h}" rx="12" fill="#0f172a" />
  <text x="{pad_l}" y="24" fill="#f8fafc" font-family="system-ui, sans-serif" font-size="14" font-weight="700">Vol Curve (60D): VIX/VIX3M {ratio:.3f} ({last_d})</text>
  {v9_legend}
  <circle cx="{w - 205}" cy="20" r="4" fill="#38bdf8" />
  <text x="{w - 195}" y="24" fill="#cbd5e1" font-family="system-ui, sans-serif" font-size="12">VIX ({last_v:.2f})</text>
  <circle cx="{w - 110}" cy="20" r="4" fill="#a78bfa" />
  <text x="{w - 100}" y="24" fill="#cbd5e1" font-family="system-ui, sans-serif" font-size="12">VIX3M ({last_v3:.2f})</text>
  {''.join(grid_lines)}
  {''.join(x_ticks)}
  <polyline fill="none" stroke="#a78bfa" stroke-width="2.2" stroke-dasharray="5,4" points="{v3_pts}" />
{v9_poly}  <polyline fill="none" stroke="#38bdf8" stroke-width="2.6" points="{vix_pts}" />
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
    *,
    vix9d_series: list[tuple[str, float]] | None = None,
    vvix_series: list[tuple[str, float]] | None = None,
    skew_series: list[tuple[str, float]] | None = None,
    factor_rows: list[dict[str, Any]] | None = None,
) -> tuple[str, dict[str, Any]]:
    hkt = dt.timezone(dt.timedelta(hours=8))
    now_hkt = now_utc.astimezone(hkt)
    vix9d_series = vix9d_series or []
    vvix_series = vvix_series or []
    skew_series = skew_series or []
    factor_rows = factor_rows or []

    vix = vix_series[-1][1] if vix_series else None
    vix_date = vix_series[-1][0] if vix_series else now_hkt.strftime("%Y-%m-%d")
    vix_5d = vix_series[-6][1] if len(vix_series) >= 6 else None
    vix_pct_1y = compute_percentile(vix, [x for _, x in vix_series]) if vix is not None else None

    vix3m = vix3m_series[-1][1] if vix3m_series else None
    vix_ratio = round(vix / vix3m, 3) if (vix is not None and vix3m and vix3m > 0) else None
    term_label = (
        "Backwardation (Stress)"
        if (vix_ratio is not None and vix_ratio >= 1.0)
        else ("Flat / Watch" if (vix_ratio is not None and vix_ratio >= 0.94) else "Contango (Calm)")
    )

    vix9d = vix9d_series[-1][1] if vix9d_series else None
    vix9d_ratio = round(vix9d / vix, 3) if (vix9d is not None and vix and vix > 0) else None

    vvix = vvix_series[-1][1] if vvix_series else None
    vvix_pct_1y = compute_percentile(vvix, [x for _, x in vvix_series]) if vvix is not None else None

    skew = skew_series[-1][1] if skew_series else None
    skew_pct_1y = compute_percentile(skew, [x for _, x in skew_series]) if skew is not None else None

    spy_row = next((r for r in cta_rows if r["ticker"] == "SPY"), None)
    qqq_row = next((r for r in cta_rows if r["ticker"] == "QQQ"), None)
    eq_scores = [r["metrics"]["cta_score"] for r in cta_rows if r["ticker"] in ("SPY", "QQQ", "IWM")]
    composite_cta = int(round(sum(eq_scores) / len(eq_scores))) if eq_scores else 0

    spy_rv1w = spy_row["metrics"]["rv_1w_est"] if spy_row else None
    spy_rv1m = spy_row["metrics"]["rv_1m_est"] if spy_row else None
    spy_rel_vol = spy_row["metrics"]["rel_vol"] if spy_row else None
    vrp = round(vix - spy_rv1m, 1) if (vix is not None and spy_rv1m is not None) else None

    vol_ctrl_alloc = compute_vol_control_allocation(vix, spy_rv1m, target_vol=10.0)
    vol_ctrl_flow, vol_ctrl_flow_note = compute_vol_control_flow(spy_rv1w, spy_rv1m, vix_ratio)

    # Trigger cliff detection on SPY / QQQ 50D & 200D
    cliff_items: list[str] = []
    for r in (spy_row, qqq_row):
        if r and r["metrics"].get("cliff_flags"):
            cliff_items.append(f"`{r['ticker']}` near {', '.join(r['metrics']['cliff_flags'])}")
    has_trigger_cliff = bool(cliff_items)

    # Factor stress detection (SMH or MTUM meaningfully below 200-DMA)
    smh_row = next((r for r in factor_rows if r["ticker"] == "SMH"), None)
    mtum_row = next((r for r in factor_rows if r["ticker"] == "MTUM"), None)
    rsp_row = next((r for r in factor_rows if r["ticker"] == "RSP"), None)
    hyg_row = next((r for r in factor_rows if r["ticker"] == "HYG"), None)
    ief_row = next((r for r in factor_rows if r["ticker"] == "IEF"), None)
    uup_row = next((r for r in factor_rows if r["ticker"] == "UUP"), None)

    smh_sma200 = smh_row["metrics"]["sma200"] if smh_row else None
    mtum_sma200 = mtum_row["metrics"]["sma200"] if mtum_row else None
    factor_stress = bool(
        (smh_sma200 is not None and smh_sma200 <= -5.0)
        or (mtum_sma200 is not None and mtum_sma200 <= -5.0)
    )

    es_cot = next((c for c in cot_rows if c["symbol"] == "ES"), None)
    nq_cot = next((c for c in cot_rows if c["symbol"] == "NQ"), None)
    es_pct = es_cot["lev_52w_pct"] if es_cot else None

    regime, stance = classify_positioning_regime(
        vix,
        vix_ratio,
        composite_cta,
        vol_ctrl_alloc,
        es_pct,
        vix9d_ratio=vix9d_ratio,
        vvix=vvix,
        skew=skew,
        has_trigger_cliff=has_trigger_cliff,
        factor_stress=factor_stress,
    )

    lines: list[str] = [
        f"## Systematic Flows & Positioning Daily Briefing — {now_hkt.strftime('%Y-%m-%d %H:%M HKT')}",
        "",
        f"**Positioning Regime: `{regime}`**",
        f"> **Desk Stance:** {stance}",
        "",
        "### Executive Positioning Snapshot",
        "| Pillar | Live Signal | Institutional Read |",
        "| :--- | :--- | :--- |",
    ]

    vix_delta_str = f" ({vix - vix_5d:+.2f} 5D)" if (vix is not None and vix_5d is not None) else ""
    if vix is not None and vix3m is not None and vix_ratio is not None:
        v9_part = f" · VIX9D **{vix9d:.2f}** ({vix9d_ratio:.2f}x)" if (vix9d is not None and vix9d_ratio is not None) else ""
        lines.append(
            f"| **Vol Term Structure** | VIX **{vix:.2f}**{vix_delta_str} · VIX3M **{vix3m:.2f}** · Ratio **{vix_ratio:.3f}**{v9_part} | **{term_label}** (1Y VIX: {vix_pct_1y:.0f}th pct) |"
        )
    if vvix is not None or skew is not None:
        tail_parts: list[str] = []
        tail_notes: list[str] = []
        if vvix is not None:
            tail_parts.append(f"VVIX **{vvix:.1f}** ({vvix_pct_1y:.0f}th 1Y)")
            tail_notes.append("Vol-of-vol stressed" if vvix >= 110 else ("Calm vol-of-vol" if vvix < 85 else "Normal vol-of-vol"))
        if skew is not None:
            tail_parts.append(f"SKEW **{skew:.1f}** ({skew_pct_1y:.0f}th 1Y)")
            tail_notes.append("Elevated tail-put demand" if skew >= 145 else ("Moderate tail hedging" if skew >= 135 else "Complacent tails"))
        lines.append(
            f"| **Dealer / Tail Stress** | {' · '.join(tail_parts)} | {' · '.join(tail_notes)} |"
        )
    if vol_ctrl_alloc is not None:
        rv_split = (
            f"SPY 1W RV **{spy_rv1w:.1f}%** vs 1M **{spy_rv1m:.1f}%**"
            if (spy_rv1w is not None and spy_rv1m is not None)
            else (f"SPY ~{spy_rv1m:.1f}% 1M RV" if spy_rv1m else "VIX-implied")
        )
        vrp_str = f" · VRP **{vrp:+.1f}**" if vrp is not None else ""
        lines.append(
            f"| **Vol-Control (10% Target)** | Alloc **{vol_ctrl_alloc:.0f}%** · Flow **`{vol_ctrl_flow}`** ({rv_split}{vrp_str}) | {vol_ctrl_flow_note} |"
        )
    cta_label = "Max Long" if composite_cta >= 60 else ("Long" if composite_cta >= 15 else ("Neutral / Mixed" if composite_cta > -15 else "Short / De-risking"))
    cliff_note = f" · **CLIFF ALERT:** {'; '.join(cliff_items)}" if cliff_items else ""
    lines.append(
        f"| **CTA Equity Trend** | Composite Score **{composite_cta:+d} / 100** (SPY/QQQ/IWM) | **{cta_label}**{cliff_note} |"
    )
    if smh_row or mtum_row:
        fb_parts: list[str] = []
        if smh_row and smh_sma200 is not None:
            fb_parts.append(f"SMH **{smh_sma200:+.1f}%** vs 200D")
        if mtum_row and mtum_sma200 is not None:
            fb_parts.append(f"MTUM **{mtum_sma200:+.1f}%** vs 200D")
        if rsp_row and rsp_row["metrics"]["sma200"] is not None:
            fb_parts.append(f"RSP **{rsp_row['metrics']['sma200']:+.1f}%** vs 200D")
        fb_read = "**AI / Momentum factor drawdown beneath index**" if factor_stress else "Factor & breadth tape constructive"
        lines.append(
            f"| **Factor & AI-Beta Tape** | {' · '.join(fb_parts)} | {fb_read} |"
        )
    if es_cot:
        nq_str = f" · NQ **{nq_cot['lev_net']:+,}**" if nq_cot else ""
        lines.append(
            f"| **CFTC COT (Lev Funds)** | ES Net **{es_cot['lev_net']:+,}** ({es_cot['lev_52w_pct']:.0f}th 52W){nq_str} | As of `{es_cot['date']}` ({es_cot['caveat']}) |"
        )
    lines.append("")

    if chart_url:
        lines.append(f"![VIX Term Structure Trend]({chart_url})")
        lines.append("")

    # Section 1: CTA Trend Signals & Flip Triggers + Shock Matrix
    lines.append("### 1. CTA Trend Signals, Flip Triggers & 1-Week Shock Matrix")
    if cta_rows:
        lines.append("| Ticker | Asset | Price (1W / 1M / YTD) | vs 20 / 50 / 200-DMA | Flip Triggers (20D / 50D / 200D) | 1W / 1M RV | CTA Score |")
        lines.append("| :--- | :--- | :--- | :--- | :--- | ---: | ---: |")
        for r in cta_rows:
            p = r["pos"]
            m = r["metrics"]
            tr = m["triggers"]
            px_str = f"${m['price']:.2f}" if m["price"] is not None else "—"
            perf_str = f"{p.get('Perf Week', '—')} / {p.get('Perf Month', '—')} / {p.get('Perf YTD', '—')}"
            sma_str = f"{p.get('SMA20', '—')} / {p.get('SMA50', '—')} / {p.get('SMA200', '—')}"
            trig_str = " / ".join(f"${tr[k]:.2f}" if tr[k] is not None else "—" for k in ("dma20", "dma50", "dma200"))
            rv_str = (
                f"{m['rv_1w_est']:.1f}% / {m['rv_1m_est']:.1f}%"
                if (m["rv_1w_est"] is not None and m["rv_1m_est"] is not None)
                else (f"— / {m['rv_1m_est']:.1f}%" if m["rv_1m_est"] is not None else "—")
            )
            lines.append(
                f"| **`{r['ticker']}`** | {r['label']} | **{px_str}** ({perf_str}) | {sma_str} | {trig_str} | {rv_str} | **{m['cta_score']:+d}** |"
            )

        shock_rows = compute_cta_shock_matrix(cta_rows)
        if shock_rows:
            lines.append("")
            lines.append("**1-Week Equity CTA Flow Scenarios (`SPY` / `QQQ` / `IWM` across 9 MA triggers):**")
            lines.append("| 1W Index Shock | Bullish Triggers | Est. CTA Score | Implied CTA Flow | Key `SPY`/`QQQ` 50D & 200D Flips |")
            lines.append("| :--- | ---: | ---: | :--- | :--- |")
            for sr in shock_rows:
                lines.append(
                    f"| **{sr['scenario']}** | {sr['above']} / {sr['total']} | **{sr['cta_score']:+d}** | {sr['flow']} | {sr['flips']} |"
                )
    else:
        lines.append("_ETF CTA data temporarily unavailable._")
    lines.append("")

    # Section 2: Factor Crowding, Breadth & Macro Liquidity Tape
    lines.append("### 2. Factor Crowding, Market Breadth & Macro Liquidity Tape")
    if factor_rows:
        lines.append("| Ticker | Factor / Proxy | Price (1W / 1M / YTD) | vs 50 / 200-DMA | 1W / 1M RV | Desk Signal |")
        lines.append("| :--- | :--- | :--- | :--- | ---: | :--- |")
        spy_1m = spy_row["metrics"]["perf_1m"] if spy_row else None
        ief_1m = ief_row["metrics"]["perf_1m"] if ief_row else None
        for r in factor_rows:
            p = r["pos"]
            m = r["metrics"]
            px_str = f"${m['price']:.2f}" if m["price"] is not None else "—"
            perf_str = f"{p.get('Perf Week', '—')} / {p.get('Perf Month', '—')} / {p.get('Perf YTD', '—')}"
            sma_str = f"{p.get('SMA50', '—')} / {p.get('SMA200', '—')}"
            rv_str = (
                f"{m['rv_1w_est']:.1f}% / {m['rv_1m_est']:.1f}%"
                if (m["rv_1w_est"] is not None and m["rv_1m_est"] is not None)
                else "—"
            )
            sig = r["role"]
            if r["ticker"] == "RSP" and m["perf_1m"] is not None and spy_1m is not None:
                spread = m["perf_1m"] - spy_1m
                sig = f"Breadth vs SPY 1M: **{spread:+.2f}%** ({'Broadening' if spread >= 0 else 'Narrow mega-cap'})"
            elif r["ticker"] == "HYG" and m["perf_1m"] is not None and ief_1m is not None:
                spread = m["perf_1m"] - ief_1m
                sig = f"HYG-IEF 1M: **{spread:+.2f}%** ({'Risk-on credit' if spread >= 0 else 'Credit lagging rates'})"
            elif r["ticker"] in ("SMH", "MTUM") and m["sma200"] is not None:
                sig = (
                    f"{r['role']} — **Below 200D ({m['sma200']:+.1f}%): factor unwind active**"
                    if m["sma200"] <= -5.0
                    else (f"{r['role']} — Healthy uptrend" if m["sma200"] > 0 else f"{r['role']} — Watch 200D test")
                )
            elif r["ticker"] == "UUP" and m["sma200"] is not None:
                sig = (
                    f"USD strong ({m['sma200']:+.1f}% vs 200D) — tighter global liquidity"
                    if m["sma200"] >= 2.0
                    else "USD contained — supportive liquidity"
                )
            lines.append(
                f"| **`{r['ticker']}`** | {r['label']} | **{px_str}** ({perf_str}) | {sma_str} | {rv_str} | {sig} |"
            )
    else:
        lines.append("_Factor & breadth tape temporarily unavailable._")
    lines.append("")

    # Section 3: CFTC COT
    lines.append("### 3. CFTC Commitment of Traders (TFF — Leveraged Funds vs. Asset Managers)")
    if cot_rows:
        lines.append("| Contract | Market | Date | Lev Funds Net | 1W Chg | 4W Chg | % OI | 52W Pct | Asset Mgrs Net | Context / Caveat |")
        lines.append("| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |")
        for c in cot_rows:
            w1 = f"{c['lev_wow']:+,}" if c["lev_wow"] is not None else "—"
            w4 = f"{c['lev_4w']:+,}" if c["lev_4w"] is not None else "—"
            lines.append(
                f"| **`{c['symbol']}`** | {c['name']} | {c['date']} | **{c['lev_net']:+,}** | {w1} | {w4} | {c['lev_pct_oi']:+.1f}% | **{c['lev_52w_pct']:.0f}%** | {c['am_net']:+,} | {c['caveat']} |"
            )
        lines.append("")
        lines.append("_Note: CFTC COT is published Fridays for Tuesday close (3–5d lag). Short `ZN`/`ES` Lev Funds offsetting Asset Mgr longs reflect cash-futures basis/hedge books rather than pure directional bearishness; prefer 4W trends over single-week roll prints._")
    else:
        lines.append("_CFTC COT data temporarily unavailable._")
    lines.append("")

    # Section 4: Mechanical Flow Calendar & Structural Blind Spots
    cal_flags = compute_mechanical_calendar(now_hkt.date(), spy_rel_vol=spy_rel_vol)
    lines.append("### 4. Mechanical Flow Calendar & Desk Context")
    for title, desc in cal_flags:
        lines.append(f"- **{title}:** {desc}")
    lines.append("- **Coverage Boundary (Free Public Feeds):** Tracks systematic CTAs, Vol-Control flow direction, CBOE vol/tail skew, ETF factor crowding, and CFTC futures COT. For single-stock pod-shop gross/net crowding or intraday 0DTE dealer gamma, cross-check each stock's Short Interest / IV / Volume tab (`NBIS`, `BE`, `EROC`, `RKT`).")
    lines.append("")
    lines.append("---")
    lines.append("_Automated daily monitor via GitHub Actions (`scripts/monitor_positioning.py`)._")

    hist_row = {
        "date": vix_date,
        "vix": f"{vix:.2f}" if vix is not None else "",
        "vix3m": f"{vix3m:.2f}" if vix3m is not None else "",
        "vix_ratio": f"{vix_ratio:.3f}" if vix_ratio is not None else "",
        "vix9d": f"{vix9d:.2f}" if vix9d is not None else "",
        "vvix": f"{vvix:.2f}" if vvix is not None else "",
        "skew": f"{skew:.2f}" if skew is not None else "",
        "spy_price": spy_row["pos"].get("Price", "") if spy_row else "",
        "qqq_price": qqq_row["pos"].get("Price", "") if qqq_row else "",
        "cta_score": str(composite_cta),
        "rv_1w": f"{spy_rv1w:.1f}" if spy_rv1w is not None else "",
        "rv_1m": f"{spy_rv1m:.1f}" if spy_rv1m is not None else "",
        "vol_ctrl_alloc_pct": f"{vol_ctrl_alloc:.1f}" if vol_ctrl_alloc is not None else "",
        "vol_ctrl_flow": vol_ctrl_flow,
        "smh_sma200": f"{smh_sma200:.2f}" if smh_sma200 is not None else "",
        "mtum_sma200": f"{mtum_sma200:.2f}" if mtum_sma200 is not None else "",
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
    vix_series = fetch_cboe_series(*CBOE_URLS["VIX"], tail=260)
    vix3m_series = fetch_cboe_series(*CBOE_URLS["VIX3M"], tail=260)
    vix9d_series = fetch_cboe_series(*CBOE_URLS["VIX9D"], tail=260)
    vvix_series = fetch_cboe_series(*CBOE_URLS["VVIX"], tail=260)
    skew_series = fetch_cboe_series(*CBOE_URLS["SKEW"], tail=260)

    all_tickers = [sym for sym, _ in CTA_BENCHMARKS] + [sym for sym, _, _ in FACTOR_BENCHMARKS]
    etf_data = fetch_finviz_etf_batch(all_tickers)

    cta_rows: list[dict[str, Any]] = []
    for sym, label in CTA_BENCHMARKS:
        pos = etf_data.get(sym)
        if pos:
            cta_rows.append({"ticker": sym, "label": label, "pos": pos, "metrics": compute_cta_metrics(pos)})

    factor_rows: list[dict[str, Any]] = []
    for sym, label, role in FACTOR_BENCHMARKS:
        pos = etf_data.get(sym)
        if pos:
            factor_rows.append({"ticker": sym, "label": label, "role": role, "pos": pos, "metrics": compute_cta_metrics(pos)})

    cot_rows = fetch_cftc_cot()

    if args.chart:
        render_vix_term_svg(vix_series, vix3m_series, Path(args.chart), vix9d_series=vix9d_series)

    md, hist_row = build_markdown(
        vix_series=vix_series,
        vix3m_series=vix3m_series,
        vix9d_series=vix9d_series,
        vvix_series=vvix_series,
        skew_series=skew_series,
        cta_rows=cta_rows,
        factor_rows=factor_rows,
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
