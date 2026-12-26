#!/usr/bin/env python3
"""Daily stock positioning, options flow, sentiment, SEC EDGAR filings, and news monitor.

Uses Python standard library only (no external pip dependencies required).
Configurable via env vars (MONITOR_TICKER, COMPANY_NAME, SEC_CIK, NEWS_LOOKBACK_HOURS).
Optional env vars:
  FINNHUB_API_KEY   - Free Finnhub API key for reliable SEC filings, analyst/insider sentiment & company news
  ALERT_WEBHOOK_URL - Optional Discord/Slack webhook URL for push alerts
"""

from __future__ import annotations

import argparse
import csv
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
from pathlib import Path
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
COMPANY_NAME = os.getenv("COMPANY_NAME", "Nebius Group")
SEC_CIK = os.getenv("SEC_CIK", "0001513845").zfill(10)
LOOKBACK_HOURS = int(os.getenv("NEWS_LOOKBACK_HOURS", "36"))
FINNHUB_API_KEY = os.getenv("FINNHUB_API_KEY", "").strip()

MATERIAL_CORP_FORMS = {
    "6-K", "6-K/A", "20-F", "20-F/A", "10-Q", "10-Q/A", "10-K", "10-K/A",
    "8-K", "8-K/A", "F-3", "F-3ASR", "S-3", "S-3ASR", "424B4", "424B5",
    "SC 13D", "SC 13D/A", "SCHEDULE 13D", "SCHEDULE 13D/A",
    "SC 13G", "SC 13G/A", "SCHEDULE 13G", "SCHEDULE 13G/A",
}

PEER_GROUPS: dict[str, list[tuple[str, str]]] = {
    "NBIS": [
        ("CRWV", "CoreWeave"),
        ("IREN", "IREN Ltd"),
        ("APLD", "Applied Digital"),
    ],
}

