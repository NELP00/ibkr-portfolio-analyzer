#!/usr/bin/env python3
"""Daily Cloud GPU Rental Pricing Monitor (Nebius AI Cloud, RunPod, Vast.ai).

Uses Python standard library only (no external pip dependencies required).
Tracks hourly $/GPU-hr rates for B300, B200, H200, H100, A100, and L40S across
Nebius AI Cloud (direct), RunPod (Secure & Community), and Vast.ai (live spot marketplace),
persists daily history to CSV, and generates a vector SVG trend chart.
"""

from __future__ import annotations

import argparse
import csv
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
from pathlib import Path
from typing import Any

USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

HISTORY_COLUMNS = [
    "date",
    "nebius_b300",
    "nebius_b200",
    "nebius_h200",
    "nebius_h100",
    "runpod_b300",
    "runpod_b200",
    "runpod_h200",
    "runpod_h100",
    "vast_b300",
    "vast_b200",
    "vast_h200",
    "vast_h100",
]

CHART_SERIES = [
    ("nebius_b300", "Nebius B300", "#7c3aed", False),
    ("nebius_b200", "Nebius B200", "#2563eb", False),
    ("nebius_h200", "Nebius H200", "#0891b2", False),
    ("nebius_h100", "Nebius H100", "#059669", False),
    ("vast_b200", "Vast Spot B200", "#f59e0b", True),
    ("vast_h200", "Vast Spot H200", "#ea580c", True),
    ("vast_h100", "Vast Spot H100", "#dc2626", True),
]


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


def _fmt_csv_val(val: float | None) -> str:
    return f"{val:.2f}" if val is not None else ""


def update_history_csv(
    history_path: Path,
    date_str: str,
    nebius: dict[str, dict[str, float | None]],
    runpod: dict[str, dict[str, float | None]],
    vast: dict[str, dict[str, Any]],
) -> list[dict[str, str]]:
    """Load existing CSV history, upsert today's row, and save sorted by date."""
    rows_by_date: dict[str, dict[str, str]] = {}
    if history_path.exists():
        with history_path.open("r", encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                d = (r.get("date") or "").strip()
                if d:
                    rows_by_date[d] = {col: r.get(col, "") for col in HISTORY_COLUMNS}

    today_row = {
        "date": date_str,
        "nebius_b300": _fmt_csv_val(nebius.get("B300", {}).get("on_demand")),
        "nebius_b200": _fmt_csv_val(nebius.get("B200", {}).get("on_demand")),
        "nebius_h200": _fmt_csv_val(nebius.get("H200 SXM", {}).get("on_demand")),
        "nebius_h100": _fmt_csv_val(nebius.get("H100 SXM", {}).get("on_demand")),
        "runpod_b300": _fmt_csv_val(runpod.get("B300", {}).get("secure")),
        "runpod_b200": _fmt_csv_val(runpod.get("B200", {}).get("secure")),
        "runpod_h200": _fmt_csv_val(runpod.get("H200 SXM", {}).get("secure")),
        "runpod_h100": _fmt_csv_val(runpod.get("H100 SXM", {}).get("secure")),
        "vast_b300": _fmt_csv_val(vast.get("B300", {}).get("median")),
        "vast_b200": _fmt_csv_val(vast.get("B200", {}).get("median")),
        "vast_h200": _fmt_csv_val(vast.get("H200 SXM", {}).get("median")),
        "vast_h100": _fmt_csv_val(vast.get("H100 SXM", {}).get("median")),
    }
    rows_by_date[date_str] = today_row
    sorted_rows = [rows_by_date[d] for d in sorted(rows_by_date.keys())]

    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HISTORY_COLUMNS)
        writer.writeheader()
        writer.writerows(sorted_rows)

    return sorted_rows


