import datetime as dt
import tempfile
import unittest
from pathlib import Path

from scripts import monitor_fedwatch as mf


class TestMonitorFedwatch(unittest.TestCase):
    def test_curve_move_and_rates_regime_classification(self):
        self.assertIn("Bear Steepener", mf.classify_curve_move(10.0, 22.0))
        self.assertIn("Bear Flattener", mf.classify_curve_move(25.0, 12.0))
        self.assertIn("Bull Steepener", mf.classify_curve_move(-24.0, -10.0))

        r1, _ = mf.classify_rates_regime(5.04, 2.87, 2.17, 2.18, 46.0, 20.0)
        self.assertEqual(r1, "REAL-RATE SHOCK (5%+ UST)")

        r2, _ = mf.classify_rates_regime(4.80, 2.10, 2.70, 2.72, 25.0, 15.0)
        self.assertEqual(r2, "INFLATION UNANCHORING")

        r3, _ = mf.classify_rates_regime(4.20, 1.85, 2.35, 2.35, -75.0, -18.0)
        self.assertEqual(r3, "EASING / CUT CYCLE")

        r4, _ = mf.classify_rates_regime(4.10, 1.80, 2.30, 2.28, -10.0, 2.0)
        self.assertEqual(r4, "GOLDILOCKS / CONSTRUCTIVE")

    def test_build_markdown_v2_and_svg(self):
        meetings = [
            {
                "label": "Jan 2027",
                "probs": {"C26": 0.5, "C25": 0.5, "H0": 11.2, "H25": 86.3, "H26": 1.5},
                "base_case": "Hike 25bp (86%)",
                "expected_bps": 22.0,
                "liquidity_tag": "Liquid (168k OI)",
            },
            {
                "label": "Mar 2027",
                "probs": {"C26": 1.5, "C25": 3.0, "H0": 34.2, "H25": 60.9, "H26": 0.5},
                "base_case": "Hike 25bp (61%)",
                "expected_bps": 14.0,
                "liquidity_tag": "Mod (45k OI)",
            },
        ]
        series_60d = [
            {"date": "2026-12-22", "us2y": 4.80, "us5y": 4.82, "us10y": 4.99, "us30y": 5.38, "spread_2s10s_bp": 19.0, "real_5y": 2.65, "real_10y": 2.82, "real_30y": 3.22, "be_5y": 2.17, "be_10y": 2.17, "fwd_5y5y": 2.17},
            {"date": "2026-12-23", "us2y": 4.83, "us5y": 4.84, "us10y": 5.02, "us30y": 5.41, "spread_2s10s_bp": 19.0, "real_5y": 2.68, "real_10y": 2.85, "real_30y": 3.25, "be_5y": 2.16, "be_10y": 2.17, "fwd_5y5y": 2.18},
            {"date": "2026-12-24", "us2y": 4.85, "us5y": 4.86, "us10y": 5.04, "us30y": 5.43, "spread_2s10s_bp": 19.0, "real_5y": 2.70, "real_10y": 2.87, "real_30y": 3.27, "be_5y": 2.16, "be_10y": 2.17, "fwd_5y5y": 2.18},
        ]
        treasury = {
            "date": "12/24/2026",
            "iso_date": "2026-12-24",
            "yields": {
                "1 Mo": {"cur": 4.35, "wow_bps": 4.0, "mom_bps": 10.0},
                "3 Mo": {"cur": 4.46, "wow_bps": 6.0, "mom_bps": 12.0},
                "1 Yr": {"cur": 4.70, "wow_bps": 5.0, "mom_bps": 18.0},
                "2 Yr": {"cur": 4.85, "wow_bps": 4.0, "mom_bps": 20.0},
                "5 Yr": {"cur": 4.86, "wow_bps": 4.0, "mom_bps": 24.0, "real_cur": 2.70, "real_mom_bps": 20.0, "be_cur": 2.16, "be_mom_bps": 4.0},
                "10 Yr": {"cur": 5.04, "wow_bps": 5.0, "mom_bps": 30.0, "real_cur": 2.87, "real_mom_bps": 28.0, "be_cur": 2.17, "be_mom_bps": 2.0},
                "30 Yr": {"cur": 5.43, "wow_bps": 5.0, "mom_bps": 32.0, "real_cur": 3.27, "real_mom_bps": 30.0, "be_cur": 2.16, "be_mom_bps": 2.0},
            },
            "spread_2s10s": 19.0,
            "spread_3m10y": 58.0,
            "spread_5s30s": 57.0,
            "fwd_5y5y": 2.18,
            "curve_move_1w": "Parallel Bear Selloff",
            "curve_move_1m": "Bear Steepener (Term-Premium / Fiscal Selloff)",
            "series_60d": series_60d,
        }
        plumbing = {
            "effr": 4.14, "target_low": 4.00, "target_high": 4.25,
            "sofr": 4.19, "sofr_p99": 4.27, "sofr_effr_spread_bp": 5.0, "rrp_bn": 0.85,
        }
        tape = {
            "MBB": {"price": "91.00", "perf1w": "-0.3%", "perf4w": "-1.5%", "perfYtd": "-5.0%", "sma200": "-2.5%", "volatility4w": "0.50%"},
            "TLT": {"price": "79.67", "perf1w": "-1.1%", "perf4w": "-2.2%", "perfYtd": "-8.6%", "sma200": "-4.2%", "volatility4w": "0.64%"},
            "RKT": {"price": "12.50", "perf1w": "-2.0%", "perf4w": "-8.0%", "perfYtd": "-15.0%", "sma200": "-12.0%", "volatility4w": "3.20%"},
        }
        md, overlay = mf.build_markdown(
            meetings, treasury, [], dt.datetime(2026, 12, 26, 12, 0, tzinfo=dt.timezone.utc),
            plumbing=plumbing, tape=tape, chart_url="https://example.com/fedwatch-trend.svg",
        )
        self.assertIn("**Rates Regime: `REAL-RATE SHOCK (5%+ UST)`**", md)
        self.assertIn("Nominal **5.04%** = Real **2.87%** + BE **2.17%**", md)
        self.assertIn("ON RRP **$0.85B**", md)
        self.assertIn("RRP buffer drained", md)
        self.assertIn("Portfolio Rates-Transmission Tape", md)
        self.assertEqual(overlay["regime"], "REAL-RATE SHOCK (5%+ UST)")

        with tempfile.TemporaryDirectory() as tmp:
            svg_p = Path(tmp) / "fedwatch.svg"
            mf.render_rates_svg(series_60d, svg_p)
            svg_txt = svg_p.read_text(encoding="utf-8")
            self.assertIn("<svg", svg_txt)
            self.assertIn("10Y Real (2.87%)", svg_txt)
            self.assertIn("10Y BE (2.17%)", svg_txt)


if __name__ == "__main__":
    unittest.main()
