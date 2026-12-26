#!/usr/bin/env python3
"""Daily Institutional FedWatch, US Rates, Real Yields & Liquidity Plumbing Monitor.

Uses Python 3.12 standard library only (zero external pip dependencies).
Free official public data sources:
  1. Kalshi CFTC-regulated FOMC markets (KXFEDDECISION) — meeting odds, implied path & book liquidity
  2. U.S. Treasury Nominal Yield Curve CSV (home.treasury.gov) — 1M to 30Y nominal yields, 1W/1M moves & curve shape
  3. U.S. Treasury Real Yield Curve (TIPS) CSV (home.treasury.gov) — 5Y/10Y/30Y real yields, breakevens & 5Y5Y fwd
  4. Federal Reserve Bank of New York Markets API (markets.newyorkfed.org) — EFFR, Target Range, SOFR & ON RRP
  5. Finviz Batch Screener — Portfolio rates-transmission tape (MBB, TLT, TIP, ITB, UUP, RKT, NBIS, BE)
  6. Google News RSS — Filtered Federal Reserve / FOMC / Treasury rates headlines
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import email.utils
import io
import json
import math
import os
import re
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

MONTH_MAP = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}

OUTCOME_ORDER = ["C26", "C25", "H0", "H25", "H26"]
OUTCOME_LABELS = {
    "C26": "Cut >25bp",
    "C25": "Cut 25bp",
    "H0": "Hold",
    "H25": "Hike 25bp",
    "H26": "Hike >25bp",
}
OUTCOME_BPS = {
    "C26": -50.0,
    "C25": -25.0,
    "H0": 0.0,
    "H25": 25.0,
    "H26": 50.0,
}

NYFED_EFFR_URL = "https://markets.newyorkfed.org/api/rates/unsecured/effr/last/5.json"
NYFED_SOFR_URL = "https://markets.newyorkfed.org/api/rates/secured/sofr/last/5.json"
NYFED_RRP_URL = "https://markets.newyorkfed.org/api/rp/reverserepo/all/results/last/5.json"

RATES_ETFS: list[tuple[str, str, str]] = [
    ("MBB", "Agency MBS ETF", "Mortgage Spread / RKT Refi Channel"),
    ("TLT", "20Y+ Treasury ETF", "Long Duration & Bond Vol (MOVE Proxy)"),
    ("TIP", "TIPS Bond ETF", "Real-Yield / Inflation Demand"),
    ("ITB", "US Homebuilders", "Housing Rate-Sensitivity Beta"),
    ("UUP", "US Dollar Index", "FX / Global Financial Conditions"),
]

RATES_STOCKS: list[tuple[str, str, str]] = [
    ("RKT", "Rocket Companies", "Direct Mortgage / Refi Watchlist Beta"),
    ("NBIS", "Nebius Group", "Long-Duration AI Equity Watchlist"),
    ("BE", "Bloom Energy", "CapEx / Rate-Sensitive AI Power Beta"),
]

HISTORY_COLUMNS = [
    "date",
    "us2y",
    "us5y",
    "us10y",
    "us30y",
    "spread_2s10s_bp",
    "real_5y",
    "real_10y",
    "real_30y",
    "be_5y",
    "be_10y",
    "fwd_5y5y",
    "effr",
    "sofr",
    "rrp_bn",
    "implied_terminal",
    "regime",
]

NOISE_HEADLINE_SUBSTRINGS = (
    "no precious metals",
    "market report on friday",
    "market report on monday",
    "bitcoin",
    "dogecoin",
    "shiba",
    "meme coin",
)


def http_get(url: str, timeout: int = 16) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, application/xml, text/xml, text/csv, */*",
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


def _parse_ust_date(raw: str) -> str:
    raw = raw.strip()
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return raw


def _prob_pct(market: dict[str, Any]) -> float:
    """Compute implied probability (%) from Kalshi yes_bid/yes_ask midpoint."""
    bid = market.get("yes_bid_dollars")
    ask = market.get("yes_ask_dollars")
    last = market.get("last_price_dollars")
    try:
        if bid is not None and ask is not None:
            b, a = float(bid), float(ask)
            if a > 0 or b > 0:
                return ((b + a) / 2.0) * 100.0
        if last is not None:
            return float(last) * 100.0
    except Exception:
        pass
    return 0.0


def _bid_ask_spread_cents(market: dict[str, Any]) -> float | None:
    b = _parse_float(market.get("yes_bid_dollars"))
    a = _parse_float(market.get("yes_ask_dollars"))
    if b is not None and a is not None and a >= b:
        return round((a - b) * 100.0, 1)
    return None


def _parse_event_sort_key(event_ticker: str) -> tuple[int, int, str]:
    """Parse KXFEDDECISION-27JAN into (2027, 1, 'Jan 2027')."""
    m = re.search(r"-(\d{2})([A-Z]{3})$", event_ticker.upper())
    if not m:
        return (9999, 12, event_ticker)
    year = 2000 + int(m.group(1))
    mon_str = m.group(2)
    month = MONTH_MAP.get(mon_str, 12)
    label = f"{mon_str.title()} {year}"
    return (year, month, label)


def fetch_fomc_probabilities(max_meetings: int = 8) -> list[dict[str, Any]]:
    """Fetch upcoming FOMC meeting rate decision probabilities & book liquidity from Kalshi."""
    url = "https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=KXFEDDECISION&status=open&limit=200"
    meetings: list[dict[str, Any]] = []
    try:
        data = json.loads(http_get(url).decode("utf-8"))
        grouped: dict[str, dict[str, Any]] = {}
        for m in data.get("markets", []):
            ev = (m.get("event_ticker") or "").strip()
            ticker = (m.get("ticker") or "").strip()
            if not ev or "-" not in ticker:
                continue
            code = ticker.rsplit("-", 1)[-1].upper()
            if code in OUTCOME_LABELS:
                rec = grouped.setdefault(ev, {"probs": {}, "oi": 0.0, "vol24": 0.0, "spreads": []})
                rec["probs"][code] = _prob_pct(m)
                oi = _parse_float(m.get("open_interest_fp") or m.get("open_interest")) or 0.0
                v24 = _parse_float(m.get("volume_24h_fp") or m.get("volume_24h")) or 0.0
                rec["oi"] += oi
                rec["vol24"] += v24
                sp = _bid_ask_spread_cents(m)
                if sp is not None:
                    rec["spreads"].append(sp)

        for ev, rec in grouped.items():
            probs = rec["probs"]
            year, month, label = _parse_event_sort_key(ev)
            raw_sum = sum(probs.values())
            norm_probs = {
                k: (probs.get(k, 0.0) / raw_sum * 100.0 if raw_sum > 0 else 0.0)
                for k in OUTCOME_ORDER
            }
            top_code = max(OUTCOME_ORDER, key=lambda k: norm_probs[k])
            exp_bps = sum((norm_probs[k] / 100.0) * OUTCOME_BPS[k] for k in OUTCOME_ORDER)
            avg_spread_c = (
                round(sum(rec["spreads"]) / len(rec["spreads"]), 1)
                if rec["spreads"]
                else None
            )
            oi_total = rec["oi"]
            if oi_total >= 100_000 and (avg_spread_c is None or avg_spread_c <= 2.5):
                liq_tag = f"Liquid ({oi_total / 1000:.0f}k OI)"
            elif oi_total >= 25_000:
                liq_tag = f"Mod ({oi_total / 1000:.0f}k OI)"
            else:
                liq_tag = f"Thin ({oi_total / 1000:.0f}k OI)"
            if avg_spread_c is not None and avg_spread_c >= 4.0:
                liq_tag += f" · {avg_spread_c:.0f}¢ spd"

            meetings.append(
                {
                    "sort_key": (year, month),
                    "label": label,
                    "event": ev,
                    "probs": norm_probs,
                    "base_case": f"{OUTCOME_LABELS[top_code]} ({norm_probs[top_code]:.0f}%)",
                    "expected_bps": exp_bps,
                    "open_interest": oi_total,
                    "avg_spread_cents": avg_spread_c,
                    "liquidity_tag": liq_tag,
                }
            )
        meetings.sort(key=lambda x: x["sort_key"])
        return meetings[:max_meetings]
    except Exception as exc:
        print(f"[warn] Kalshi FOMC probabilities unavailable: {exc}", file=sys.stderr)
        return []


def _fetch_ust_csv_rows(curve_type: str, now_utc: dt.datetime) -> list[dict[str, str]]:
    """Fetch current & prior year official U.S. Treasury daily curve CSV rows (newest-first, deduplicated)."""
    rows_by_iso: dict[str, dict[str, str]] = {}
    for yr in (now_utc.year, now_utc.year - 1):
        url = (
            f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            f"daily-treasury-rates.csv/{yr}/all?type={curve_type}"
            f"&field_tdr_date_value={yr}&page&_format=csv"
        )
        try:
            text = http_get(url, timeout=18).decode("utf-8", errors="replace").lstrip("\ufeff").strip()
            for row in csv.DictReader(io.StringIO(text)):
                d_raw = (row.get("Date") or "").strip()
                if not d_raw:
                    continue
                iso = _parse_ust_date(d_raw)
                row["_iso"] = iso
                rows_by_iso[iso] = row
        except Exception as exc:
            print(f"[warn] US Treasury {curve_type} ({yr}) unavailable: {exc}", file=sys.stderr)
    return [rows_by_iso[d] for d in sorted(rows_by_iso.keys(), reverse=True)]


def classify_curve_move(y2_chg_bp: float | None, y10_chg_bp: float | None) -> str:
    """Classify the curve move direction (Bear/Bull Steepener/Flattener)."""
    if y2_chg_bp is None or y10_chg_bp is None:
        return "Mixed / Flat"
    slope_chg = y10_chg_bp - y2_chg_bp
    if abs(y2_chg_bp) < 4.0 and abs(y10_chg_bp) < 4.0:
        return "Range-Bound"
    if y10_chg_bp >= 4.0 and y2_chg_bp >= 4.0:
        if slope_chg >= 4.0:
            return "Bear Steepener (Term-Premium / Fiscal Selloff)"
        if slope_chg <= -4.0:
            return "Bear Flattener (Hawkish Fed Pricing)"
        return "Parallel Bear Selloff"
    if y10_chg_bp <= -4.0 and y2_chg_bp <= -4.0:
        if slope_chg >= 4.0:
            return "Bull Steepener (Growth Scare / Cut Pricing)"
        if slope_chg <= -4.0:
            return "Bull Flattener (Duration Rally)"
        return "Parallel Bull Rally"
    return "Twist Steepener" if slope_chg > 0 else "Twist Flattener"


def fetch_treasury_curves(now_utc: dt.datetime) -> dict[str, Any] | None:
    """Fetch official U.S. Treasury Nominal + Real (TIPS) curves, breakevens, 1W/1M moves & 60D history."""
    nom_rows = _fetch_ust_csv_rows("daily_treasury_yield_curve", now_utc)
    if not nom_rows:
        return None
    real_rows = _fetch_ust_csv_rows("daily_treasury_real_yield_curve", now_utc)
    real_by_iso = {r["_iso"]: r for r in real_rows}

    latest = nom_rows[0]
    prev_1w = nom_rows[5] if len(nom_rows) > 5 else (nom_rows[-1] if len(nom_rows) > 1 else None)
    prev_1m = nom_rows[21] if len(nom_rows) > 21 else (nom_rows[-1] if len(nom_rows) > 1 else None)

    latest_iso = latest["_iso"]
    real_latest = real_by_iso.get(latest_iso) or (real_rows[0] if real_rows else None)
    real_1w = real_by_iso.get(prev_1w["_iso"]) if prev_1w else (real_rows[5] if len(real_rows) > 5 else None)
    real_1m = real_by_iso.get(prev_1m["_iso"]) if prev_1m else (real_rows[21] if len(real_rows) > 21 else None)

    tenors = ["1 Mo", "3 Mo", "1 Yr", "2 Yr", "5 Yr", "10 Yr", "30 Yr"]
    real_col_map = {"5 Yr": "5 YR", "10 Yr": "10 YR", "30 Yr": "30 YR"}

    yields: dict[str, dict[str, float | None]] = {}
    for t in tenors:
        cur = _parse_float(latest.get(t))
        p1w = _parse_float(prev_1w.get(t)) if prev_1w else None
        p1m = _parse_float(prev_1m.get(t)) if prev_1m else None
        wow_bps = (cur - p1w) * 100.0 if (cur is not None and p1w is not None) else None
        mom_bps = (cur - p1m) * 100.0 if (cur is not None and p1m is not None) else None

        real_cur = real_wow = real_mom = be_cur = be_mom = None
        if t in real_col_map and real_latest:
            rc = real_col_map[t]
            real_cur = _parse_float(real_latest.get(rc))
            r1w = _parse_float(real_1w.get(rc)) if real_1w else None
            r1m = _parse_float(real_1m.get(rc)) if real_1m else None
            if real_cur is not None and r1w is not None:
                real_wow = (real_cur - r1w) * 100.0
            if real_cur is not None and r1m is not None:
                real_mom = (real_cur - r1m) * 100.0
            if cur is not None and real_cur is not None:
                be_cur = round(cur - real_cur, 2)
                if p1m is not None and r1m is not None:
                    be_mom = (be_cur - (p1m - r1m)) * 100.0

        yields[t] = {
            "cur": cur,
            "wow_bps": wow_bps,
            "mom_bps": mom_bps,
            "real_cur": real_cur,
            "real_wow_bps": real_wow,
            "real_mom_bps": real_mom,
            "be_cur": be_cur,
            "be_mom_bps": be_mom,
        }

    def _sp(hi: str, lo: str) -> float | None:
        a, b = yields[hi]["cur"], yields[lo]["cur"]
        return (a - b) * 100.0 if (a is not None and b is not None) else None

    spread_2s10s = _sp("10 Yr", "2 Yr")
    spread_3m10y = _sp("10 Yr", "3 Mo")
    spread_5s30s = _sp("30 Yr", "5 Yr")

    be5 = yields["5 Yr"]["be_cur"]
    be10 = yields["10 Yr"]["be_cur"]
    fwd_5y5y = round(2.0 * be10 - be5, 2) if (be10 is not None and be5 is not None) else None

    curve_move_1m = classify_curve_move(yields["2 Yr"]["mom_bps"], yields["10 Yr"]["mom_bps"])
    curve_move_1w = classify_curve_move(yields["2 Yr"]["wow_bps"], yields["10 Yr"]["wow_bps"])

    # Build chronological 60-session history for CSV & SVG trend chart
    series_60d: list[dict[str, Any]] = []
    for row in reversed(nom_rows[:65]):
        iso = row["_iso"]
        y2 = _parse_float(row.get("2 Yr"))
        y5 = _parse_float(row.get("5 Yr"))
        y10 = _parse_float(row.get("10 Yr"))
        y30 = _parse_float(row.get("30 Yr"))
        rrow = real_by_iso.get(iso)
        r5 = _parse_float(rrow.get("5 YR")) if rrow else None
        r10 = _parse_float(rrow.get("10 YR")) if rrow else None
        r30 = _parse_float(rrow.get("30 YR")) if rrow else None
        b5 = round(y5 - r5, 2) if (y5 is not None and r5 is not None) else None
        b10 = round(y10 - r10, 2) if (y10 is not None and r10 is not None) else None
        f55 = round(2.0 * b10 - b5, 2) if (b10 is not None and b5 is not None) else None
        series_60d.append(
            {
                "date": iso,
                "us2y": y2,
                "us5y": y5,
                "us10y": y10,
                "us30y": y30,
                "spread_2s10s_bp": round((y10 - y2) * 100.0, 1) if (y10 is not None and y2 is not None) else None,
                "real_5y": r5,
                "real_10y": r10,
                "real_30y": r30,
                "be_5y": b5,
                "be_10y": b10,
                "fwd_5y5y": f55,
            }
        )

    return {
        "date": latest.get("Date", latest_iso),
        "iso_date": latest_iso,
        "prev_1w_date": prev_1w.get("Date", "") if prev_1w else "",
        "prev_1m_date": prev_1m.get("Date", "") if prev_1m else "",
        "yields": yields,
        "spread_2s10s": spread_2s10s,
        "spread_3m10y": spread_3m10y,
        "spread_5s30s": spread_5s30s,
        "fwd_5y5y": fwd_5y5y,
        "curve_move_1w": curve_move_1w,
        "curve_move_1m": curve_move_1m,
        "series_60d": series_60d[-60:],
    }


def fetch_nyfed_plumbing() -> dict[str, Any]:
    """Fetch official NY Fed EFFR, Target Range, SOFR, and ON RRP balance."""
    out: dict[str, Any] = {}
    try:
        effr_data = json.loads(http_get(NYFED_EFFR_URL).decode("utf-8"))
        rates = effr_data.get("refRates") or []
        if rates:
            lat = rates[0]
            out["effr_date"] = lat.get("effectiveDate", "")
            out["effr"] = _parse_float(lat.get("percentRate"))
            out["target_low"] = _parse_float(lat.get("targetRateFrom"))
            out["target_high"] = _parse_float(lat.get("targetRateTo"))
            out["effr_vol_bn"] = _parse_float(lat.get("volumeInBillions"))
    except Exception as exc:
        print(f"[warn] NY Fed EFFR unavailable: {exc}", file=sys.stderr)

    try:
        sofr_data = json.loads(http_get(NYFED_SOFR_URL).decode("utf-8"))
        rates = sofr_data.get("refRates") or []
        if rates:
            lat = rates[0]
            out["sofr_date"] = lat.get("effectiveDate", "")
            out["sofr"] = _parse_float(lat.get("percentRate"))
            out["sofr_p99"] = _parse_float(lat.get("percentPercentile99"))
            out["sofr_vol_bn"] = _parse_float(lat.get("volumeInBillions"))
    except Exception as exc:
        print(f"[warn] NY Fed SOFR unavailable: {exc}", file=sys.stderr)

    try:
        rrp_data = json.loads(http_get(NYFED_RRP_URL).decode("utf-8"))
        ops = (rrp_data.get("repo") or {}).get("operations") or []
        if ops:
            lat = ops[0]
            amt = _parse_float(lat.get("totalAmtAccepted"))
            out["rrp_date"] = lat.get("operationDate", "")
            out["rrp_bn"] = round(amt / 1e9, 2) if amt is not None else None
    except Exception as exc:
        print(f"[warn] NY Fed ON RRP unavailable: {exc}", file=sys.stderr)

    if out.get("sofr") is not None and out.get("effr") is not None:
        out["sofr_effr_spread_bp"] = round((out["sofr"] - out["effr"]) * 100.0, 1)
    return out


def _fetch_finviz_batch(tickers: list[str]) -> dict[str, dict[str, str]]:
    """Fetch performance, SMA200, and volatility from Finviz (keep ETFs and stocks separated)."""
    out: dict[str, dict[str, str]] = {}
    wanted = set(tickers)
    for view in ("141", "171"):
        url = f"https://finviz.com/screener.ashx?v={view}&t={','.join(tickers)}"
        html = http_get(url, timeout=16).decode("utf-8", errors="replace")
        for chunk in html.split('role="row"')[1:]:
            cells = re.findall(r'data-column-id="([^"]+)"[^>]*>(.*?)</div>', chunk, re.S)
            if not cells:
                continue
            raw_map = dict(cells)
            spans = re.findall(r"<span>([A-Z0-9.\-]+)</span>", raw_map.get("ticker", ""))
            tk = next((s for s in reversed(spans) if s in wanted), None)
            if not tk:
                continue
            cleaned = {cid: re.sub(r"<[^>]+>", "", val).strip() for cid, val in cells}
            rec = out.setdefault(tk, {})
            for k in ("price", "change", "perf1w", "perf4w", "perfYtd", "sma200", "volatility1w", "volatility4w"):
                if cleaned.get(k) and cleaned[k] != "-":
                    rec[k] = cleaned[k]
        time.sleep(0.35)
    return out


def fetch_rates_transmission_tape() -> dict[str, dict[str, str]]:
    """Fetch rates-sensitive ETFs & watchlist stocks via 2 separated Finviz batch calls."""
    merged: dict[str, dict[str, str]] = {}
    for grp, tks in (
        ("etfs", [t for t, _, _ in RATES_ETFS]),
        ("stocks", [t for t, _, _ in RATES_STOCKS]),
    ):
        try:
            merged.update(_fetch_finviz_batch(tks))
        except Exception as exc:
            print(f"[warn] Finviz {grp} rates tape unavailable: {exc}", file=sys.stderr)
    return merged


def classify_rates_regime(
    us10y: float | None,
    real10y: float | None,
    be10y: float | None,
    fwd5y5y: float | None,
    peak_cum_bps: float | None,
    y2_mom_bp: float | None,
) -> tuple[str, str]:
    """Classify the institutional US rates regime and equity/mortgage stance."""
    if (be10y is not None and be10y >= 2.60) or (fwd5y5y is not None and fwd5y5y >= 2.65):
        return (
            "INFLATION UNANCHORING",
            "Long-term inflation breakevens broke above 2.60% — Fed trapped hawkish; avoid adding duration (`RKT`, long-duration multiples) until inflation cools.",
        )
    if (us10y is not None and us10y >= 5.00) or (real10y is not None and real10y >= 2.50):
        return (
            "REAL-RATE SHOCK (5%+ UST)",
            "10Y nominal >= 5.0% and/or 10Y real yield >= 2.50% creates acute discount-rate compression on long-duration AI (`NBIS`, `BE`) and freezes `RKT` mortgage refis; wait for real yields to roll over before pressing duration.",
        )
    if (peak_cum_bps is not None and peak_cum_bps >= 20.0) or (y2_mom_bp is not None and y2_mom_bp >= 25.0):
        return (
            "HAWKISH REPRICING",
            "Front-end pricing active Fed hikes — headwind for housing/rate-sensitive equities (`RKT`) and multiple expansion.",
        )
    if peak_cum_bps is not None and peak_cum_bps <= -50.0:
        return (
            "EASING / CUT CYCLE",
            "Market pricing >= 50 bps of Fed cuts — major tailwind for `RKT` mortgage refi volumes if driven by disinflation rather than credit recession.",
        )
    if (us10y is not None and us10y < 4.40) and (real10y is None or real10y < 2.00):
        return (
            "GOLDILOCKS / CONSTRUCTIVE",
            "Contained real yields (< 2.0%) and anchored breakevens — supportive discount-rate backdrop for `NBIS`, `BE`, and `RKT`.",
        )
    return (
        "RESTRICTIVE / HIGHER-FOR-LONGER",
        "Policy remains restrictive without acute 5% real-rate breakout; watch 10Y real yield and FOMC path for directional break.",
    )


def fetch_fed_news(limit: int = 6) -> list[dict[str, Any]]:
    """Fetch filtered Federal Reserve / FOMC / Treasury rates headlines."""
    query = '("Federal Reserve" OR "FOMC" OR "Treasury yield" OR "Fed rate") when:7d'
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=en-US&gl=US&ceid=US:en"
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        root = ET.fromstring(http_get(url))
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_raw = (item.findtext("pubDate") or "").strip()
            source_el = item.find("source")
            source = source_el.text.strip() if source_el is not None and source_el.text else "Google News"
            low = title.lower()
            if any(noise in low for noise in NOISE_HEADLINE_SUBSTRINGS):
                continue
            pub_dt = None
            if pub_raw:
                try:
                    parsed = email.utils.parsedate_to_datetime(pub_raw)
                    pub_dt = parsed.astimezone(dt.timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)
                except Exception:
                    pub_dt = None
            norm = re.sub(r"[^a-z0-9]+", " ", low).strip()[:55]
            if title and link and norm not in seen:
                seen.add(norm)
                items.append({"title": title, "link": link, "source": source, "published": pub_dt})
    except Exception as exc:
        print(f"[warn] Fed news RSS unavailable: {exc}", file=sys.stderr)

    items.sort(key=lambda x: x["published"] or dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc), reverse=True)
    return items[:limit]


def update_history_csv(
    history_path: Path,
    series_60d: list[dict[str, Any]],
    latest_overlay: dict[str, Any],
) -> list[dict[str, str]]:
    """Upsert 60D UST nominal/real/breakeven history and today's NY Fed/Kalshi snapshot."""
    rows_by_date: dict[str, dict[str, str]] = {}
    if history_path.exists():
        with history_path.open("r", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                d = (r.get("date") or "").strip()
                if d:
                    rows_by_date[d] = {col: str(r.get(col, "")) for col in HISTORY_COLUMNS}

    for pt in series_60d:
        d = pt["date"]
        rec = rows_by_date.get(d, {col: "" for col in HISTORY_COLUMNS})
        rec["date"] = d
        for k in ("us2y", "us5y", "us10y", "us30y", "real_5y", "real_10y", "real_30y", "be_5y", "be_10y", "fwd_5y5y"):
            if pt.get(k) is not None:
                rec[k] = f"{pt[k]:.2f}"
        if pt.get("spread_2s10s_bp") is not None:
            rec["spread_2s10s_bp"] = f"{pt['spread_2s10s_bp']:.1f}"
        rows_by_date[d] = rec

    if latest_overlay.get("date"):
        d = str(latest_overlay["date"])
        rec = rows_by_date.get(d, {col: "" for col in HISTORY_COLUMNS})
        rec["date"] = d
        for k, v in latest_overlay.items():
            if k in HISTORY_COLUMNS and v not in (None, ""):
                rec[k] = str(v)
        rows_by_date[d] = rec

    ordered = [rows_by_date[d] for d in sorted(rows_by_date.keys())]
    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HISTORY_COLUMNS)
        writer.writeheader()
        writer.writerows(ordered)
    return ordered


