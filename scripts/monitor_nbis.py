#!/usr/bin/env python3
"""Daily Nebius Group (NBIS) price, LEAPS milestone, SEC EDGAR, and news catalyst monitor.

Uses Python standard library only (no external pip dependencies required).
Optional env vars:
  FINNHUB_API_KEY   - Free Finnhub API key for reliable quotes + structured company news
  ALERT_WEBHOOK_URL - Optional Discord/Slack webhook URL for push alerts
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import json
import math
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
SEC_USER_AGENT = os.getenv(
    "SEC_USER_AGENT",
    "IbkrPortfolioAnalyzer nelp00@users.noreply.github.com",
)

TICKER = os.getenv("MONITOR_TICKER", "NBIS")
SEC_CIK = os.getenv("SEC_CIK", "0001513845").zfill(10)
LEAPS_STRIKE = float(os.getenv("LEAPS_STRIKE", "125.0"))
LEAPS_EXPIRY = os.getenv("LEAPS_EXPIRY", "2027-12-17")
TARGET_PRICE = float(os.getenv("TARGET_PRICE", "220.0"))
LOOKBACK_HOURS = int(os.getenv("NEWS_LOOKBACK_HOURS", "36"))
FINNHUB_API_KEY = os.getenv("FINNHUB_API_KEY", "").strip()

CATALYST_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "EARNINGS",
        re.compile(
            r"\b(earnings|eps|revenue|guidance|quarter|q[1-4]|fy\d{2,4}|results|beat|miss)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "CAPACITY / DC",
        re.compile(
            r"\b(data\s*center|capacity|megawatt|gigawatt|\bmw\b|\bgw\b|vineland|missouri|alabama|finland|pennsylvania|delay|buildout|capex|cluster|gpu|blackwell|rubin)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "CONTRACTS",
        re.compile(
            r"\b(microsoft|meta|nvidia|cloudflare|contract|agreement|deal|partnership|backlog|rpo|sovereign|customer)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ANALYST",
        re.compile(
            r"\b(upgrade|downgrade|price\s*target|rating|analyst|cantor|goldman|morgan|jpmorgan|outperform|overweight|underweight|neutral|buy\s*rating|sell\s*rating)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "FINANCING",
        re.compile(
            r"\b(financing|debt|bond|convertible|prepayment|offering|dilution|credit\s*facility|asset-backed|loan|capital\s*raise)\b",
            re.IGNORECASE,
        ),
    ),
]

NOISE_PATTERN = re.compile(
    r"([A-Z]{2,5}\d{6}[CP]\d{8}|interactive\s+stock\s+chart|stock\s+price,\s*news,\s*quote\s*&\s*history|2x\s+(long|short)\s+nbis\s+daily\s+etf|options\s+chain)",
    re.IGNORECASE,
)


def http_get(url: str, timeout: int = 12, user_agent: str = USER_AGENT) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "application/json, application/xml, text/xml, text/csv, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_quote_finnhub(ticker: str, api_key: str) -> dict[str, Any] | None:
    """Fetch reliable quote from Finnhub free API."""
    if not api_key:
        return None
    url = (
        f"https://finnhub.io/api/v1/quote?symbol={urllib.parse.quote(ticker)}"
        f"&token={urllib.parse.quote(api_key)}"
    )
    try:
        data = json.loads(http_get(url).decode("utf-8"))
        price = data.get("c")
        if not price or float(price) <= 0:
            return None
        return {
            "price": float(price),
            "prev_close": float(data["pc"]) if data.get("pc") else None,
            "change": float(data["d"]) if data.get("d") is not None else None,
            "change_pct": float(data["dp"]) if data.get("dp") is not None else None,
            "day_high": float(data["h"]) if data.get("h") else None,
            "day_low": float(data["l"]) if data.get("l") else None,
            "high_52w": None,
            "low_52w": None,
            "currency": "USD",
            "source": "Finnhub",
        }
    except Exception as exc:
        print(f"[warn] Finnhub quote unavailable: {exc}", file=sys.stderr)
        return None


def fetch_quote_yahoo(ticker: str) -> dict[str, Any] | None:
    """Fallback quote from Yahoo Finance chart API."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(ticker)}?range=5d&interval=1d"
    try:
        raw = http_get(url)
        data = json.loads(raw.decode("utf-8"))
        result = data["chart"]["result"][0]
        meta = result["meta"]
        price = meta.get("regularMarketPrice")
        prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")
        closes = [c for c in result.get("indicators", {}).get("quote", [{}])[0].get("close", []) if c is not None]
        if len(closes) >= 2:
            prev_close = closes[-2]
            if price is None:
                price = closes[-1]
        if price is None:
            return None
        change = price - prev_close if prev_close else None
        change_pct = (change / prev_close * 100.0) if (change is not None and prev_close) else None
        return {
            "price": float(price),
            "prev_close": float(prev_close) if prev_close else None,
            "change": float(change) if change is not None else None,
            "change_pct": float(change_pct) if change_pct is not None else None,
            "high_52w": meta.get("fiftyTwoWeekHigh"),
            "low_52w": meta.get("fiftyTwoWeekLow"),
            "currency": meta.get("currency", "USD"),
            "source": "Yahoo Finance",
        }
    except Exception as exc:
        print(f"[warn] Yahoo Finance quote unavailable: {exc}", file=sys.stderr)
        return None