CATALYST_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "EARNINGS",
        re.compile(
            r"\b(earnings|eps|revenue|guidance|quarter|q[1-4]|fy\d{2,4}|results|beat|miss|arr|run-rate)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "CAPACITY / DC",
        re.compile(
            r"\b(data\s*center|capacity|megawatt|gigawatt|\bmw\b|\bgw\b|vineland|missouri|alabama|finland|pennsylvania|west\s*texas|delay|buildout|capex|cluster|gpu|blackwell|rubin|microgrid|bridge\s*power|onsite\s*power|natural\s*gas|generator|ercot|grid|fuel\s*cell|solid\s*oxide)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "CONTRACTS",
        re.compile(
            r"\b(microsoft|meta|nvidia|oracle|aep|cloudflare|utility|contract|agreement|deal|partnership|backlog|rpo|sovereign|customer|supply\s*agreement)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "SOTP / ASSETS",
        re.compile(
            r"\b(clickhouse|avride|toloka|tripleten|non-core|subsidiary|spin-?off|monetiz|stake\s+sale|autonomous\s+vehicle|robotaxi)\b",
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
            r"\b(financing|debt|bond|convertible|prepayment|offering|dilution|credit\s*facility|asset-backed|loan|capital\s*raise|ipo|shelf|atm)\b",
            re.IGNORECASE,
        ),
    ),
]

NOISE_PATTERN = re.compile(
    r"([A-Z]{2,5}\d{6}[CP]\d{8}|interactive\s+stock\s+chart|stock\s+price,\s*news,\s*quote\s*&\s*history|2x\s+(long|short)\s+[a-z0-9]+\s+daily\s+etf|options\s+chain)",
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
    "8-K": "Current Report / Material Event (8-K)",
    "8-K/A": "Current Report Amendment (8-K/A)",
    "10-Q": "Quarterly Report (10-Q)",
    "10-Q/A": "Quarterly Report Amendment (10-Q/A)",
    "10-K": "Annual Report (10-K)",
    "10-K/A": "Annual Report Amendment (10-K/A)",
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
    "S-1": "Registration Statement (S-1)",
    "S-1/A": "Registration Statement Amendment (S-1/A)",
    "F-3": "Shelf Registration Statement (F-3)",
    "F-3ASR": "Automatic Shelf Registration (F-3ASR)",
    "424B4": "Final Prospectus (424B4)",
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


def fetch_sec_filings_finnhub(ticker: str, api_key: str, limit: int = 5, material_extra: int = 3) -> list[dict[str, Any]]:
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
        seen_urls: set[str] = set()
        material_added = 0

        def _append_entry(entry: dict[str, Any]) -> bool:
            form = (entry.get("form") or "").strip()
            filed = (entry.get("filedDate") or "").strip()[:10]
            report_url = (entry.get("reportUrl") or "").strip()
            filing_url = (entry.get("filingUrl") or "").strip()
            best_url = pick_readable_sec_url(report_url, filing_url)
            if not (form and best_url) or best_url in seen_urls:
                return False
            seen_urls.add(best_url)
            summary = summarize_sec_filing(form, report_url)
            filings.append(
                {
                    "form": form,
                    "date": filed,
                    "description": summary,
                    "url": best_url,
                }
            )
            return True

        for entry in data[:limit]:
            _append_entry(entry)

        for entry in data[limit:40]:
            if material_added >= material_extra:
                break
            form_up = (entry.get("form") or "").strip().upper()
            if form_up in MATERIAL_CORP_FORMS and _append_entry(entry):
                material_added += 1

        return filings
    except Exception as exc:
        print(f"[warn] Finnhub SEC filings unavailable: {exc}", file=sys.stderr)
        return []


def fetch_sec_filings_edgar(cik: str, limit: int = 5, material_extra: int = 3) -> list[dict[str, Any]]:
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
        seen_urls: set[str] = set()
        material_added = 0

        def _append_idx(idx: int) -> bool:
            acc = accessions[idx]
            acc_nodash = acc.replace("-", "")
            doc = primary_docs[idx] if idx < len(primary_docs) else ""
            raw_doc = doc.split("/")[-1] if doc else ""
            index_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{acc}-index.htm"
            report_url = f"https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/{raw_doc}" if raw_doc else ""
            best_url = pick_readable_sec_url(report_url, index_url)
            if not best_url or best_url in seen_urls:
                return False
            seen_urls.add(best_url)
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
            return True

        for idx in range(min(len(forms), limit)):
            _append_idx(idx)

        for idx in range(limit, min(len(forms), 40)):
            if material_added >= material_extra:
                break
            if forms[idx].strip().upper() in MATERIAL_CORP_FORMS and _append_idx(idx):
                material_added += 1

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
    custom_query = os.getenv("NEWS_QUERY", "").strip()
    if custom_query:
        query = f"{custom_query} when:3d"
    elif COMPANY_NAME and len(ticker) <= 2:
        query = f'"{COMPANY_NAME}" OR "{ticker} stock" when:3d'
    elif COMPANY_NAME:
        query = f'{ticker} OR "{COMPANY_NAME}" when:3d'
    else:
        query = f'"{ticker} stock" when:3d'
    feeds = [
        (
            f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=en-US&gl=US&ceid=US:en",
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


BULLISH_WORDS = re.compile(
    r"\b(buy|strong\s+buy|upgrade|outperform|overweight|beat|beats|surge|surging|rally|double|undervalued|fair\s+value|bull|bullish|deal|contract|partnership|breakeven|prepayment|funding|growth|soar)\b",
    re.IGNORECASE,
)
BEARISH_WORDS = re.compile(
    r"\b(sell|downgrade|underperform|underweight|miss|misses|cut|cuts|delay|delays|crater|cratered|tumble|retreat|slump|bear|bearish|lose\s+confidence|dilution|risk|concern|warning|headwind|selloff|sell-off|drop|drops)\b",
    re.IGNORECASE,
)


def fetch_quote_finnhub(ticker: str, api_key: str) -> dict[str, Any] | None:
    """Fetch last price, daily change, and day range from Finnhub free API."""
    if not api_key:
        return None
    url = (
        f"https://finnhub.io/api/v1/quote?symbol={urllib.parse.quote(ticker)}"
        f"&token={urllib.parse.quote(api_key)}"
    )
    try:
        data = json.loads(http_get(url, timeout=12).decode("utf-8"))
        price = data.get("c")
        if not price or float(price) <= 0:
            return None
        return {
            "price": float(price),
            "change": float(data["d"]) if data.get("d") is not None else None,
            "change_pct": float(data["dp"]) if data.get("dp") is not None else None,
            "day_high": float(data["h"]) if data.get("h") else None,
            "day_low": float(data["l"]) if data.get("l") else None,
        }
    except Exception as exc:
        print(f"[warn] Finnhub quote unavailable: {exc}", file=sys.stderr)
        return None


def _parse_human_number(val: str | None) -> float | None:
    """Parse Finviz compact numbers like '36.41B', '259.60M', '690.71K', or '$25.35'."""
    if not val:
        return None
    s = val.strip().replace(",", "").replace("$", "").replace("%", "")
    if not s or s == "-":
        return None
    mult = 1.0
    if s[-1] in ("T", "B", "M", "K"):
        mult = {"T": 1e12, "B": 1e9, "M": 1e6, "K": 1e3}[s[-1]]
        s = s[:-1]
    try:
        return float(s) * mult
    except ValueError:
        return None


def _fmt_usd_short(amount: float | None) -> str:
    if amount is None:
        return "n/a"
    sign = "-" if amount < 0 else ""
    a = abs(amount)
    if a >= 1e9:
        return f"{sign}${a / 1e9:.2f}B"
    if a >= 1e6:
        return f"{sign}${a / 1e6:.0f}M"
    return f"{sign}${a:,.0f}"


def compute_ev_sales(pos: dict[str, str]) -> str | None:
    ev = _parse_human_number(pos.get("Enterprise Value"))
    sales = _parse_human_number(pos.get("Sales"))
    if ev and sales and sales > 0:
        return f"{ev / sales:.1f}x"
    return None


def fetch_finviz_positioning(ticker: str) -> dict[str, str]:
    """Fetch price, valuation, balance sheet, technicals, short interest, and ownership from Finviz."""
    url = f"https://finviz.com/quote.ashx?t={urllib.parse.quote(ticker)}"
    fields = [
        "Price",
        "Change",
        "Market Cap",
        "Enterprise Value",
        "Sales",
        "P/S",
        "P/B",
        "Cash/sh",
        "Debt/Eq",
        "Shs Outstand",
        "Shs Float",
        "52W High",
        "52W Low",
        "SMA20",
        "SMA50",
        "SMA200",
        "Perf Week",
        "Perf Month",
        "Perf YTD",
        "Earnings",
        "Short Float",
        "Short Ratio",
        "Short Interest",
        "Inst Own",
        "Insider Own",
        "Target Price",
        "Rel Volume",
        "Avg Volume",
        "RSI (14)",
        "Beta",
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
        print(f"[warn] Finviz positioning unavailable ({ticker}): {exc}", file=sys.stderr)
    return out


def fetch_peer_comps(ticker: str) -> list[dict[str, Any]]:
    """Fetch institutional relative-value peer comps for tickers configured in PEER_GROUPS."""
    peers = PEER_GROUPS.get(ticker.upper(), [])
    rows: list[dict[str, Any]] = []
    for peer_ticker, peer_name in peers:
        pos = fetch_finviz_positioning(peer_ticker)
        if pos:
            rows.append({"ticker": peer_ticker, "name": peer_name, "pos": pos})
    return rows


def _latest_nonempty_csv_values(csv_path: Path) -> dict[str, str]:
    """Return latest non-empty value per column from a date-ordered CSV history file."""
    if not csv_path.exists():
        return {}
    latest: dict[str, str] = {}
    try:
        with csv_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                for k, v in row.items():
                    if k and v is not None and v.strip():
                        latest[k.strip()] = v.strip()
    except Exception as exc:
        print(f"[warn] Could not read {csv_path}: {exc}", file=sys.stderr)
    return latest


def load_nbis_cross_monitor_context(repo_root: Path | None = None) -> dict[str, Any]:
    """Load latest Nebius GPU pricing spreads and AI credit regime from local repo CSVs."""
    root = repo_root or Path(__file__).resolve().parent.parent
    gpu = _latest_nonempty_csv_values(root / "data" / "gpu-rent-history.csv")
    credit = _latest_nonempty_csv_values(root / "data" / "ai-credit-history.csv")
    return {"gpu": gpu, "credit": credit}


def fetch_options_flow(ticker: str) -> dict[str, str]:
    """Fetch daily options volume, put/call ratio, IV, IV rank, and total OI from OptionCharts."""
    out: dict[str, str] = {}
    try:
        ov_html = http_get(
            f"https://optioncharts.io/options/{urllib.parse.quote(ticker)}", timeout=12
        ).decode("utf-8", errors="replace")
        ov_txt = " ".join(re.sub(r"<[^>]+>", " ", ov_html).split())

        m_vol = re.search(
            r"options traded\s+([\d.,]+[KMB]?)\s+contracts\s+on\s+([A-Za-z]+\s+\d+,\s+\d{4}),\s+with a put-call ratio of\s+([\d.]+)",
            ov_txt,
            re.IGNORECASE,
        )
        if m_vol:
            out["opt_volume"] = m_vol.group(1)
            out["opt_date"] = m_vol.group(2)
            out["pc_vol_ratio"] = m_vol.group(3)

        m_iv = re.search(
            r"30-day implied volatility is\s+([\d.]+%)\s+with an IV rank of\s+([\d.]+)",
            ov_txt,
            re.IGNORECASE,
        )
        if m_iv:
            out["iv_30d"] = m_iv.group(1)
            out["iv_rank"] = m_iv.group(2)
    except Exception as exc:
        print(f"[warn] OptionCharts overview unavailable: {exc}", file=sys.stderr)

    try:
        oi_html = http_get(
            f"https://optioncharts.io/open-interest/{urllib.parse.quote(ticker)}", timeout=12
        ).decode("utf-8", errors="replace")
        oi_txt = " ".join(re.sub(r"<[^>]+>", " ", oi_html).split())

        m_oi = re.search(
            r"has\s+([\d.,]+[KMB]?)\s+open option contracts\.\s+Over the past 30 days,\s+open interest averaged\s+([\d.,]+[KMB]?)\s+contracts",
            oi_txt,
            re.IGNORECASE,
        )
        if m_oi:
            out["total_oi"] = m_oi.group(1)
            out["avg_oi_30d"] = m_oi.group(2)

        m_pcoi = re.search(r"put-call open interest ratio was\s+(\d+(?:\.\d+)?)", oi_txt, re.IGNORECASE)
        if m_pcoi:
            out["pc_oi_ratio"] = m_pcoi.group(1)
    except Exception as exc:
        print(f"[warn] OptionCharts open interest unavailable: {exc}", file=sys.stderr)

    return out


def fetch_finnhub_sentiment(ticker: str, api_key: str, now_utc: dt.datetime) -> dict[str, Any]:
    """Fetch Wall Street analyst consensus & insider MSPR sentiment from Finnhub free API."""
    out: dict[str, Any] = {}
    if not api_key:
        return out

    try:
        rec_url = (
            f"https://finnhub.io/api/v1/stock/recommendation?symbol={urllib.parse.quote(ticker)}"
            f"&token={urllib.parse.quote(api_key)}"
        )
        recs = json.loads(http_get(rec_url, timeout=12).decode("utf-8"))
        if isinstance(recs, list) and recs:
            latest = recs[0]
            out["analyst"] = {
                "period": latest.get("period", ""),
                "strong_buy": int(latest.get("strongBuy", 0)),
                "buy": int(latest.get("buy", 0)),
                "hold": int(latest.get("hold", 0)),
                "sell": int(latest.get("sell", 0)),
                "strong_sell": int(latest.get("strongSell", 0)),
            }
    except Exception as exc:
        print(f"[warn] Finnhub analyst recommendations unavailable: {exc}", file=sys.stderr)

    try:
        from_date = (now_utc.date() - dt.timedelta(days=120)).isoformat()
        to_date = now_utc.date().isoformat()
        ins_url = (
            f"https://finnhub.io/api/v1/stock/insider-sentiment?symbol={urllib.parse.quote(ticker)}"
            f"&from={from_date}&to={to_date}&token={urllib.parse.quote(api_key)}"
        )
        ins = json.loads(http_get(ins_url, timeout=12).decode("utf-8"))
        rows = ins.get("data", []) if isinstance(ins, dict) else []
        if rows:
            latest_ins = sorted(rows, key=lambda r: (r.get("year", 0), r.get("month", 0)))[-1]
            out["insider"] = {
                "period": f"{latest_ins.get('year')}-{int(latest_ins.get('month', 0)):02d}",
                "mspr": float(latest_ins.get("mspr", 0.0)),
                "change": int(latest_ins.get("change", 0)),
            }
    except Exception as exc:
        print(f"[warn] Finnhub insider sentiment unavailable: {exc}", file=sys.stderr)

    return out


def compute_headline_sentiment(items: list[dict[str, Any]]) -> dict[str, Any]:
    bull = bear = neutral = 0
    for item in items:
        title = item.get("title", "")
        b_hits = len(BULLISH_WORDS.findall(title))
        s_hits = len(BEARISH_WORDS.findall(title))
        if b_hits > s_hits:
            bull += 1
        elif s_hits > b_hits:
            bear += 1
        else:
            neutral += 1
    total = bull + bear + neutral
    if total == 0:
        label = "Neutral"
    elif bull >= bear + 2:
        label = "Bullish"
    elif bear >= bull + 2:
        label = "Bearish"
    elif bull > bear:
        label = "Slightly Bullish"
    elif bear > bull:
        label = "Slightly Bearish"
    else:
        label = "Mixed / Neutral"
    return {"bull": bull, "bear": bear, "neutral": neutral, "label": label}


def build_markdown(
    quote: dict[str, Any] | None,
    positioning: dict[str, str],
    options_flow: dict[str, str],
    sentiment: dict[str, Any],
    filings: list[dict[str, Any]],
    news_items: list[dict[str, Any]],
    now_utc: dt.datetime,
    peer_comps: list[dict[str, Any]] | None = None,
    cross_context: dict[str, Any] | None = None,
) -> str:
    hkt = dt.timezone(dt.timedelta(hours=8))
    now_hkt = now_utc.astimezone(hkt)
    cutoff = now_utc - dt.timedelta(hours=LOOKBACK_HOURS)

    recent = [n for n in news_items if n["published"] and n["published"] >= cutoff]
    showing_fallback = False
    if not recent and news_items:
        recent = news_items[:6]
        showing_fallback = True

    headline_sent = compute_headline_sentiment(recent)

    lines: list[str] = [
        f"## {TICKER} Daily Briefing — {now_hkt.strftime('%Y-%m-%d %H:%M HKT')}",
        "",
    ]

    # 1. Price, Valuation, Positioning, Options Flow & Sentiment
    lines.append("### Price, Valuation, Positioning & Sentiment")
    table_rows: list[tuple[str, str]] = []

    if quote:
        px_str = f"**${quote['price']:.2f}**"
        if quote.get("change_pct") is not None:
            pct = quote["change_pct"]
            sign = "+" if pct >= 0 else ""
            if quote.get("change") is not None:
                chg = quote["change"]
                chg_sign = "+" if chg >= 0 else ""
                px_str += f" (**{sign}{pct:.2f}%** / {chg_sign}${chg:.2f})"
            else:
                px_str += f" (**{sign}{pct:.2f}%**)"
        if quote.get("day_low") and quote.get("day_high"):
            px_str += f" · Day ${quote['day_low']:.2f} – ${quote['day_high']:.2f}"
        table_rows.append(("Last Price", px_str))
    elif positioning.get("Price"):
        px_str = f"**${positioning['Price']}**"
        if positioning.get("Change"):
            px_str += f" (**{positioning['Change']}**)"
        table_rows.append(("Last Price", px_str))

    # Institutional Valuation & EV
    val_parts: list[str] = []
    if positioning.get("Market Cap"):
        val_parts.append(f"Mkt Cap **${positioning['Market Cap']}**")
    if positioning.get("Enterprise Value"):
        val_parts.append(f"EV **${positioning['Enterprise Value']}**")
    if positioning.get("Sales"):
        val_parts.append(f"TTM Sales ${positioning['Sales']}")
    ev_sales = compute_ev_sales(positioning)
    if ev_sales:
        val_parts.append(f"EV/Sales **{ev_sales}**")
    if positioning.get("P/S"):
        val_parts.append(f"P/S {positioning['P/S']}x")
    if positioning.get("P/B"):
        val_parts.append(f"P/B {positioning['P/B']}x")
    if val_parts:
        table_rows.append(("Valuation & EV", " · ".join(val_parts)))

    # Balance Sheet, Liquidity & Share Count
    bs_parts: list[str] = []
    cash_sh = _parse_human_number(positioning.get("Cash/sh"))
    shs_out = _parse_human_number(positioning.get("Shs Outstand"))
    mkt_cap = _parse_human_number(positioning.get("Market Cap"))
    ev_val = _parse_human_number(positioning.get("Enterprise Value"))
    if cash_sh is not None and shs_out is not None:
        bs_parts.append(f"Est. Cash **~{_fmt_usd_short(cash_sh * shs_out)}** (${positioning['Cash/sh']}/sh)")
    elif positioning.get("Cash/sh"):
        bs_parts.append(f"Cash/sh **${positioning['Cash/sh']}**")
    if ev_val is not None and mkt_cap is not None:
        net_debt = ev_val - mkt_cap
        label_nd = "Implied Net Debt" if net_debt >= 0 else "Implied Net Cash"
        bs_parts.append(f"{label_nd} **~{_fmt_usd_short(abs(net_debt))}**")
    if positioning.get("Debt/Eq"):
        bs_parts.append(f"Debt/Eq **{positioning['Debt/Eq']}**")
    if positioning.get("Shs Outstand"):
        sh_str = f"Out {positioning['Shs Outstand']}"
        if positioning.get("Shs Float"):
            sh_str += f" (Float {positioning['Shs Float']})"
        bs_parts.append(sh_str)
    if bs_parts:
        table_rows.append(("Balance Sheet & Dilution", " · ".join(bs_parts)))

    # Technicals, Drawdown & Performance
    tech_parts: list[str] = []
    if positioning.get("52W High"):
        tech_parts.append(f"52W High **${positioning['52W High']}**")
    if positioning.get("52W Low"):
        tech_parts.append(f"52W Low ${positioning['52W Low']}")
    sma_bits = [f"{k} {positioning[k]}" for k in ("SMA20", "SMA50", "SMA200") if positioning.get(k)]
    if sma_bits:
        tech_parts.append("vs " + " / ".join(sma_bits))
    perf_bits = [
        f"{lbl} **{positioning[k]}**"
        for lbl, k in (("1W", "Perf Week"), ("1M", "Perf Month"), ("YTD", "Perf YTD"))
        if positioning.get(k)
    ]
    if perf_bits:
        tech_parts.append("Perf " + " · ".join(perf_bits))
    if tech_parts:
        table_rows.append(("Technicals & Perf", " · ".join(tech_parts)))

    if positioning.get("Earnings"):
        table_rows.append(("Earnings Calendar", f"**{positioning['Earnings']}**"))

    if positioning.get("Short Float") or positioning.get("Short Interest"):
        si_parts = []
        if positioning.get("Short Float"):
            si_parts.append(f"**{positioning['Short Float']}** of float")
        if positioning.get("Short Interest"):
            si_parts.append(f"{positioning['Short Interest']} shares")
        if positioning.get("Short Ratio"):
            si_parts.append(f"{positioning['Short Ratio']} days to cover")
        table_rows.append(("Short Interest", " · ".join(si_parts)))

    if positioning.get("Inst Own") or positioning.get("Insider Own"):
        own_parts = []
        if positioning.get("Inst Own"):
            own_parts.append(f"Institutional **{positioning['Inst Own']}**")
        if positioning.get("Insider Own"):
            own_parts.append(f"Insider **{positioning['Insider Own']}**")
        table_rows.append(("Ownership", " · ".join(own_parts)))

    if options_flow.get("opt_volume"):
        flow_str = f"**{options_flow['opt_volume']}** contracts ({options_flow.get('opt_date', 'latest')})"
        if options_flow.get("pc_vol_ratio"):
            flow_str += f" · Put/Call Vol **{options_flow['pc_vol_ratio']}**"
        table_rows.append(("Options Flow", flow_str))

    if options_flow.get("total_oi") or options_flow.get("iv_30d"):
        oi_parts = []
        if options_flow.get("total_oi"):
            oi_str = f"OI **{options_flow['total_oi']}**"
            if options_flow.get("avg_oi_30d"):
                oi_str += f" (30d avg {options_flow['avg_oi_30d']})"
            oi_parts.append(oi_str)
        if options_flow.get("pc_oi_ratio"):
            oi_parts.append(f"P/C OI **{options_flow['pc_oi_ratio']}**")
        if options_flow.get("iv_30d"):
            iv_str = f"30d IV **{options_flow['iv_30d']}**"
            if options_flow.get("iv_rank"):
                iv_str += f" (IV Rank **{options_flow['iv_rank']}**)"
            oi_parts.append(iv_str)
        table_rows.append(("Options OI & IV", " · ".join(oi_parts)))

    if positioning.get("RSI (14)") or positioning.get("Rel Volume"):
        tape_parts = []
        if positioning.get("RSI (14)"):
            tape_parts.append(f"RSI(14) **{positioning['RSI (14)']}**")
        if positioning.get("Rel Volume"):
            rv = f"Rel Vol **{positioning['Rel Volume']}x**"
            if positioning.get("Avg Volume"):
                rv += f" (Avg {positioning['Avg Volume']})"
            tape_parts.append(rv)
        if positioning.get("Beta"):
            tape_parts.append(f"Beta {positioning['Beta']}")
        table_rows.append(("Tape / Momentum", " · ".join(tape_parts)))

    analyst = sentiment.get("analyst")
    if analyst:
        buys = analyst["strong_buy"] + analyst["buy"]
        sells = analyst["sell"] + analyst["strong_sell"]
        a_str = f"**{buys} Buy** / {analyst['hold']} Hold / {sells} Sell ({analyst['period']})"
        if positioning.get("Target Price"):
            a_str += f" · Mean Target **${positioning['Target Price']}**"
        table_rows.append(("Analyst Consensus", a_str))
    elif positioning.get("Target Price"):
        table_rows.append(("Analyst Target", f"Mean Target **${positioning['Target Price']}**"))

    insider = sentiment.get("insider")
    if insider:
        table_rows.append(
            (
                "Insider Sentiment",
                f"MSPR **{insider['mspr']:+.1f}** · Net {insider['change']:+,} shares ({insider['period']})",
            )
        )

    table_rows.append(
        (
            "Headline Sentiment",
            f"**{headline_sent['label']}** ({headline_sent['bull']} bullish / {headline_sent['neutral']} neutral / {headline_sent['bear']} bearish)",
        )
    )

    lines.append("| Metric | Snapshot |")
    lines.append("| :--- | :--- |")
    for k, v in table_rows:
        lines.append(f"| **{k}** | {v} |")
    lines.append("")

    # 1B. Institutional Peer Relative Value & Cross-Monitor Unit Economics (NBIS)
    if peer_comps or (cross_context and (cross_context.get("gpu") or cross_context.get("credit"))):
        lines.append("### Institutional Relative Value & Unit Economics")
        if peer_comps:
            lines.append("| Ticker | Price | 1W / 1M / YTD | Mkt Cap | EV | TTM Sales | EV/Sales | Debt/Eq | Short Float | Earnings |")
            lines.append("| :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |")

            def _peer_row(sym: str, pos: dict[str, str], bold: bool = False) -> str:
                px = f"${pos['Price']}" if pos.get("Price") else "—"
                perf = " / ".join(pos.get(k, "—") for k in ("Perf Week", "Perf Month", "Perf YTD"))
                mc = f"${pos['Market Cap']}" if pos.get("Market Cap") else "—"
                ev = f"${pos['Enterprise Value']}" if pos.get("Enterprise Value") else "—"
                sl = f"${pos['Sales']}" if pos.get("Sales") else "—"
                evs = compute_ev_sales(pos) or "—"
                de = pos.get("Debt/Eq", "—")
                sf = pos.get("Short Float", "—")
                ea = pos.get("Earnings", "—")
                tag = f"**{sym}**" if bold else sym
                return f"| {tag} | {px} | {perf} | {mc} | {ev} | {sl} | {evs} | {de} | {sf} | {ea} |"

            lines.append(_peer_row(TICKER, positioning, bold=True))
            for peer in peer_comps:
                lines.append(_peer_row(peer["ticker"], peer["pos"], bold=False))
            lines.append("")

        gpu = (cross_context or {}).get("gpu") or {}
        credit = (cross_context or {}).get("credit") or {}
        if gpu:
            gpu_bits: list[str] = []
            for label, n_col, s_col, c_col in (
                ("B300", "nebius_b300", "settle_b300", "coreweave_b300"),
                ("B200", "nebius_b200", "settle_b200", "coreweave_b200"),
                ("H200", "nebius_h200", "settle_h200", "coreweave_h200"),
                ("H100", "nebius_h100", "settle_h100", "coreweave_h100"),
            ):
                n_px = _parse_float(gpu.get(n_col, ""))
                s_px = _parse_float(gpu.get(s_col, ""))
                c_px = _parse_float(gpu.get(c_col, ""))
                if n_px is not None:
                    bit = f"**{label}** Nebius **${n_px:.2f}**"
                    if s_px:
                        prem = ((n_px - s_px) / s_px) * 100.0
                        bit += f" vs Settle ${s_px:.2f} ({prem:+.0f}%)"
                    if c_px:
                        bit += f" / CRWV ${c_px:.2f}"
                    gpu_bits.append(bit)
            if gpu_bits:
                lines.append(f"- **GPU Pricing Power ({gpu.get('date', 'latest')}):** " + " · ".join(gpu_bits))

        if credit:
            cr_bits: list[str] = []
            crwv_cds = _parse_float(credit.get("crwv_5y_bp", ""))
            crwv_bond = _parse_float(credit.get("crwv_bond_5y_bp", ""))
            orcl_cds = _parse_float(credit.get("orcl_5y_bp", ""))
            hyp_bond = _parse_float(credit.get("hyperscaler_bond_5y_bp", ""))
            if crwv_cds is not None:
                regime = "NORMALIZING (<1,000 bp)" if crwv_cds < 1000 else ("ACUTE STRESS (>1,300 bp)" if crwv_cds > 1300 else "ELEVATED (1,000–1,300 bp)")
                bit = f"CRWV 5Y CDS **{crwv_cds:,.1f} bp** [{regime}]"
                if crwv_bond is not None:
                    bit += f" / 5Y Bond G-Spread {crwv_bond:,.1f} bp"
                cr_bits.append(bit)
            if orcl_cds is not None:
                cr_bits.append(f"ORCL 5Y CDS **{orcl_cds:,.1f} bp**")
            if hyp_bond is not None:
                cr_bits.append(f"Hyperscaler 5Y Bond Avg **{hyp_bond:,.1f} bp**")
            if cr_bits:
                lines.append(f"- **Neocloud Financing / Credit Overhang ({credit.get('date', 'latest')}):** " + " · ".join(cr_bits))
        lines.append("")

    # 2. SEC EDGAR Filings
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
    lines.append("_Automated daily monitor via GitHub Actions (`scripts/monitor_stock.py`)._")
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
    parser = argparse.ArgumentParser(description="Daily stock positioning, flow, sentiment, SEC & news monitor")
    parser.add_argument("--output", "-o", help="Write markdown report to file")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    quote = fetch_quote_finnhub(TICKER, FINNHUB_API_KEY)
    positioning = fetch_finviz_positioning(TICKER)
    options_flow = fetch_options_flow(TICKER)
    sentiment = fetch_finnhub_sentiment(TICKER, FINNHUB_API_KEY, now_utc)
    filings = fetch_sec_filings(TICKER, SEC_CIK, limit=5)
    news = fetch_news(TICKER, now_utc)
    peer_comps = fetch_peer_comps(TICKER)
    cross_context = load_nbis_cross_monitor_context() if TICKER.upper() == "NBIS" else None
    md = build_markdown(
        quote,
        positioning,
        options_flow,
        sentiment,
        filings,
        news,
        now_utc,
        peer_comps=peer_comps,
        cross_context=cross_context,
    )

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