def render_rates_svg(series_60d: list[dict[str, Any]], out_path: Path) -> None:
    """Render a clean dual-panel dark-theme SVG: Top = 2Y vs 10Y Nominal, Bottom = 10Y Real vs 10Y Breakeven."""
    pts = [p for p in series_60d if p.get("us10y") is not None][-60:]
    if len(pts) < 2:
        return

    w, h = 840, 440
    pad_l, pad_r = 56, 28
    pw = w - pad_l - pad_r

    def _panel(
        y_top: int,
        ph: int,
        title: str,
        s1_key: str,
        s1_lbl: str,
        s1_col: str,
        s2_key: str,
        s2_lbl: str,
        s2_col: str,
        s2_dash: str = "",
    ) -> list[str]:
        vals = [p[k] for p in pts for k in (s1_key, s2_key) if p.get(k) is not None]
        if not vals:
            return []
        lo = math.floor((min(vals) - 0.15) * 4.0) / 4.0
        hi = math.ceil((max(vals) + 0.15) * 4.0) / 4.0
        if hi <= lo:
            hi = lo + 0.5

        def sx(i: int) -> float:
            return pad_l + (i / (len(pts) - 1)) * pw

        def sy(v: float) -> float:
            return y_top + ph - ((v - lo) / (hi - lo)) * ph

        p1 = " ".join(f"{sx(i):.1f},{sy(p[s1_key]):.1f}" for i, p in enumerate(pts) if p.get(s1_key) is not None)
        p2 = " ".join(f"{sx(i):.1f},{sy(p[s2_key]):.1f}" for i, p in enumerate(pts) if p.get(s2_key) is not None)
        l1 = next((p[s1_key] for p in reversed(pts) if p.get(s1_key) is not None), None)
        l2 = next((p[s2_key] for p in reversed(pts) if p.get(s2_key) is not None), None)

        els: list[str] = [
            f'<text x="{pad_l}" y="{y_top - 12}" fill="#f8fafc" font-family="system-ui, sans-serif" font-size="13" font-weight="700">{title}</text>',
            f'<circle cx="{w - 245}" cy="{y_top - 16}" r="4" fill="{s1_col}" />',
            f'<text x="{w - 235}" y="{y_top - 12}" fill="#cbd5e1" font-family="system-ui, sans-serif" font-size="11.5">{s1_lbl} ({l1:.2f}%)</text>' if l1 is not None else "",
            f'<circle cx="{w - 122}" cy="{y_top - 16}" r="4" fill="{s2_col}" />',
            f'<text x="{w - 112}" y="{y_top - 12}" fill="#cbd5e1" font-family="system-ui, sans-serif" font-size="11.5">{s2_lbl} ({l2:.2f}%)</text>' if l2 is not None else "",
        ]
        for step in range(4):
            val = lo + (hi - lo) * (step / 3.0)
            yy = sy(val)
            els.append(f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{w - pad_r}" y2="{yy:.1f}" stroke="#1e293b" stroke-width="1" />')
            els.append(f'<text x="{pad_l - 8}" y="{yy + 4:.1f}" fill="#94a3b8" font-size="10.5" text-anchor="end">{val:.2f}%</text>')
        dash_attr = f' stroke-dasharray="{s2_dash}"' if s2_dash else ""
        if p2:
            els.append(f'<polyline fill="none" stroke="{s2_col}" stroke-width="2.1"{dash_attr} points="{p2}" />')
        if p1:
            els.append(f'<polyline fill="none" stroke="{s1_col}" stroke-width="2.5" points="{p1}" />')
        return els

    top_els = _panel(44, 150, f"US Treasury Nominal Curve (60D): 10Y vs. 2Y ({pts[-1]['date']})", "us10y", "10Y UST", "#38bdf8", "us2y", "2Y UST", "#a78bfa", "5,4")
    bot_els = _panel(248, 150, "10Y Yield Decomposition: Real Yield (TIPS) vs. Breakeven Inflation", "real_10y", "10Y Real", "#f97316", "be_10y", "10Y BE", "#34d399", "")

    x_ticks: list[str] = []
    for idx in sorted({0, len(pts) // 3, (2 * len(pts)) // 3, len(pts) - 1}):
        xx = pad_l + (idx / (len(pts) - 1)) * pw
        x_ticks.append(f'<text x="{xx:.1f}" y="{h - 14}" fill="#94a3b8" font-size="10.5" text-anchor="middle">{pts[idx]["date"][5:]}</text>')

    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">\n'
        f'  <rect width="{w}" height="{h}" rx="12" fill="#0f172a" />\n'
        f'  <line x1="{pad_l}" y1="212" x2="{w - pad_r}" y2="212" stroke="#1e293b" stroke-width="1" />\n'
        f'  {"".join(top_els)}\n'
        f'  {"".join(bot_els)}\n'
        f'  {"".join(x_ticks)}\n'
        f"</svg>\n"
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg, encoding="utf-8")


def build_markdown(
    meetings: list[dict[str, Any]],
    treasury: dict[str, Any] | None,
    news: list[dict[str, Any]],
    now_utc: dt.datetime,
    *,
    plumbing: dict[str, Any] | None = None,
    tape: dict[str, dict[str, str]] | None = None,
    chart_url: str = "",
) -> tuple[str, dict[str, Any]]:
    hkt = dt.timezone(dt.timedelta(hours=8))
    now_hkt = now_utc.astimezone(hkt)
    plumbing = plumbing or {}
    tape = tape or {}

    effr = plumbing.get("effr")
    t_low = plumbing.get("target_low")
    t_high = plumbing.get("target_high")
    sofr = plumbing.get("sofr")
    sofr_p99 = plumbing.get("sofr_p99")
    sofr_spr = plumbing.get("sofr_effr_spread_bp")
    rrp_bn = plumbing.get("rrp_bn")

    # Compute Kalshi cumulative path & peak implied terminal rate
    cum_path: list[float] = []
    running = 0.0
    for m in meetings:
        running += m["expected_bps"]
        cum_path.append(running)
    peak_cum_bps = max(cum_path, key=abs) if cum_path else None
    peak_idx = cum_path.index(peak_cum_bps) if peak_cum_bps is not None else None
    peak_label = meetings[peak_idx]["label"] if peak_idx is not None else ""
    implied_terminal = round(effr + (peak_cum_bps / 100.0), 2) if (effr is not None and peak_cum_bps is not None) else None

    y10 = treasury["yields"]["10 Yr"]["cur"] if treasury else None
    y2 = treasury["yields"]["2 Yr"]["cur"] if treasury else None
    y30 = treasury["yields"]["30 Yr"]["cur"] if treasury else None
    real10 = treasury["yields"]["10 Yr"]["real_cur"] if treasury else None
    be10 = treasury["yields"]["10 Yr"]["be_cur"] if treasury else None
    fwd5y5y = treasury.get("fwd_5y5y") if treasury else None
    y2_mom = treasury["yields"]["2 Yr"]["mom_bps"] if treasury else None

    regime, stance = classify_rates_regime(y10, real10, be10, fwd5y5y, peak_cum_bps, y2_mom)

    lines: list[str] = [
        f"## FedWatch & US Rates Daily Briefing — {now_hkt.strftime('%Y-%m-%d %H:%M HKT')}",
        "",
        f"**Rates Regime: `{regime}`**",
        f"> **Desk Stance:** {stance}",
        "",
        "### Executive Rates & Liquidity Snapshot",
        "| Pillar | Live Signal | Institutional Read |",
        "| :--- | :--- | :--- |",
    ]

    if effr is not None:
        tgt_s = f"Target **{t_low:.2f}%–{t_high:.2f}%**" if (t_low is not None and t_high is not None) else ""
        term_s = (
            f" · Kalshi Peak **{implied_terminal:.2f}%** ({peak_cum_bps:+.0f} bps by {peak_label})"
            if (implied_terminal is not None and peak_cum_bps is not None)
            else ""
        )
        bond_vs_kalshi = ""
        if y2 is not None and implied_terminal is not None:
            diff_bp = (y2 - implied_terminal) * 100.0
            bond_vs_kalshi = (
                f"2Y UST ({y2:.2f}%) prices **{diff_bp:+.0f} bps** vs. Kalshi peak ({'bond market more hawkish / term premium' if diff_bp > 10 else ('bonds more dovish' if diff_bp < -10 else 'aligned')})"
            )
        lines.append(
            f"| **Policy & Terminal Path** | EFFR **{effr:.2f}%** ({tgt_s}){term_s} | {bond_vs_kalshi or 'NY Fed official effective rate'} |"
        )
    if y10 is not None and real10 is not None and be10 is not None:
        f55_s = f" · 5Y5Y Fwd **{fwd5y5y:.2f}%**" if fwd5y5y is not None else ""
        driver = (
            "**Real-yield / term-premium driven** (inflation anchored)"
            if (real10 >= 2.30 and be10 <= 2.40)
            else ("**Inflation-expectations driven**" if be10 >= 2.50 else "Balanced real/inflation mix")
        )
        lines.append(
            f"| **10Y Decomposition** | Nominal **{y10:.2f}%** = Real **{real10:.2f}%** + BE **{be10:.2f}%**{f55_s} | {driver} |"
        )
    if treasury:
        s210 = treasury.get("spread_2s10s")
        s3m10 = treasury.get("spread_3m10y")
        s530 = treasury.get("spread_5s30s")
        parts = []
        if s210 is not None:
            parts.append(f"2s10s **{s210:+.0f} bps**")
        if s3m10 is not None:
            parts.append(f"3M10Y **{s3m10:+.0f} bps**")
        if s530 is not None:
            parts.append(f"5s30s **{s530:+.0f} bps**")
        lines.append(
            f"| **Curve Shape & Regime** | {' · '.join(parts)} | 1M: **{treasury['curve_move_1m']}** (1W: {treasury['curve_move_1w']}) |"
        )
    if sofr is not None or rrp_bn is not None:
        p_parts = []
        p_reads = []
        if sofr is not None:
            spr_s = f" ({sofr_spr:+.0f} bps vs EFFR)" if sofr_spr is not None else ""
            p99_s = f", p99 {sofr_p99:.2f}%" if sofr_p99 is not None else ""
            p_parts.append(f"SOFR **{sofr:.2f}%**{spr_s}{p99_s}")
            if sofr_spr is not None and sofr_spr >= 10:
                p_reads.append("**Elevated repo funding stress**")
            elif sofr_spr is not None and sofr_spr >= 4:
                p_reads.append("Mild quarter/year-end repo pressure")
            else:
                p_reads.append("Orderly repo funding")
        if rrp_bn is not None:
            p_parts.append(f"ON RRP **${rrp_bn:.2f}B**")
            if rrp_bn < 50.0:
                p_reads.append("**RRP buffer drained (<$50B)** — issuance drains bank reserves directly")
            else:
                p_reads.append("Active RRP liquidity cushion")
        lines.append(
            f"| **NY Fed Funding Plumbing** | {' · '.join(p_parts)} | {' · '.join(p_reads)} |"
        )
    lines.append("")

    if chart_url:
        lines.append(f"![US Treasury Nominal, Real Yield & Breakeven Trend]({chart_url})")
        lines.append("")

    # 1. FOMC Rate Decision Probabilities (preserve first 7 columns for dashboard regex compatibility)
    lines.append("### 1. FOMC Meeting Rate Probabilities _(Kalshi CFTC-Regulated Exchange)_")
    if meetings:
        cum_bps = 0.0
        lines.append("| Meeting | Cut >25bp | Cut 25bp | Hold | Hike 25bp | Hike >25bp | Base Case | Cum. Move (Implied) | Book Liquidity |")
        lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: | :--- |")
        for m in meetings:
            p = m["probs"]
            cum_bps += m["expected_bps"]
            imp_s = f" ({effr + cum_bps / 100.0:.2f}%)" if effr is not None else ""
            lines.append(
                f"| **{m['label']}** | {p['C26']:.1f}% | {p['C25']:.1f}% | {p['H0']:.1f}% | "
                f"{p['H25']:.1f}% | {p['H26']:.1f}% | **{m['base_case']}** | {cum_bps:+.0f} bps{imp_s} | {m.get('liquidity_tag', '—')} |"
            )
    else:
        lines.append("_FOMC rate probabilities temporarily unavailable._")
    lines.append("")

    # 2. US Treasury Nominal, Real (TIPS) & Breakeven Curve (preserve 10 Yr row first 3 cols for server.js regex)
    if treasury:
        lines.append(f"### 2. US Treasury Nominal, Real (TIPS) & Breakeven Curve _(as of {treasury['date']})_")
        lines.append("| Tenor | Yield | 1-Week Change | 1-Month Change | Real Yield (TIPS) | Breakeven Inflation |")
        lines.append("| :--- | ---: | ---: | ---: | ---: | ---: |")
        for tenor in ["1 Mo", "3 Mo", "1 Yr", "2 Yr", "5 Yr", "10 Yr", "30 Yr"]:
            val = treasury["yields"].get(tenor, {})
            cur = val.get("cur")
            if cur is None:
                continue
            wow_s = f"{val['wow_bps']:+.0f} bps" if val.get("wow_bps") is not None else "—"
            mom_s = f"{val['mom_bps']:+.0f} bps" if val.get("mom_bps") is not None else "—"
            real_s = (
                f"**{val['real_cur']:.2f}%** ({val['real_mom_bps']:+.0f} bp 1M)"
                if (val.get("real_cur") is not None and val.get("real_mom_bps") is not None)
                else (f"**{val['real_cur']:.2f}%**" if val.get("real_cur") is not None else "—")
            )
            be_s = (
                f"**{val['be_cur']:.2f}%** ({val['be_mom_bps']:+.0f} bp 1M)"
                if (val.get("be_cur") is not None and val.get("be_mom_bps") is not None)
                else (f"**{val['be_cur']:.2f}%**" if val.get("be_cur") is not None else "—")
            )
            lines.append(f"| **{tenor}** | **{cur:.2f}%** | {wow_s} | {mom_s} | {real_s} | {be_s} |")
        if treasury.get("spread_2s10s") is not None:
            lines.append(
                f"| **2s10s / 3M10Y / 5s30s** | **{treasury['spread_2s10s']:+.0f} bps** | 3M10Y: {treasury['spread_3m10y']:+.0f} bps | 5s30s: {treasury['spread_5s30s']:+.0f} bps | 5Y5Y Fwd BE: **{fwd5y5y:.2f}%** | {treasury['curve_move_1m']} |"
                if (treasury.get("spread_3m10y") is not None and treasury.get("spread_5s30s") is not None and fwd5y5y is not None)
                else f"| **2s10s Spread** | **{treasury['spread_2s10s']:+.0f} bps** | _(10Y − 2Y)_ | — | — | — |"
            )
    else:
        lines.append("### 2. US Treasury Yield Curve")
        lines.append("_US Treasury yields temporarily unavailable._")
    lines.append("")

    # 3. Portfolio Rates-Transmission Tape (RKT / Mortgage / Bond Vol / Long-Duration AI)
    if tape:
        lines.append("### 3. Portfolio Rates-Transmission Tape (`RKT`, Mortgage Spreads, Bond Vol & AI Duration)")
        lines.append("| Ticker | Instrument | Price | 1W | 1M | YTD | vs 200-DMA | Est. 1M RV | Desk Signal |")
        lines.append("| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |")
        for tk, name, role in RATES_ETFS + RATES_STOCKS:
            m = tape.get(tk)
            if not m:
                continue
            v4 = _parse_float(m.get("volatility4w"))
            rv_1m = round(v4 * 0.60 * math.sqrt(252), 1) if v4 is not None else None
            rv_s = f"{rv_1m:.1f}%" if rv_1m is not None else "—"
            sma200 = _parse_float(m.get("sma200"))
            sig = role
            if tk == "TLT" and rv_1m is not None:
                sig = (
                    f"Bond vol **ELEVATED ({rv_1m:.1f}% RV)** — widens MBS spreads"
                    if rv_1m >= 14.0
                    else f"Bond vol contained ({rv_1m:.1f}% RV) · duration trend {m.get('sma200', '—')} vs 200D"
                )
            elif tk == "MBB" and y10 is not None:
                est_mtg_lo, est_mtg_hi = y10 + 1.75, y10 + 2.15
                sig = (
                    f"Est. 30Y Mortgage ~**{est_mtg_lo:.2f}%–{est_mtg_hi:.2f}%** — **refi freeze zone** (`10Y > 4.75%`)"
                    if y10 >= 4.75
                    else f"Est. 30Y Mortgage ~**{est_mtg_lo:.2f}%–{est_mtg_hi:.2f}%** — refi window opening"
                )
            elif tk == "RKT" and y10 is not None:
                sig = (
                    f"Refi engine gated while 10Y = {y10:.2f}% (needs 10Y < 4.25% for refi surge)"
                    if y10 >= 4.50
                    else "Constructive rate backdrop for refi origination volume"
                )
            elif tk in ("NBIS", "BE") and real10 is not None and real10 >= 2.40:
                sig = f"High-duration multiple headwind (`10Y Real {real10:.2f}%`)"
            elif tk == "ITB" and sma200 is not None:
                sig = "Housing under rate pressure (<200D)" if sma200 < 0 else "Homebuilders resilient (>200D)"
            lines.append(
                f"| **`{tk}`** | {name} | ${m.get('price', '—')} | {m.get('perf1w', '—')} | **{m.get('perf4w', '—')}** | {m.get('perfYtd', '—')} | {m.get('sma200', '—')} | {rv_s} | {sig} |"
            )
        lines.append("")

    # 4. Top Fed & Rates Headlines
    lines.append("### 4. Top Fed & Rates Headlines (Last 7 Days)")
    if news:
        for item in news:
            ts = item["published"].astimezone(hkt).strftime("%b %d %H:%M HKT") if item["published"] else ""
            lines.append(f"- [{item['title']}]({item['link']}) — _{item['source']}_ ({ts})")
    else:
        lines.append("_No recent headlines found._")

    lines.append("")
    lines.append("---")
    lines.append("_Automated daily monitor via GitHub Actions (`scripts/monitor_fedwatch.py`). Sources: Kalshi (`KXFEDDECISION`), U.S. Treasury Nominal & Real (TIPS) curves, NY Fed Markets API (EFFR/SOFR/ON RRP), Finviz, Google News RSS._")

    overlay = {
        "date": treasury["iso_date"] if treasury else now_hkt.strftime("%Y-%m-%d"),
        "effr": f"{effr:.2f}" if effr is not None else "",
        "sofr": f"{sofr:.2f}" if sofr is not None else "",
        "rrp_bn": f"{rrp_bn:.2f}" if rrp_bn is not None else "",
        "implied_terminal": f"{implied_terminal:.2f}" if implied_terminal is not None else "",
        "regime": regime,
    }
    return "\n".join(lines) + "\n", overlay


def send_webhook(webhook_url: str, markdown: str) -> None:
    content = markdown[:1900] + ("\n...(truncated)" if len(markdown) > 1900 else "")
    payload = json.dumps({"content": content, "text": content}).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        print(f"[info] Webhook status: {resp.status}", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily Institutional FedWatch, US Rates & Liquidity Monitor")
    parser.add_argument("--output", "-o", help="Write markdown report to file")
    parser.add_argument("--history", default="", help="Optional CSV history path (e.g. data/fedwatch-history.csv)")
    parser.add_argument("--chart", default="", help="Optional SVG trend chart path (e.g. data/fedwatch-trend.svg)")
    parser.add_argument("--chart-url", default="", help="Public SVG URL to embed in Markdown")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    meetings = fetch_fomc_probabilities(max_meetings=8)
    treasury = fetch_treasury_curves(now_utc)
    plumbing = fetch_nyfed_plumbing()
    tape = fetch_rates_transmission_tape()
    news = fetch_fed_news(limit=6)

    if args.chart and treasury and treasury.get("series_60d"):
        render_rates_svg(treasury["series_60d"], Path(args.chart))

    md, overlay = build_markdown(
        meetings,
        treasury,
        news,
        now_utc,
        plumbing=plumbing,
        tape=tape,
        chart_url=args.chart_url,
    )

    if args.history and treasury:
        update_history_csv(Path(args.history), treasury.get("series_60d", []), overlay)

    if args.output:
        Path(args.output).write_text(md, encoding="utf-8")
    else:
        print(md)

    webhook_url = os.getenv("ALERT_WEBHOOK_URL", "").strip()
    if webhook_url:
        try:
            send_webhook(webhook_url, md)
        except Exception as exc:
            print(f"[warn] Webhook delivery failed: {exc}", file=sys.stderr)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