def generate_trend_svg(rows: list[dict[str, str]], svg_path: Path, max_days: int = 90) -> None:
    """Generate a clean, self-contained vector SVG trend chart of hourly GPU rental rates."""
    recent = rows[-max_days:]
    dates = [r["date"] for r in recent]
    n = len(dates)

    width, height = 880, 400
    pad_l, pad_r, pad_t, pad_b = 64, 175, 52, 52
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    # Determine Y-axis bounds
    all_vals: list[float] = []
    series_points: list[tuple[str, str, str, bool, list[tuple[int, float]]]] = []
    for col, label, color, dashed in CHART_SERIES:
        pts: list[tuple[int, float]] = []
        for idx, r in enumerate(recent):
            raw = (r.get(col) or "").strip()
            if raw:
                try:
                    v = float(raw)
                    pts.append((idx, v))
                    all_vals.append(v)
                except ValueError:
                    pass
        if pts:
            series_points.append((col, label, color, dashed, pts))

    y_max = max(all_vals) if all_vals else 10.0
    y_top = max(2.0, float(int(y_max) + 2))
    y_min = 0.0

    def x_pos(i: int) -> float:
        if n <= 1:
            return pad_l + plot_w / 2.0
        return pad_l + (i / (n - 1)) * plot_w

    def y_pos(val: float) -> float:
        return pad_t + plot_h - ((val - y_min) / (y_top - y_min)) * plot_h

    svg: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', Roboto, sans-serif">',
        f'  <rect width="{width}" height="{height}" rx="12" fill="#0f172a"/>',
        f'  <text x="{pad_l}" y="28" fill="#f8fafc" font-size="16" font-weight="700">Cloud GPU Rental Price Trend ($/GPU-hr)</text>',
        f'  <text x="{width - 20}" y="28" fill="#94a3b8" font-size="11" text-anchor="end">Updated {dates[-1] if dates else "N/A"} · {n}d history</text>',
    ]

    # Horizontal gridlines & Y ticks
    y_steps = 5
    for step in range(y_steps + 1):
        val = y_min + (y_top - y_min) * (step / y_steps)
        yp = y_pos(val)
        svg.append(f'  <line x1="{pad_l}" y1="{yp:.1f}" x2="{pad_l + plot_w}" y2="{yp:.1f}" stroke="#1e293b" stroke-width="1"/>')
        svg.append(f'  <text x="{pad_l - 10}" y="{yp + 4:.1f}" fill="#94a3b8" font-size="11" text-anchor="end">${val:.2f}</text>')

    # Plot axes
    svg.append(f'  <line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#334155" stroke-width="1.2"/>')
    svg.append(f'  <line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{pad_l + plot_w}" y2="{pad_t + plot_h}" stroke="#334155" stroke-width="1.2"/>')

    # X-axis date ticks (up to 6 evenly spaced labels)
    if n == 1:
        tick_indices = [0]
    else:
        max_ticks = min(6, n)
        tick_indices = sorted({round(i * (n - 1) / (max_ticks - 1)) for i in range(max_ticks)})
    for idx in tick_indices:
        xp = x_pos(idx)
        d_lbl = dates[idx][5:] if len(dates[idx]) >= 10 else dates[idx]
        svg.append(f'  <line x1="{xp:.1f}" y1="{pad_t + plot_h}" x2="{xp:.1f}" y2="{pad_t + plot_h + 5}" stroke="#475569" stroke-width="1"/>')
        svg.append(f'  <text x="{xp:.1f}" y="{pad_t + plot_h + 20}" fill="#94a3b8" font-size="11" text-anchor="middle">{d_lbl}</text>')

    # Series lines, points & right-hand legend
    legend_x = pad_l + plot_w + 18
    legend_y = pad_t + 14
    for s_idx, (_col, label, color, dashed, pts) in enumerate(series_points):
        dash_attr = ' stroke-dasharray="5,4"' if dashed else ""
        if len(pts) >= 2:
            poly = " ".join(f"{x_pos(i):.1f},{y_pos(v):.1f}" for i, v in pts)
            svg.append(f'  <polyline fill="none" stroke="{color}" stroke-width="2.4"{dash_attr} points="{poly}"/>')
        # Draw dots (all points if <= 15 days, else only latest point)
        dot_pts = pts if n <= 15 else [pts[-1]]
        for i, v in dot_pts:
            svg.append(f'  <circle cx="{x_pos(i):.1f}" cy="{y_pos(v):.1f}" r="3.6" fill="{color}" stroke="#0f172a" stroke-width="1.2"/>')

        # Legend entry with latest price
        ly = legend_y + s_idx * 26
        last_val = pts[-1][1]
        svg.append(f'  <line x1="{legend_x}" y1="{ly}" x2="{legend_x + 18}" y2="{ly}" stroke="{color}" stroke-width="2.6"{dash_attr}/>')
        svg.append(f'  <text x="{legend_x + 24}" y="{ly + 4}" fill="#e2e8f0" font-size="11" font-weight="600">{label}</text>')
        svg.append(f'  <text x="{width - 14}" y="{ly + 4}" fill="#cbd5e1" font-size="11" text-anchor="end">${last_val:.2f}</text>')

    if n == 1:
        svg.append(
            f'  <text x="{pad_l + plot_w / 2:.1f}" y="{height - 12}" fill="#64748b" font-size="11" text-anchor="middle">'
            "Day 1 baseline recorded — trend lines will build automatically with each daily run</text>"
        )
    else:
        svg.append(
            f'  <text x="{pad_l + plot_w / 2:.1f}" y="{height - 12}" fill="#64748b" font-size="11" text-anchor="middle">'
            "Solid: Nebius AI Cloud On-Demand · Dashed: Vast.ai Verified Spot Median</text>"
        )

    svg.append("</svg>\n")
    svg_path.parent.mkdir(parents=True, exist_ok=True)
    svg_path.write_text("\n".join(svg), encoding="utf-8")


