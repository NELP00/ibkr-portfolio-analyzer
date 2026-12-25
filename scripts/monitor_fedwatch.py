#!/usr/bin/env python3
"""Weekly FedWatch (FOMC rate probabilities) and US Treasury yield curve monitor.

Uses Python standard library only (no external pip dependencies required).
Data sources (free, no API key required):
  1. Kalshi CFTC-regulated FOMC markets (KXFEDDECISION) — meeting-by-meeting rate odds
  2. US Department of the Treasury daily yield curve CSV (home.treasury.gov)
  3. Google News RSS — top weekly Fed / FOMC / rates headlines
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import email.utils
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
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


def http_get(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, application/xml, text/xml, text/csv, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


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
    """Fetch upcoming FOMC meeting rate decision probabilities from Kalshi."""
    url = "https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=KXFEDDECISION&status=open&limit=200"
    meetings: list[dict[str, Any]] = []
    try:
        data = json.loads(http_get(url).decode("utf-8"))
        grouped: dict[str, dict[str, float]] = {}
        for m in data.get("markets", []):
            ev = (m.get("event_ticker") or "").strip()
            ticker = (m.get("ticker") or "").strip()
            if not ev or "-" not in ticker:
                continue
            code = ticker.rsplit("-", 1)[-1].upper()
            if code in OUTCOME_LABELS:
                grouped.setdefault(ev, {})[code] = _prob_pct(m)

        for ev, probs in grouped.items():
            year, month, label = _parse_event_sort_key(ev)
            # Normalize slightly if bid/ask midpoints sum to ~98-102%
            raw_sum = sum(probs.values())
            norm_probs = {
                k: (probs.get(k, 0.0) / raw_sum * 100.0 if raw_sum > 0 else 0.0)
                for k in OUTCOME_ORDER
            }
            top_code = max(OUTCOME_ORDER, key=lambda k: norm_probs[k])
            exp_bps = sum((norm_probs[k] / 100.0) * OUTCOME_BPS[k] for k in OUTCOME_ORDER)
            meetings.append(
                {
                    "sort_key": (year, month),
                    "label": label,
                    "event": ev,
                    "probs": norm_probs,
                    "base_case": f"{OUTCOME_LABELS[top_code]} ({norm_probs[top_code]:.0f}%)",
                    "expected_bps": exp_bps,
                }
            )
        meetings.sort(key=lambda x: x["sort_key"])
        return meetings[:max_meetings]
    except Exception as exc:
        print(f"[warn] Kalshi FOMC probabilities unavailable: {exc}", file=sys.stderr)
        return []


def fetch_treasury_yields(now_utc: dt.datetime) -> dict[str, Any] | None:
    """Fetch official US Treasury daily yield curve CSV and 1-week changes."""
    years_to_try = [now_utc.year, now_utc.year - 1]
    rows: list[dict[str, str]] = []
    for yr in years_to_try:
        url = (
            f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            f"daily-treasury-rates.csv/{yr}/all?type=daily_treasury_yield_curve"
            f"&field_tdr_date_value={yr}&page&_format=csv"
        )
        try:
            text = http_get(url).decode("utf-8", errors="replace").strip()
            parsed = list(csv.DictReader(io.StringIO(text)))
            if parsed:
                rows.extend(parsed)
                if len(rows) >= 6:
                    break
        except Exception as exc:
            print(f"[warn] US Treasury CSV ({yr}) unavailable: {exc}", file=sys.stderr)

    if not rows:
        return None

    # Treasury CSV is sorted newest-first
    latest = rows[0]
    prev_week = rows[5] if len(rows) > 5 else (rows[-1] if len(rows) > 1 else None)

    def _f(row: dict[str, str] | None, col: str) -> float | None:
        if not row or col not in row or not row[col]:
            return None
        try:
            return float(row[col].strip())
        except Exception:
            return None

    tenors = ["1 Mo", "3 Mo", "2 Yr", "5 Yr", "10 Yr", "30 Yr"]
    yields: dict[str, dict[str, float | None]] = {}
    for t in tenors:
        cur = _f(latest, t)
        prv = _f(prev_week, t)
        wow_bps = (cur - prv) * 100.0 if (cur is not None and prv is not None) else None
        yields[t] = {"cur": cur, "wow_bps": wow_bps}

    y2 = yields["2 Yr"]["cur"]
    y10 = yields["10 Yr"]["cur"]
    spread_2s10s = (y10 - y2) * 100.0 if (y2 is not None and y10 is not None) else None

    return {
        "date": latest.get("Date", ""),
        "prev_date": prev_week.get("Date", "") if prev_week else "",
        "yields": yields,
        "spread_2s10s": spread_2s10s,
    }


def fetch_fed_news(limit: int = 6) -> list[dict[str, Any]]:
    """Fetch top weekly Federal Reserve / FOMC / Treasury rates headlines."""
    query = '"Federal Reserve" OR "FOMC" OR "FedWatch" OR "Fed rate" when:7d'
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
        print(f"[warn] Fed news RSS unavailable: {exc}", file=sys.stderr)

    items.sort(key=lambda x: x["published"] or dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc), reverse=True)
    return items[:limit]


def build_markdown(
    meetings: list[dict[str, Any]],
    treasury: dict[str, Any] | None,
    news: list[dict[str, Any]],
    now_utc: dt.datetime,
) -> str:
    hkt = dt.timezone(dt.timedelta(hours=8))
    now_hkt = now_utc.astimezone(hkt)

    lines: list[str] = [
        f"## FedWatch & US Rates Weekly Briefing — {now_hkt.strftime('%Y-%m-%d %H:%M HKT')}",
        "",
    ]

    # 1. FOMC Rate Decision Probabilities
    lines.append("### FOMC Meeting Rate Probabilities _(Kalshi Regulated Exchange)_")
    if meetings:
        cum_bps = 0.0
        lines.append("| Meeting | Cut >25bp | Cut 25bp | Hold | Hike 25bp | Hike >25bp | Base Case | Cum. Implied Move |")
        lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | :--- | ---: |")
        for m in meetings:
            p = m["probs"]
            cum_bps += m["expected_bps"]
            lines.append(
                f"| **{m['label']}** | {p['C26']:.1f}% | {p['C25']:.1f}% | {p['H0']:.1f}% | "
                f"{p['H25']:.1f}% | {p['H26']:.1f}% | **{m['base_case']}** | {cum_bps:+.0f} bps |"
            )
    else:
        lines.append("_FOMC rate probabilities temporarily unavailable._")
    lines.append("")

    # 2. US Treasury Yield Curve
    if treasury:
        lines.append(f"### US Treasury Yield Curve _(as of {treasury['date']})_")
        lines.append("| Tenor | Yield | 1-Week Change |")
        lines.append("| :--- | ---: | ---: |")
        for tenor in ["1 Mo", "3 Mo", "2 Yr", "5 Yr", "10 Yr", "30 Yr"]:
            val = treasury["yields"].get(tenor, {})
            cur = val.get("cur")
            wow = val.get("wow_bps")
            if cur is not None:
                wow_str = f"{wow:+.0f} bps" if wow is not None else "—"
                lines.append(f"| **{tenor}** | **{cur:.2f}%** | {wow_str} |")
        if treasury.get("spread_2s10s") is not None:
            lines.append(f"| **2s10s Spread** | **{treasury['spread_2s10s']:+.0f} bps** | _(10Y − 2Y)_ |")
    else:
        lines.append("### US Treasury Yield Curve")
        lines.append("_US Treasury yields temporarily unavailable._")
    lines.append("")

    # 3. Top Weekly Fed & Rates Headlines
    lines.append("### Top Fed & Rates Headlines (Last 7 Days)")
    if news:
        for item in news:
            ts = item["published"].astimezone(hkt).strftime("%b %d %H:%M HKT") if item["published"] else ""
            lines.append(f"- [{item['title']}]({item['link']}) — _{item['source']}_ ({ts})")
    else:
        lines.append("_No recent headlines found._")

    lines.append("")
    lines.append("---")
    lines.append("_Automated weekly monitor via GitHub Actions (`scripts/monitor_fedwatch.py`)._")
    return "\n".join(lines) + "\n"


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
    parser = argparse.ArgumentParser(description="Weekly FedWatch FOMC probabilities & US Treasury yield monitor")
    parser.add_argument("--output", "-o", help="Write markdown report to file")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    meetings = fetch_fomc_probabilities(max_meetings=8)
    treasury = fetch_treasury_yields(now_utc)
    news = fetch_fed_news(limit=6)
    md = build_markdown(meetings, treasury, news, now_utc)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(md)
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
