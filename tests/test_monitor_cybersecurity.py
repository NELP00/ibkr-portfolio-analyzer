import datetime as dt
import re
import tempfile
import unittest
from pathlib import Path

from scripts import monitor_cybersecurity as mc


class TestMonitorCybersecurity(unittest.TestCase):
    def test_analyze_cisa_kev_batch_adjusted_and_surface(self):
        ref = dt.date(2026, 12, 26)
        vulns = [
            # Same-day Fortinet batch of 3 -> collapses to 1 vendor-day cluster
            {"dateAdded": "2026-12-23", "cveID": "CVE-2026-1001", "vendorProject": "Fortinet", "product": "FortiOS", "knownRansomwareCampaignUse": "Known", "vulnerabilityName": "Auth bypass"},
            {"dateAdded": "2026-12-23", "cveID": "CVE-2026-1002", "vendorProject": "Fortinet", "product": "FortiWeb", "knownRansomwareCampaignUse": "Unknown", "vulnerabilityName": "SQLi"},
            {"dateAdded": "2026-12-23", "cveID": "CVE-2022-0500", "vendorProject": "Fortinet", "product": "FortiProxy", "knownRansomwareCampaignUse": "Unknown", "vulnerabilityName": "Old backlog"},
            {"dateAdded": "2026-12-10", "cveID": "CVE-2026-1003", "vendorProject": "Microsoft", "product": "Windows", "knownRansomwareCampaignUse": "Unknown", "vulnerabilityName": "Priv esc"},
            {"dateAdded": "2026-12-05", "cveID": "CVE-2026-1004", "vendorProject": "Palo Alto Networks", "product": "PAN-OS", "knownRansomwareCampaignUse": "Unknown", "vulnerabilityName": "Cmd inj"},
            {"dateAdded": "2026-11-15", "cveID": "CVE-2026-0900", "vendorProject": "Apache", "product": "Tomcat", "knownRansomwareCampaignUse": "Unknown", "vulnerabilityName": "RCE"},
        ]
        res = mc.analyze_cisa_kev(vulns, ref)
        self.assertEqual(res["count_7d"], 3)
        self.assertEqual(res["count_30d"], 5)
        self.assertEqual(res["clusters_30d"], 3)  # (12-23, fortinet), (12-10, msft), (12-05, panw)
        self.assertEqual(res["fresh_30d"], 4)
        self.assertEqual(res["backlog_30d"], 1)
        self.assertEqual(res["edge_30d"], 4)  # 3 Fortinet + 1 PANW
        self.assertEqual(res["ransom_30d"], 1)
        self.assertEqual(len(res["monthly_series"]), 12)
        tickers = [h["ticker"] for h in res["cyber_vendor_hits"]]
        self.assertIn("FTNT", tickers)
        self.assertIn("PANW", tickers)
        surf_map = {s["ticker"]: s for s in res["vendor_surface"]}
        self.assertEqual(surf_map["FTNT"]["c30"], 3)
        self.assertTrue(surf_map["FTNT"]["covered"])
        self.assertFalse(surf_map["MSFT"]["covered"])

    def test_derive_stock_metrics_and_earnings_flag(self):
        ref = dt.date(2026, 12, 26)
        rec = {
            "price": "200.00",
            "PS": "20.0",
            "evSales": "18.0",
            "PFCF": "80.0",
            "salesQoQ": "25.0%",
            "forwardPE": "50.0",
            "targetPrice": "180.00",
            "operMargin": "12.0%",
            "perf4w": "15.0%",
            "perfYtd": "0.00%",
            "earningsDate": "Nov 02/b",
        }
        d = mc.derive_stock_metrics(rec, ref)
        self.assertEqual(d["fcf_margin"], 25.0)
        self.assertEqual(d["rule40"], 50.0)
        self.assertEqual(d["evs_to_growth"], 0.72)  # 18.0 / 25.0
        self.assertEqual(d["tgt_upside"], -10.0)
        self.assertEqual(d["fwd_eps"], 4.0)
        self.assertTrue(d["ytd_suspect"])
        self.assertIn("(past", d["earnings_label"])

        _, upcoming_lbl = mc.parse_earnings_date("Jan 05/a", ref)
        self.assertIn("in 10d", upcoming_lbl)

    def test_analyze_ransomware_and_sec_parsing(self):
        ref = dt.date(2026, 12, 26)
        recs = [
            {"victim": "Acme", "group": "qilin", "discovered": "2026-12-25T10:00:00Z", "country": "US", "activity": "Healthcare"},
            {"victim": "Acme", "group": "qilin", "discovered": "2026-12-25T12:00:00Z", "country": "US", "activity": "Healthcare"},  # dupe
            {"victim": "Beta", "group": "akira", "discovered": "2026-12-10T10:00:00Z", "country": "DE", "activity": "Manufacturing"},
        ]
        monthly = {f"2026-{m:02d}": 10 for m in range(1, 12)}
        monthly["2025-12"] = 10
        r = mc.analyze_ransomware(recs, monthly, ref)
        self.assertEqual(r["count_30d"], 2)
        self.assertEqual(r["count_7d"], 1)
        self.assertEqual(r["us_share"], 50.0)

        hits = [
            {"_id": "0001-26-0001:primary.htm", "_source": {"items": ["8.01"], "file_date": "2026-12-20", "display_names": ["Voya Financial (VOYA) (CIK 0001535929)"], "adsh": "0001-26-0001", "ciks": ["1535929"], "form": "8-K"}},
            {"_id": "0001-26-0002:ex99_1.htm", "_source": {"items": ["8.01"], "file_date": "2026-12-19", "display_names": ["Noise Corp (NOIS)"], "adsh": "0001-26-0002", "ciks": ["999"], "form": "8-K"}},
            {"_id": "0001-26-0003:item105.htm", "_source": {"items": ["1.05"], "file_date": "2026-12-08", "display_names": ["IBOC Corp (IBOC) (CIK 0000315709)"], "adsh": "0001-26-0003", "ciks": ["315709"], "form": "8-K"}},
        ]
        p801 = mc.parse_sec_hits(hits, "8.01")
        self.assertEqual(len(p801), 1)
        self.assertEqual(p801[0]["ticker"], "VOYA")
        p105 = mc.parse_sec_hits(hits, "1.05")
        self.assertEqual(len(p105), 1)
        self.assertEqual(p105[0]["ticker"], "IBOC")

    def test_revisions_and_pm_scorecard(self):
        ref = dt.date(2026, 12, 26)
        rows = [
            {"date": "2026-11-20", "ticker": "CRWD", "fwd_eps": "4.0000", "target": "250.0"},
            {"date": "2026-12-26", "ticker": "CRWD", "fwd_eps": "4.4000", "target": "275.0"},
        ]
        rev = mc.compute_revisions(rows, ref, lookback_days=28)
        self.assertEqual(rev["CRWD"]["fwd_eps_chg"], 10.0)
        self.assertEqual(rev["CRWD"]["target_chg"], 10.0)

        sc = mc.build_pm_scorecard({
            "cibr_vs_igv_1m": 10.0, "cibr_sma200": 20.0, "cibr_sma50": 18.0,
            "breadth_50": 100.0, "breadth_200": 100.0, "med_growth": 20.0, "med_rule40": 45.0,
            "med_evs_to_growth": 0.9, "med_ps": 13.0, "med_tgt_upside": -8.0, "n_above_target": 12, "n_with_target": 14,
            "med_rsi": 68.0, "pct_rsi_70": 35.0, "kev_cluster_velocity": 1.6, "ransom_velocity": 1.8,
            "med_rev_chg": None, "real_10y": 2.87, "real_10y_chg_4w": 0.25, "positioning_regime": "FRAGILE / TRIGGER CLIFF",
        })
        self.assertIn("NEUTRAL", sc["call"])

    def test_classify_cyber_regime(self):
        r1, _ = mc.classify_cyber_regime(26.3, 16.3, 24.0, 14.5, 71.0, 1.4, 2.87)
        self.assertEqual(r1, "PARABOLIC / CROWDED BREAKOUT")

        r2, _ = mc.classify_cyber_regime(9.5, 6.0, 8.0, 10.5, 58.0, 1.0, 2.10)
        self.assertEqual(r2, "AI-SAFE-HAVEN LEADERSHIP")

        r3, _ = mc.classify_cyber_regime(-6.0, -7.0, -4.0, 9.0, 38.0, 1.0, 2.60)
        self.assertEqual(r3, "MULTIPLE COMPRESSION / RISK-OFF")

        r4, _ = mc.classify_cyber_regime(2.0, 1.0, 3.0, 9.5, 52.0, 1.60, 2.00)
        self.assertEqual(r4, "BREACH-DRIVEN DEMAND SPIKE")

    def test_build_markdown_dashboard_contract_and_svg(self):
        etfs = {
            "CIBR": {"price": "119.20", "perf1w": "6.81%", "perf4w": "26.32%", "perfYtd": "66.83%", "sma20": "9.0%", "sma50": "15.0%", "sma200": "25.0%", "rsi": "74.0", "volatility4w": "3.2%"},
            "HACK": {"price": "153.05", "perf1w": "7.52%", "perf4w": "28.19%", "perfYtd": "90.43%", "sma50": "16.0%", "sma200": "30.0%", "rsi": "75.0"},
            "BUG": {"price": "61.36", "perf1w": "8.33%", "perf4w": "30.41%", "perfYtd": "101.44%", "sma50": "18.0%", "sma200": "35.0%", "rsi": "76.0"},
            "IGV": {"price": "104.87", "perf1w": "3.63%", "perf4w": "9.98%", "perfYtd": "-0.78%", "sma50": "4.0%", "sma200": "1.0%", "rsi": "58.0"},
            "QQQ": {"price": "680.84", "perf1w": "2.02%", "perf4w": "6.70%", "perfYtd": "10.83%", "sma50": "1.2%", "sma200": "-1.1%", "rsi": "55.0"},
        }
        stocks = {
            "CRWD": {"marketCap": "267.58B", "price": "259.64", "perf4w": "28.0%", "perfYtd": "80.0%", "sma50": "10.0%", "sma200": "30.0%", "PS": "24.5", "evSales": "23.8", "forwardPE": "157.6", "PFCF": "95.0", "salesQoQ": "28.0%", "targetPrice": "250.0", "grossMargin": "75.4%", "operMargin": "-0.5%", "shortInterestShare": "2.4%", "rsi": "72.0", "earningsDate": "Nov 23/b"},
            "PANW": {"marketCap": "145.0B", "price": "210.00", "perf4w": "18.0%", "perfYtd": "45.0%", "sma50": "12.0%", "sma200": "15.0%", "PS": "15.0", "evSales": "14.5", "forwardPE": "55.0", "PFCF": "40.0", "salesQoQ": "22.0%", "targetPrice": "200.0", "grossMargin": "74.0%", "operMargin": "13.0%", "shortInterestShare": "3.1%", "rsi": "66.0", "earningsDate": "Nov 20/a"},
        }
        kev = mc.analyze_cisa_kev(
            [{"dateAdded": "2026-12-23", "cveID": "CVE-2026-1001", "vendorProject": "Fortinet", "product": "FortiOS", "knownRansomwareCampaignUse": "Known", "vulnerabilityName": "Bypass"}],
            dt.date(2026, 12, 26),
        )
        kev["released"] = "2026-12-23"
        ransomware = {
            "count_30d": 1200, "count_7d": 300, "avg_monthly_12m": 800.0, "baseline_months": 12,
            "velocity": 1.52, "us_share": 42.0, "top_groups": [("qilin", 100)], "top_sectors": [("Healthcare", 150)],
            "monthly_series": [("2026-11", 900), ("2026-12", 1200)],
        }
        sec = {
            "item105": [{"date": "2026-12-08", "company": "INTERNATIONAL BANCSHARES CORP", "ticker": "IBOC", "form": "8-K", "item": "1.05", "url": "https://www.sec.gov/example"}],
            "item801": [{"date": "2026-12-21", "company": "Voya Financial", "ticker": "VOYA", "form": "8-K", "item": "8.01", "url": "https://www.sec.gov/example2"}],
        }
        md, hist = mc.build_markdown(
            etfs, stocks, kev, sec, {"us10y": 5.04, "real_10y": 2.87, "real_10y_chg_4w": 0.14}, [],
            dt.datetime(2026, 12, 26, 12, 0, tzinfo=dt.timezone.utc),
            chart_url="https://example.com/cybersecurity-trend.svg",
            ransomware=ransomware,
            positioning={"regime": "FRAGILE / TRIGGER CLIFF"},
        )
        # Verify web/server.js extractSummaryMetrics regex contract
        self.assertRegex(md, r"\*\*Theme Regime:\s*`([^`]+)`\*\*")
        self.assertRegex(md, r"`CIBR`\s+\*\*([+-]?[\d.]+%)\*\*\s+1M")
        self.assertRegex(md, r"vs\s+`IGV`\s+\*\*([+-]?[\d.]+%)\*\*\s+1M")
        self.assertRegex(md, r"\*\*30D:\s*(\d+)\*\*")
        self.assertRegex(md, r"Median P/S\s+\*\*([\d.]+x)\*\*")
        self.assertIn("PM Decision Scorecard", md)
        self.assertIn("Vendor Attack-Surface Risk", md)
        self.assertIn("Coverage Boundary", md)
        self.assertEqual(hist["regime"], "PARABOLIC / CROWDED BREAKOUT")
        self.assertEqual(hist["sec_105_30d"], "1")
        self.assertEqual(hist["sec_801_30d"], "1")

        with tempfile.TemporaryDirectory() as tmp:
            svg_p = Path(tmp) / "cyber.svg"
            mc.render_cyber_svg(kev, etfs, svg_p, ransomware=ransomware)
            txt = svg_p.read_text(encoding="utf-8")
            self.assertIn("<svg", txt)
            self.assertIn("CISA KEV Known-Exploited CVEs", txt)
            self.assertIn("Theme Relative Strength", txt)
            self.assertIn("Ransomware leak-site victims", txt)


if __name__ == "__main__":
    unittest.main()
