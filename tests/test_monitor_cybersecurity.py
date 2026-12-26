import datetime as dt
import tempfile
import unittest
from pathlib import Path

from scripts import monitor_cybersecurity as mc


class TestMonitorCybersecurity(unittest.TestCase):
    def test_analyze_cisa_kev_velocity_and_vendor_hits(self):
        ref = dt.date(2026, 12, 26)
        vulns = [
            {"dateAdded": "2026-12-23", "cveID": "CVE-2026-1001", "vendorProject": "Fortinet", "product": "FortiOS", "knownRansomwareCampaignUse": "Known", "vulnerabilityName": "Auth bypass"},
            {"dateAdded": "2026-12-10", "cveID": "CVE-2026-1002", "vendorProject": "Microsoft", "product": "Windows", "knownRansomwareCampaignUse": "Unknown", "vulnerabilityName": "Priv esc"},
            {"dateAdded": "2026-12-05", "cveID": "CVE-2026-1003", "vendorProject": "Palo Alto Networks", "product": "PAN-OS", "knownRansomwareCampaignUse": "Unknown", "vulnerabilityName": "Cmd inj"},
            {"dateAdded": "2026-11-15", "cveID": "CVE-2026-0900", "vendorProject": "Apache", "product": "Tomcat", "knownRansomwareCampaignUse": "Unknown", "vulnerabilityName": "RCE"},
        ]
        res = mc.analyze_cisa_kev(vulns, ref)
        self.assertEqual(res["count_7d"], 1)
        self.assertEqual(res["count_30d"], 3)
        self.assertEqual(res["ransom_30d"], 1)
        self.assertEqual(len(res["monthly_series"]), 12)
        tickers = [h["ticker"] for h in res["cyber_vendor_hits"]]
        self.assertIn("FTNT", tickers)
        self.assertIn("PANW", tickers)

    def test_classify_cyber_regime(self):
        r1, _ = mc.classify_cyber_regime(26.3, 16.3, 24.0, 14.5, 71.0, 1.4, 2.87)
        self.assertEqual(r1, "PARABOLIC / CROWDED BREAKOUT")

        r2, _ = mc.classify_cyber_regime(9.5, 6.0, 8.0, 10.5, 58.0, 1.0, 2.10)
        self.assertEqual(r2, "AI-SAFE-HAVEN LEADERSHIP")

        r3, _ = mc.classify_cyber_regime(-6.0, -7.0, -4.0, 9.0, 38.0, 1.0, 2.60)
        self.assertEqual(r3, "MULTIPLE COMPRESSION / RISK-OFF")

        r4, _ = mc.classify_cyber_regime(2.0, 1.0, 3.0, 9.5, 52.0, 1.60, 2.00)
        self.assertEqual(r4, "BREACH-DRIVEN DEMAND SPIKE")

    def test_build_markdown_and_svg(self):
        etfs = {
            "CIBR": {"price": "119.20", "perf1w": "6.81%", "perf4w": "26.32%", "perfYtd": "66.83%", "sma50": "15.0%", "sma200": "25.0%", "rsi": "74.0"},
            "HACK": {"price": "153.05", "perf1w": "7.52%", "perf4w": "28.19%", "perfYtd": "90.43%", "sma50": "16.0%", "sma200": "30.0%", "rsi": "75.0"},
            "BUG": {"price": "61.36", "perf1w": "8.33%", "perf4w": "30.41%", "perfYtd": "101.44%", "sma50": "18.0%", "sma200": "35.0%", "rsi": "76.0"},
            "IGV": {"price": "104.87", "perf1w": "3.63%", "perf4w": "9.98%", "perfYtd": "-0.78%", "sma50": "4.0%", "sma200": "1.0%", "rsi": "58.0"},
            "QQQ": {"price": "680.84", "perf1w": "2.02%", "perf4w": "6.70%", "perfYtd": "10.83%", "sma50": "1.2%", "sma200": "-1.1%", "rsi": "55.0"},
        }
        stocks = {
            "CRWD": {"marketCap": "267.58B", "price": "259.64", "perf4w": "28.0%", "perfYtd": "80.0%", "sma200": "30.0%", "PS": "24.5", "forwardPE": "157.6", "PFCF": "95.0", "grossMargin": "75.4%", "operMargin": "-0.5%", "shortInterestShare": "2.4%", "rsi": "72.0", "earningsDate": "Nov 23/b"},
            "PANW": {"marketCap": "145.0B", "price": "210.00", "perf4w": "18.0%", "perfYtd": "45.0%", "sma200": "15.0%", "PS": "15.0", "forwardPE": "55.0", "PFCF": "40.0", "grossMargin": "74.0%", "operMargin": "13.0%", "shortInterestShare": "3.1%", "rsi": "66.0", "earningsDate": "Nov 20/a"},
        }
        kev = mc.analyze_cisa_kev(
            [{"dateAdded": "2026-12-23", "cveID": "CVE-2026-1001", "vendorProject": "Fortinet", "product": "FortiOS", "knownRansomwareCampaignUse": "Known", "vulnerabilityName": "Bypass"}],
            dt.date(2026, 12, 26),
        )
        kev["released"] = "2026-12-23"
        breaches = [{"date": "2026-12-08", "company": "INTERNATIONAL BANCSHARES CORP", "form": "8-K", "url": "https://www.sec.gov/example"}]
        md, hist = mc.build_markdown(
            etfs, stocks, kev, breaches, {"us10y": 5.04, "real_10y": 2.87}, [],
            dt.datetime(2026, 12, 26, 12, 0, tzinfo=dt.timezone.utc),
            chart_url="https://example.com/cybersecurity-trend.svg",
        )
        self.assertIn("**Theme Regime: `PARABOLIC / CROWDED BREAKOUT`**", md)
        self.assertIn("CISA KEV Threat Velocity", md)
        self.assertIn("SEC Form 8-K Item 1.05", md)
        self.assertIn("Sub-Sector Dispersion", md)
        self.assertEqual(hist["regime"], "PARABOLIC / CROWDED BREAKOUT")
        self.assertEqual(hist["sec_105_30d"], "1")

        with tempfile.TemporaryDirectory() as tmp:
            svg_p = Path(tmp) / "cyber.svg"
            mc.render_cyber_svg(kev, etfs, svg_p)
            txt = svg_p.read_text(encoding="utf-8")
            self.assertIn("<svg", txt)
            self.assertIn("CISA KEV Actively Exploited Zero-Days", txt)
            self.assertIn("Theme Relative Strength", txt)


if __name__ == "__main__":
    unittest.main()
