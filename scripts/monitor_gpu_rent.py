#!/usr/bin/env python3
"""Daily Cloud GPU Rental Pricing Monitor (Nebius AI Cloud, RunPod, Vast.ai).

Uses Python standard library only (no external pip dependencies required).
Tracks hourly $/GPU-hr rates for B300, B200, H200, H100, A100, and L40S across
Nebius AI Cloud (direct), RunPod (Secure & Community), and Vast.ai (live spot marketplace).
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import json
import os
import re
import statistics
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from typing import Any

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def http_request(
    url: str,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
) -> bytes:
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json, text/html, application/xml, */*"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_nebius_prices() -> dict[str, dict[str, float | None]]:
    """Parse official GPU hourly pricing from https://nebius.com/prices."""
    out: dict[str, dict[str, float | None]] = {}
    try:
        html = http_request("https://nebius.com/prices").decode("utf-8", errors="replace")
        txt = " ".join(re.sub(r"<[^>]+>", " ", html).split())

        patterns = [
            ("B300", r"NVIDIA HGX B300\b[^\$]{0,40}from\s+\$(\d+\.\d+)\s+\$(\d+\.\d+)"),
            ("B200", r"NVIDIA HGX B200\b[^\$]{0,40}from\s+\$(\d+\.\d+)\s+\$(\d+\.\d+)"),
            ("H200 SXM", r"NVIDIA HGX H200\b[^\$]{0,40}from\s+\$(\d+\.\d+)\s+\$(\d+\.\d+)"),
            ("H100 SXM", r"NVIDIA HGX H100\b[^\$]{0,40}from\s+\$(\d+\.\d+)\s+\$(\d+\.\d+)"),
            ("L40S", r"NVIDIA L40S with Intel CPU\b[^\$]{0,50}from\s+\$(\d+\.\d+)\*{0,2}\s+from\s+\$(\d+\.\d+)"),
        ]
        for key, pat in patterns:
            m = re.search(pat, txt, re.IGNORECASE)
            if m:
                out[key] = {
                    "spot_from": float(m.group(1)),
                    "on_demand": float(m.group(2)),
                }
    except Exception as exc:
        print(f"[warn] Nebius pricing unavailable: {exc}", file=sys.stderr)
    return out


