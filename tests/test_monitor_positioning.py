import datetime as dt
import tempfile
import unittest
from pathlib import Path

from scripts import monitor_positioning as mp


class TestMonitorPositioning(unittest.TestCase):
    def test_cta_metrics_flip_triggers_and_cliff_detection(self):
        pos = {
            "Price": "740.23",
            "SMA20": "2.46%",
            "SMA50": "0.22%",
            "SMA200": "0.43%",
            "Volatility": "0.98% 1.45%",
            "Rel Volume": "0.29",
            "Perf Week": "2.93%",
            "Perf Month": "2.98%",
            "Perf YTD": "8.55%",
        }
        m = mp.compute_cta_metrics(pos)
        self.assertAlmostEqual(m["triggers"]["dma20"], 740.23 / 1.0246, places=2)
        self.assertAlmostEqual(m["triggers"]["dma50"], 740.23 / 1.0022, places=2)
        self.assertAlmostEqual(m["triggers"]["dma200"], 740.23 / 1.0043, places=2)
        self.assertGreater(m["cta_score"], 0)
        self.assertLess(m["rv_1w_est"], m["rv_1m_est"])
        self.assertEqual(len(m["cliff_flags"]), 2)
        self.assertAlmostEqual(m["rel_vol"], 0.29, places=2)

    def test_vol_control_flow_and_shock_matrix(self):
        flow, _ = mp.compute_vol_control_flow(9.3, 13.8, 0.792)
        self.assertEqual(flow, "MECHANICAL BUYING")
        flow_sell, _ = mp.compute_vol_control_flow(18.0, 12.0, 0.90)
        self.assertEqual(flow_sell, "FORCED SELLING")

        cta_rows = [
            {
                "ticker": "SPY",
                "label": "S&P 500",
                "pos": {"Price": "740.23", "SMA20": "2.46%", "SMA50": "0.22%", "SMA200": "0.43%"},
                "metrics": mp.compute_cta_metrics({"Price": "740.23", "SMA20": "2.46%", "SMA50": "0.22%", "SMA200": "0.43%"}),
            },
            {
                "ticker": "QQQ",
                "label": "Nasdaq-100",
                "pos": {"Price": "680.84", "SMA20": "3.62%", "SMA50": "1.19%", "SMA200": "-1.12%"},
                "metrics": mp.compute_cta_metrics({"Price": "680.84", "SMA20": "3.62%", "SMA50": "1.19%", "SMA200": "-1.12%"}),
            },
        ]
        matrix = mp.compute_cta_shock_matrix(cta_rows)
        self.assertEqual(len(matrix), 4)
        down_15 = next(r for r in matrix if "-1.5%" in r["scenario"])
        self.assertIn("SPY breaks 50D", down_15["flips"])
        self.assertIn("SPY breaks 200D", down_15["flips"])
        up_2 = next(r for r in matrix if "+2.0%" in r["scenario"])
        self.assertIn("QQQ reclaims 200D", up_2["flips"])

    def test_regime_classification_and_calendar(self):
        r1, _ = mp.classify_positioning_regime(27.0, 1.05, -45, 50.0, 30.0)
        self.assertEqual(r1, "MECHANICAL FLUSH")
        r2, _ = mp.classify_positioning_regime(12.0, 0.82, 75, 120.0, 88.0)
        self.assertEqual(r2, "CROWDED / AIR-POCKET")
        r3, _ = mp.classify_positioning_regime(14.8, 0.79, -4, 71.0, 44.0, skew=152.4, has_trigger_cliff=True, factor_stress=True)
        self.assertEqual(r3, "FRAGILE / TRIGGER CLIFF")
        r4, _ = mp.classify_positioning_regime(15.0, 0.85, 35, 85.0, 22.0, skew=132.0, has_trigger_cliff=False, factor_stress=False)
        self.assertEqual(r4, "ASYMMETRIC LONG")

        self.assertTrue(mp.is_quarterly_roll_date("2026-12-21"))
        self.assertFalse(mp.is_quarterly_roll_date("2026-11-10"))
        cal = mp.compute_mechanical_calendar(dt.date(2026, 12, 26), spy_rel_vol=0.29)
        titles = [t for t, _ in cal]
        self.assertIn("Quarter/Year-End Rebalance", titles)
        self.assertIn("Buyback Blackout Window", titles)
        self.assertIn("Thin Liquidity Tape", titles)

    def test_build_markdown_v2_and_svg(self):
        vix = [("2026-12-22", 18.0), ("2026-12-23", 16.0), ("2026-12-24", 14.82)]
        vix3m = [("2026-12-22", 19.5), ("2026-12-23", 19.0), ("2026-12-24", 18.71)]
        vix9d = [("2026-12-22", 16.0), ("2026-12-23", 13.5), ("2026-12-24", 11.71)]
        vvix = [("2026-12-24", 79.12)]
        skew = [("2026-12-24", 152.37)]
        spy_pos = {
            "Price": "740.23", "SMA20": "2.46%", "SMA50": "0.22%", "SMA200": "0.43%",
            "Volatility": "0.98% 1.45%", "Rel Volume": "0.29",
            "Perf Week": "2.93%", "Perf Month": "2.98%", "Perf YTD": "8.55%",
        }
        smh_pos = {
            "Price": "448.65", "SMA20": "1.39%", "SMA50": "-5.94%", "SMA200": "-15.24%",
            "Volatility": "2.79% 3.71%", "Perf Week": "-4.19%", "Perf Month": "5.13%", "Perf YTD": "20.0%",
        }
        cta_rows = [{"ticker": "SPY", "label": "S&P 500", "pos": spy_pos, "metrics": mp.compute_cta_metrics(spy_pos)}]
        factor_rows = [{"ticker": "SMH", "label": "Semiconductors", "role": "AI Beta", "pos": smh_pos, "metrics": mp.compute_cta_metrics(smh_pos)}]
        cot_rows = [
            {
                "symbol": "ES", "name": "S&P 500 E-Mini", "date": "2026-12-21",
                "lev_net": -376183, "lev_wow": -199899, "lev_4w": -120000,
                "lev_pct_oi": -20.1, "lev_52w_pct": 44.0, "am_net": 899685,
                "caveat": "Index hedge/arb vs Asset Mgr long; Roll-week WoW noise",
            }
        ]
        md, hist = mp.build_markdown(
            vix, vix3m, cta_rows, cot_rows,
            dt.datetime(2026, 12, 26, 11, 0, tzinfo=dt.timezone.utc),
            chart_url="https://example.com/positioning-trend.svg",
            vix9d_series=vix9d, vvix_series=vvix, skew_series=skew, factor_rows=factor_rows,
        )
        self.assertIn("**Positioning Regime: `FRAGILE / TRIGGER CLIFF`**", md)
        self.assertIn("SKEW **152.4**", md)
        self.assertIn("MECHANICAL BUYING", md)
        self.assertIn("1-Week Equity CTA Flow Scenarios", md)
        self.assertIn("Factor Crowding, Market Breadth & Macro Liquidity Tape", md)
        self.assertIn("Mechanical Flow Calendar", md)
        self.assertEqual(hist["regime"], "FRAGILE / TRIGGER CLIFF")
        self.assertEqual(hist["vol_ctrl_flow"], "MECHANICAL BUYING")

        with tempfile.TemporaryDirectory() as tmp:
            svg_path = Path(tmp) / "trend.svg"
            mp.render_vix_term_svg(vix, vix3m, svg_path, vix9d_series=vix9d)
            svg_txt = svg_path.read_text(encoding="utf-8")
            self.assertIn("<svg", svg_txt)
            self.assertIn("VIX9D (11.71)", svg_txt)


if __name__ == "__main__":
    unittest.main()
