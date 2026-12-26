#!/usr/bin/env python3
"""
Daily AI Credit Stress Monitor (ORCL, CRWV & Hyperscaler 5Y CDS + Cash Bond Spreads)

Fetches daily 5-year CDS settlement spreads for Oracle (ORCL), CoreWeave (CRWV),
and AI/Tech credit peers from Gloom Data public credit pages, fetches daily
corporate cash bond EOD yields for CRWV, ORCL, META, AMZN, GOOG, and MSFT from
FINRA TRACE and computes G-spreads against the official interpolated U.S.
Treasury daily par yield curve, appends to a historical CSV, generates a
dual-panel SVG trend chart, pulls recent AI credit news headlines via Google
News RSS, and writes a Markdown briefing.

Zero external dependencies (Python 3.12 stdlib only).
"""

from __future__ import annotations

import argparse
import bisect
import csv
import datetime as dt
import http.cookiejar
import io
import json
import math
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Optional, Tuple

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
)

GLOOM_URLS = {
    "ORCL": "https://gloom.sh/credit/oracle-cds",
    "CRWV": "https://gloom.sh/credit/coreweave-cds",
    "META": "https://gloom.sh/credit/meta-cds",
    "GOOG": "https://gloom.sh/credit/alphabet-cds",
    "AMZN": "https://gloom.sh/credit/amazon-cds",
    "MSFT": "https://gloom.sh/credit/microsoft-cds",
    "F": "https://gloom.sh/credit/ford-cds",
}

FINRA_TRACE_URL = (
    "https://services-dynarep.ddwa.finra.org/public/reporting/v2/data/group/"
    "FixedIncomeMarket/name"
)
FINRA_ORIGIN = "https://www.finra.org"
FINRA_REFERER = "https://www.finra.org/finra-data/fixed-income/corp-and-agency/trade"

UST_TENORS: List[Tuple[float, str]] = [
    (1 / 12, "1 Mo"),
    (2 / 12, "2 Mo"),
    (3 / 12, "3 Mo"),
    (6 / 12, "6 Mo"),
    (1.0, "1 Yr"),
    (2.0, "2 Yr"),
    (3.0, "3 Yr"),
    (5.0, "5 Yr"),
    (7.0, "7 Yr"),
    (10.0, "10 Yr"),
    (20.0, "20 Yr"),
    (30.0, "30 Yr"),
]

HYPERSCALER_TICKERS = ("META", "AMZN", "GOOG", "MSFT")
CDS_ISSUERS = ("ORCL", "CRWV", "META", "GOOG", "AMZN", "MSFT", "F")

BENCHMARK_BONDS_FRONT: Dict[str, Dict[str, str]] = {
    "CRWV": {"cusip": "21873SAB4", "label": "9.25% Jun '30", "maturity": "2030-06-01", "name": "CoreWeave", "note": "144A ~3.5Y"},
    "ORCL": {"cusip": "68389XCY9", "label": "4.80% Aug '28", "maturity": "2028-08-03", "name": "Oracle", "note": "~2Y"},
}

BENCHMARK_BONDS_CONVERT: Dict[str, Dict[str, str]] = {
    "CRWV_CV": {"cusip": "21873SAE8", "label": "1.75% Dec '31 Conv", "maturity": "2031-12-01", "name": "CoreWeave Conv", "note": "Convertible"},
}

BENCHMARK_BONDS_5Y: Dict[str, Dict[str, str]] = {
    "CRWV": {"cusip": "21873SAG3", "label": "9.75% Oct '31", "maturity": "2031-10-01", "name": "CoreWeave", "note": "144A HoldCo Unsec"},
    "ORCL": {"cusip": "68389XED3", "label": "7.45% Nov '31", "maturity": "2031-11-04", "name": "Oracle", "note": "Sr Unsec"},
    "META": {"cusip": "30303MAM4", "label": "5.85% Nov '31", "maturity": "2031-11-15", "name": "Meta", "note": ""},
    "AMZN": {"cusip": "023135EC6", "label": "4.80% Jul '31", "maturity": "2031-07-09", "name": "Amazon", "note": ""},
    "GOOG": {"cusip": "02079KCQ8", "label": "4.875% Aug '31", "maturity": "2031-08-15", "name": "Alphabet", "note": ""},
    "MSFT": {"cusip": "594918DB7", "label": "5.20% Nov '31", "maturity": "2031-11-03", "name": "Microsoft", "note": ""},
}

BENCHMARK_BONDS_10Y: Dict[str, Dict[str, str]] = {
    "ORCL": {"cusip": "68389XEF8", "label": "8.00% Feb '37", "maturity": "2037-02-04", "name": "Oracle"},
    "META": {"cusip": "30303MAP7", "label": "6.55% Nov '36", "maturity": "2036-11-15", "name": "Meta"},
    "AMZN": {"cusip": "023135EE2", "label": "5.30% Jul '36", "maturity": "2036-07-09", "name": "Amazon"},
    "GOOG": {"cusip": "02079KCS4", "label": "5.45% Aug '36", "maturity": "2036-08-15", "name": "Alphabet"},
    "MSFT": {"cusip": "594918DD3", "label": "5.55% Nov '36", "maturity": "2036-11-03", "name": "Microsoft"},
}

CREDIT_EQUITY_STOCKS: List[Tuple[str, str, str]] = [
    ("CRWV", "CoreWeave", "Neocloud Issuer (vs. 5Y CDS/Bond)"),
    ("ORCL", "Oracle", "AI Cloud Issuer (vs. 5Y CDS/Bond)"),
    ("NBIS", "Nebius", "Watchlist Neocloud Read-Through"),
    ("BE", "Bloom Energy", "Watchlist AI Power Offtaker"),
    ("OWL", "Blue Owl Capital", "Private Credit AI DC SPV Lender"),
    ("EQIX", "Equinix", "IG Data-Center REIT Funding"),
    ("DLR", "Digital Realty", "IG Data-Center REIT Funding"),
]

CREDIT_MARKET_ETFS: List[Tuple[str, str, str]] = [
    ("LQD", "US IG Corporate", "Broad IG Credit Beta"),
    ("HYG", "US High Yield", "Broad HY Credit Beta"),
    ("BKLN", "Senior Lev Loans", "Floating-Rate Leveraged Loan Market"),
    ("BIZD", "Private Credit BDCs", "Private Credit / Direct Lending Health"),
]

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
    "amzn_5y_bp",
    "crwv_bond_5y_bp",
    "orcl_bond_5y_bp",
    "meta_bond_5y_bp",
    "amzn_bond_5y_bp",
    "goog_bond_5y_bp",
    "msft_bond_5y_bp",
    "hyperscaler_bond_5y_bp",
    "orcl_bond_10y_bp",
    "meta_bond_10y_bp",
    "amzn_bond_10y_bp",
    "goog_bond_10y_bp",
    "msft_bond_10y_bp",
    "hyperscaler_bond_10y_bp",
    "ford_5y_bp",
    "orcl_bond_2y_bp",
    "crwv_bond_3y_bp",
]