def fetch_quote_stooq(ticker: str) -> dict[str, Any] | None:
    """Fallback daily quote from Stooq CSV endpoint."""
    url = f"https://stooq.com/q/d/l/?s={urllib.parse.quote(ticker.lower())}.us&i=d"
    try:
        raw = http_get(url).decode("utf-8", errors="replace").strip().splitlines()
        if len(raw) < 2 or not raw[0].lower().startswith("date,"):
            return None
        rows = [line.split(",") for line in raw[1:] if len(line.split(",")) >= 5]
        if not rows:
            return None
        last_close = float(rows[-1][4])
        prev_close = float(rows[-2][4]) if len(rows) >= 2 else None
        recent_252 = rows[-252:]
        high_52w = max(float(r[2]) for r in recent_252)
        low_52w = min(float(r[3]) for r in recent_252)
        change = last_close - prev_close if prev_close else None
        change_pct = (change / prev_close * 100.0) if (change is not None and prev_close) else None
        return {
            "price": last_close,
            "prev_close": prev_close,
            "change": change,
            "change_pct": change_pct,
            "high_52w": high_52w,
            "low_52w": low_52w,
            "currency": "USD",
            "source": "Stooq",
        }
    except Exception as exc:
        print(f"[warn] Stooq quote unavailable: {exc}", file=sys.stderr)
        return None


def fetch_quote(ticker: str) -> dict[str, Any] | None:
    return (
        fetch_quote_finnhub(ticker, FINNHUB_API_KEY)
        or fetch_quote_yahoo(ticker)
        or fetch_quote_stooq(ticker)
    )


def fetch_sec_filings_finnhub(ticker: str, api_key: str, limit: int = 5) -> list[dict[str, Any]]:
    """Fetch official SEC filings via Finnhub free API (avoids SEC cloud-IP 403 blocks)."""
    if not api_key:
        return []
    url = (
        f"https://finnhub.io/api/v1/stock/filings?symbol={urllib.parse.quote(ticker)}"
        f"&token={urllib.parse.quote(api_key)}"
    )
    try:
        data = json.loads(http_get(url, timeout=15).decode("utf-8"))
        if not isinstance(data, list):
            return []
        filings: list[dict[str, Any]] = []
        for entry in data[:limit]:
            form = (entry.get("form") or "").strip()
            filed = (entry.get("filedDate") or "").strip()[:10]
            filing_url = (entry.get("reportUrl") or entry.get("filingUrl") or "").strip()
            if form and filing_url:
                filings.append(
                    {
                        "form": form,
                        "date": filed,
                        "description": form,
                        "url": filing_url,
                    }
                )
        return filings
    except Exception as exc:
        print(f"[warn] Finnhub SEC filings unavailable: {exc}", file=sys.stderr)
        return []


