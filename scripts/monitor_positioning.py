#!/usr/bin/env python3
"""Daily Systematic Flows & Institutional Positioning Monitor (v3).

Uses Python 3.12 standard library only (zero external pip dependencies).
Free official / public data sources:
  1. CBOE Official Daily Index CSVs (cdn.cboe.com) ->
       - 5-point Vol Term Structure: VIX1D (0DTE/1DTE proxy), VIX9D, VIX, VIX3M, VIX6M
       - Dealer / Tail Stress: VVIX, SKEW
       - Dispersion & Implied Correlation Pod-Pinch Radar: COR1M, COR3M, DSPX (DSPX - VIX spread)
       - Cross-Index Equity Vol Spreads: VXN (Nasdaq-100), RVX (Russell 2000)
  2. CBOE Official Daily Options Market Statistics JSON (cdn.cboe.com/data/us/options/market_statistics/daily) ->
       - Spot & 5-Session Avg Put/Call Ratios + Open-Interest Put/Call across Total, Single-Stock Equity (retail
         call-chasing gauge), SPX Index (institutional hedging), ETPs, and VIX Options (tail-call inventory)
  3. Finviz Batch ETF Screener (v=171 Technical & v=141 Performance; fallback to quote.ashx) ->
       - Core CTA benchmarks (SPY, QQQ, IWM, TLT, DBMF): notional-weighted & equal-weight CTA scores,
         20/50/200-DMA dollar triggers, cliff alerts, delta-score 1W shock matrix, 1W vs 1M RV
       - Factor, Style, Breadth & Macro Liquidity tape (RSP, MTUM, SMH, SPHB, SPLV, IWF, IWD, HYG, IEF, UUP, FXY, GLD)
  4. CFTC Public Reporting API (TFF Financial Futures, gpe5-46if) ->
       - 6 contracts (ES, NQ, RTY, ZN, VIX Futures 1170E1, JPY Carry 097741): Leveraged Funds, Asset Managers
         & Dealer net positioning, 1W/4W deltas, 52W percentiles, basis-trade & roll-week flags
  5. Local Cross-Monitor Macro & Credit Veto (data/fedwatch-history.csv & data/ai-credit-history.csv) ->
       - 10Y Real Yield / FedWatch regime + ORCL / CRWV / Ford 5Y CDS contagion read-across to NBIS, BE, EROC, RKT
  6. Deterministic Mechanical Flow Calendar, 9-Signal PM Gross/Net Sizing Scorecard & 7-Point Free-Data Boundary
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import re
import statistics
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
    "VIX1D": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX1D_History.csv", "CLOSE"),
    "VIX9D": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX9D_History.csv", "CLOSE"),
    "VIX": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv", "CLOSE"),
    "VIX3M": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX3M_History.csv", "CLOSE"),
    "VIX6M": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX6M_History.csv", "CLOSE"),
    "VVIX": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/VVIX_History.csv", "VVIX"),
    "SKEW": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/SKEW_History.csv", "SKEW"),
    "COR1M": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/COR1M_History.csv", "CLOSE"),
    "COR3M": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/COR3M_History.csv", "CLOSE"),
    "DSPX": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/DSPX_History.csv", "DSPX"),
    "VXN": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/VXN_History.csv", "CLOSE"),
    "RVX": ("https://cdn.cboe.com/api/global/us_indices/daily_prices/RVX_History.csv", "CLOSE"),
}
CBOE_VIX_URL = CBOE_URLS["VIX"][0]
CBOE_VIX3M_URL = CBOE_URLS["VIX3M"][0]
CBOE_DAILY_OPTIONS_URL = "https://cdn.cboe.com/data/us/options/market_statistics/daily/{date}_daily_options"
CFTC_TFF_URL = "https://publicreporting.cftc.gov/resource/gpe5-46if.json"

# Institutional US equity CTA futures liquidity weights (ES ~50%, NQ ~35%, RTY ~15%)
CTA_EQUITY_WEIGHTS: dict[str, float] = {"SPY": 0.50, "QQQ": 0.35, "IWM": 0.15}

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
    ("SPHB", "S&P High Beta", "High-Beta Risk Appetite"),
    ("SPLV", "S&P Low Volatility", "Defensive Low-Vol Benchmark"),
    ("IWF", "Russell 1000 Growth", "Long-Duration Growth"),
    ("IWD", "Russell 1000 Value", "Short-Duration Value"),
    ("HYG", "High-Yield Credit", "Credit Risk Appetite"),
    ("IEF", "7-10Y Treasury", "Credit Benchmark"),
    ("UUP", "US Dollar Index", "Global USD Liquidity"),
    ("FXY", "Japanese Yen", "Global Carry-Trade Funding"),
    ("GLD", "Gold Trust", "Hard-Asset / De-Dollarization"),
]

COT_CONTRACTS: list[tuple[str, str, str]] = [
    ("13874A", "ES", "S&P 500 E-Mini"),
    ("209742", "NQ", "Nasdaq-100 E-Mini"),
    ("239742", "RTY", "Russell 2000 E-Mini"),
    ("043602", "ZN", "10Y US Treasury"),
    ("1170E1", "VIX", "CBOE VIX Futures"),
    ("097741", "JPY", "Japanese Yen (6J)"),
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
    # v3 institutional columns (appended for 100% backward compatibility)
    "vix1d",
    "vix6m",
    "cor1m",
    "cor3m",
    "dspx",
    "disp_spread",
    "vxn",
    "rvx",
    "pc_total",
    "pc_equity",
    "pc_spx",
    "pc_vix",
    "vix_cot_lev_net",
    "jpy_cot_lev_net",
    "sphb_splv_1w",
    "iwf_iwd_1w",
    "cta_weighted_score",
    "pm_score",
    "pm_call",
]

COVERAGE_BOUNDARY: list[str] = [
    "**Prime-Brokerage HF Gross/Net Leverage & Pod Crowding (Invisible):** Goldman Sachs PB, Morgan Stanley PB, and JPM Prime daily L/S Gross & Net leverage percentiles, single-name VIP crowding scores, and multi-manager factor de-grossing flows are strictly proprietary client data. `MTUM`, `SMH`, and `SPHB - SPLV` only observe *price consequences* after pods trade, not pre-unwind gross leverage.",
    "**Strike-Level Intraday 0DTE / 1DTE Dealer Gamma (GEX), Vanna & Charm (Invisible):** Free CBOE feeds give end-of-day `VIX1D`, `VIX9D`, `VVIX`, and aggregate Put/Call volume & OI, but **lack signed customer trade direction** (whether puts/calls were bought-to-open or sold-to-open). Computing real dealer gamma flip strikes requires paid OPRA / CBOE Open-Close signed customer-origin feeds (e.g., SpotGamma, Tier1Alpha, MenthorQ).",
    "**Multi-Speed Institutional CTA Dollar-Notional Models (Approximated):** Our `20/50/200-DMA` model captures major medium/long-term trend cliffs on `SPY`/`QQQ`/`IWM`/`TLT`, whereas bank QIS desks (Nomura, GS, DB, UBS) model 10+ lookback speeds, volatility-scaled position caps, and cross-asset correlations across 60+ global futures markets in exact `$B` notional.",
    "**OTC Dispersion, Variance Swaps & Autocallable Structured-Note Barriers (Partially Proxied):** `COR1M` + `DSPX` expose the *listed* S&P 500 dispersion pinch, but bespoke OTC single-stock/basket dispersion books, bank QIS variance-swap Vega supply, and Korean/retail autocallable knock-in barriers do not report to any public tape.",
    "**Corporate Buyback Execution, Dark-Pool Prints & MOC Imbalances (Calendar-Only):** Public feeds only allow deterministic blackout calendar estimation (~2W pre-quarter-end to ~3W post) rather than live VWAP 10b5-1 corporate desk execution, FINRA off-exchange dark-pool institutional block direction, or NYSE/Nasdaq 15:50 ET MOC imbalance feeds.",
    "**Real-Time Short Borrow Utilization, Cost-to-Borrow (CTB) & Squeeze Recall Risk (Lagged):** Finviz/exchange Short Interest updates bi-monthly with a ~10-day settlement lag; intraday stock-loan utilization spikes, fee surges, and prime-broker recall notices require S3 Partners, Ortex, or Hazeltree.",
    "**CFTC COT Structural Lag & Basis Contamination (3–5d Lag):** CFTC TFF reports Friday afternoon for **Tuesday's close** and mixes directional macro bets with cash-futures basis (`ZN`), equity index swap/ETF arbitrage (`ES`), and quarterly roll noise. Treat COT as a slow crowding anchor, never a next-day timing trigger.",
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


def _f(val: float | None, spec: str = ".1f", suffix: str = "", dash: str = "—") -> str:
    return dash if val is None else f"{val:{spec}}{suffix}"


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


def parse_cboe_daily_options_payload(date_str: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Extract Put/Call volume ratios and Open-Interest skew from a CBOE daily_options JSON payload."""
    rmap: dict[str, float] = {}
    for item in payload.get("ratios") or []:
        nm = str(item.get("name") or "").strip().upper()
        val = _parse_float(item.get("value"))
        if nm and val is not None:
            rmap[nm] = val

    def _book(section: str) -> dict[str, float | int | None]:
        entries = payload.get(section) or []
        vol = next((x for x in entries if str(x.get("name") or "").upper() == "VOLUME"), {})
        oi = next((x for x in entries if str(x.get("name") or "").upper() == "OPEN INTEREST"), {})
        v_tot = int(vol.get("total") or 0)
        oi_call = int(oi.get("call") or 0)
        oi_put = int(oi.get("put") or 0)
        oi_tot = int(oi.get("total") or 0)
        oi_pc = round(oi_put / oi_call, 2) if oi_call > 0 else None
        oi_cp = round(oi_call / oi_put, 2) if oi_put > 0 else None
        return {"vol_total": v_tot, "oi_call": oi_call, "oi_put": oi_put, "oi_total": oi_tot, "oi_pc": oi_pc, "oi_cp": oi_cp}

    return {
        "date": date_str,
        "total_pc": rmap.get("TOTAL PUT/CALL RATIO"),
        "equity_pc": rmap.get("EQUITY PUT/CALL RATIO"),
        "index_pc": rmap.get("INDEX PUT/CALL RATIO"),
        "etp_pc": rmap.get("EXCHANGE TRADED PRODUCTS PUT/CALL RATIO"),
        "spx_pc": rmap.get("SPX + SPXW + SPXO PUT/CALL RATIO"),
        "vix_pc": rmap.get("CBOE VOLATILITY INDEX (VIX) PUT/CALL RATIO"),
        "total_book": _book("SUM OF ALL PRODUCTS"),
        "equity_book": _book("EQUITY OPTIONS"),
        "spx_book": _book("SPX + SPXW + SPXO"),
        "vix_book": _book("CBOE VOLATILITY INDEX (VIX)"),
    }


