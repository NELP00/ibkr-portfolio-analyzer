#!/usr/bin/env python3
"""Unit tests for scripts/monitor_positioning.py."""

from __future__ import annotations

import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import monitor_positioning as mp


class TestMonitorPositioning(unittest.TestCase):
    def test_cta_metrics_and_flip_triggers(self) -> None:
        m = mp.compute_cta_metrics(
            {
                "Price": "100.00",
                "SMA20": "2.00%",
                "SMA50": "5.00%",
                "SMA200": "10.00%",
                "Volatility": "1.00% 1.20%",
            }
        )
        self.assertGreater(m["cta_score"], 50)
        self.assertAlmostEqual(m["triggers"]["dma20"], 100.0 / 1.02, places=2)
        self.assertAlmostEqual(m["triggers"]["dma50"], 100.0 / 1.05, places=2)
        self.assertIsNotNone(m["rv_1m_est"])

    def test_regime_classification(self) -> None:
        r_flush, _ = mp.classify_positioning_regime(26.5, 1.06, -40, 45.0, 20.0)
        self.assertEqual(r_flush, "MECHANICAL FLUSH")

        r_crowded, _ = mp.classify_positioning_regime(11.5, 0.82, 80, 125.0, 92.0)
        self.assertEqual(r_crowded, "CROWDED / AIR-POCKET")

        r_asym, _ = mp.classify_positioning_regime(14.8, 0.79, 25, 85.0, 18.0)
        self.assertEqual(r_asym, "ASYMMETRIC LONG")

    def test_build_markdown_and_svg(self) -> None:
        vix = [("2026-12-23", 15.2), ("2026-12-24", 14.82)]
        vix3m = [("2026-12-23", 18.9), ("2026-12-24", 18.71)]
        cta_rows = [
            {
                "ticker": "SPY",
                "label": "S&P 500",
                "pos": {
                    "Price": "740.23",
                    "SMA20": "2.46%",
                    "SMA50": "0.22%",
                    "SMA200": "0.43%",
                    "Volatility": "0.98% 1.45%",
                    "Perf Week": "2.93%",
                    "Perf Month": "2.98%",
                    "Perf YTD": "8.55%",
                },
                "metrics": mp.compute_cta_metrics(
                    {
                        "Price": "740.23",
                        "SMA20": "2.46%",
                        "SMA50": "0.22%",
                        "SMA200": "0.43%",
                        "Volatility": "0.98% 1.45%",
                    }
                ),
            }
        ]
        cot_rows = [
            {
                "code": "13874A",
                "symbol": "ES",
                "name": "S&P 500 E-Mini",
                "date": "2026-12-21",
                "lev_net": -376183,
                "lev_wow": 12400,
                "lev_pct_oi": -20.1,
                "lev_52w_pct": 18.0,
                "am_net": 899685,
                "oi": 1873642,
            }
        ]
        md, hist_row = mp.build_markdown(
            vix_series=vix,
            vix3m_series=vix3m,
            cta_rows=cta_rows,
            cot_rows=cot_rows,
            now_utc=dt.datetime(2026, 12, 26, 10, 0, tzinfo=dt.timezone.utc),
            chart_url="https://raw.githubusercontent.com/NELP00/daily-market-monitors/main/data/positioning-trend.svg",
        )
        self.assertIn("**Positioning Regime: `ASYMMETRIC LONG`**", md)
        self.assertIn("VIX **14.82**", md)
        self.assertIn("`ES`", md)
        self.assertEqual(hist_row["regime"], "ASYMMETRIC LONG")

        with tempfile.TemporaryDirectory() as tmp:
            svg_path = Path(tmp) / "positioning-trend.svg"
            mp.render_vix_term_svg(vix, vix3m, svg_path)
            self.assertTrue(svg_path.exists())
            self.assertIn("<svg", svg_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