def fetch_sec_filings_edgar(cik: str, limit: int = 5) -> list[dict[str, Any]]:
    """Fallback: fetch recent SEC EDGAR filings directly from data.sec.gov."""
    url = f"https://data.sec.gov/submissions/CIK{cik}.json"
    try:
        data = json.loads(http_get(url, timeout=15, user_agent=SEC_USER_AGENT).decode("utf-8"))
        recent = data.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        filing_dates = recent.get("filingDate", [])
        accessions = recent.get("accessionNumber", [])
        primary_docs = recent.get("primaryDocument", [])
        descriptions = recent.get("primaryDocDescription", [])

        cik_int = str(int(cik))
        filings: list[dict[str, Any]] = []
        for idx in range(min(len(forms), limit)):
            acc = accessions[idx]
            acc_nodash = acc.replace("-", "")
            doc = primary_docs[idx] if idx < len(primary_docs) else ""
            filing_url = (
                f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{doc}"
                if doc
                else f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{acc}-index.htm"
            )
            desc = (descriptions[idx] if idx < len(descriptions) else "").strip()
            filings.append(
                {
                    "form": forms[idx],
                    "date": filing_dates[idx],
                    "description": desc or forms[idx],
                    "url": filing_url,
                }
            )
        return filings
    except Exception as exc:
        print(f"[warn] SEC EDGAR filings unavailable: {exc}", file=sys.stderr)
        return []


def fetch_sec_filings(ticker: str, cik: str, limit: int = 5) -> list[dict[str, Any]]:
    return fetch_sec_filings_finnhub(ticker, FINNHUB_API_KEY, limit=limit) or fetch_sec_filings_edgar(cik, limit=limit)


def fetch_finnhub_news(ticker: str, api_key: str, now_utc: dt.datetime) -> list[dict[str, Any]]:
    """Fetch structured company news from Finnhub free API."""
    if not api_key:
        return []
    to_date = now_utc.date().isoformat()
    from_date = (now_utc.date() - dt.timedelta(days=3)).isoformat()
    url = (
        f"https://finnhub.io/api/v1/company-news?symbol={urllib.parse.quote(ticker)}"
        f"&from={from_date}&to={to_date}&token={urllib.parse.quote(api_key)}"
    )
    items: list[dict[str, Any]] = []
    try:
        data = json.loads(http_get(url).decode("utf-8"))
        if not isinstance(data, list):
            return []
        for entry in data:
            title = (entry.get("headline") or "").strip()
            link = (entry.get("url") or "").strip()
            source = (entry.get("source") or "Finnhub").strip()
            ts = entry.get("datetime")
            pub_dt = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc) if ts else None
            if title and link and not NOISE_PATTERN.search(title):
                items.append(
                    {
                        "title": title,
                        "link": link,
                        "source": source,
                        "published": pub_dt,
                    }
                )
    except Exception as exc:
        print(f"[warn] Finnhub company news unavailable: {exc}", file=sys.stderr)
    return items