def summarize_cboe_options(daily_snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize spot + 5-session moving average Put/Call ratios & retail-vs-institutional sentiment split."""
    if not daily_snapshots:
        return {}
    ordered = sorted(daily_snapshots, key=lambda x: x["date"])
    latest = ordered[-1]

    def _avg5(key: str) -> float | None:
        vals = [x[key] for x in ordered[-5:] if x.get(key) is not None]
        return round(sum(vals) / len(vals), 2) if vals else None

    eq_5d = _avg5("equity_pc")
    spx_5d = _avg5("spx_pc")
    tot_5d = _avg5("total_pc")
    vix_5d = _avg5("vix_pc")
    eq_spot = latest.get("equity_pc")
    spx_spot = latest.get("spx_pc")
    inst_retail_gap = round((spx_spot - eq_spot), 2) if (spx_spot is not None and eq_spot is not None) else None
    inst_retail_gap_5d = round((spx_5d - eq_5d), 2) if (spx_5d is not None and eq_5d is not None) else None

    spx_oi_pc = (latest.get("spx_book") or {}).get("oi_pc")
    vix_oi_cp = (latest.get("vix_book") or {}).get("oi_cp")
    eq_oi_pc = (latest.get("equity_book") or {}).get("oi_pc")

    if eq_spot is not None and eq_spot <= 0.48 and (spx_spot or 0) >= 0.78:
        read = "**Retail single-stock call froth vs. institutional SPX/VIX hedging**"
    elif eq_spot is not None and eq_spot >= 0.80:
        read = "**Broad retail put capitulation / fear (contrarian support)**"
    elif (spx_spot or 0) >= 1.10:
        read = "**Heavy institutional index put buying active**"
    else:
        read = "Balanced options put/call flow"

    return {
        "date": latest["date"],
        "sessions": len(ordered),
        "total_pc": latest.get("total_pc"),
        "total_pc_5d": tot_5d,
        "equity_pc": eq_spot,
        "equity_pc_5d": eq_5d,
        "index_pc": latest.get("index_pc"),
        "etp_pc": latest.get("etp_pc"),
        "spx_pc": spx_spot,
        "spx_pc_5d": spx_5d,
        "vix_pc": latest.get("vix_pc"),
        "vix_pc_5d": vix_5d,
        "inst_retail_gap": inst_retail_gap,
        "inst_retail_gap_5d": inst_retail_gap_5d,
        "spx_oi_pc": spx_oi_pc,
        "eq_oi_pc": eq_oi_pc,
        "vix_oi_cp": vix_oi_cp,
        "total_vol_m": round(((latest.get("total_book") or {}).get("vol_total") or 0) / 1_000_000.0, 2),
        "spx_oi_m": round(((latest.get("spx_book") or {}).get("oi_total") or 0) / 1_000_000.0, 2),
        "vix_oi_m": round(((latest.get("vix_book") or {}).get("oi_total") or 0) / 1_000_000.0, 2),
        "read": read,
    }


def fetch_cboe_options_stats(trading_dates: list[str], lookback: int = 5) -> dict[str, Any]:
    """Fetch last `lookback` trading dates of official CBOE options market statistics JSON."""
    snaps: list[dict[str, Any]] = []
    for d_str in trading_dates[-lookback:]:
        try:
            raw = json.loads(http_get(CBOE_DAILY_OPTIONS_URL.format(date=d_str), timeout=12).decode("utf-8"))
            if isinstance(raw, dict) and raw.get("ratios"):
                snaps.append(parse_cboe_daily_options_payload(d_str, raw))
        except Exception as exc:
            print(f"[warn] CBOE daily_options unavailable ({d_str}): {exc}", file=sys.stderr)
    return summarize_cboe_options(snaps)


def compute_percentile(value: float, series: list[float]) -> float:
    if not series:
        return 50.0
    below = sum(1 for x in series if x <= value)
    return round((below / len(series)) * 100.0, 1)


def analyze_dispersion_correlation(
    vix_series: list[tuple[str, float]],
    cor1m_series: list[tuple[str, float]],
    cor3m_series: list[tuple[str, float]],
    dspx_series: list[tuple[str, float]],
    vxn_series: list[tuple[str, float]] | None = None,
    rvx_series: list[tuple[str, float]] | None = None,
) -> dict[str, Any]:
    """Diagnose S&P 500 dispersion pod crowding (COR1M, COR3M, DSPX - VIX) and cross-index vol spreads (VXN, RVX)."""
    vix = vix_series[-1][1] if vix_series else None
    cor1m = cor1m_series[-1][1] if cor1m_series else None
    cor3m = cor3m_series[-1][1] if cor3m_series else None
    dspx = dspx_series[-1][1] if dspx_series else None
    vxn = (vxn_series or [])[-1][1] if vxn_series else None
    rvx = (rvx_series or [])[-1][1] if rvx_series else None

    cor1m_pct = compute_percentile(cor1m, [x for _, x in cor1m_series]) if cor1m is not None else None
    dspx_pct = compute_percentile(dspx, [x for _, x in dspx_series]) if dspx is not None else None
    disp_spread = round(dspx - vix, 1) if (dspx is not None and vix is not None) else None
    cor_slope = round(cor3m - cor1m, 1) if (cor3m is not None and cor1m is not None) else None
    vxn_spread = round(vxn - vix, 2) if (vxn is not None and vix is not None) else None
    rvx_spread = round(rvx - vix, 2) if (rvx is not None and vix is not None) else None

    pinch = bool(
        cor1m is not None
        and (cor1m <= 14.0 or (cor1m_pct is not None and cor1m_pct <= 15.0))
        and (disp_spread is None or disp_spread >= 15.0)
    )
    corr_spike = bool(cor1m is not None and cor1m >= 32.0)

    if pinch:
        read = (
            f"**EXTREME CORRELATION PINCH (`COR1M` {cor1m:.1f}%)** — dispersion pods pinning index VIX artificially low "
            f"while single-stock dispersion (`DSPX` {_f(dspx, '.1f')}) stays high; vulnerable to violent correlation snapback"
        )
    elif corr_spike:
        read = f"**Correlation stress active (`COR1M` {cor1m:.1f}%)** — macro beta dominating single-stock alpha"
    else:
        read = "Normal index correlation / dispersion regime"

    return {
        "cor1m": cor1m,
        "cor1m_pct": cor1m_pct,
        "cor3m": cor3m,
        "cor_slope": cor_slope,
        "dspx": dspx,
        "dspx_pct": dspx_pct,
        "disp_spread": disp_spread,
        "vxn": vxn,
        "vxn_spread": vxn_spread,
        "rvx": rvx,
        "rvx_spread": rvx_spread,
        "pinch": pinch,
        "corr_spike": corr_spike,
        "read": read,
    }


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
        "rsi": _parse_float(pos.get("RSI (14)")),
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


def compute_weighted_cta_score(cta_rows: list[dict[str, Any]]) -> tuple[int, int]:
    """Return (equal_weight_score, notional_weighted_score) across SPY (50%), QQQ (35%), IWM (15%)."""
    eq_rows = [r for r in cta_rows if r["ticker"] in ("SPY", "QQQ", "IWM")]
    if not eq_rows:
        return 0, 0
    eq_avg = int(round(sum(r["metrics"]["cta_score"] for r in eq_rows) / len(eq_rows)))
    w_sum = sum(CTA_EQUITY_WEIGHTS.get(r["ticker"], 0.0) for r in eq_rows)
    if w_sum <= 0:
        return eq_avg, eq_avg
    w_avg = int(
        round(
            sum(r["metrics"]["cta_score"] * CTA_EQUITY_WEIGHTS.get(r["ticker"], 0.0) for r in eq_rows) / w_sum
        )
    )
    return eq_avg, w_avg


def compute_vol_control_allocation(vix: float | None, rv_1m_est: float | None, target_vol: float = 10.0) -> float | None:
    """Estimate 10%-target Vol-Control fund equity allocation % (capped at 150%)."""
    eff_vol = rv_1m_est if (rv_1m_est and rv_1m_est > 0) else vix
    if not eff_vol or eff_vol <= 0:
        return None
    if rv_1m_est and vix:
        eff_vol = 0.70 * rv_1m_est + 0.30 * vix
    return round(min(150.0, (target_vol / eff_vol) * 100.0), 1)


def compute_vol_control_details(
    vix: float | None,
    rv_1w: float | None,
    rv_1m: float | None,
    target_vol: float = 10.0,
) -> dict[str, float | None]:
    """Compute Fast (1M-RV) vs Blended Vol-Control allocations, projected steady-state delta, and daily SPY breakeven %."""
    blended = compute_vol_control_allocation(vix, rv_1m, target_vol=target_vol)
    fast_cur = round(min(150.0, (target_vol / rv_1m) * 100.0), 1) if (rv_1m and rv_1m > 0) else None
    # Steady-state allocation if current 1W RV replaces 1M RV while VIX holds steady
    proj_blended = compute_vol_control_allocation(vix, rv_1w, target_vol=target_vol) if (rv_1w and rv_1w > 0) else None
    # Next 5-session (~25% of 21D window) marginal allocation shift
    delta_5d = round((proj_blended - blended) * (5.0 / 21.0), 1) if (proj_blended is not None and blended is not None) else None
    # Daily SPY close-to-close move % above which realized vol expands (annualized RV / sqrt(252))
    breakeven_daily_pct = round(rv_1m / math.sqrt(252), 2) if (rv_1m and rv_1m > 0) else None
    return {
        "blended_alloc": blended,
        "fast_alloc": fast_cur,
        "projected_alloc": proj_blended,
        "delta_5d_pp": delta_5d,
        "breakeven_daily_pct": breakeven_daily_pct,
    }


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
    """Simulate 1-week equity shock scenarios (+2%, Flat, -1.5%, -3%) across SPY/QQQ/IWM CTA triggers.

    Implied flow is driven by *marginal score change (delta_score) and fresh DMA trigger flips*, not static level.
    """
    eq_rows = [r for r in cta_rows if r["ticker"] in ("SPY", "QQQ", "IWM")]
    if not eq_rows:
        return []

    base_eq, base_w = compute_weighted_cta_score(eq_rows)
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
        scores: list[tuple[str, float]] = []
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
                cur_dist = m.get(f"sma{dma_label[:-1]}")
                if shock != 0.0 and r["ticker"] in ("SPY", "QQQ") and key in ("dma50", "dma200") and cur_dist is not None:
                    if cur_dist >= 0 and dist_pct < 0:
                        notable.append(f"{r['ticker']} breaks {dma_label}")
                    elif cur_dist < 0 and dist_pct >= 0:
                        notable.append(f"{r['ticker']} reclaims {dma_label}")
                s_sum += max(-1.0, min(1.0, dist_pct / 5.0)) * w
                w_sum += w
            if w_sum > 0:
                scores.append((r["ticker"], (s_sum / w_sum) * 100.0))

        comp = int(round(sum(s for _, s in scores) / len(scores))) if scores else 0
        wt_sum = sum(CTA_EQUITY_WEIGHTS.get(tk, 0.0) for tk, _ in scores)
        w_comp = int(round(sum(s * CTA_EQUITY_WEIGHTS.get(tk, 0.0) for tk, s in scores) / wt_sum)) if wt_sum > 0 else comp
        delta = comp - base_eq
        w_delta = w_comp - base_w

        if shock == 0.0 or abs(w_delta) <= 4:
            flow = "Minimal Marginal CTA Turnover (Hold)"
        elif w_delta >= 18 or (w_delta >= 10 and any("reclaims" in n for n in notable)):
            flow = "CTA Buying / Short-Covering Acceleration"
        elif w_delta > 4:
            flow = "Modest CTA Re-Risking Bid"
        elif w_delta <= -20 or any("breaks 200D" in n or "breaks 50D" in n for n in notable):
            flow = "Broad CTA Selling / Cliff De-risking"
        else:
            flow = "Moderate CTA Supply"

        results.append(
            {
                "scenario": label,
                "above": above_cnt,
                "total": total_cnt,
                "cta_score": comp,
                "weighted_score": w_comp,
                "delta_score": delta,
                "weighted_delta": w_delta,
                "flow": flow,
                "flips": ", ".join(notable) if notable else "No major SPY/QQQ 50D/200D flips",
            }
        )
    return results


def _third_friday(year: int, month: int) -> dt.date:
    first = dt.date(year, month, 1)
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

    next_month = dt.date(ref_date.year + (1 if ref_date.month == 12 else 0), 1 if ref_date.month == 12 else ref_date.month + 1, 1)
    month_end = next_month - dt.timedelta(days=1)
    days_to_me = (month_end - ref_date).days
    if 0 <= days_to_me <= 5:
        me_label = "Quarter/Year-End Rebalance" if ref_date.month in (3, 6, 9, 12) else "Month-End Rebalance"
        flags.append((me_label, f"{days_to_me}d to `{month_end.isoformat()}` — pension/target-date equity-vs-bond rebalance flows."))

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

    is_year_end_holiday = md_tuple >= (12, 22) or md_tuple <= (1, 3)
    if is_year_end_holiday or (spy_rel_vol is not None and spy_rel_vol < 0.65):
        rv_note = f"SPY RelVol **{spy_rel_vol:.2f}x** avg" if spy_rel_vol is not None else "year-end holiday week"
        flags.append(("Thin Liquidity Tape", f"{rv_note} — compressed headline VIX can mask sharp air-pocket gap risk."))

    if not flags:
        flags.append(("Clean Flow Window", "No OpEx, quarter-end rebalance, or peak buyback blackout overlap today."))
    return flags


def fetch_cftc_cot() -> list[dict[str, Any]]:
    """Fetch 52-week CFTC TFF COT for ES, NQ, RTY, ZN, VIX, and JPY with Asset Mgr/Dealer decomposition."""
    codes = ",".join(f"'{c}'" for c, _, _ in COT_CONTRACTS)
    query = urllib.parse.urlencode(
        {
            "$limit": "450",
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
        dealer_net = _net(latest, "dealer_positions_long_all", "dealer_positions_short_all")
        oi = int(float(latest.get("open_interest_all") or 0))
        lev_wow = lev_net - _net(prev_1w, "lev_money_positions_long", "lev_money_positions_short") if prev_1w else None
        lev_4w = lev_net - _net(prev_4w, "lev_money_positions_long", "lev_money_positions_short") if prev_4w else None

        hist_nets = [_net(r, "lev_money_positions_long", "lev_money_positions_short") for r in deduped[:52]]
        am_hist = [_net(r, "asset_mgr_positions_long", "asset_mgr_positions_short") for r in deduped[:52]]
        pct_52w = compute_percentile(float(lev_net), [float(x) for x in hist_nets])
        am_pct_52w = compute_percentile(float(am_net), [float(x) for x in am_hist])
        net_pct_oi = round((lev_net / oi) * 100.0, 1) if oi > 0 else 0.0

        caveats: list[str] = []
        if sym == "ZN" and lev_net < 0 and am_net > 0 and abs(net_pct_oi) >= 20.0:
            caveats.append("Basis trade (NOT directional)")
        elif sym == "ES" and lev_net < 0 and am_net > 0:
            caveats.append("Index hedge/arb vs Asset Mgr long")
        elif sym == "VIX":
            caveats.append("Short-vol squeeze fuel if <20th pct" if lev_net < 0 and pct_52w <= 20 else "Vol carry / tail hedge")
        elif sym == "JPY":
            caveats.append("Yen carry funding short" if (lev_net < 0 and am_net < 0) else "FX macro positioning")
        if sym in ("ES", "NQ", "RTY", "ZN") and is_quarterly_roll_date(report_date):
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
                "am_52w_pct": am_pct_52w,
                "dealer_net": dealer_net,
                "oi": oi,
                "caveat": "; ".join(caveats),
            }
        )
    return out


def read_cross_monitor_context(fedwatch_csv: Path | None, ai_credit_csv: Path | None) -> dict[str, Any]:
    """Read latest US Real/Nominal 10Y rates and ORCL/CRWV/Ford 5Y CDS from local repo CSVs."""
    out: dict[str, Any] = {}
    if fedwatch_csv and fedwatch_csv.exists():
        try:
            with fedwatch_csv.open("r", encoding="utf-8", newline="") as f:
                rows = [r for r in csv.DictReader(f) if _parse_float(r.get("us10y")) is not None or _parse_float(r.get("real_10y")) is not None]
            if rows:
                last = rows[-1]
                out["rates_date"] = last.get("date", "")
                out["us10y"] = _parse_float(last.get("us10y"))
                out["real_10y"] = _parse_float(last.get("real_10y"))
                out["rates_regime"] = (last.get("regime") or "").strip()
        except Exception:
            pass

    if ai_credit_csv and ai_credit_csv.exists():
        try:
            with ai_credit_csv.open("r", encoding="utf-8", newline="") as f:
                rows = [r for r in csv.DictReader(f) if _parse_float(r.get("orcl_5y_bp")) is not None or _parse_float(r.get("crwv_5y_bp")) is not None]
            if rows:
                last = rows[-1]
                out["credit_date"] = last.get("date", "")
                out["orcl_cds"] = _parse_float(last.get("orcl_5y_bp"))
                out["crwv_cds"] = _parse_float(last.get("crwv_5y_bp"))
                out["ford_cds"] = _parse_float(last.get("ford_5y_bp"))
        except Exception:
            pass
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
    correlation_pinch: bool = False,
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
    if (
        (has_trigger_cliff and (factor_stress or correlation_pinch or (skew is not None and skew >= 145.0) or (vvix is not None and vvix >= 110.0)))
        or (factor_stress and ((skew is not None and skew >= 145.0) or correlation_pinch))
    ):
        pinch_txt = " and single-digit `COR1M` dispersion pinch" if correlation_pinch else ""
        return (
            "FRAGILE / TRIGGER CLIFF",
            f"Headline VIX looks calm, but `SPY`/`QQQ` sit near 50D/200D CTA flip levels with elevated tail hedging (`SKEW`), AI-beta (`SMH`/`MTUM`) drawdown{pinch_txt}. Avoid chasing breakouts; keep tight net beta, stage entries on confirmed support holds, and fund cheap index puts.",
        )
    if (
        (vix_ratio is not None and vix_ratio <= 0.93)
        and cta_score >= 10
        and not factor_stress
        and not correlation_pinch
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


def build_pm_positioning_scorecard(ctx: dict[str, Any]) -> dict[str, Any]:
    """Nine-signal hedge fund PM Gross/Net sizing scorecard (-2..+2 per signal)."""
    rows: list[tuple[str, str, int, str]] = []

    def add(name: str, live: str, score: int, why: str) -> None:
        rows.append((name, live, max(-2, min(2, score)), why))

    # 1. Vol Term Structure
    vr, v9r = ctx.get("vix_ratio"), ctx.get("vix9d_ratio")
    if vr is None:
        sc = 0
    elif vr >= 1.02 or (v9r is not None and v9r >= 1.08):
        sc = -2
    elif vr >= 0.95:
        sc = -1
    elif vr <= 0.82 and (v9r is None or v9r <= 0.88):
        sc = 2
    elif vr <= 0.90:
        sc = 1
    else:
        sc = 0
    add("Vol Term Structure", f"VIX/VIX3M {_f(vr, '.3f')} · VIX9D/VIX {_f(v9r, '.2f', 'x')} · VIX1D {_f(ctx.get('vix1d'), '.2f')}", sc, "Steep contango funds carry; >1.0 triggers forced vol-control selling")

    # 2. Dispersion & Implied Correlation Pinch
    c1, dsp, vxns = ctx.get("cor1m"), ctx.get("disp_spread"), ctx.get("vxn_spread")
    if ctx.get("corr_pinch"):
        sc = -2
    elif c1 is not None and (c1 <= 16.0 or (vxns is not None and vxns >= 6.0)):
        sc = -1
    elif c1 is not None and 18.0 <= c1 <= 28.0:
        sc = 1
    else:
        sc = 0
    add("Dispersion / Correlation Pinch", f"COR1M {_f(c1, '.1f', '%')} · DSPX−VIX {_f(dsp, '+.1f')} pts · VXN−VIX {_f(vxns, '+.1f')} pts", sc, "Single-digit COR1M = dispersion pods pinning VIX; violent snapback risk")

    # 3. Tail Skew & Vol-of-Vol
    sk, vv = ctx.get("skew"), ctx.get("vvix")
    sc = 0
    if sk is not None and sk >= 150:
        sc -= 1
    if vv is not None and vv >= 110:
        sc -= 1
    if sk is not None and sk < 135 and (vv is None or vv < 92):
        sc = 1
    add("Dealer Vol-of-Vol & Tail Skew", f"VVIX {_f(vv, '.1f')} · SKEW {_f(sk, '.1f')}", sc, "High SKEW + low VIX = institutions paying up for crash tails")

    # 4. Options Put/Call & OI Split
    eq_pc, spx_pc, vix_cp = ctx.get("equity_pc"), ctx.get("spx_pc"), ctx.get("vix_oi_cp")
    if eq_pc is None:
        sc, live = 0, "CBOE daily options stats unavailable"
    else:
        if eq_pc <= 0.48 and (spx_pc or 0) >= 0.78:
            sc = -1
        elif eq_pc >= 0.80:
            sc = 2  # contrarian retail fear washout
        elif 0.55 <= eq_pc <= 0.72:
            sc = 1
        else:
            sc = 0
        live = f"Equity P/C {eq_pc:.2f} (5D {_f(ctx.get('equity_pc_5d'), '.2f')}) vs SPX P/C {_f(spx_pc, '.2f')} · VIX Call/Put OI {_f(vix_cp, '.2f', 'x')}"
    add("Options Sentiment Split", live, sc, "Eq P/C <0.48 = retail call froth; >0.80 = contrarian capitulation")

    # 5. CTA Level vs Cliff Convexity
    w_cta, d_down15, cliff = ctx.get("weighted_cta", 0), ctx.get("shock_down15_delta", 0), ctx.get("has_cliff", False)
    if cliff and d_down15 <= -20:
        sc = -2
    elif cliff or w_cta <= -30:
        sc = -1
    elif 15 <= w_cta <= 65 and not cliff:
        sc = 1
    else:
        sc = 0
    add("CTA Trend vs. Cliff Convexity", f"Notional-Wt CTA {w_cta:+d} (Eq-Wt {ctx.get('eq_cta', 0):+d}) · -1.5% tape Δ {d_down15:+d}", sc, "Negative convexity when spot sits <1.5% above 50D/200D sell triggers")

    # 6. Vol-Control Marginal Flow
    vcf, d5 = ctx.get("vol_ctrl_flow"), ctx.get("vol_ctrl_delta_5d")
    if vcf == "FORCED SELLING":
        sc = -2
    elif vcf == "MECHANICAL BUYING":
        sc = 2 if (d5 is not None and d5 >= 4.0) else 1
    else:
        sc = 0
    add("Vol-Control Marginal Flow", f"`{vcf}` · Alloc {_f(ctx.get('vol_ctrl_alloc'), '.0f', '%')} (5D proj {_f(d5, '+.1f', 'pp')} · BE ±{_f(ctx.get('vol_ctrl_be'), '.2f', '%/d')})", sc, "1W RV << 1M RV creates steady mechanical daily re-leveraging bid")

    # 7. Factor, Breadth & Pod-Shop Tape
    smh200, mtum200, hb1w = ctx.get("smh_sma200"), ctx.get("mtum_sma200"), ctx.get("sphb_splv_1w")
    if (smh200 is not None and smh200 <= -10.0) or (mtum200 is not None and mtum200 <= -5.0):
        sc = -2 if (hb1w is not None and hb1w < -1.5) else -1
    elif (smh200 or 0) > 0 and (mtum200 or 0) > 0 and (ctx.get("rsp_spy_1m") or 0) >= -0.5:
        sc = 2
    else:
        sc = 0
    add("Factor, Breadth & Pod Tape", f"SMH {_f(smh200, '+.1f', '%')} 200D · MTUM {_f(mtum200, '+.1f', '%')} 200D · SPHB−SPLV 1W {_f(hb1w, '+.2f', '%')}", sc, "Pod-shop momentum/AI unwind beneath calm headline index")

    # 8. CFTC Futures & Carry Positioning
    vix_pct, rty_pct = ctx.get("vix_cot_pct"), ctx.get("rty_cot_pct")
    sc = 0
    if vix_pct is not None and vix_pct <= 20:
        sc -= 1  # crowded short VIX futures
    if rty_pct is not None and rty_pct >= 85:
        sc -= 1  # fast-money near 52W least-short despite IWM < 200D
    elif (ctx.get("es_cot_pct") or 50) <= 25:
        sc += 1
    add("CFTC Fast-Money & Carry COT", f"ES {_f(ctx.get('es_cot_pct'), '.0f')}th · RTY {_f(rty_pct, '.0f')}th · VIX {_f(vix_pct, '.0f')}th · JPY Net {ctx.get('jpy_lev_net', 0):+,}", sc, "Crowded short VIX (<20th) or unhedged RTY (>85th) / JPY carry risk")

    # 9. Liquidity, Real-Rate & AI-Credit Veto
    relv, r10, orcl, crwv = ctx.get("spy_rel_vol"), ctx.get("real_10y"), ctx.get("orcl_cds"), ctx.get("crwv_cds")
    sc = 0
    if r10 is not None and r10 >= 2.50:
        sc -= 1
    if (orcl is not None and orcl >= 250) or (crwv is not None and crwv >= 800):
        sc -= 1
    if relv is not None and relv < 0.50 and sc == 0:
        sc = -1
    add("Liquidity, Real-Rate & Credit Veto", f"SPY RelVol {_f(relv, '.2f', 'x')} · 10Y Real {_f(r10, '.2f', '%')} · ORCL/CRWV CDS {_f(orcl, '.0f')}/{_f(crwv, '.0f')} bp", sc, "Thin tape + 2.8%+ real rates + wide AI CDS cap high-beta gross")

    total = sum(r[2] for r in rows)
    forced_unwind = bool((vr is not None and vr >= 1.0) or vcf == "FORCED SELLING")
    if total >= 5 and not forced_unwind:
        call = "EXPAND GROSS & NET (+15-25% BETA) — PRESS BREAKOUTS"
    elif total >= 2 and not forced_unwind:
        call = "CONSTRUCTIVE — HOLD CORE GROSS, ADD ON 20D PULLBACKS"
    elif total >= -2 and not forced_unwind:
        call = "NEUTRAL / SELECTIVE — CAP GROSS, TIGHT NET, OWN INDEX HEDGES"
    elif total >= -9 and not forced_unwind:
        call = "DEFENSIVE / HEDGED — TRIM HIGH-BETA GROSS, TIGHT NET, OWN CHEAP INDEX PUTS"
    else:
        call = "MAX DEFENSIVE / DE-GROSS — FORCED LIQUIDATION GUARD"
    return {"rows": rows, "total": total, "max": 18, "call": call}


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
    *,
    cor1m_series: list[tuple[str, float]] | None = None,
    dspx_series: list[tuple[str, float]] | None = None,
) -> None:
    """Render dark-theme SVG: Top = 60D VIX9D/VIX/VIX3M term structure; Bottom (when available) = DSPX vs COR1M pinch."""
    v3_map = dict(vix3m_series)
    v9_map = dict(vix9d_series or [])
    c1_map = dict(cor1m_series or [])
    ds_map = dict(dspx_series or [])
    paired = [(d, v, v3_map[d], v9_map.get(d), c1_map.get(d), ds_map.get(d)) for d, v in vix_series if d in v3_map][-60:]
    if len(paired) < 2:
        return

    has_disp_panel = sum(1 for *_, c1, ds in paired if c1 is not None and ds is not None) >= 2
    w = 820
    h = 460 if has_disp_panel else 300
    pad_l, pad_r = 54, 24
    pw = w - pad_l - pad_r

    # Panel 1 geometry
    pad_t, ph = 44, (164 if has_disp_panel else h - 44 - 40)

    all_vals = [v for _, v, _, _, _, _ in paired] + [v3 for _, _, v3, _, _, _ in paired] + [v9 for _, _, _, v9, _, _ in paired if v9 is not None]
    y_min = max(0.0, math.floor(min(all_vals) - 2.0))
    y_max = math.ceil(max(all_vals) + 2.0)
    if y_max <= y_min:
        y_max = y_min + 10.0

    def sx(i: int) -> float:
        return pad_l + (i / (len(paired) - 1)) * pw

    def sy(val: float) -> float:
        return pad_t + ph - ((val - y_min) / (y_max - y_min)) * ph

    vix_pts = " ".join(f"{sx(i):.1f},{sy(v):.1f}" for i, (_, v, _, _, _, _) in enumerate(paired))
    v3_pts = " ".join(f"{sx(i):.1f},{sy(v3):.1f}" for i, (_, _, v3, _, _, _) in enumerate(paired))
    v9_pts = " ".join(f"{sx(i):.1f},{sy(v9):.1f}" for i, (_, _, _, v9, _, _) in enumerate(paired) if v9 is not None)

    els: list[str] = [f'<rect width="{w}" height="{h}" rx="12" fill="#0f172a" />']
    for step in range(5):
        val = y_min + (y_max - y_min) * (step / 4.0)
        yy = sy(val)
        els.append(f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{w - pad_r}" y2="{yy:.1f}" stroke="#1e293b" stroke-width="1" />')
        els.append(f'<text x="{pad_l - 8}" y="{yy + 4:.1f}" fill="#94a3b8" font-size="11" text-anchor="end">{val:.0f}</text>')

    last_d, last_v, last_v3, last_v9, last_c1, last_ds = paired[-1]
    ratio = last_v / last_v3 if last_v3 else 0.0
    els.append(f'<text x="{pad_l}" y="24" fill="#f8fafc" font-family="system-ui, sans-serif" font-size="14" font-weight="700">Vol Curve (60D): VIX/VIX3M {ratio:.3f} ({last_d})</text>')
    if last_v9 is not None and v9_pts:
        els.append(f'<circle cx="{w - 312}" cy="20" r="4" fill="#fbbf24" />')
        els.append(f'<text x="{w - 302}" y="24" fill="#cbd5e1" font-family="system-ui, sans-serif" font-size="12">VIX9D ({last_v9:.2f})</text>')
    els.append(f'<circle cx="{w - 205}" cy="20" r="4" fill="#38bdf8" />')
    els.append(f'<text x="{w - 195}" y="24" fill="#cbd5e1" font-family="system-ui, sans-serif" font-size="12">VIX ({last_v:.2f})</text>')
    els.append(f'<circle cx="{w - 110}" cy="20" r="4" fill="#a78bfa" />')
    els.append(f'<text x="{w - 100}" y="24" fill="#cbd5e1" font-family="system-ui, sans-serif" font-size="12">VIX3M ({last_v3:.2f})</text>')
    els.append(f'<polyline fill="none" stroke="#a78bfa" stroke-width="2.2" stroke-dasharray="5,4" points="{v3_pts}" />')
    if last_v9 is not None and v9_pts:
        els.append(f'<polyline fill="none" stroke="#fbbf24" stroke-width="1.6" stroke-opacity="0.85" points="{v9_pts}" />')
    els.append(f'<polyline fill="none" stroke="#38bdf8" stroke-width="2.6" points="{vix_pts}" />')

    if has_disp_panel:
        els.append(f'<line x1="{pad_l}" y1="230" x2="{w - pad_r}" y2="230" stroke="#1e293b" stroke-width="1" />')
        t2, ph2 = 266, 152
        d_vals = [ds for *_, ds in paired if ds is not None] + [c1 for *_, c1, _ in paired if c1 is not None]
        y2_min = max(0.0, math.floor(min(d_vals) - 2.0))
        y2_max = math.ceil(max(d_vals) + 3.0)
        if y2_max <= y2_min:
            y2_max = y2_min + 10.0

        def sy2(val: float) -> float:
            return t2 + ph2 - ((val - y2_min) / (y2_max - y2_min)) * ph2

        for step in range(4):
            val = y2_min + (y2_max - y2_min) * (step / 3.0)
            yy = sy2(val)
            els.append(f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{w - pad_r}" y2="{yy:.1f}" stroke="#1e293b" stroke-width="1" />')
            els.append(f'<text x="{pad_l - 8}" y="{yy + 4:.1f}" fill="#94a3b8" font-size="11" text-anchor="end">{val:.0f}</text>')

        ds_pts = " ".join(f"{sx(i):.1f},{sy2(ds):.1f}" for i, (*_, ds) in enumerate(paired) if ds is not None)
        c1_pts = " ".join(f"{sx(i):.1f},{sy2(c1):.1f}" for i, (*_, c1, _) in enumerate(paired) if c1 is not None)
        spread = (last_ds - last_v) if (last_ds is not None) else 0.0
        els.append(
            f'<text x="{pad_l}" y="250" fill="#f8fafc" font-family="system-ui, sans-serif" font-size="13.5" font-weight="700">'
            f'Dispersion vs. Implied Correlation (60D): DSPX−VIX {spread:+.1f} pts · COR1M {_f(last_c1, ".1f", "%")}</text>'
        )
        if last_ds is not None:
            els.append(f'<circle cx="{w - 235}" cy="246" r="4" fill="#34d399" />')
            els.append(f'<text x="{w - 225}" y="250" fill="#cbd5e1" font-family="system-ui, sans-serif" font-size="12">DSPX ({last_ds:.1f})</text>')
        if last_c1 is not None:
            els.append(f'<circle cx="{w - 130}" cy="246" r="4" fill="#f43f5e" />')
            els.append(f'<text x="{w - 120}" y="250" fill="#cbd5e1" font-family="system-ui, sans-serif" font-size="12">COR1M ({last_c1:.1f}%)</text>')
        els.append(f'<polyline fill="none" stroke="#34d399" stroke-width="2.2" points="{ds_pts}" />')
        els.append(f'<polyline fill="none" stroke="#f43f5e" stroke-width="2.4" points="{c1_pts}" />')

    for idx in sorted({0, len(paired) // 3, (2 * len(paired)) // 3, len(paired) - 1}):
        xx = sx(idx)
        els.append(f'<text x="{xx:.1f}" y="{h - 14}" fill="#94a3b8" font-size="11" text-anchor="middle">{paired[idx][0][5:]}</text>')

    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">\n  ' + "\n  ".join(els) + "\n</svg>\n"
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
    vix1d_series: list[tuple[str, float]] | None = None,
    vix9d_series: list[tuple[str, float]] | None = None,
    vix6m_series: list[tuple[str, float]] | None = None,
    vvix_series: list[tuple[str, float]] | None = None,
    skew_series: list[tuple[str, float]] | None = None,
    cor1m_series: list[tuple[str, float]] | None = None,
    cor3m_series: list[tuple[str, float]] | None = None,
    dspx_series: list[tuple[str, float]] | None = None,
    vxn_series: list[tuple[str, float]] | None = None,
    rvx_series: list[tuple[str, float]] | None = None,
    options_stats: dict[str, Any] | None = None,
    factor_rows: list[dict[str, Any]] | None = None,
    cross_context: dict[str, Any] | None = None,
) -> tuple[str, dict[str, Any]]:
    hkt = dt.timezone(dt.timedelta(hours=8))
    now_hkt = now_utc.astimezone(hkt)
    vix1d_series = vix1d_series or []
    vix9d_series = vix9d_series or []
    vix6m_series = vix6m_series or []
    vvix_series = vvix_series or []
    skew_series = skew_series or []
    cor1m_series = cor1m_series or []
    cor3m_series = cor3m_series or []
    dspx_series = dspx_series or []
    vxn_series = vxn_series or []
    rvx_series = rvx_series or []
    options_stats = options_stats or {}
    factor_rows = factor_rows or []
    cross_context = cross_context or {}

    vix = vix_series[-1][1] if vix_series else None
    vix_date = vix_series[-1][0] if vix_series else now_hkt.strftime("%Y-%m-%d")
    vix_5d = vix_series[-6][1] if len(vix_series) >= 6 else None
    vix_pct_1y = compute_percentile(vix, [x for _, x in vix_series]) if vix is not None else None

    vix1d = vix1d_series[-1][1] if vix1d_series else None
    vix3m = vix3m_series[-1][1] if vix3m_series else None
    vix6m = vix6m_series[-1][1] if vix6m_series else None
    vix_ratio = round(vix / vix3m, 3) if (vix is not None and vix3m and vix3m > 0) else None
    v3_v6_ratio = round(vix3m / vix6m, 3) if (vix3m is not None and vix6m and vix6m > 0) else None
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

    disp = analyze_dispersion_correlation(vix_series, cor1m_series, cor3m_series, dspx_series, vxn_series, rvx_series)

    spy_row = next((r for r in cta_rows if r["ticker"] == "SPY"), None)
    qqq_row = next((r for r in cta_rows if r["ticker"] == "QQQ"), None)
    composite_cta, weighted_cta = compute_weighted_cta_score(cta_rows)

    spy_rv1w = spy_row["metrics"]["rv_1w_est"] if spy_row else None
    spy_rv1m = spy_row["metrics"]["rv_1m_est"] if spy_row else None
    spy_rel_vol = spy_row["metrics"]["rel_vol"] if spy_row else None
    vrp = round(vix - spy_rv1m, 1) if (vix is not None and spy_rv1m is not None) else None

    vc_details = compute_vol_control_details(vix, spy_rv1w, spy_rv1m, target_vol=10.0)
    vol_ctrl_alloc = vc_details["blended_alloc"]
    vol_ctrl_flow, vol_ctrl_flow_note = compute_vol_control_flow(spy_rv1w, spy_rv1m, vix_ratio)

    cliff_items: list[str] = []
    for r in (spy_row, qqq_row):
        if r and r["metrics"].get("cliff_flags"):
            cliff_items.append(f"`{r['ticker']}` near {', '.join(r['metrics']['cliff_flags'])}")
    has_trigger_cliff = bool(cliff_items)

    f_map = {r["ticker"]: r for r in factor_rows}
    smh_row, mtum_row, rsp_row = f_map.get("SMH"), f_map.get("MTUM"), f_map.get("RSP")
    ief_row, sphb_row, splv_row = f_map.get("IEF"), f_map.get("SPHB"), f_map.get("SPLV")
    iwf_row, iwd_row = f_map.get("IWF"), f_map.get("IWD")

    smh_sma200 = smh_row["metrics"]["sma200"] if smh_row else None
    mtum_sma200 = mtum_row["metrics"]["sma200"] if mtum_row else None
    factor_stress = bool(
        (smh_sma200 is not None and smh_sma200 <= -5.0)
        or (mtum_sma200 is not None and mtum_sma200 <= -5.0)
    )

    def _pair_spread(a: dict[str, Any] | None, b: dict[str, Any] | None, horizon: str) -> float | None:
        va = a["metrics"].get(horizon) if a else None
        vb = b["metrics"].get(horizon) if b else None
        return round(va - vb, 2) if (va is not None and vb is not None) else None

    rsp_spy_1m = _pair_spread(rsp_row, spy_row, "perf_1m")
    sphb_splv_1w = _pair_spread(sphb_row, splv_row, "perf_1w")
    sphb_splv_1m = _pair_spread(sphb_row, splv_row, "perf_1m")
    iwf_iwd_1w = _pair_spread(iwf_row, iwd_row, "perf_1w")
    iwf_iwd_1m = _pair_spread(iwf_row, iwd_row, "perf_1m")

    cot_map = {c["symbol"]: c for c in cot_rows}
    es_cot, nq_cot, rty_cot = cot_map.get("ES"), cot_map.get("NQ"), cot_map.get("RTY")
    vix_cot, jpy_cot = cot_map.get("VIX"), cot_map.get("JPY")
    es_pct = es_cot["lev_52w_pct"] if es_cot else None

    shock_rows = compute_cta_shock_matrix(cta_rows)
    down15_delta = next((sr["weighted_delta"] for sr in shock_rows if "-1.5%" in sr["scenario"]), 0)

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
        correlation_pinch=disp["pinch"],
    )

    pm_score = build_pm_positioning_scorecard(
        {
            "vix_ratio": vix_ratio,
            "vix9d_ratio": vix9d_ratio,
            "vix1d": vix1d,
            "cor1m": disp["cor1m"],
            "disp_spread": disp["disp_spread"],
            "vxn_spread": disp["vxn_spread"],
            "corr_pinch": disp["pinch"],
            "skew": skew,
            "vvix": vvix,
            "equity_pc": options_stats.get("equity_pc"),
            "equity_pc_5d": options_stats.get("equity_pc_5d"),
            "spx_pc": options_stats.get("spx_pc"),
            "vix_oi_cp": options_stats.get("vix_oi_cp"),
            "weighted_cta": weighted_cta,
            "eq_cta": composite_cta,
            "shock_down15_delta": down15_delta,
            "has_cliff": has_trigger_cliff,
            "vol_ctrl_flow": vol_ctrl_flow,
            "vol_ctrl_alloc": vol_ctrl_alloc,
            "vol_ctrl_delta_5d": vc_details["delta_5d_pp"],
            "vol_ctrl_be": vc_details["breakeven_daily_pct"],
            "smh_sma200": smh_sma200,
            "mtum_sma200": mtum_sma200,
            "sphb_splv_1w": sphb_splv_1w,
            "rsp_spy_1m": rsp_spy_1m,
            "es_cot_pct": es_pct,
            "rty_cot_pct": rty_cot["lev_52w_pct"] if rty_cot else None,
            "vix_cot_pct": vix_cot["lev_52w_pct"] if vix_cot else None,
            "jpy_lev_net": jpy_cot["lev_net"] if jpy_cot else 0,
            "spy_rel_vol": spy_rel_vol,
            "real_10y": cross_context.get("real_10y"),
            "orcl_cds": cross_context.get("orcl_cds"),
            "crwv_cds": cross_context.get("crwv_cds"),
        }
    )

    lines: list[str] = [
        f"## Systematic Flows & Positioning Daily Briefing — {now_hkt.strftime('%Y-%m-%d %H:%M HKT')}",
        "",
        f"**Positioning Regime: `{regime}`**",
        f"> **Desk Stance:** {stance}",
        ">",
        f"> **PM Book Directive: `{pm_score['call']}`** (Scorecard **{pm_score['total']:+d}** of ±{pm_score['max']})",
        "",
        "### Executive Positioning Snapshot",
        "| Pillar | Live Signal | Institutional Read |",
        "| :--- | :--- | :--- |",
    ]

    vix_delta_str = f" ({vix - vix_5d:+.2f} 5D)" if (vix is not None and vix_5d is not None) else ""
    if vix is not None and vix3m is not None and vix_ratio is not None:
        v1_part = f" · VIX1D **{vix1d:.2f}**" if vix1d is not None else ""
        v9_part = f" · VIX9D **{vix9d:.2f}** ({vix9d_ratio:.2f}x)" if (vix9d is not None and vix9d_ratio is not None) else ""
        v6_part = f" · VIX6M **{vix6m:.2f}** (3M/6M {v3_v6_ratio:.3f})" if (vix6m is not None and v3_v6_ratio is not None) else ""
        lines.append(
            f"| **Vol Term Structure** | VIX **{vix:.2f}**{vix_delta_str} · VIX3M **{vix3m:.2f}** · Ratio **{vix_ratio:.3f}**{v9_part}{v1_part}{v6_part} | **{term_label}** (1Y VIX: {vix_pct_1y:.0f}th pct) |"
        )
    if disp["cor1m"] is not None or disp["dspx"] is not None:
        c_parts: list[str] = []
        if disp["cor1m"] is not None:
            c_parts.append(f"COR1M **{disp['cor1m']:.1f}%** ({_f(disp['cor1m_pct'], '.0f')}th 1Y)")
        if disp["cor3m"] is not None:
            c_parts.append(f"COR3M **{disp['cor3m']:.1f}%**")
        if disp["dspx"] is not None:
            c_parts.append(f"DSPX **{disp['dspx']:.1f}** (DSPX−VIX **{_f(disp['disp_spread'], '+.1f')}**)")
        if disp["vxn"] is not None:
            c_parts.append(f"VXN **{disp['vxn']:.1f}** (**{_f(disp['vxn_spread'], '+.1f')}** vs VIX)")
        lines.append(f"| **Dispersion & Correlation** | {' · '.join(c_parts)} | {disp['read']} |")
    if vvix is not None or skew is not None:
        tail_parts: list[str] = []
        tail_notes: list[str] = []
        if vvix is not None:
            tail_parts.append(f"VVIX **{vvix:.1f}** ({vvix_pct_1y:.0f}th 1Y)")
            tail_notes.append("Vol-of-vol stressed" if vvix >= 110 else ("Calm vol-of-vol" if vvix < 85 else "Normal vol-of-vol"))
        if skew is not None:
            tail_parts.append(f"SKEW **{skew:.1f}** ({skew_pct_1y:.0f}th 1Y)")
            tail_notes.append("Elevated tail-put demand" if skew >= 145 else ("Moderate tail hedging" if skew >= 135 else "Complacent tails"))
        lines.append(f"| **Dealer / Tail Stress** | {' · '.join(tail_parts)} | {' · '.join(tail_notes)} |")
    if options_stats.get("equity_pc") is not None:
        lines.append(
            f"| **CBOE Options Put/Call** | Total **{_f(options_stats.get('total_pc'), '.2f')}** (5D {_f(options_stats.get('total_pc_5d'), '.2f')}) · "
            f"Equity **{options_stats['equity_pc']:.2f}** (5D {_f(options_stats.get('equity_pc_5d'), '.2f')}) · "
            f"SPX **{_f(options_stats.get('spx_pc'), '.2f')}** (OI P/C **{_f(options_stats.get('spx_oi_pc'), '.2f')}**) · "
            f"VIX P/C **{_f(options_stats.get('vix_pc'), '.2f')}** (Call/Put OI **{_f(options_stats.get('vix_oi_cp'), '.2f', 'x')}**) | {options_stats['read']} |"
        )
    if vol_ctrl_alloc is not None:
        rv_split = (
            f"SPY 1W RV **{spy_rv1w:.1f}%** vs 1M **{spy_rv1m:.1f}%**"
            if (spy_rv1w is not None and spy_rv1m is not None)
            else (f"SPY ~{spy_rv1m:.1f}% 1M RV" if spy_rv1m else "VIX-implied")
        )
        vrp_str = f" · VRP **{vrp:+.1f}**" if vrp is not None else ""
        proj_str = (
            f" · 5D Proj **{vc_details['delta_5d_pp']:+.1f}pp** (BE ±{vc_details['breakeven_daily_pct']:.2f}%/d)"
            if (vc_details["delta_5d_pp"] is not None and vc_details["breakeven_daily_pct"] is not None)
            else ""
        )
        lines.append(
            f"| **Vol-Control (10% Target)** | Alloc **{vol_ctrl_alloc:.0f}%** (Fast 1M: {_f(vc_details['fast_alloc'], '.0f', '%')}) · Flow **`{vol_ctrl_flow}`** ({rv_split}{vrp_str}{proj_str}) | {vol_ctrl_flow_note} |"
        )
    cta_label = "Max Long" if weighted_cta >= 60 else ("Long" if weighted_cta >= 15 else ("Neutral / Mixed" if weighted_cta > -15 else "Short / De-risking"))
    cliff_note = f" · **CLIFF ALERT:** {'; '.join(cliff_items)}" if cliff_items else ""
    lines.append(
        f"| **CTA Equity Trend** | Composite Score **{composite_cta:+d} / 100** (Eq-Wt) · Notional-Wt **{weighted_cta:+d} / 100** (50% SPY / 35% QQQ / 15% IWM) | **{cta_label}**{cliff_note} |"
    )
    if smh_row or mtum_row:
        fb_parts: list[str] = []
        if smh_row and smh_sma200 is not None:
            fb_parts.append(f"SMH **{smh_sma200:+.1f}%** vs 200D")
        if mtum_row and mtum_sma200 is not None:
            fb_parts.append(f"MTUM **{mtum_sma200:+.1f}%** vs 200D")
        if sphb_splv_1w is not None:
            fb_parts.append(f"SPHB−SPLV 1W **{sphb_splv_1w:+.2f}%** (1M {_f(sphb_splv_1m, '+.1f', '%')})")
        if iwf_iwd_1w is not None:
            fb_parts.append(f"IWF−IWD 1W **{iwf_iwd_1w:+.2f}%**")
        fb_read = "**AI / Momentum factor drawdown beneath index**" if factor_stress else "Factor & breadth tape constructive"
        lines.append(f"| **Factor & AI-Beta Tape** | {' · '.join(fb_parts)} | {fb_read} |")
    if es_cot:
        nq_str = f" · NQ **{nq_cot['lev_net']:+,}**" if nq_cot else ""
        vix_str = f" · VIX **{vix_cot['lev_net']:+,}** ({vix_cot['lev_52w_pct']:.0f}th)" if vix_cot else ""
        jpy_str = f" · JPY **{jpy_cot['lev_net']:+,}**" if jpy_cot else ""
        lines.append(
            f"| **CFTC COT (Lev Funds)** | ES Net **{es_cot['lev_net']:+,}** ({es_cot['lev_52w_pct']:.0f}th 52W){nq_str}{vix_str}{jpy_str} | As of `{es_cot['date']}` ({es_cot['caveat']}) |"
        )
    if cross_context.get("real_10y") is not None or cross_context.get("orcl_cds") is not None:
        cx_parts: list[str] = []
        if cross_context.get("real_10y") is not None:
            cx_parts.append(f"10Y Real **{cross_context['real_10y']:.2f}%** (UST {_f(cross_context.get('us10y'), '.2f', '%')})")
        if cross_context.get("orcl_cds") is not None or cross_context.get("crwv_cds") is not None:
            cx_parts.append(f"5Y CDS: `ORCL` **{_f(cross_context.get('orcl_cds'), '.1f')} bp** · `CRWV` **{_f(cross_context.get('crwv_cds'), '.1f')} bp** (vs Ford {_f(cross_context.get('ford_cds'), '.1f')} bp)")
        veto = (cross_context.get("real_10y") or 0) >= 2.50 or (cross_context.get("crwv_cds") or 0) >= 800
        cx_read = "**Macro real-rate & AI-credit veto active — cap high-beta gross (`NBIS`/`BE`/`EROC`)**" if veto else "Macro rates & AI credit supportive"
        lines.append(f"| **Cross-Asset Macro & Credit** | {' · '.join(cx_parts)} | {cx_read} |")
    lines.append("")

    if chart_url:
        lines.append(f"![VIX Term Structure & Dispersion Pinch Trend]({chart_url})")
        lines.append("")

    # PM Decision Scorecard
    lines.append("### PM Gross / Net Exposure Scorecard & Book Transmission")
    lines.append("| Signal | Live Read | Score | Why It Matters for Sizing |")
    lines.append("| :--- | :--- | :---: | :--- |")
    for name, live, sc, why in pm_score["rows"]:
        icon = "🟢" if sc > 0 else ("🔴" if sc < 0 else "⚪")
        lines.append(f"| **{name}** | {live} | {icon} **{sc:+d}** | {why} |")
    lines.append(
        f"| **Net Book Call** | **`{pm_score['call']}`** | **{pm_score['total']:+d}** | ≥+5 press beta · +2..+4 add on dips · −2..+1 cap gross/own hedges · ≤−3 de-gross |"
    )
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

        if shock_rows:
            lines.append("")
            lines.append("**1-Week Equity CTA Flow Scenarios (`SPY` 50% / `QQQ` 35% / `IWM` 15% across 9 MA triggers):**")
            lines.append("| 1W Index Shock | Bullish Triggers | Eq-Wt Score (Δ) | Notional-Wt Score (Δ) | Implied Marginal CTA Flow | Key `SPY`/`QQQ` 50D & 200D Flips |")
            lines.append("| :--- | ---: | ---: | ---: | :--- | :--- |")
            for sr in shock_rows:
                lines.append(
                    f"| **{sr['scenario']}** | {sr['above']} / {sr['total']} | **{sr['cta_score']:+d}** ({sr['delta_score']:+d}) | **{sr['weighted_score']:+d}** ({sr['weighted_delta']:+d}) | {sr['flow']} | {sr['flips']} |"
                )
    else:
        lines.append("_ETF CTA data temporarily unavailable._")
    lines.append("")

    # Section 2: Dispersion, Options Put/Call & Cross-Index Volatility Microstructure
    lines.append("### 2. Volatility Microstructure, Dispersion Pinch & CBOE Options Put/Call Split")
    lines.append("| Metric / Ratio | Spot | 5D Avg / Benchmark | 1Y Pct / OI Skew | Institutional Microstructure Read |")
    lines.append("| :--- | ---: | ---: | ---: | :--- |")
    if vix is not None:
        lines.append(
            f"| **CBOE Vol Curve (`1D / 9D / 30D / 3M / 6M`)** | {_f(vix1d, '.2f')} / {_f(vix9d, '.2f')} / **{vix:.2f}** / {_f(vix3m, '.2f')} / {_f(vix6m, '.2f')} | VIX/3M **{_f(vix_ratio, '.3f')}** | {_f(vix_pct_1y, '.0f')}th pct | {term_label}; front carry {'steep' if (vix_ratio or 1) < 0.85 else 'moderate'} |"
        )
    if disp["cor1m"] is not None or disp["dspx"] is not None:
        lines.append(
            f"| **Implied Correlation & Dispersion (`COR1M` / `DSPX`)** | **{_f(disp['cor1m'], '.1f', '%')}** / **{_f(disp['dspx'], '.1f')}** | COR3M {_f(disp['cor3m'], '.1f', '%')} · DSPX−VIX **{_f(disp['disp_spread'], '+.1f')}** | COR1M {_f(disp['cor1m_pct'], '.0f')}th pct | {disp['read']} |"
        )
    if disp["vxn"] is not None or disp["rvx"] is not None:
        lines.append(
            f"| **Cross-Index Equity Vol (`VXN` Nasdaq / `RVX` Russell)** | **{_f(disp['vxn'], '.2f')}** / **{_f(disp['rvx'], '.2f')}** | vs VIX: **{_f(disp['vxn_spread'], '+.2f')}** / **{_f(disp['rvx_spread'], '+.2f')}** | — | {'Tech/AI vol premium elevated over S&P' if (disp['vxn_spread'] or 0) >= 4.5 else 'Normal cross-index vol spread'} |"
        )
    if options_stats.get("equity_pc") is not None:
        lines.append(
            f"| **Single-Stock Equity Options Put/Call** | **{options_stats['equity_pc']:.2f}** | 5D Avg **{_f(options_stats.get('equity_pc_5d'), '.2f')}** | Eq OI P/C {_f(options_stats.get('eq_oi_pc'), '.2f')} | {'Speculative call chasing (<0.50)' if options_stats['equity_pc'] < 0.50 else ('Retail put fear (>0.80)' if options_stats['equity_pc'] > 0.80 else 'Neutral single-stock flow')} |"
        )
        lines.append(
            f"| **Index (`SPX`) vs. Equity Put/Call Divergence** | **{_f(options_stats.get('spx_pc'), '.2f')}** (Gap **{_f(options_stats.get('inst_retail_gap'), '+.2f')}**) | 5D Avg **{_f(options_stats.get('spx_pc_5d'), '.2f')}** (Gap {_f(options_stats.get('inst_retail_gap_5d'), '+.2f')}) | SPX OI P/C **{_f(options_stats.get('spx_oi_pc'), '.2f')}** ({options_stats.get('spx_oi_m', 0):.1f}M OI) | {options_stats['read']} |"
        )
        lines.append(
            f"| **VIX Options Put/Call & Upside Tail OI** | **{_f(options_stats.get('vix_pc'), '.2f')}** | 5D Avg **{_f(options_stats.get('vix_pc_5d'), '.2f')}** | Call/Put OI **{_f(options_stats.get('vix_oi_cp'), '.2f', 'x')}** ({options_stats.get('vix_oi_m', 0):.1f}M OI) | {'Heavy institutional VIX call inventory (>2.0x Call/Put OI)' if (options_stats.get('vix_oi_cp') or 0) >= 2.0 else 'Normal VIX options positioning'} |"
        )
    lines.append("")

    # Section 3: Factor Crowding, Breadth & Macro Liquidity Tape
    lines.append("### 3. Factor Crowding, Style Rotation, Market Breadth & Macro Liquidity Tape")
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
            elif r["ticker"] == "SPHB" and sphb_splv_1w is not None:
                sig = f"High-Beta vs Low-Vol: 1W **{sphb_splv_1w:+.2f}%** · 1M **{_f(sphb_splv_1m, '+.2f', '%')}** ({'Beta rolling over 1W' if sphb_splv_1w < -1.0 else 'Beta bid intact'})"
            elif r["ticker"] == "IWF" and iwf_iwd_1w is not None:
                sig = f"Growth vs Value: 1W **{iwf_iwd_1w:+.2f}%** · 1M **{_f(iwf_iwd_1m, '+.2f', '%')}** ({'Duration headwind vs Value' if (m['sma200'] or 0) < 0 else 'Growth leading'})"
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
            elif r["ticker"] == "FXY" and m["sma200"] is not None:
                sig = (
                    f"Yen weak ({m['sma200']:+.1f}% vs 200D, RSI {_f(m.get('rsi'), '.0f')}) — carry trade extended"
                    if m["sma200"] <= -1.5
                    else "Yen firming — watch carry unwind pressure on tech beta"
                )
            lines.append(
                f"| **`{r['ticker']}`** | {r['label']} | **{px_str}** ({perf_str}) | {sma_str} | {rv_str} | {sig} |"
            )
    else:
        lines.append("_Factor & breadth tape temporarily unavailable._")
    lines.append("")

    # Section 4: CFTC COT
    lines.append("### 4. CFTC Commitment of Traders (TFF — Leveraged Funds, Asset Managers & Dealers)")
    if cot_rows:
        lines.append("| Contract | Market | Date | Lev Funds Net | 1W Chg | 4W Chg | % OI | Lev 52W Pct | Asset Mgrs Net (52W) | Dealer Net | Context / Caveat |")
        lines.append("| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |")
        for c in cot_rows:
            w1 = f"{c['lev_wow']:+,}" if c["lev_wow"] is not None else "—"
            w4 = f"{c['lev_4w']:+,}" if c["lev_4w"] is not None else "—"
            am_pct_s = f" ({c['am_52w_pct']:.0f}%)" if c.get("am_52w_pct") is not None else ""
            d_net_s = f"{c['dealer_net']:+,}" if c.get("dealer_net") is not None else "—"
            lines.append(
                f"| **`{c['symbol']}`** | {c['name']} | {c['date']} | **{c['lev_net']:+,}** | {w1} | {w4} | {c['lev_pct_oi']:+.1f}% | **{c['lev_52w_pct']:.0f}%** | {c['am_net']:+,}{am_pct_s} | {d_net_s} | {c['caveat']} |"
            )
        lines.append("")
        lines.append("_Note: CFTC COT is published Fridays for Tuesday close (3–5d lag). Short `ZN`/`ES` Lev Funds offsetting Asset Mgr longs reflect cash-futures basis/hedge books rather than pure directional bearishness; `VIX` (`1170E1`) tracks short-vol squeeze risk and `JPY` (`097741`) tracks carry-funding vulnerability._")
    else:
        lines.append("_CFTC COT data temporarily unavailable._")
    lines.append("")

    # Section 5: Mechanical Flow Calendar & Watchlist Transmission
    cal_flags = compute_mechanical_calendar(now_hkt.date(), spy_rel_vol=spy_rel_vol)
    lines.append("### 5. Mechanical Flow Calendar & Active Watchlist Transmission (`NBIS`, `BE`, `EROC`, `RKT`)")
    for title, desc in cal_flags:
        lines.append(f"- **{title}:** {desc}")
    lines.append(
        f"- **Active Book Read-Across:** High-beta AI/power names (`NBIS`, `BE`) carry ~1.8–2.5x sensitivity to `SMH` ({_f(smh_sma200, '+.1f', '%')} vs 200D) and `ORCL`/`CRWV` 5Y CDS ({_f(cross_context.get('orcl_cds'), '.0f')}/{_f(cross_context.get('crwv_cds'), '.0f')} bp); rate-sensitive housing (`RKT`) is governed by 10Y Real Yield ({_f(cross_context.get('real_10y'), '.2f', '%')}); energy midstream (`EROC`) offers lower-beta cash-flow shelter when growth/momentum pods unwind."
    )
    lines.append("")

    # Section 6: Explicit Free-vs-Paid Coverage Boundary
    lines.append("### 6. Coverage Boundary — What Free Public Data Cannot Observe")
    for item in COVERAGE_BOUNDARY:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("---")
    lines.append("_Automated daily monitor via GitHub Actions (`scripts/monitor_positioning.py`). Sources: CBOE Official Index CSVs (`VIX1D`/`VIX9D`/`VIX`/`VIX3M`/`VIX6M`/`VVIX`/`SKEW`/`COR1M`/`COR3M`/`DSPX`/`VXN`/`RVX`), CBOE Daily Options Market Statistics, Finviz ETF Screener, CFTC TFF (`gpe5-46if`), and local FedWatch / AI-Credit CSV cross-links. Not investment advice._")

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
        "vix1d": _f(vix1d, ".2f", dash=""),
        "vix6m": _f(vix6m, ".2f", dash=""),
        "cor1m": _f(disp["cor1m"], ".2f", dash=""),
        "cor3m": _f(disp["cor3m"], ".2f", dash=""),
        "dspx": _f(disp["dspx"], ".2f", dash=""),
        "disp_spread": _f(disp["disp_spread"], ".2f", dash=""),
        "vxn": _f(disp["vxn"], ".2f", dash=""),
        "rvx": _f(disp["rvx"], ".2f", dash=""),
        "pc_total": _f(options_stats.get("total_pc"), ".2f", dash=""),
        "pc_equity": _f(options_stats.get("equity_pc"), ".2f", dash=""),
        "pc_spx": _f(options_stats.get("spx_pc"), ".2f", dash=""),
        "pc_vix": _f(options_stats.get("vix_pc"), ".2f", dash=""),
        "vix_cot_lev_net": str(vix_cot["lev_net"]) if vix_cot else "",
        "jpy_cot_lev_net": str(jpy_cot["lev_net"]) if jpy_cot else "",
        "sphb_splv_1w": _f(sphb_splv_1w, ".2f", dash=""),
        "iwf_iwd_1w": _f(iwf_iwd_1w, ".2f", dash=""),
        "cta_weighted_score": str(weighted_cta),
        "pm_score": str(pm_score["total"]),
        "pm_call": pm_score["call"],
    }
    return "\n".join(lines) + "\n", hist_row


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily Systematic Flows & Institutional Positioning Monitor")
    parser.add_argument("--output", "-o", help="Write Markdown report to file")
    parser.add_argument("--history", default="", help="Optional CSV history path (e.g. data/positioning-history.csv)")
    parser.add_argument("--chart", default="", help="Optional SVG chart output path (e.g. data/positioning-trend.svg)")
    parser.add_argument("--chart-url", default="", help="Public SVG URL to embed in Markdown")
    parser.add_argument("--fedwatch-csv", default="data/fedwatch-history.csv", help="Optional FedWatch history CSV for real-rate cross-link")
    parser.add_argument("--ai-credit-csv", default="data/ai-credit-history.csv", help="Optional AI Credit history CSV for CDS cross-link")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    cboe: dict[str, list[tuple[str, float]]] = {
        key: fetch_cboe_series(url, col, tail=260) for key, (url, col) in CBOE_URLS.items()
    }
    vix_series = cboe["VIX"]
    options_stats = fetch_cboe_options_stats([d for d, _ in vix_series], lookback=5) if vix_series else {}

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
    cross_context = read_cross_monitor_context(
        Path(args.fedwatch_csv) if args.fedwatch_csv else None,
        Path(args.ai_credit_csv) if args.ai_credit_csv else None,
    )

    if args.chart:
        render_vix_term_svg(
            vix_series,
            cboe["VIX3M"],
            Path(args.chart),
            vix9d_series=cboe["VIX9D"],
            cor1m_series=cboe["COR1M"],
            dspx_series=cboe["DSPX"],
        )

    md, hist_row = build_markdown(
        vix_series=vix_series,
        vix3m_series=cboe["VIX3M"],
        vix1d_series=cboe["VIX1D"],
        vix9d_series=cboe["VIX9D"],
        vix6m_series=cboe["VIX6M"],
        vvix_series=cboe["VVIX"],
        skew_series=cboe["SKEW"],
        cor1m_series=cboe["COR1M"],
        cor3m_series=cboe["COR3M"],
        dspx_series=cboe["DSPX"],
        vxn_series=cboe["VXN"],
        rvx_series=cboe["RVX"],
        options_stats=options_stats,
        cta_rows=cta_rows,
        factor_rows=factor_rows,
        cot_rows=cot_rows,
        cross_context=cross_context,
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