def _fmt_px(val: float | None) -> str:
    return f"${val:.2f}" if val is not None else "—"


def build_markdown(
    nebius: dict[str, dict[str, float | None]],
    runpod: dict[str, dict[str, float | None]],
    vast: dict[str, dict[str, Any]],
    news: list[dict[str, Any]],
    history_rows: list[dict[str, str]],
    now_utc: dt.datetime,
    chart_url: str | None = None,
) -> str:
    hkt = dt.timezone(dt.timedelta(hours=8))
    now_hkt = now_utc.astimezone(hkt)

    lines: list[str] = [
        f"## Cloud GPU Rental Pricing Briefing — {now_hkt.strftime('%Y-%m-%d %H:%M HKT')}",
        "",
    ]

    if chart_url:
        lines.append(f"### Price Trend ({len(history_rows)}d History)")
        lines.append(f"![Cloud GPU Rental Price Trend]({chart_url})")
        lines.append("")

    lines.extend(
        [
            "### Hourly GPU Rental Rates ($/GPU-hr)",
            "| GPU | Nebius On-Demand | Nebius Spot | RunPod Secure | RunPod Comm. | Vast.ai Spot Median (Min) | Vast.ai Avail GPUs |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )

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
    parser.add_argument("--history", default="data/gpu-rent-history.csv", help="CSV history file path")
    parser.add_argument("--chart", default="data/gpu-rent-trend.svg", help="Output SVG trend chart path")
    parser.add_argument("--chart-url", default="", help="Optional raw GitHub URL for embedding the SVG chart")
    args = parser.parse_args()

    now_utc = dt.datetime.now(dt.timezone.utc)
    hkt = dt.timezone(dt.timedelta(hours=8))
    date_str = now_utc.astimezone(hkt).date().isoformat()

    nebius = fetch_nebius_prices()
    runpod = fetch_runpod_prices()
    vast = fetch_vast_spot_prices()
    news = fetch_gpu_pricing_news(limit=5)

    history_rows = update_history_csv(Path(args.history), date_str, nebius, runpod, vast)
    generate_trend_svg(history_rows, Path(args.chart))

    chart_url = args.chart_url.strip() or None
    if chart_url:
        sep = "&" if "?" in chart_url else "?"
        chart_url = f"{chart_url}{sep}v={date_str}"

    md = build_markdown(nebius, runpod, vast, news, history_rows, now_utc, chart_url=chart_url)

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