def parse_rss_items(xml_bytes: bytes, source_fallback: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    root = ET.fromstring(xml_bytes)
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_raw = (item.findtext("pubDate") or "").strip()
        source_el = item.find("source")
        source = (source_el.text.strip() if source_el is not None and source_el.text else source_fallback)
        pub_dt: dt.datetime | None = None
        if pub_raw:
            try:
                parsed = email.utils.parsedate_to_datetime(pub_raw)
                pub_dt = parsed.astimezone(dt.timezone.utc) if parsed.tzinfo else parsed.replace(tzinfo=dt.timezone.utc)
            except Exception:
                pub_dt = None
        if title and link and not NOISE_PATTERN.search(title):
            items.append(
                {
                    "title": title,
                    "link": link,
                    "source": source,
                    "published": pub_dt,
                }
            )
    return items


def fetch_news(ticker: str, now_utc: dt.datetime) -> list[dict[str, Any]]:
    all_items: list[dict[str, Any]] = []
    # 1. Finnhub structured company news (when API key is configured)
    all_items.extend(fetch_finnhub_news(ticker, FINNHUB_API_KEY, now_utc))

    # 2. Free public RSS feeds
    feeds = [
        (
            f"https://news.google.com/rss/search?q={urllib.parse.quote(ticker + ' OR \"Nebius Group\" when:3d')}&hl=en-US&gl=US&ceid=US:en",
            "Google News",
        ),
        (
            f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={urllib.parse.quote(ticker)}&region=US&lang=en-US",
            "Yahoo Finance",
        ),
    ]
    for url, fallback in feeds:
        try:
            raw = http_get(url)
            all_items.extend(parse_rss_items(raw, fallback))
        except Exception as exc:
            print(f"[warn] Failed to fetch RSS ({fallback}): {exc}", file=sys.stderr)

    # Deduplicate by normalized title prefix
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for item in sorted(
        all_items,
        key=lambda x: x["published"] or dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc),
        reverse=True,
    ):
        norm = re.sub(r"[^a-z0-9]+", " ", item["title"].lower()).strip()
        norm_key = norm[:60]
        if norm_key in seen:
            continue
        seen.add(norm_key)
        tags = [label for label, pattern in CATALYST_RULES if pattern.search(item["title"])]
        item["tags"] = tags
        deduped.append(item)
    return deduped


def bs_call_price(spot: float, strike: float, t_years: float, rate: float, iv: float) -> float:
    if t_years <= 0:
        return max(0.0, spot - strike)
    d1 = (math.log(spot / strike) + (rate + 0.5 * iv * iv) * t_years) / (iv * math.sqrt(t_years))
    d2 = d1 - iv * math.sqrt(t_years)
    norm_cdf = lambda x: 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))
    return spot * norm_cdf(d1) - strike * math.exp(-rate * t_years) * norm_cdf(d2)