PEER_NAME_MAP = {
    "coreweave": ("CRWV", "CoreWeave", "Neocloud"),
    "softbank": ("SFTBY", "SoftBank", "AI HoldCo"),
    "oracle": ("ORCL", "Oracle", "AI Cloud / DB"),
    "ford": ("F", "Ford (Non-AI BBB-/BB+)", "Non-AI Benchmark"),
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


def parse_float(val: object) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    text = str(val)
    if not text:
        return None
    cleaned = text.replace(",", "").replace("bp", "").replace("%", "").strip()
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


def fmt_pct(val: Optional[float]) -> str:
    if val is None:
        return "—"
    return f"{val:.2f}%"


def fmt_px(val: Optional[float]) -> str:
    if val is None:
        return "—"
    return f"{val:.2f}"


def svg_escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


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


def fetch_treasury_curve(now_utc: dt.datetime) -> Tuple[Dict[str, Dict[str, str]], List[str]]:
    """Fetch official U.S. Treasury daily par yield curve CSV (current + prior year)."""
    ust_by_date: Dict[str, Dict[str, str]] = {}
    for yr in (now_utc.year, now_utc.year - 1):
        url = (
            "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            f"daily-treasury-rates.csv/{yr}/all?type=daily_treasury_yield_curve"
            f"&field_tdr_date_value={yr}&page&_format=csv"
        )
        try:
            text = http_get(url, timeout=20).lstrip("\ufeff").strip()
            for row in csv.DictReader(io.StringIO(text)):
                raw_date = (row.get("Date") or "").strip()
                if not raw_date:
                    continue
                try:
                    iso = dt.datetime.strptime(raw_date, "%m/%d/%Y").strftime("%Y-%m-%d")
                except ValueError:
                    continue
                ust_by_date[iso] = row
        except Exception as exc:
            print(f"[warn] U.S. Treasury CSV ({yr}) fetch failed: {exc}", file=sys.stderr)
    return ust_by_date, sorted(ust_by_date.keys())


def interp_ust_yield(row: Dict[str, str], years: float) -> Optional[float]:
    """Linearly interpolate par Treasury yield (%) to remaining years to maturity."""
    pts: List[Tuple[float, float]] = []
    for yr, col in UST_TENORS:
        v = parse_float(row.get(col))
        if v is not None:
            pts.append((yr, v))
    if not pts:
        return None
    if years <= pts[0][0]:
        return pts[0][1]
    if years >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= years <= x1:
            return y0 + (y1 - y0) * (years - x0) / (x1 - x0)
    return pts[-1][1]


def get_ust_row_for_date(
    ust_by_date: Dict[str, Dict[str, str]], sorted_dates: List[str], iso_date: str
) -> Tuple[Optional[str], Optional[Dict[str, str]]]:
    """Return exact UST row for iso_date, or latest available row <= iso_date."""
    if not sorted_dates:
        return None, None
    if iso_date in ust_by_date:
        return iso_date, ust_by_date[iso_date]
    idx = bisect.bisect_right(sorted_dates, iso_date) - 1
    chosen = sorted_dates[idx] if idx >= 0 else sorted_dates[0]
    return chosen, ust_by_date[chosen]


def _compute_spread_changes(
    daily: Dict[str, Dict], value_key: str = "g_spread_bp"
) -> Tuple[Optional[float], Optional[float]]:
    dates = sorted(daily.keys())
    if not dates:
        return None, None
    latest_d = dates[-1]
    latest_v = daily[latest_d].get(value_key)
    if latest_v is None:
        return None, None

    chg_1d: Optional[float] = None
    if len(dates) >= 2 and daily[dates[-2]].get(value_key) is not None:
        chg_1d = latest_v - daily[dates[-2]][value_key]

    chg_1w: Optional[float] = None
    if len(dates) >= 6 and daily[dates[-6]].get(value_key) is not None:
        chg_1w = latest_v - daily[dates[-6]][value_key]
    else:
        latest_dt = dt.date.fromisoformat(latest_d)
        candidates = []
        for d in dates[:-1]:
            delta = (latest_dt - dt.date.fromisoformat(d)).days
            if 5 <= delta <= 9 and daily[d].get(value_key) is not None:
                candidates.append((abs(delta - 7), d))
        if candidates:
            candidates.sort()
            ref_d = candidates[0][1]
            chg_1w = latest_v - daily[ref_d][value_key]

    return chg_1d, chg_1w


def fetch_finra_bond_spreads(now_utc: dt.datetime) -> Dict:
    """Fetch FINRA TRACE EOD corporate bond yields and compute G-spreads vs. UST curve."""
    ust_by_date, ust_sorted_dates = fetch_treasury_curve(now_utc)
    if not ust_sorted_dates:
        raise RuntimeError("U.S. Treasury yield curve returned no rows")

    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

    # Seed XSRF cookie; FINRA intentionally returns HTTP 400 on bare GET while setting XSRF-TOKEN.
    seed_req = urllib.request.Request(
        f"{FINRA_TRACE_URL}/CorporateAndAgencySecurities",
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    try:
        with opener.open(seed_req, timeout=20) as resp:
            resp.read()
    except urllib.error.HTTPError as exc:
        try:
            exc.read()
        except Exception:
            pass
    xsrf = next((c.value for c in cj if c.name == "XSRF-TOKEN" and c.value), "")
    if not xsrf:
        raise RuntimeError("FINRA TRACE did not issue XSRF-TOKEN cookie")

    def trace_post(dataset: str, payload: Dict) -> List[Dict]:
        req = urllib.request.Request(
            f"{FINRA_TRACE_URL}/{dataset}",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json, text/plain, */*",
                "Content-Type": "application/json",
                "Origin": FINRA_ORIGIN,
                "Referer": FINRA_REFERER,
                "X-XSRF-TOKEN": xsrf,
            },
        )
        with opener.open(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if body.get("status") != "success":
            raise RuntimeError(
                f"FINRA TRACE {dataset} failed: {body.get('statusMessage') or body.get('status')}"
            )
        raw = (body.get("returnBody") or {}).get("data")
        if isinstance(raw, str):
            return json.loads(raw) if raw.strip() else []
        return raw if isinstance(raw, list) else []

    all_cusips = (
        [v["cusip"] for v in BENCHMARK_BONDS_5Y.values()]
        + [v["cusip"] for v in BENCHMARK_BONDS_10Y.values()]
        + [v["cusip"] for v in BENCHMARK_BONDS_FRONT.values()]
        + [v["cusip"] for v in BENCHMARK_BONDS_CONVERT.values()]
    )

    sec_rows = trace_post(
        "corporateAndAgencySecurities",
        {
            "fields": [
                "cusip",
                "issuerName",
                "couponRate",
                "maturityDate",
                "moodysRating",
                "standardAndPoorsRating",
                "lastSalePrice",
                "lastSaleYield",
                "lastTradeDate",
            ],
            "domainFilters": [{"fieldName": "cusip", "values": all_cusips}],
            "offset": 0,
            "limit": 100,
        },
    )
    sec_by_cusip = {str(r.get("cusip") or "").strip(): r for r in sec_rows if r.get("cusip")}

    since_date = (now_utc.date() - dt.timedelta(days=75)).isoformat()
    eod_rows = trace_post(
        "endOfDayPriceYield",
        {
            "fields": ["tradeDate", "cusip", "lastSalePrice", "lastSaleYield"],
            "domainFilters": [{"fieldName": "cusip", "values": all_cusips}],
            "compareFilters": [{"fieldName": "tradeDate", "fieldValue": since_date, "compareType": "GTE"}],
            "offset": 0,
            "limit": 3000,
        },
    )

    eod_by_cusip: Dict[str, List[Dict]] = {}
    for r in eod_rows:
        c = str(r.get("cusip") or "").strip()
        if c:
            eod_by_cusip.setdefault(c, []).append(r)

    def build_bond_entry(ticker: str, cfg: Dict[str, str]) -> Dict:
        cusip = cfg["cusip"]
        sec = sec_by_cusip.get(cusip, {})
        mat_raw = str(sec.get("maturityDate") or cfg["maturity"])[:10]
        mat_dt = dt.date.fromisoformat(mat_raw)
        moodys = str(sec.get("moodysRating") or "").strip()
        sp = str(sec.get("standardAndPoorsRating") or "").strip()
        rating = " / ".join(x for x in (moodys, sp) if x and x != "-") or "—"

        daily: Dict[str, Dict] = {}
        for row in eod_by_cusip.get(cusip, []):
            td_raw = str(row.get("tradeDate") or "")[:10]
            ytm = parse_float(row.get("lastSaleYield"))
            px = parse_float(row.get("lastSalePrice"))
            if not td_raw or ytm is None:
                continue
            try:
                td_dt = dt.date.fromisoformat(td_raw)
            except ValueError:
                continue
            rem_years = (mat_dt - td_dt).days / 365.25
            ust_d, ust_row = get_ust_row_for_date(ust_by_date, ust_sorted_dates, td_raw)
            ust_y = interp_ust_yield(ust_row, rem_years) if ust_row else None
            if ust_y is None:
                continue
            daily[td_raw] = {
                "date": td_raw,
                "price": px,
                "ytm_pct": ytm,
                "ust_pct": ust_y,
                "ust_date": ust_d,
                "rem_years": rem_years,
                "g_spread_bp": (ytm - ust_y) * 100.0,
            }

        # Merge latest sale from reference snapshot if newer than EOD feed
        last_td = str(sec.get("lastTradeDate") or "")[:10]
        last_ytm = parse_float(sec.get("lastSaleYield"))
        last_px = parse_float(sec.get("lastSalePrice"))
        if last_td and last_ytm is not None:
            latest_eod = max(daily.keys()) if daily else ""
            if last_td > latest_eod or last_td not in daily:
                try:
                    td_dt = dt.date.fromisoformat(last_td)
                    rem_years = (mat_dt - td_dt).days / 365.25
                    ust_d, ust_row = get_ust_row_for_date(ust_by_date, ust_sorted_dates, last_td)
                    ust_y = interp_ust_yield(ust_row, rem_years) if ust_row else None
                    if ust_y is not None:
                        daily[last_td] = {
                            "date": last_td,
                            "price": last_px,
                            "ytm_pct": last_ytm,
                            "ust_pct": ust_y,
                            "ust_date": ust_d,
                            "rem_years": rem_years,
                            "g_spread_bp": (last_ytm - ust_y) * 100.0,
                        }
                except ValueError:
                    pass

        sorted_d = sorted(daily.keys())
        latest = daily[sorted_d[-1]] if sorted_d else None
        chg_1d, chg_1w = _compute_spread_changes(daily)
        med_3d, odd_lot_flag = compute_trace_quality(daily, is_hy=(ticker.startswith("CRWV")))
        return {
            "ticker": ticker,
            "name": cfg["name"],
            "cusip": cusip,
            "label": cfg["label"],
            "note": cfg.get("note", ""),
            "maturity": mat_raw,
            "rating": rating,
            "daily": daily,
            "sorted_dates": sorted_d,
            "latest": latest,
            "chg_1d": chg_1d,
            "chg_1w": chg_1w,
            "med_3d_bp": med_3d,
            "odd_lot_flag": odd_lot_flag,
        }

    bonds_5y = {t: build_bond_entry(t, cfg) for t, cfg in BENCHMARK_BONDS_5Y.items()}
    bonds_10y = {t: build_bond_entry(t, cfg) for t, cfg in BENCHMARK_BONDS_10Y.items()}
    bonds_front = {t: build_bond_entry(t, cfg) for t, cfg in BENCHMARK_BONDS_FRONT.items()}
    bonds_convert = {t: build_bond_entry(t, cfg) for t, cfg in BENCHMARK_BONDS_CONVERT.items()}

    all_dates = sorted(
        set().union(
            *(b["sorted_dates"] for b in bonds_5y.values()),
            *(b["sorted_dates"] for b in bonds_10y.values()),
        )
    )

    hyp_5y_daily: Dict[str, Dict] = {}
    hyp_10y_daily: Dict[str, Dict] = {}
    for d in all_dates:
        vals_5 = [bonds_5y[t]["daily"][d] for t in HYPERSCALER_TICKERS if d in bonds_5y[t]["daily"]]
        if len(vals_5) >= 3:
            hyp_5y_daily[d] = {
                "date": d,
                "g_spread_bp": sum(x["g_spread_bp"] for x in vals_5) / len(vals_5),
                "ytm_pct": sum(x["ytm_pct"] for x in vals_5) / len(vals_5),
                "count": len(vals_5),
            }
        vals_10 = [bonds_10y[t]["daily"][d] for t in HYPERSCALER_TICKERS if d in bonds_10y[t]["daily"]]
        if len(vals_10) >= 3:
            hyp_10y_daily[d] = {
                "date": d,
                "g_spread_bp": sum(x["g_spread_bp"] for x in vals_10) / len(vals_10),
                "ytm_pct": sum(x["ytm_pct"] for x in vals_10) / len(vals_10),
                "count": len(vals_10),
            }

    hyp_5y_dates = sorted(hyp_5y_daily.keys())
    hyp_10y_dates = sorted(hyp_10y_daily.keys())
    hyp_5y_latest = hyp_5y_daily[hyp_5y_dates[-1]] if hyp_5y_dates else None
    hyp_10y_latest = hyp_10y_daily[hyp_10y_dates[-1]] if hyp_10y_dates else None
    hyp_5y_chg_1d, hyp_5y_chg_1w = _compute_spread_changes(hyp_5y_daily)
    hyp_10y_chg_1d, hyp_10y_chg_1w = _compute_spread_changes(hyp_10y_daily)

    latest_date = all_dates[-1] if all_dates else ""
    ust_latest_date = ust_sorted_dates[-1] if ust_sorted_dates else ""
    return {
        "bonds_5y": bonds_5y,
        "bonds_10y": bonds_10y,
        "bonds_front": bonds_front,
        "bonds_convert": bonds_convert,
        "hyp_5y_daily": hyp_5y_daily,
        "hyp_5y_latest": hyp_5y_latest,
        "hyp_5y_chg_1d": hyp_5y_chg_1d,
        "hyp_5y_chg_1w": hyp_5y_chg_1w,
        "hyp_10y_daily": hyp_10y_daily,
        "hyp_10y_latest": hyp_10y_latest,
        "hyp_10y_chg_1d": hyp_10y_chg_1d,
        "hyp_10y_chg_1w": hyp_10y_chg_1w,
        "all_dates": all_dates,
        "latest_date": latest_date,
        "ust_latest_date": ust_latest_date,
    }


def compute_trace_quality(
    daily: Dict[str, Dict], *, is_hy: bool = False
) -> Tuple[Optional[float], bool]:
    """Return (3-session median G-spread, odd_lot_spike_flag) to guard against retail TRACE EOD prints."""
    dates = sorted(daily.keys())
    if not dates:
        return None, False
    recent_vals = [daily[d]["g_spread_bp"] for d in dates[-3:] if daily[d].get("g_spread_bp") is not None]
    if not recent_vals:
        return None, False
    med_3d = statistics.median(recent_vals)
    latest_v = recent_vals[-1]
    threshold = 75.0 if is_hy else 20.0
    spike = False
    if len(dates) >= 2:
        prev_v = daily[dates[-2]].get("g_spread_bp")
        if prev_v is not None and abs(latest_v - prev_v) >= threshold:
            spike = True
    if abs(latest_v - med_3d) >= threshold:
        spike = True
    return med_3d, spike


def _fetch_finviz_screener_perf(tickers: List[str]) -> Dict[str, Dict[str, str]]:
    """Fetch performance + SMA200 batch data from Finviz (must keep stocks and ETFs in separate calls)."""
    out: Dict[str, Dict[str, str]] = {}
    wanted = set(tickers)
    for view in ("141", "171"):
        url = f"https://finviz.com/screener.ashx?v={view}&t={','.join(tickers)}"
        html = http_get(url, timeout=16)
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
            for k in ("price", "change", "perf1w", "perf4w", "perfYtd", "sma200", "sma50"):
                if cleaned.get(k) and cleaned[k] != "-":
                    rec[k] = cleaned[k]
        time.sleep(0.35)
    return out


def fetch_credit_equity_proxies() -> Dict[str, Dict[str, str]]:
    """Fetch equity/private-credit/DC-REIT/broad-credit ETF tape via 2 separated Finviz batch calls."""
    merged: Dict[str, Dict[str, str]] = {}
    stock_tks = [t for t, _, _ in CREDIT_EQUITY_STOCKS]
    etf_tks = [t for t, _, _ in CREDIT_MARKET_ETFS]
    for group_name, tks in (("stocks", stock_tks), ("etfs", etf_tks)):
        try:
            merged.update(_fetch_finviz_screener_perf(tks))
        except Exception as exc:
            print(f"[warn] Finviz {group_name} credit proxy fetch failed: {exc}", file=sys.stderr)
    return merged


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


def _render_dual_axis_panel(
    pts: List[Dict],
    *,
    W: int,
    ml: int,
    pw: int,
    mt: int,
    ph: int,
    title: str,
    subtitle: str,
    title_y: int,
    subtitle_y: int,
    left_axis_label: str,
    right_axis_label: str,
    left_series: List[Tuple[str, str, str, float, str]],
    legend_title: str,
    legend_row_step: int = 25,
    x_label_y: int,
    l_min_floor: float = 0.0,
) -> List[str]:
    """Render one dual-axis SVG chart panel (CRWV on right axis, ORCL & peers on left)."""
    plot_right = ml + pw
    left_keys = [s[0] for s in left_series]
    left_vals = [p[k] for p in pts for k in left_keys if p.get(k) is not None]
    crwv_vals = [p["crwv"] for p in pts if p.get("crwv") is not None]

    l_min = l_min_floor
    if left_vals and min(left_vals) < 0:
        l_min = math.floor(min(left_vals) / 50.0) * 50.0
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
            val = p.get(key)
            if val is None:
                continue
            cmd = "M" if not segs else "L"
            segs.append(f"{cmd}{x_at(i):.1f},{y_fn(val):.1f}")
        return " ".join(segs)

    lines: List[str] = [
        f'<text x="24" y="{title_y}" fill="#f8fafc" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif" font-size="14.5" font-weight="700">{svg_escape(title)}</text>',
        f'<text x="24" y="{subtitle_y}" fill="#94a3b8" font-family="-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif" font-size="11">{svg_escape(subtitle)}</text>',
    ]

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

    lines.append(f'<text x="{ml}" y="{mt - 10}" text-anchor="start" fill="#94a3b8" font-family="sans-serif" font-size="10" font-weight="600">{svg_escape(left_axis_label)}</text>')
    lines.append(f'<text x="{plot_right}" y="{mt - 10}" text-anchor="end" fill="#f97316" font-family="sans-serif" font-size="10" font-weight="600">{svg_escape(right_axis_label)}</text>')

    step = max(1, len(pts) // 5)
    for i, p in enumerate(pts):
        if i % step == 0 or i == len(pts) - 1:
            lbl = dt.datetime.strptime(p["date"], "%Y-%m-%d").strftime("%b %d")
            lines.append(f'<text x="{x_at(i):.1f}" y="{x_label_y}" text-anchor="middle" fill="#94a3b8" font-family="sans-serif" font-size="11">{svg_escape(lbl)}</text>')

    # Left-axis paths
    for key, _lbl, color, sw, dash in left_series:
        dpath = build_path(key, y_left)
        if dpath:
            dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
            lines.append(f'<path d="{dpath}" fill="none" stroke="{color}" stroke-width="{sw}"{dash_attr} stroke-linejoin="round" stroke-linecap="round"/>')
            last_pt = next((p for p in reversed(pts) if p.get(key) is not None), None)
            if last_pt:
                idx = pts.index(last_pt)
                lines.append(f'<circle cx="{x_at(idx):.1f}" cy="{y_left(last_pt[key]):.1f}" r="3.4" fill="{color}" stroke="#f8fafc" stroke-width="1.1"/>')

    # Right-axis path (CRWV)
    crwv_path = build_path("crwv", y_crwv)
    if crwv_path:
        lines.append(f'<path d="{crwv_path}" fill="none" stroke="#f97316" stroke-width="2.6" stroke-dasharray="6,3" stroke-linejoin="round" stroke-linecap="round"/>')
        last_c = next((p for p in reversed(pts) if p.get("crwv") is not None), None)
        if last_c:
            idx = pts.index(last_c)
            lines.append(f'<circle cx="{x_at(idx):.1f}" cy="{y_crwv(last_c["crwv"]):.1f}" r="4.0" fill="#f97316" stroke="#f8fafc" stroke-width="1.2"/>')

    # Peak callouts clamped inside plot bounds with collision avoidance
    peak_orcl = max((p for p in pts if p.get("orcl") is not None), key=lambda x: x["orcl"], default=None)
    peak_crwv = max((p for p in pts if p.get("crwv") is not None), key=lambda x: x["crwv"], default=None)

    def clamp_x(x: float) -> float:
        return max(ml + 46.0, min(plot_right - 46.0, x))

    def clamp_y(y: float) -> float:
        return max(mt + 14.0, min(mt + ph - 10.0, y))

    orcl_lbl_pos: Optional[Tuple[float, float]] = None
    crwv_lbl_pos: Optional[Tuple[float, float]] = None
    orcl_dot: Optional[Tuple[float, float, float]] = None
    crwv_dot: Optional[Tuple[float, float, float]] = None

    for i, p in enumerate(pts):
        if peak_orcl and p["date"] == peak_orcl["date"] and p.get("orcl") is not None:
            xo, yo = x_at(i), y_left(p["orcl"])
            orcl_dot = (xo, yo, p["orcl"])
            orcl_lbl_pos = (clamp_x(xo), clamp_y(yo - 9.0))
        if peak_crwv and p["date"] == peak_crwv["date"] and p.get("crwv") is not None:
            xc, yc = x_at(i), y_crwv(p["crwv"])
            crwv_dot = (xc, yc, p["crwv"])
            crwv_lbl_pos = (clamp_x(xc), clamp_y(yc - 9.0))

    if orcl_lbl_pos and crwv_lbl_pos:
        ox, oy = orcl_lbl_pos
        cx, cy = crwv_lbl_pos
        if abs(ox - cx) < 92.0 and abs(oy - cy) < 16.0:
            if oy <= cy:
                cy = clamp_y(oy + 18.0)
                crwv_lbl_pos = (cx, cy)
            else:
                oy = clamp_y(cy + 18.0)
                orcl_lbl_pos = (ox, oy)

    if orcl_dot and orcl_lbl_pos:
        xo, yo, val = orcl_dot
        ox, oy = orcl_lbl_pos
        lines.append(f'<circle cx="{xo:.1f}" cy="{yo:.1f}" r="4.0" fill="#38bdf8" stroke="#0f172a" stroke-width="1.4"/>')
        lines.append(f'<text x="{ox:.1f}" y="{oy:.1f}" text-anchor="middle" fill="#7dd3fc" font-family="ui-monospace,monospace" font-size="10" font-weight="700">ORCL {val:,.1f}</text>')
    if crwv_dot and crwv_lbl_pos:
        xc, yc, val = crwv_dot
        cx, cy = crwv_lbl_pos
        lines.append(f'<circle cx="{xc:.1f}" cy="{yc:.1f}" r="4.0" fill="#f97316" stroke="#0f172a" stroke-width="1.4"/>')
        lines.append(f'<text x="{cx:.1f}" y="{cy:.1f}" text-anchor="middle" fill="#fdba74" font-family="ui-monospace,monospace" font-size="10" font-weight="700">CRWV {val:,.1f}</text>')

    # Legend panel
    latest_val = {
        k: next((p[k] for p in reversed(pts) if p.get(k) is not None), None)
        for k in ["crwv"] + left_keys
    }
    lx = plot_right + 62
    ly = mt + 12
    lines.append(f'<text x="{lx}" y="{ly}" fill="#f97316" font-family="sans-serif" font-size="10" font-weight="700">NEOCLOUD (RIGHT AXIS)</text>')
    lines.append(f'<line x1="{lx}" y1="{ly + 18}" x2="{lx + 18}" y2="{ly + 18}" stroke="#f97316" stroke-width="2.6" stroke-dasharray="5,3"/>')
    lines.append(f'<text x="{lx + 24}" y="{ly + 22}" fill="#f8fafc" font-family="sans-serif" font-size="11.5" font-weight="700">CRWV</text>')
    lines.append(f'<text x="{W - 18}" y="{ly + 22}" text-anchor="end" fill="#fdba74" font-family="ui-monospace,monospace" font-size="11.5" font-weight="700">{svg_escape(fmt_bp(latest_val["crwv"]))}</text>')

    ly2 = ly + 50
    lines.append(f'<text x="{lx}" y="{ly2}" fill="#94a3b8" font-family="sans-serif" font-size="10" font-weight="700">{svg_escape(legend_title)}</text>')
    for idx, (key, lbl, color, _sw, dash) in enumerate(left_series):
        row_y = ly2 + 20 + idx * legend_row_step
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        fw = "700" if lbl in ("ORCL", "HYP AVG") else "600"
        lines.append(f'<line x1="{lx}" y1="{row_y}" x2="{lx + 18}" y2="{row_y}" stroke="{color}" stroke-width="2.4"{dash_attr}/>')
        lines.append(f'<text x="{lx + 24}" y="{row_y + 4}" fill="#f8fafc" font-family="sans-serif" font-size="11.5" font-weight="{fw}">{svg_escape(lbl)}</text>')
        lines.append(f'<text x="{W - 18}" y="{row_y + 4}" text-anchor="end" fill="#cbd5e1" font-family="ui-monospace,monospace" font-size="11.5">{svg_escape(fmt_bp(latest_val[key]))}</text>')

    return lines


def generate_svg_chart(history: List[Dict[str, str]], out_path: Path) -> None:
    """Render a stacked dual-panel SVG chart: Panel 1 (5Y CDS), Panel 2 (5Y Cash Bond G-Spread)."""
    cds_pts = []
    for r in history:
        pt = {
            "date": r["date"],
            "orcl": parse_float(r.get("orcl_5y_bp", "")),
            "crwv": parse_float(r.get("crwv_5y_bp", "")),
            "meta": parse_float(r.get("meta_5y_bp", "")),
            "goog": parse_float(r.get("goog_5y_bp", "")),
            "amzn": parse_float(r.get("amzn_5y_bp", "")),
            "msft": parse_float(r.get("msft_5y_bp", "")),
        }
        if any(pt[k] is not None for k in ("orcl", "crwv", "meta", "goog", "amzn", "msft")):
            cds_pts.append(pt)
    cds_pts = cds_pts[-60:]

    bond_pts = []
    for r in history:
        pt = {
            "date": r["date"],
            "crwv": parse_float(r.get("crwv_bond_5y_bp", "")),
            "orcl": parse_float(r.get("orcl_bond_5y_bp", "")),
            "hyp": parse_float(r.get("hyperscaler_bond_5y_bp", "")),
            "meta": parse_float(r.get("meta_bond_5y_bp", "")),
            "amzn": parse_float(r.get("amzn_bond_5y_bp", "")),
            "goog": parse_float(r.get("goog_bond_5y_bp", "")),
            "msft": parse_float(r.get("msft_bond_5y_bp", "")),
        }
        if any(pt[k] is not None for k in ("crwv", "orcl", "hyp", "meta", "amzn", "goog", "msft")):
            bond_pts.append(pt)
    bond_pts = bond_pts[-60:]

    out_path.parent.mkdir(parents=True, exist_ok=True)
    if len(cds_pts) < 2 and len(bond_pts) < 2:
        out_path.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="880" height="220">'
            '<rect width="880" height="220" rx="12" fill="#0f172a"/>'
            '<text x="440" y="115" text-anchor="middle" fill="#94a3b8" font-family="sans-serif" font-size="14">'
            'Collecting AI Credit CDS &amp; bond spread history (need &gt;= 2 data points)</text></svg>',
            encoding="utf-8",
        )
        return

    has_bonds = len(bond_pts) >= 2
    W = 900
    H = 770 if has_bonds else 405
    ml, mr = 60, 225
    pw = W - ml - mr

    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
        "<defs>",
        '  <linearGradient id="bgGrad" x1="0" y1="0" x2="0" y2="1">',
        '    <stop offset="0%" stop-color="#0f172a"/>',
        '    <stop offset="100%" stop-color="#0b1220"/>',
        "  </linearGradient>",
        "</defs>",
        f'<rect width="{W}" height="{H}" rx="12" fill="url(#bgGrad)" stroke="#1e293b" stroke-width="1"/>',
    ]

    if len(cds_pts) >= 2:
        cds_left_series = [
            ("orcl", "ORCL", "#38bdf8", 2.5, ""),
            ("meta", "META", "#a78bfa", 2.0, ""),
            ("goog", "GOOG", "#34d399", 2.0, ""),
            ("amzn", "AMZN", "#f472b6", 2.0, ""),
            ("msft", "MSFT", "#fbbf24", 2.0, ""),
        ]
        lines += _render_dual_axis_panel(
            cds_pts,
            W=W,
            ml=ml,
            pw=pw,
            mt=74,
            ph=270 if has_bonds else 283,
            title="AI Credit Stress — 5-Year CDS: Neocloud vs. ORCL & Hyperscalers",
            subtitle=f"Window: {cds_pts[0]['date']} to {cds_pts[-1]['date']} ({len(cds_pts)} sessions) · Dual Axis (bp) · Source: Gloom Data",
            title_y=26,
            subtitle_y=43,
            left_axis_label="LEFT AXIS: ORCL / META / GOOG / AMZN / MSFT (bp)",
            right_axis_label="RIGHT AXIS: CRWV (bp)",
            left_series=cds_left_series,
            legend_title="ORCL & HYPERSCALERS (LEFT)",
            legend_row_step=25 if has_bonds else 27,
            x_label_y=362 if has_bonds else H - 18,
        )

    if has_bonds:
        lines.append('<line x1="24" y1="382" x2="876" y2="382" stroke="#1e293b" stroke-width="1"/>')
        bond_left_series = [
            ("orcl", "ORCL", "#38bdf8", 2.5, ""),
            ("hyp", "HYP AVG", "#e2e8f0", 2.2, "4,2"),
            ("meta", "META", "#a78bfa", 1.8, ""),
            ("amzn", "AMZN", "#f472b6", 1.8, ""),
            ("goog", "GOOG", "#34d399", 1.8, ""),
            ("msft", "MSFT", "#fbbf24", 1.8, ""),
        ]
        lines += _render_dual_axis_panel(
            bond_pts,
            W=W,
            ml=ml,
            pw=pw,
            mt=458,
            ph=260,
            title="5-Year Cash Corporate Bond G-Spread over UST: CRWV vs. ORCL & Hyperscalers",
            subtitle=f"Window: {bond_pts[0]['date']} to {bond_pts[-1]['date']} ({len(bond_pts)} sessions) · 2031 Benchmarks vs. UST Curve · FINRA TRACE",
            title_y=408,
            subtitle_y=425,
            left_axis_label="LEFT AXIS: ORCL / HYP AVG / META / AMZN / GOOG / MSFT (bp)",
            right_axis_label="RIGHT AXIS: CRWV (bp)",
            left_series=bond_left_series,
            legend_title="ORCL & HYPERSCALERS (LEFT)",
            legend_row_step=23,
            x_label_y=738,
        )

    lines.append("</svg>")
    out_path.write_text("\n".join(lines), encoding="utf-8")


def classify_regime(
    orcl_bp: Optional[float],
    crwv_bp: Optional[float],
    *,
    orcl_1w: Optional[float] = None,
    crwv_1w: Optional[float] = None,
    hyp_5y_bp: Optional[float] = None,
    orcl_5s10s: Optional[float] = None,
) -> Tuple[str, str]:
    o = orcl_bp or 0.0
    c = crwv_bp or 0.0
    if hyp_5y_bp is not None and hyp_5y_bp >= 85.0:
        return (
            "HYPERSCALER CONTAGION",
            f"Core IG hyperscaler 5Y cash spreads widened to {hyp_5y_bp:.1f} bp (>= 85 bp) — AI credit stress is spilling beyond leveraged neoclouds into Big Tech funding.",
        )
    if o >= 400 or c >= 1300 or (orcl_5s10s is not None and orcl_5s10s <= 0.0):
        return (
            "ACUTE STRESS",
            "Acute AI debt-stress territory (ORCL >= 400 bp, CRWV >= 1,300 bp, or ORCL 5s10s credit curve inverted). Expect severe neocloud multiple compression.",
        )
    if o >= 300 or c >= 1000:
        is_widening = (orcl_1w is not None and orcl_1w > 5.0) or (crwv_1w is not None and crwv_1w > 25.0)
        is_tightening = (orcl_1w is not None and orcl_1w <= -5.0) or (crwv_1w is not None and crwv_1w <= -20.0)
        if is_widening:
            return (
                "ELEVATED (WIDENING)",
                "Spreads remain elevated (ORCL 300–400 bp / CRWV 1,000–1,300 bp) and are actively widening WoW — caution on adding leveraged AI beta (`NBIS`, `BE`).",
            )
        if is_tightening:
            return (
                "ELEVATED (TIGHTENING)",
                "Spreads remain structurally elevated (ORCL 300–400 bp / CRWV 1,000–1,300 bp) vs. 2025 norms, but 1W tightening signals easing acute pressure.",
            )
        return (
            "ELEVATED",
            "Credit spreads remain elevated vs. 2025 norms (ORCL 300–400 bp / CRWV 1,000–1,300 bp); watch for break < 300 / < 1,000 bp.",
        )
    return (
        "NORMALIZING",
        "AI credit spreads have cooled below key stress thresholds (ORCL < 300 bp and CRWV < 1,000 bp) — constructive for AI infrastructure multiples.",
    )


def _lookup_cds_for_date(
    series_map: Dict[str, Dict], ticker: str, target_date: str
) -> Optional[float]:
    ds = series_map.get(ticker)
    if not ds:
        return None
    if target_date and target_date in ds["daily"]:
        return ds["daily"][target_date]["spread_bp"]
    if ds.get("latest"):
        return ds["latest"].get("spread_bp")
    return None


def _cds_5d_trades(ds: Dict) -> Tuple[int, int]:
    """Return (latest_session_trades, sum_last_5_sessions_trades)."""
    dates = ds.get("sorted_dates") or []
    if not dates:
        return 0, 0
    lat_t = int(ds["daily"][dates[-1]].get("trades") or 0)
    sum_5d = sum(int(ds["daily"][d].get("trades") or 0) for d in dates[-5:])
    return lat_t, sum_5d


def evaluate_credit_equity_divergence(
    ticker: str,
    eq_1m: Optional[float],
    cds_bp: Optional[float],
    bond_px: Optional[float],
    cds_1w: Optional[float],
) -> str:
    """Flag institutional credit-vs-equity divergences (e.g., equity squeeze while bonds stay distressed)."""
    if ticker == "CRWV" and eq_1m is not None and bond_px is not None:
        if eq_1m >= 15.0 and bond_px < 85.0:
            return f"**DIVERGENCE:** Equity `{eq_1m:+.1f}%` 1M while HoldCo bond stays distressed at **{bond_px:.2f}** — short squeeze until bond clears 88–90."
        if eq_1m <= -15.0 and cds_1w is not None and cds_1w <= -30.0:
            return f"**BULLISH CREDIT LEAD:** CDS tightened `{cds_1w:+.1f} bp` 1W despite weak equity (`{eq_1m:+.1f}%` 1M)."
    if ticker == "ORCL" and eq_1m is not None and cds_bp is not None:
        if eq_1m >= 8.0 and cds_bp >= 340.0:
            return f"**WATCH:** Equity bounced `{eq_1m:+.1f}%` 1M, but 5Y CDS still wide at **{cds_bp:.1f} bp** — credit not yet confirming."
        if cds_bp >= 400.0:
            return f"**FALLEN-ANGEL RISK:** 5Y CDS at **{cds_bp:.1f} bp** pricing sub-IG risk."
    if cds_bp is not None:
        return f"Aligned with 5Y CDS ({cds_bp:.1f} bp)"
    return "Watchlist / Funding Read-Through"


def build_markdown(
    series_map: Dict[str, Dict],
    peers: List[Dict],
    bond_data: Optional[Dict],
    news: List[Dict[str, str]],
    chart_url: str,
    market_proxies: Optional[Dict[str, Dict[str, str]]] = None,
) -> str:
    now_utc = dt.datetime.now(dt.timezone.utc)
    now_hkt = now_utc + dt.timedelta(hours=8)
    market_proxies = market_proxies or {}

    orcl_data = series_map["ORCL"]
    crwv_data = series_map["CRWV"]
    meta_data = series_map["META"]
    goog_data = series_map["GOOG"]
    amzn_data = series_map["AMZN"]
    msft_data = series_map["MSFT"]
    ford_data = series_map.get("F") or {"latest": None, "daily": {}, "sorted_dates": []}

    o_latest = orcl_data["latest"] or {}
    c_latest = crwv_data["latest"] or {}
    f_latest = ford_data["latest"] or {}
    o_bp = o_latest.get("spread_bp")
    c_bp = c_latest.get("spread_bp")
    f_bp = f_latest.get("spread_bp")

    peer_by_tkr = {p["ticker"]: p for p in peers}
    o_peer = peer_by_tkr.get("ORCL", {})
    c_peer = peer_by_tkr.get("CRWV", {})
    f_peer = peer_by_tkr.get("F", {})

    o_lat_trd, o_5d_trd = _cds_5d_trades(orcl_data)
    c_lat_trd, c_5d_trd = _cds_5d_trades(crwv_data)
    f_lat_trd, f_5d_trd = _cds_5d_trades(ford_data)

    def _print_cell(dt_str: str, lat_t: int, sum_5d: int) -> str:
        tag = f"{lat_t}d / {sum_5d} (5D)"
        if lat_t == 0:
            return f"{dt_str} · _Mark ({sum_5d} trd 5D)_"
        return f"{dt_str} · {tag}"

    hyp5_bp = bond_data["hyp_5y_latest"]["g_spread_bp"] if (bond_data and bond_data.get("hyp_5y_latest")) else None
    orcl_5y_sp = (
        bond_data["bonds_5y"]["ORCL"]["latest"]["g_spread_bp"]
        if (bond_data and bond_data.get("bonds_5y", {}).get("ORCL", {}).get("latest"))
        else None
    )
    orcl_10y_sp = (
        bond_data["bonds_10y"]["ORCL"]["latest"]["g_spread_bp"]
        if (bond_data and bond_data.get("bonds_10y", {}).get("ORCL", {}).get("latest"))
        else None
    )
    orcl_5s10s = (orcl_10y_sp - orcl_5y_sp) if (orcl_10y_sp is not None and orcl_5y_sp is not None) else None

    regime, regime_note = classify_regime(
        o_bp,
        c_bp,
        orcl_1w=o_peer.get("chg_1w"),
        crwv_1w=c_peer.get("chg_1w"),
        hyp_5y_bp=hyp5_bp,
        orcl_5s10s=orcl_5s10s,
    )

    o_pd = f"{implied_5y_default_prob(o_bp):.1f}%" if o_bp is not None else "—"
    c_pd = f"{implied_5y_default_prob(c_bp):.1f}%" if c_bp is not None else "—"
    c_pd_20 = f"{implied_5y_default_prob(c_bp, recovery=0.20):.1f}%" if c_bp is not None else "—"
    f_pd = f"{implied_5y_default_prob(f_bp):.1f}%" if f_bp is not None else "—"

    excess_orcl_ford = (o_bp - f_bp) if (o_bp is not None and f_bp is not None) else None
    excess_note = (
        f" **Idiosyncratic AI Premium:** `ORCL` trades **{fmt_chg(excess_orcl_ford)}** vs. non-AI BBB-/BB+ benchmark `Ford` ({fmt_bp(f_bp)})."
        if excess_orcl_ford is not None
        else ""
    )

    lines: List[str] = [
        f"## AI Credit Stress Daily Monitor — {now_hkt.strftime('%Y-%m-%d')} (06:30 HKT)",
        "",
        f"> **Stress Regime: `{regime}`** — {regime_note}{excess_note}",
        "",
        "### Core AI Credit Barometers (5-Year CDS)",
        "",
        "| Issuer | Latest 5Y CDS | 1D Change | 1W Change | 1M Change | Implied 5Y Default* | Latest Print & Liquidity |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | :--- |",
        f"| **Oracle (`ORCL`)** | **{fmt_bp(o_bp)}** | {fmt_chg(o_latest.get('change_bp'))} | **{fmt_chg(o_peer.get('chg_1w'))}** | {fmt_chg(o_peer.get('chg_1m'))} | **{o_pd}** | {_print_cell(o_latest.get('date', '—'), o_lat_trd, o_5d_trd)} |",
        f"| **CoreWeave (`CRWV`)** | **{fmt_bp(c_bp)}** | {fmt_chg(c_latest.get('change_bp'))} | **{fmt_chg(c_peer.get('chg_1w'))}** | {fmt_chg(c_peer.get('chg_1m'))} | **{c_pd}** (20% rec: {c_pd_20}) | {_print_cell(c_latest.get('date', '—'), c_lat_trd, c_5d_trd)} |",
    ]
    if f_bp is not None:
        lines.append(
            f"| **Ford (`F` — Non-AI BBB-/BB+)** | **{fmt_bp(f_bp)}** | {fmt_chg(f_latest.get('change_bp'))} | **{fmt_chg(f_peer.get('chg_1w'))}** | {fmt_chg(f_peer.get('chg_1m'))} | {f_pd} | {_print_cell(f_latest.get('date', '—'), f_lat_trd, f_5d_trd)} |"
        )
    lines += [
        "",
        "_*Implied 5Y default assumes 40% recovery (IG convention); `CRWV` HoldCo 144A notes are structurally subordinated behind GPU-SPV project debt, so 20% recovery is also shown. `Mark (N trd 5D)` flags 0 DTCC/SDR trades on the latest session (dealer mark rather than traded print)._",
        "",
    ]

    # Cash Corporate Bond Spreads table (FINRA TRACE vs. U.S. Treasury)
    lines += ["### Cash Corporate Bond Spreads & Credit Curve (FINRA TRACE vs. U.S. Treasury)", ""]
    if bond_data and bond_data.get("bonds_5y"):
        bonds_5y = bond_data["bonds_5y"]
        bonds_10y = bond_data.get("bonds_10y", {})
        bonds_front = bond_data.get("bonds_front", {})
        bonds_convert = bond_data.get("bonds_convert", {})
        bond_print_date = bond_data.get("latest_date") or "—"
        ust_date = bond_data.get("ust_latest_date") or "—"

        hyp5 = bond_data.get("hyp_5y_latest")
        hyp10 = bond_data.get("hyp_10y_latest")
        hyp_cds_avg: Optional[float] = None
        hyp_basis: Optional[float] = None
        if hyp5:
            hyp_dt = hyp5["date"]
            hyp_cds_vals = [
                v
                for t in HYPERSCALER_TICKERS
                if (v := _lookup_cds_for_date(series_map, t, hyp_dt)) is not None
            ]
            hyp_cds_avg = sum(hyp_cds_vals) / len(hyp_cds_vals) if hyp_cds_vals else None
            hyp_basis = (hyp_cds_avg - hyp5["g_spread_bp"]) if hyp_cds_avg is not None else None

        lines += [
            "| Issuer | Rating | ~5Y Benchmark | Price | YTM | 5Y G-Spread (3D Med) | 1W Chg | Excess Basis* | 10Y G-Spread | 5s10s Slope |",
            "| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for tkr in ("CRWV", "ORCL", "META", "AMZN", "GOOG", "MSFT"):
            b5 = bonds_5y.get(tkr)
            if not b5 or not b5.get("latest"):
                continue
            lat5 = b5["latest"]
            b5_dt = lat5["date"]
            b5_sp = lat5["g_spread_bp"]
            cds_val = _lookup_cds_for_date(series_map, tkr, b5_dt)
            raw_basis = (cds_val - b5_sp) if cds_val is not None else None
            excess_basis = (raw_basis - hyp_basis) if (raw_basis is not None and hyp_basis is not None) else raw_basis
            b10 = bonds_10y.get(tkr)
            b10_sp = b10["latest"]["g_spread_bp"] if b10 and b10.get("latest") else None
            slope_5s10s = (b10_sp - b5_sp) if b10_sp is not None else None
            bench_lbl = f"{b5['label']}" + (f" ({b5['note']})" if b5.get("note") else "")
            med_s = f" ({b5['med_3d_bp']:,.0f})" if b5.get("med_3d_bp") is not None else ""
            noise_tag = " ⚠️" if b5.get("odd_lot_flag") else ""
            lines.append(
                f"| **{b5['name']}** (`{tkr}`) | {b5['rating']} | {bench_lbl} | {fmt_px(lat5.get('price'))} | {fmt_pct(lat5.get('ytm_pct'))} | **{fmt_bp(b5_sp)}**{med_s}{noise_tag} | {fmt_chg(b5.get('chg_1w'))} | {fmt_chg(excess_basis)} | {fmt_bp(b10_sp)} | {fmt_chg(slope_5s10s)} |"
            )

        if hyp5:
            hyp_slope = (hyp10["g_spread_bp"] - hyp5["g_spread_bp"]) if hyp10 else None
            lines.append(
                f"| **Hyperscaler Avg (4)** | Aa/AA | META/AMZN/GOOG/MSFT | — | {fmt_pct(hyp5.get('ytm_pct'))} | **{fmt_bp(hyp5['g_spread_bp'])}** | {fmt_chg(bond_data.get('hyp_5y_chg_1w'))} | 0.0 bp (raw {fmt_chg(hyp_basis)}) | {fmt_bp(hyp10['g_spread_bp'] if hyp10 else None)} | {fmt_chg(hyp_slope)} |"
            )

        # Front-End Maturity Wall & CoreWeave Convertible Watch
        front_lines: List[str] = []
        for tkr in ("ORCL", "CRWV"):
            bf = bonds_front.get(tkr)
            b5 = bonds_5y.get(tkr)
            if bf and bf.get("latest") and b5 and b5.get("latest"):
                fl = bf["latest"]
                f_sp = fl["g_spread_bp"]
                b5_sp = b5["latest"]["g_spread_bp"]
                front_slope = b5_sp - f_sp
                shape = "Steep / No near-term wall" if front_slope >= 40 else ("Flat / Watch" if front_slope >= 0 else "**INVERTED / Refi stress**")
                front_lines.append(
                    f"| **`{tkr}` Front-End** | {bf['label']} ({bf['note']}) | **{fmt_px(fl.get('price'))}** | {fmt_pct(fl.get('ytm_pct'))} | **{fmt_bp(f_sp)}** | {fmt_chg(front_slope)} to 5Y ({shape}) |"
                )
        cv = bonds_convert.get("CRWV_CV")
        if cv and cv.get("latest"):
            cl = cv["latest"]
            cv_px = cl.get("price")
            cv_read = "Busted / credit-sensitive convert (<85)" if (cv_px is not None and cv_px < 85.0) else "Balanced / equity-linked convert"
            front_lines.append(
                f"| **`CRWV` Convertible** | {cv['label']} | **{fmt_px(cv_px)}** | {fmt_pct(cl.get('ytm_pct'))} | {fmt_bp(cl.get('g_spread_bp'))} | {cv_read} |"
            )

        if front_lines:
            lines += [
                "",
                "**Front-End Maturity Wall (`2Y–3.5Y`) & CoreWeave Convertible Check:**",
                "| Instrument | Issue | Price | YTM | G-Spread | Curve / Distress Read |",
                "| :--- | :--- | ---: | ---: | ---: | :--- |",
                *front_lines,
            ]

        ten_yr_desc = ", ".join(
            f"`{t}` {BENCHMARK_BONDS_10Y[t]['label']}" for t in ("ORCL", "META", "AMZN", "GOOG", "MSFT")
        )
        lines += [
            "",
            f"_TRACE EOD print: **{bond_print_date}** (UST curve: {ust_date}). *Excess Basis = issuer `(5Y CDS − 5Y G-Spread)` minus Hyperscaler Avg raw basis ({fmt_chg(hyp_basis)}), stripping out the ~25–30 bp UST–SOFR swap-spread offset. `⚠️` flags single-day TRACE odd-lot spikes (`>20 bp` IG / `>75 bp` HY); check `(3D Med)` when flagged. 10Y benchmarks: {ten_yr_desc}._",
            "",
        ]
    else:
        lines += ["_Cash corporate bond spread feed temporarily unavailable._", ""]

    if chart_url:
        lines += [
            "### Credit Spread Trends — 5Y CDS & 5Y Cash Bond G-Spreads",
            "",
            f"![AI Credit Stress CDS & Bond Spread Trend]({chart_url})",
            "",
        ]

    # Credit-vs-Equity Divergence & Private-Credit / DC-REIT Funding Panel
    if market_proxies:
        lines += [
            "### Credit-vs-Equity Divergence & Private-Credit / DC-REIT Funding Tape",
            "",
            "| Ticker | Role / Funding Channel | Price | 1W Equity | 1M Equity | YTD | vs 200-DMA | Credit / Funding Read |",
            "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :--- |",
        ]
        crwv_px = (
            bond_data["bonds_5y"]["CRWV"]["latest"].get("price")
            if (bond_data and bond_data.get("bonds_5y", {}).get("CRWV", {}).get("latest"))
            else None
        )
        for tk, name, role in CREDIT_EQUITY_STOCKS:
            m = market_proxies.get(tk)
            if not m:
                continue
            eq_1m = parse_float(m.get("perf4w"))
            if tk == "CRWV":
                read = evaluate_credit_equity_divergence("CRWV", eq_1m, c_bp, crwv_px, c_peer.get("chg_1w"))
            elif tk == "ORCL":
                read = evaluate_credit_equity_divergence("ORCL", eq_1m, o_bp, None, o_peer.get("chg_1w"))
            elif tk == "OWL":
                ytd_v = parse_float(m.get("perfYtd"))
                read = "**Private-credit AI SPV stress** (major YTD drawdown)" if (ytd_v is not None and ytd_v <= -20.0) else "Private credit SPV funding gauge"
            else:
                read = role
            lines.append(
                f"| **`{tk}`** | {name} ({role.split(' (')[0]}) | ${m.get('price', '—')} | {m.get('perf1w', '—')} | **{m.get('perf4w', '—')}** | {m.get('perfYtd', '—')} | {m.get('sma200', '—')} | {read} |"
            )
        for tk, name, role in CREDIT_MARKET_ETFS:
            m = market_proxies.get(tk)
            if not m:
                continue
            sma200 = parse_float(m.get("sma200"))
            read = (
                f"{role} — **Below 200D ({sma200:+.1f}%)**"
                if (sma200 is not None and sma200 <= -3.0)
                else f"{role} — Stable"
            )
            lines.append(
                f"| **`{tk}`** | {name} | ${m.get('price', '—')} | {m.get('perf1w', '—')} | {m.get('perf4w', '—')} | {m.get('perfYtd', '—')} | {m.get('sma200', '—')} | {read} |"
            )
        lines.append("")

    # Peer comparison table
    if peers:
        lines += [
            "### AI & Tech Credit Peer Comparison (5Y CDS)",
            "",
            "| Issuer | Sector | 5Y CDS | 1W Change | 1M Change | Implied 5Y Default |",
            "| :--- | :--- | ---: | ---: | ---: | ---: |",
        ]
        peer_list = list(peers)
        if f_bp is not None and "F" not in peer_by_tkr:
            peer_list.append(
                {
                    "ticker": "F",
                    "name": "Ford (Non-AI BBB-/BB+)",
                    "sector": "Non-AI Benchmark",
                    "spread_bp": f_bp,
                    "chg_1w": f_peer.get("chg_1w"),
                    "chg_1m": f_peer.get("chg_1m"),
                }
            )
            peer_list.sort(key=lambda x: x["spread_bp"] or 0.0, reverse=True)
        for p in peer_list:
            pd_str = f"{implied_5y_default_prob(p['spread_bp']):.1f}%" if p["spread_bp"] is not None else "—"
            lines.append(
                f"| **{p['name']}** (`{p['ticker']}`) | {p['sector']} | **{fmt_bp(p['spread_bp'])}** | {fmt_chg(p['chg_1w'])} | {fmt_chg(p['chg_1m'])} | {pd_str} |"
            )
        lines.append("")

    # Last 7 trading sessions — Cash Bond 5Y G-Spread tape
    if bond_data and bond_data.get("all_dates"):
        b_dates = sorted(bond_data["all_dates"], reverse=True)[:7]
        b5_map = bond_data["bonds_5y"]
        hyp_map = bond_data.get("hyp_5y_daily", {})
        lines += [
            "### Recent 7-Session Cash Bond Spread Tape (5Y G-Spread, bp)",
            "",
            "| Date | CRWV | ORCL | META | AMZN | GOOG | MSFT | Hyperscaler Avg |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for d in b_dates:
            vals = []
            for t in ("CRWV", "ORCL", "META", "AMZN", "GOOG", "MSFT"):
                row = b5_map[t]["daily"].get(d) if t in b5_map else None
                vals.append(fmt_bp(row["g_spread_bp"]) if row else "—")
            h_row = hyp_map.get(d)
            vals.append(fmt_bp(h_row["g_spread_bp"]) if h_row else "—")
            lines.append(
                f"| {d} | {vals[0]} | {vals[1]} | {vals[2]} | {vals[3]} | {vals[4]} | {vals[5]} | {vals[6]} |"
            )
        lines.append("")

    # Last 7 trading sessions — 5Y CDS tape across tracked issuers
    all_dates = sorted(
        set().union(*(ds["sorted_dates"] for ds in series_map.values())),
        reverse=True,
    )[:7]
    if all_dates:
        lines += [
            "### Recent 7-Session 5Y CDS Tape (bp)",
            "",
            "| Date | CRWV | ORCL | Ford (Non-AI) | META | GOOG | AMZN | MSFT |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for d in all_dates:
            vals = []
            for ds in (crwv_data, orcl_data, ford_data, meta_data, goog_data, amzn_data, msft_data):
                row = ds["daily"].get(d)
                vals.append(fmt_bp(row["spread_bp"]) if row else "—")
            lines.append(f"| {d} | {vals[0]} | {vals[1]} | {vals[2]} | {vals[3]} | {vals[4]} | {vals[5]} | {vals[6]} |")
        lines.append("")

    # Dynamic portfolio read-across
    crwv_b5_str = fmt_bp(bond_data["bonds_5y"]["CRWV"]["latest"]["g_spread_bp"]) if bond_data and bond_data["bonds_5y"]["CRWV"].get("latest") else "—"
    orcl_b5_str = fmt_bp(bond_data["bonds_5y"]["ORCL"]["latest"]["g_spread_bp"]) if bond_data and bond_data["bonds_5y"]["ORCL"].get("latest") else "—"
    orcl_b10_str = fmt_bp(bond_data["bonds_10y"]["ORCL"]["latest"]["g_spread_bp"]) if bond_data and bond_data["bonds_10y"]["ORCL"].get("latest") else "—"
    hyp_b5_str = fmt_bp(bond_data["hyp_5y_latest"]["g_spread_bp"]) if bond_data and bond_data.get("hyp_5y_latest") else "—"
    hyp_b10_str = fmt_bp(bond_data["hyp_10y_latest"]["g_spread_bp"]) if bond_data and bond_data.get("hyp_10y_latest") else "—"

    hyp_cds_latest_vals = [
        ds["latest"]["spread_bp"]
        for ds in (meta_data, goog_data, amzn_data, msft_data)
        if ds.get("latest") and ds["latest"].get("spread_bp") is not None
    ]
    hyp_cds_range = (
        f"{min(hyp_cds_latest_vals):.0f}–{max(hyp_cds_latest_vals):.0f} bp"
        if hyp_cds_latest_vals
        else "43–106 bp"
    )
    slope_note = (
        f" (`5s10s` slope **{fmt_chg(orcl_5s10s)}** — {'positively sloped, multi-year CapEx overhang rather than immediate refi crisis' if orcl_5s10s > 0 else '**inverted — acute near-term refi stress**'})"
        if orcl_5s10s is not None
        else ""
    )
    ford_comp = f" (and **{fmt_chg(excess_orcl_ford)}** wider than non-AI BBB-/BB+ benchmark `Ford`)" if excess_orcl_ford is not None else ""

    lines += [
        "### Portfolio Read-Across (`NBIS`, `EROC`, `BE`)",
        "",
        f"- **Neocloud vs. Hyperscaler Spread (`NBIS`):** `CRWV` trades at **{fmt_bp(c_bp)}** in 5Y CDS and **{crwv_b5_str}** in 5Y HoldCo cash bonds vs. hyperscalers at **{hyp_cds_range}** CDS (**{hyp_b5_str}** 5Y / **{hyp_b10_str}** 10Y bond avg). Stress remains concentrated in leveraged neocloud/private-credit balance sheets rather than core hyperscaler demand. Tightening in `CRWV` below **1,000 bp** and bond price > **88–90** removes neocloud multiple overhang.",
        f"- **AI Data Center & Power Offtakers (`BE`, `EROC`):** `ORCL` trades at **{fmt_bp(o_bp)}** in 5Y CDS{ford_comp} and **{orcl_b5_str}** 5Y / **{orcl_b10_str}** 10Y in cash bonds{slope_note}. Watch **300 bp** (normalization) vs. **400 bp** (acute fallen-angel stress) and track `OWL`/`BIZD` for private-credit SPV funding capacity.",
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
        f"_Generated at {now_utc.strftime('%Y-%m-%d %H:%M UTC')} · Sources: [Gloom Data]({GLOOM_URLS['ORCL']}) (5Y CDS: ORCL, CRWV, F, META, GOOG, AMZN, MSFT), [FINRA TRACE](https://www.finra.org/finra-data/fixed-income/corp-and-agency) (2Y/3.5Y/5Y/10Y & Conv cash bonds), [U.S. Treasury](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_yield_curve) (par yield curve), Finviz (Credit-Equity & Private Credit tape), Google News RSS._",
    ]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description="Daily AI Credit Stress Monitor")
    ap.add_argument("--output", default="ai-credit-digest.md", help="Output markdown path")
    ap.add_argument("--history", default="data/ai-credit-history.csv", help="History CSV path")
    ap.add_argument("--chart", default="data/ai-credit-trend.svg", help="Output SVG chart path")
    ap.add_argument("--chart-url", default="", help="Public URL to embed SVG chart in markdown")
    args = ap.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    series_map = {tkr: fetch_gloom_cds(tkr) for tkr in CDS_ISSUERS}

    peers = series_map["CRWV"]["peers"] or series_map["ORCL"]["peers"]
    peer_by_tkr = {p["ticker"]: p for p in peers}

    bond_data: Optional[Dict] = None
    try:
        bond_data = fetch_finra_bond_spreads(now_utc)
    except Exception as exc:
        print(f"[warn] FINRA TRACE / Treasury bond spread fetch failed: {exc}", file=sys.stderr)

    market_proxies = fetch_credit_equity_proxies()

    # Merge daily CDS histories + cash bond G-spreads into CSV
    history_path = Path(args.history)
    rows = load_history(history_path)

    cds_dates = set().union(*(ds["sorted_dates"] for ds in series_map.values()))
    cds_field_map = {
        "ORCL": "orcl_5y_bp",
        "CRWV": "crwv_5y_bp",
        "META": "meta_5y_bp",
        "GOOG": "goog_5y_bp",
        "AMZN": "amzn_5y_bp",
        "MSFT": "msft_5y_bp",
        "F": "ford_5y_bp",
    }
    for d in sorted(cds_dates):
        rec = rows.get(d, {k: "" for k in HISTORY_FIELDS})
        rec["date"] = d
        for tkr, col in cds_field_map.items():
            if d in series_map[tkr]["daily"]:
                rec[col] = f"{series_map[tkr]['daily'][d]['spread_bp']:.1f}"
        rows[d] = rec

    # Attach latest peer snapshot for remaining non-charted CDS peers onto the most recent CDS date
    if cds_dates:
        latest_cds_d = max(cds_dates)
        rec = rows[latest_cds_d]
        for tkr, field in [
            ("SFTBY", "sftby_5y_bp"),
            ("NVDA", "nvda_5y_bp"),
            ("AVGO", "avgo_5y_bp"),
        ]:
            if tkr in peer_by_tkr and peer_by_tkr[tkr]["spread_bp"] is not None:
                rec[field] = f"{peer_by_tkr[tkr]['spread_bp']:.1f}"
        rows[latest_cds_d] = rec

    if bond_data:
        bond_5y_col = {
            "CRWV": "crwv_bond_5y_bp",
            "ORCL": "orcl_bond_5y_bp",
            "META": "meta_bond_5y_bp",
            "AMZN": "amzn_bond_5y_bp",
            "GOOG": "goog_bond_5y_bp",
            "MSFT": "msft_bond_5y_bp",
        }
        bond_10y_col = {
            "ORCL": "orcl_bond_10y_bp",
            "META": "meta_bond_10y_bp",
            "AMZN": "amzn_bond_10y_bp",
            "GOOG": "goog_bond_10y_bp",
            "MSFT": "msft_bond_10y_bp",
        }
        for d in bond_data.get("all_dates", []):
            rec = rows.get(d, {k: "" for k in HISTORY_FIELDS})
            rec["date"] = d
            for tkr, col in bond_5y_col.items():
                if d in bond_data["bonds_5y"][tkr]["daily"]:
                    rec[col] = f"{bond_data['bonds_5y'][tkr]['daily'][d]['g_spread_bp']:.1f}"
            if d in bond_data["hyp_5y_daily"]:
                rec["hyperscaler_bond_5y_bp"] = f"{bond_data['hyp_5y_daily'][d]['g_spread_bp']:.1f}"
            for tkr, col in bond_10y_col.items():
                if d in bond_data["bonds_10y"][tkr]["daily"]:
                    rec[col] = f"{bond_data['bonds_10y'][tkr]['daily'][d]['g_spread_bp']:.1f}"
            if d in bond_data["hyp_10y_daily"]:
                rec["hyperscaler_bond_10y_bp"] = f"{bond_data['hyp_10y_daily'][d]['g_spread_bp']:.1f}"
            for tkr, col in (("ORCL", "orcl_bond_2y_bp"), ("CRWV", "crwv_bond_3y_bp")):
                if d in bond_data.get("bonds_front", {}).get(tkr, {}).get("daily", {}):
                    rec[col] = f"{bond_data['bonds_front'][tkr]['daily'][d]['g_spread_bp']:.1f}"
            rows[d] = rec

    ordered_history = save_history(history_path, rows)
    generate_svg_chart(ordered_history, Path(args.chart))

    news = fetch_credit_news(limit=6)
    md = build_markdown(series_map, peers, bond_data, news, args.chart_url, market_proxies=market_proxies)
    Path(args.output).write_text(md, encoding="utf-8")

    cds_summary = " | ".join(
        f"{t}={fmt_bp(series_map[t]['latest']['spread_bp'] if series_map[t]['latest'] else None)}"
        for t in ("CRWV", "ORCL", "F", "META", "GOOG", "AMZN", "MSFT")
    )
    if bond_data:
        b5_summary = " | ".join(
            f"{t}={fmt_bp(bond_data['bonds_5y'][t]['latest']['g_spread_bp'] if bond_data['bonds_5y'][t].get('latest') else None)}"
            for t in ("CRWV", "ORCL", "META", "AMZN", "GOOG", "MSFT")
        )
        hyp_s = fmt_bp(bond_data["hyp_5y_latest"]["g_spread_bp"] if bond_data.get("hyp_5y_latest") else None)
        print(f"OK: CDS[{cds_summary}] | BOND_5Y[{b5_summary} | HYP={hyp_s}] | proxies={len(market_proxies)} | history_rows={len(ordered_history)} | news={len(news)}")
    else:
        print(f"OK: CDS[{cds_summary}] | BOND_5Y[UNAVAILABLE] | proxies={len(market_proxies)} | history_rows={len(ordered_history)} | news={len(news)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