def fetch_runpod_prices() -> dict[str, dict[str, float | None]]:
    """Fetch live Secure & Community GPU pricing from RunPod public GraphQL API."""
    out: dict[str, dict[str, float | None]] = {}
    name_map = {
        "B300": "B300",
        "B200": "B200",
        "H200 SXM": "H200 SXM",
        "H100 SXM": "H100 SXM",
        "H100 PCIe": "H100 PCIe",
        "A100 SXM": "A100 SXM",
        "L40S": "L40S",
    }
    try:
        payload = json.dumps(
            {"query": "{ gpuTypes { displayName memoryInGb securePrice communityPrice } }"}
        ).encode("utf-8")
        raw = http_request(
            "https://api.runpod.io/graphql",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        data = json.loads(raw.decode("utf-8"))
        for g in data.get("data", {}).get("gpuTypes", []):
            disp = (g.get("displayName") or "").strip()
            if disp in name_map:
                sec = g.get("securePrice")
                com = g.get("communityPrice")
                out[name_map[disp]] = {
                    "secure": float(sec) if sec and float(sec) > 0 else None,
                    "community": float(com) if com and float(com) > 0 else None,
                    "vram_gb": g.get("memoryInGb"),
                }
    except Exception as exc:
        print(f"[warn] RunPod pricing unavailable: {exc}", file=sys.stderr)
    return out


def fetch_vast_spot_prices() -> dict[str, dict[str, Any]]:
    """Fetch live verified GPU rental offers from Vast.ai public marketplace API."""
    out: dict[str, dict[str, Any]] = {}
    gpu_groups = {
        "B300": ["B300"],
        "B200": ["B200"],
        "H200 SXM": ["H200", "H200 SXM"],
        "H100 SXM": ["H100 SXM"],
        "H100 PCIe": ["H100 PCIE"],
        "A100 SXM": ["A100 SXM4", "A100 SXM"],
        "L40S": ["L40S"],
    }
    all_names = [n for names in gpu_groups.values() for n in names]
    try:
        payload = json.dumps(
            {
                "limit": 500,
                "verified": {"eq": True},
                "rentable": {"eq": True},
                "gpu_name": {"in": all_names},
            }
        ).encode("utf-8")
        raw = http_request(
            "https://console.vast.ai/api/v0/bundles/",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        offers = json.loads(raw.decode("utf-8")).get("offers", [])
        per_key_prices: dict[str, list[float]] = {k: [] for k in gpu_groups}
        per_key_gpus: dict[str, int] = {k: 0 for k in gpu_groups}

        for offer in offers:
            gname = (offer.get("gpu_name") or "").strip()
            num_gpus = int(offer.get("num_gpus") or 0)
            dph = offer.get("dph_total")
            if num_gpus <= 0 or dph is None or float(dph) <= 0:
                continue
            per_gpu = float(dph) / num_gpus
            # Ignore extreme outliers / mispriced hosts
            if per_gpu < 0.20 or per_gpu > 25.0:
                continue
            for key, aliases in gpu_groups.items():
                if gname in aliases:
                    per_key_prices[key].append(per_gpu)
                    per_key_gpus[key] += num_gpus
                    break

        for key, prices in per_key_prices.items():
            if prices:
                out[key] = {
                    "min": min(prices),
                    "median": statistics.median(prices),
                    "offers": len(prices),
                    "avail_gpus": per_key_gpus[key],
                }
    except Exception as exc:
        print(f"[warn] Vast.ai spot pricing unavailable: {exc}", file=sys.stderr)
    return out


def fetch_gpu_pricing_news(limit: int = 5) -> list[dict[str, Any]]:
    query = '("GPU rental" OR "H100 price" OR "H200" OR "B200" OR "neocloud") (pricing OR rent OR cloud OR compute) when:3d'
    url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=en-US&gl=US&ceid=US:en"
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        root = ET.fromstring(http_request(url))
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
        print(f"[warn] GPU rental news unavailable: {exc}", file=sys.stderr)

    items.sort(key=lambda x: x["published"] or dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc), reverse=True)
    return items[:limit]


def _fmt_px(val: float | None) -> str:
    return f"${val:.2f}" if val is not None else "—"


def build_markdown(
    nebius: dict[str, dict[str, float | None]],
    runpod: dict[str, dict[str, float | None]],
    vast: dict[str, dict[str, Any]],
    news: list[dict[str, Any]],
    now_utc: dt.datetime,
) -> str:
    hkt = dt.timezone(dt.timedelta(hours=8))
    now_hkt = now_utc.astimezone(hkt)

    lines: list[str] = [
        f"## Cloud GPU Rental Pricing Briefing — {now_hkt.strftime('%Y-%m-%d %H:%M HKT')}",
        "",
        "### Hourly GPU Rental Rates ($/GPU-hr)",
        "| GPU | Nebius On-Demand | Nebius Spot | RunPod Secure | RunPod Comm. | Vast.ai Spot Median (Min) | Vast.ai Avail GPUs |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    order = ["B300", "B200", "H200 SXM", "H100 SXM", "H100 PCIe", "A100 SXM", "L40S"]
    for gpu in order:
        nb = nebius.get(gpu, {})
        rp = runpod.get(gpu, {})
        va = vast.get(gpu, {})
        if not nb and not rp and not va:
            continue
        nb_od = f"**${nb['on_demand']:.2f}**" if nb.get("on_demand") is not None else "—"
        nb_sp = f"from ${nb['spot_from']:.2f}" if nb.get("spot_from") is not None else "—"
        rp_sec = _fmt_px(rp.get("secure"))
        rp_com = _fmt_px(rp.get("community"))
        if va:
            va_px = f"**${va['median']:.2f}** (${va['min']:.2f})"
            va_cnt = f"{va['avail_gpus']:,} ({va['offers']} offers)"
        else:
            va_px = "—"
            va_cnt = "—"
        lines.append(f"| **{gpu}** | {nb_od} | {nb_sp} | {rp_sec} | {rp_com} | {va_px} | {va_cnt} |")

    lines.append("")

    # Pricing Power & Spot Spread Summary
    signals: list[str] = []
    for gpu in ["B200", "H200 SXM", "H100 SXM"]:
        nb_od = nebius.get(gpu, {}).get("on_demand")
        rp_sec = runpod.get(gpu, {}).get("secure")
        va_med = vast.get(gpu, {}).get("median")
        parts: list[str] = []
        if nb_od and rp_sec:
            diff_pct = (nb_od / rp_sec - 1.0) * 100.0
            parts.append(f"Nebius vs RunPod Secure: **{diff_pct:+.1f}%**")
        if nb_od and va_med:
            disc_pct = (va_med / nb_od - 1.0) * 100.0
            parts.append(f"Vast.ai spot vs Nebius: **{disc_pct:+.1f}%**")
        if parts:
            signals.append(f"- **{gpu}:** " + " · ".join(parts))

    if signals:
        lines.append("### Pricing Power & Spot Spread Signals")
        lines.extend(signals)
        lines.append("")

    lines.append("### Recent GPU Compute & Neocloud News")
    if news:
        for item in news:
            ts = item["published"].astimezone(hkt).strftime("%b %d %H:%M HKT") if item["published"] else ""
            lines.append(f"- [{item['title']}]({item['link']}) — _{item['source']}_ ({ts})")
    else:
        lines.append("_No recent headlines found._")

    lines.append("")
    lines.append("---")
    lines.append("_Automated daily monitor via GitHub Actions (`scripts/monitor_gpu_rent.py`)._")
    return "\n".join(lines) + "\n"


def send_webhook(webhook_url: str, markdown: str) -> None:
    content = markdown[:1900] + ("\n...(truncated)" if len(markdown) > 1900 else "")
    payload = json.dumps({"content": content, "text": content}).encode("utf-8")
    http_request(webhook_url, data=payload, headers={"Content-Type": "application/json"})


def main() -> int:
    parser = argparse.ArgumentParser(description="Daily cloud GPU rental pricing monitor")
    parser.add_argument("--output", "-o", help="Write markdown report to file")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    nebius = fetch_nebius_prices()
    runpod = fetch_runpod_prices()
    vast = fetch_vast_spot_prices()
    news = fetch_gpu_pricing_news(limit=5)
    md = build_markdown(nebius, runpod, vast, news, now_utc)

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