def build_markdown(
    quote: dict[str, Any] | None,
    filings: list[dict[str, Any]],
    news_items: list[dict[str, Any]],
    now_utc: dt.datetime,
) -> str:
    hkt = dt.timezone(dt.timedelta(hours=8))
    now_hkt = now_utc.astimezone(hkt)
    cutoff = now_utc - dt.timedelta(hours=LOOKBACK_HOURS)

    recent = [n for n in news_items if n["published"] and n["published"] >= cutoff]
    showing_fallback = False
    if not recent and news_items:
        recent = news_items[:6]
        showing_fallback = True

    lines: list[str] = [
        f"## {TICKER} Daily Briefing — {now_hkt.strftime('%Y-%m-%d %H:%M HKT')}",
        "",
    ]

    # 1. Price & LEAPS Milestone Snapshot
    lines.append("### Price & LEAPS Milestone Snapshot")
    if quote:
        px = quote["price"]
        chg_str = ""
        if quote["change"] is not None and quote["change_pct"] is not None:
            sign = "+" if quote["change"] >= 0 else ""
            chg_str = f" ({sign}${quote['change']:.2f} / {sign}{quote['change_pct']:.2f}%)"
        expiry_date = dt.date.fromisoformat(LEAPS_EXPIRY)
        dte = (expiry_date - now_utc.date()).days
        t_years = max(dte, 0) / 365.0
        to_strike = (LEAPS_STRIKE / px - 1.0) * 100.0
        to_target = (TARGET_PRICE / px - 1.0) * 100.0
        est_c_80 = bs_call_price(px, LEAPS_STRIKE, t_years, 0.04, 0.80)
        est_c_90 = bs_call_price(px, LEAPS_STRIKE, t_years, 0.04, 0.90)

        lines.extend(
            [
                "| Metric | Value |",
                "| :--- | :--- |",
                f"| **Last Price** _({quote.get('source', 'Market')})_ | **${px:.2f}**{chg_str} |",
                f"| **Distance to ${LEAPS_STRIKE:.0f} Strike** | {to_strike:+.1f}% |",
                f"| **Distance to ${TARGET_PRICE:.0f} Target** | {to_target:+.1f}% |",
                f"| **Days to Expiry ({LEAPS_EXPIRY})** | {dte} days |",
                f"| **Modeled ${LEAPS_STRIKE:.0f}C Est. (80%–90% IV)** | ${est_c_80:.2f} – ${est_c_90:.2f} |",
            ]
        )
        if quote.get("day_low") and quote.get("day_high"):
            lines.append(f"| **Day Range** | ${quote['day_low']:.2f} – ${quote['day_high']:.2f} |")
        if quote.get("low_52w") and quote.get("high_52w"):
            lines.append(f"| **52-Week Range** | ${quote['low_52w']:.2f} – ${quote['high_52w']:.2f} |")
    else:
        hint = "" if FINNHUB_API_KEY else " Add a free `FINNHUB_API_KEY` repo secret for guaranteed live quotes."
        lines.append(f"_Quote temporarily unavailable.{hint}_")

    lines.append("")

    # 2. SEC EDGAR Filings
    lines.append(f"### SEC EDGAR Filings (CIK {SEC_CIK})")
    if filings:
        week_ago = (now_utc.date() - dt.timedelta(days=7)).isoformat()
        for f in filings:
            badge = " 🆕" if f["date"] >= week_ago else ""
            lines.append(f"- **`{f['form']}`** ({f['date']}){badge} — [{f['description']}]({f['url']})")
    else:
        lines.append("_SEC EDGAR filings temporarily unavailable._")

    lines.append("")

    # 3. News & Catalysts
    if showing_fallback:
        lines.append(f"### Latest Headlines _(No new items in the last {LOOKBACK_HOURS}h — showing most recent)_")
    else:
        lines.append(f"### News & Catalysts (Last {LOOKBACK_HOURS}h — {len(recent)} items)")

    if not recent:
        lines.append(f"_No {TICKER} headlines found._")
    else:
        catalyst_hits = [n for n in recent if n["tags"]]
        if catalyst_hits:
            lines.append("")
            lines.append("**Flagged Catalyst Headlines:**")
            for item in catalyst_hits[:10]:
                tag_str = " ".join(f"`[{t}]`" for t in item["tags"])
                ts = item["published"].astimezone(hkt).strftime("%b %d %H:%M HKT") if item["published"] else ""
                lines.append(f"- {tag_str} [{item['title']}]({item['link']}) — _{item['source']}_ ({ts})")

        other_items = [n for n in recent if not n["tags"]]
        if other_items:
            lines.append("")
            lines.append("**Other Recent Headlines:**")
            for item in other_items[:8]:
                ts = item["published"].astimezone(hkt).strftime("%b %d %H:%M HKT") if item["published"] else ""
                lines.append(f"- [{item['title']}]({item['link']}) — _{item['source']}_ ({ts})")

    lines.append("")
    lines.append("---")
    lines.append("_Automated daily monitor via GitHub Actions (`scripts/monitor_nbis.py`)._")
    return "\n".join(lines) + "\n"


def send_webhook(webhook_url: str, markdown: str) -> None:
    """Optionally post a condensed message to a Discord or Slack webhook."""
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
    parser = argparse.ArgumentParser(description="Daily NBIS news, SEC EDGAR & catalyst monitor")
    parser.add_argument("--output", "-o", help="Write markdown report to file")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    quote = fetch_quote(TICKER)
    filings = fetch_sec_filings(TICKER, SEC_CIK, limit=5)
    news = fetch_news(TICKER, now_utc)
    md = build_markdown(quote, filings, news, now_utc)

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
