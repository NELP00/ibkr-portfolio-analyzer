#!/usr/bin/env python3
"""Daily Nebius Group (NBIS) SEC EDGAR filings and news catalyst monitor.

Uses Python standard library only (no external pip dependencies required).
Optional env vars:
  FINNHUB_API_KEY   - Free Finnhub API key for reliable SEC filings + structured company news
  ALERT_WEBHOOK_URL - Optional Discord/Slack webhook URL for push alerts
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import json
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
    "IbkrPortfolioAnalyzer contact@ibkr-analyzer.local",
)

TICKER = os.getenv("MONITOR_TICKER", "NBIS")
SEC_CIK = os.getenv("SEC_CIK", "0001513845").zfill(10)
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
            "Accept": "application/json, application/xml, text/xml, text/html, text/csv, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


FORM_DESCRIPTIONS: dict[str, str] = {
    "6-K": "Current Report / Material Event (6-K)",
    "20-F": "Annual Report (20-F)",
    "20-F/A": "Annual Report Amendment (20-F/A)",
    "4": "Insider Transaction (Form 4)",
    "4/A": "Insider Transaction Amendment (Form 4/A)",
    "3": "Initial Insider Ownership (Form 3)",
    "144": "Notice of Proposed Insider Sale (Form 144)",
    "144/A": "Proposed Insider Sale Amendment (Form 144/A)",
    "SC 13G": "Passive >=5% Shareholder Filing (13G)",
    "SC 13G/A": "Passive >=5% Shareholder Update (13G/A)",
    "SCHEDULE 13G": "Passive >=5% Shareholder Filing (13G)",
    "SCHEDULE 13G/A": "Passive >=5% Shareholder Update (13G/A)",
    "SC 13D": "Activist >=5% Shareholder Filing (13D)",
    "SC 13D/A": "Activist >=5% Shareholder Update (13D/A)",
    "SCHEDULE 13D": "Activist >=5% Shareholder Filing (13D)",
    "SCHEDULE 13D/A": "Activist >=5% Shareholder Update (13D/A)",
    "F-3": "Shelf Registration Statement (F-3)",
    "F-3ASR": "Automatic Shelf Registration (F-3ASR)",
    "424B5": "Prospectus / Offering Supplement (424B5)",
    "S-8": "Employee Equity Plan Registration (S-8)",
}

FORM4_TX_VERBS: dict[str, str] = {
    "P": "bought",
    "S": "sold",
    "A": "acquired/granted",
    "D": "disposed",
    "F": "withheld for tax",
    "M": "exercised",
    "G": "gifted",
    "C": "converted",
}


def describe_sec_form(form: str, fallback_desc: str = "") -> str:
    key = form.strip().upper()
    if key in FORM_DESCRIPTIONS:
        return FORM_DESCRIPTIONS[key]
    return fallback_desc.strip() or f"SEC Form {form}"


def pick_readable_sec_url(report_url: str, filing_url: str) -> str:
    """Prefer human-readable HTML pages over raw .xml files."""
    if report_url and not report_url.lower().endswith(".xml"):
        return report_url
    if filing_url:
        return filing_url
    return report_url


def _xml_find_text(root: ET.Element, local_name: str) -> str:
    for elem in root.iter():
        if elem.tag.split("}")[-1] == local_name and elem.text and elem.text.strip():
            return elem.text.strip()
    return ""


def _xml_find_direct_text(parent: ET.Element, path_tags: list[str]) -> str:
    cur: ET.Element | None = parent
    for tag in path_tags:
        if cur is None:
            return ""
        nxt = None
        for child in cur:
            if child.tag.split("}")[-1] == tag:
                nxt = child
                break
        cur = nxt
    return (cur.text or "").strip() if cur is not None else ""


def _parse_float(val: str) -> float | None:
    try:
        return float(val.replace(",", "").replace("$", "").replace("%", "").strip())
    except Exception:
        return None


def summarize_form4_xml(xml_bytes: bytes) -> str | None:
    root = ET.fromstring(xml_bytes)
    owner = _xml_find_text(root, "rptOwnerName")
    role = _xml_find_text(root, "officerTitle")
    if not role:
        if _xml_find_text(root, "isDirector") in ("1", "true", "True"):
            role = "Director"
        elif _xml_find_text(root, "isTenPercentOwner") in ("1", "true", "True"):
            role = "10% Owner"
    actor = f"{owner} ({role})" if (owner and role) else (owner or "Insider")

    totals: dict[str, dict[str, float]] = {}
    post_shares: float | None = None
    for elem in root.iter():
        tag = elem.tag.split("}")[-1]
        if tag not in ("nonDerivativeTransaction", "derivativeTransaction"):
            continue
        code = _xml_find_direct_text(elem, ["transactionCoding", "transactionCode"]).upper() or "T"
        shares = _parse_float(_xml_find_direct_text(elem, ["transactionAmounts", "transactionShares", "value"]))
        price = _parse_float(_xml_find_direct_text(elem, ["transactionAmounts", "transactionPricePerShare", "value"]))
        post = _parse_float(_xml_find_direct_text(elem, ["postTransactionAmounts", "sharesOwnedFollowingTransaction", "value"]))
        if post is not None:
            post_shares = post
        if shares:
            bucket = totals.setdefault(code, {"shares": 0.0, "notional": 0.0, "priced_shares": 0.0})
            bucket["shares"] += shares
            if price is not None and price > 0:
                bucket["notional"] += shares * price
                bucket["priced_shares"] += shares

    if not totals:
        return f"{actor} — ownership/equity report (no open-market share count listed)"

    parts: list[str] = []
    for code, stats in totals.items():
        verb = FORM4_TX_VERBS.get(code, f"transacted ({code})")
        sh_str = f"{stats['shares']:,.0f} shares"
        if stats["priced_shares"] > 0:
            avg_px = stats["notional"] / stats["priced_shares"]
            parts.append(f"{verb} {sh_str} @ ${avg_px:,.2f} (~${stats['notional']:,.0f})")
        else:
            parts.append(f"{verb} {sh_str}")

    summary = f"{actor} " + "; ".join(parts)
    if post_shares is not None:
        summary += f" (holds {post_shares:,.0f} shares after)"
    return summary


def summarize_13g_xml(xml_bytes: bytes) -> str | None:
    root = ET.fromstring(xml_bytes)
    holder = _xml_find_text(root, "reportingPersonName") or _xml_find_text(root, "filingPersonName")
    if holder:
        holder = " ".join(holder.splitlines()[0].split()).rstrip(";")
    shares = _parse_float(
        _xml_find_text(root, "reportingPersonBeneficiallyOwnedAggregateNumberOfShares")
        or _xml_find_text(root, "amountBeneficiallyOwned")
    )
    pct = _parse_float(_xml_find_text(root, "classPercent"))
    event_date = _xml_find_text(root, "eventDateRequiresFilingThisStatement")

    if not holder and shares is None:
        return None
    details: list[str] = []
    if shares is not None:
        details.append(f"{shares:,.0f} shares")
    if pct is not None:
        details.append(f"{pct:.1f}% stake")
    stake_str = " (" + ", ".join(details) + ")" if details else ""
    date_str = f" as of {event_date}" if event_date else ""
    return f"{holder or 'Shareholder'} disclosed passive stake{stake_str}{date_str}"


def summarize_form144_xml(xml_bytes: bytes) -> str | None:
    root = ET.fromstring(xml_bytes)
    seller = _xml_find_text(root, "nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold")
    role = _xml_find_text(root, "relationshipToIssuer")
    units = _parse_float(_xml_find_text(root, "noOfUnitsSold"))
    mkt_val = _parse_float(_xml_find_text(root, "aggregateMarketValue"))
    sale_date = _xml_find_text(root, "approxSaleDate")
    plan_date = _xml_find_text(root, "planAdoptionDate")

    actor = f"{seller} ({role})" if (seller and role) else (seller or "Insider")
    parts: list[str] = []
    if units is not None:
        parts.append(f"{units:,.0f} shares")
    if mkt_val is not None:
        parts.append(f"~${mkt_val:,.0f}")
    amt_str = " (" + ", ".join(parts) + ")" if parts else ""
    date_str = f" around {sale_date}" if sale_date else ""
    plan_str = " [10b5-1 plan]" if plan_date else ""
    return f"{actor} filed notice to sell{amt_str}{date_str}{plan_str}"


def summarize_html_filing(html_bytes: bytes) -> str | None:
    text = html_bytes[:50000].decode("utf-8", errors="replace")
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", "\n", text)
    text = re.sub(r"&nbsp;|&#160;", " ", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"&quot;", '"', text)

    boilerplate = re.compile(
        r"^(united states|securities and exchange commission|washington,\s*d\.?c\.?|form\s+[0-9a-z\-]+|report of foreign|pursuant to rule|for the month of|commission file|nebius group|burgerweeshuispad|amsterdam|netherlands|indicate by check|table of contents|exhibit\s+\d|signature)",
        re.IGNORECASE,
    )
    for raw_line in text.splitlines():
        line = " ".join(raw_line.split())
        if len(line) < 35 or len(line) > 300:
            continue
        if boilerplate.search(line):
            continue
        return line[:180] + ("..." if len(line) > 180 else "")
    return None


def summarize_sec_filing(form: str, report_url: str) -> str:
    """Download and extract a concise plain-English summary of an SEC filing."""
    fallback = describe_sec_form(form)
    if not report_url:
        return fallback
    try:
        raw = http_get(report_url, timeout=10, user_agent=SEC_USER_AGENT)
        form_up = form.strip().upper()
        if report_url.lower().endswith(".xml"):
            if form_up.startswith("4"):
                return summarize_form4_xml(raw) or fallback
            if "13G" in form_up or "13D" in form_up:
                return summarize_13g_xml(raw) or fallback
            if form_up.startswith("144"):
                return summarize_form144_xml(raw) or fallback
        elif report_url.lower().endswith((".htm", ".html")):
            snippet = summarize_html_filing(raw)
            if snippet:
                return f"{fallback}: {snippet}"
    except Exception as exc:
        print(f"[warn] Could not summarize SEC filing ({form}): {exc}", file=sys.stderr)
    return fallback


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
            report_url = (entry.get("reportUrl") or "").strip()
            filing_url = (entry.get("filingUrl") or "").strip()
            best_url = pick_readable_sec_url(report_url, filing_url)
            if form and best_url:
                summary = summarize_sec_filing(form, report_url)
                filings.append(
                    {
                        "form": form,
                        "date": filed,
                        "description": summary,
                        "url": best_url,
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
            index_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{acc}-index.htm"
            report_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{doc}" if doc else ""
            best_url = pick_readable_sec_url(report_url, index_url)
            desc = (descriptions[idx] if idx < len(descriptions) else "").strip()
            summary = summarize_sec_filing(forms[idx], report_url) if report_url else describe_sec_form(forms[idx], desc)
            filings.append(
                {
                    "form": forms[idx],
                    "date": filing_dates[idx],
                    "description": summary,
                    "url": best_url,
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


def build_markdown(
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

    # 1. SEC EDGAR Filings
    lines.append(f"### SEC EDGAR Filings (CIK {SEC_CIK})")
    if filings:
        week_ago = (now_utc.date() - dt.timedelta(days=7)).isoformat()
        for f in filings:
            badge = " 🆕" if f["date"] >= week_ago else ""
            lines.append(f"- **`{f['form']}`** ({f['date']}){badge} — [{f['description']}]({f['url']})")
    else:
        hint = "" if FINNHUB_API_KEY else " Add a free `FINNHUB_API_KEY` repo secret to fetch SEC filings reliably from GitHub Actions."
        lines.append(f"_SEC EDGAR filings temporarily unavailable.{hint}_")

    lines.append("")

    # 2. News & Catalysts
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
    parser = argparse.ArgumentParser(description="Daily NBIS news & SEC EDGAR monitor")
    parser.add_argument("--output", "-o", help="Write markdown report to file")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    filings = fetch_sec_filings(TICKER, SEC_CIK, limit=5)
    news = fetch_news(TICKER, now_utc)
    md = build_markdown(filings, news, now_utc)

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
