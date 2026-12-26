import unittest

from scripts import monitor_ai_credit as mac


class TestMonitorAiCredit(unittest.TestCase):
    def test_classify_regime_trend_and_contagion(self):
        r1, _ = mac.classify_regime(356.5, 1154.4, orcl_1w=-7.0, crwv_1w=-39.8, hyp_5y_bp=54.4, orcl_5s10s=37.4)
        self.assertEqual(r1, "ELEVATED (TIGHTENING)")

        r2, _ = mac.classify_regime(360.0, 1180.0, orcl_1w=12.0, crwv_1w=40.0, hyp_5y_bp=58.0, orcl_5s10s=30.0)
        self.assertEqual(r2, "ELEVATED (WIDENING)")

        r3, _ = mac.classify_regime(340.0, 1100.0, hyp_5y_bp=92.0)
        self.assertEqual(r3, "HYPERSCALER CONTAGION")

        r4, _ = mac.classify_regime(350.0, 1100.0, orcl_5s10s=-5.0)
        self.assertEqual(r4, "ACUTE STRESS")

        r5, _ = mac.classify_regime(260.0, 880.0, hyp_5y_bp=48.0, orcl_5s10s=40.0)
        self.assertEqual(r5, "NORMALIZING")

    def test_trace_odd_lot_quality_detector(self):
        calm = {
            "2026-12-21": {"g_spread_bp": 60.0},
            "2026-12-22": {"g_spread_bp": 62.0},
            "2026-12-23": {"g_spread_bp": 59.0},
        }
        med, spike = mac.compute_trace_quality(calm, is_hy=False)
        self.assertAlmostEqual(med, 60.0)
        self.assertFalse(spike)

        noisy_ig = {
            "2026-12-21": {"g_spread_bp": 60.0},
            "2026-12-22": {"g_spread_bp": 61.0},
            "2026-12-23": {"g_spread_bp": 28.0},
        }
        _, spike_ig = mac.compute_trace_quality(noisy_ig, is_hy=False)
        self.assertTrue(spike_ig)

    def test_credit_equity_divergence_and_markdown_v2(self):
        div = mac.evaluate_credit_equity_divergence("CRWV", 33.9, 1154.4, 81.0, -39.8)
        self.assertIn("DIVERGENCE", div)

        def _mk_cds(spread: float, trades: int = 0):
            return {
                "daily": {"2026-12-23": {"date": "2026-12-23", "spread_bp": spread, "change_bp": 0.0, "trades": trades}},
                "sorted_dates": ["2026-12-23"],
                "latest": {"date": "2026-12-23", "spread_bp": spread, "change_bp": 0.0, "trades": trades},
            }

        series_map = {
            "ORCL": _mk_cds(356.5, 0),
            "CRWV": _mk_cds(1154.4, 1),
            "META": _mk_cds(106.0, 2),
            "GOOG": _mk_cds(84.0, 1),
            "AMZN": _mk_cds(83.0, 1),
            "MSFT": _mk_cds(43.5, 1),
            "F": _mk_cds(173.8, 0),
        }
        peers = [
            {"ticker": "CRWV", "name": "CoreWeave", "sector": "Neocloud", "spread_bp": 1154.4, "chg_1w": -39.8, "chg_1m": -178.0},
            {"ticker": "ORCL", "name": "Oracle", "sector": "AI Cloud / DB", "spread_bp": 356.5, "chg_1w": -7.0, "chg_1m": -4.7},
        ]
        bond_data = {
            "latest_date": "2026-12-23",
            "ust_latest_date": "2026-12-24",
            "all_dates": ["2026-12-23"],
            "bonds_5y": {
                "CRWV": {"name": "CoreWeave", "rating": "B1 / B", "label": "9.75% Oct '31", "note": "144A", "latest": {"date": "2026-12-23", "price": 81.0, "ytm_pct": 15.52, "g_spread_bp": 1065.1}, "chg_1w": -87.2, "med_3d_bp": 1065.1, "odd_lot_flag": False, "daily": {"2026-12-23": {"g_spread_bp": 1065.1}}},
                "ORCL": {"name": "Oracle", "rating": "Baa2 / BBB-", "label": "7.45% Nov '31", "note": "Sr Unsec", "latest": {"date": "2026-12-23", "price": 97.75, "ytm_pct": 8.01, "g_spread_bp": 314.1}, "chg_1w": -27.1, "med_3d_bp": 308.1, "odd_lot_flag": False, "daily": {"2026-12-23": {"g_spread_bp": 314.1}}},
                "META": {"name": "Meta", "rating": "Aa3 / AA-", "label": "5.85% Nov '31", "note": "", "latest": {"date": "2026-12-23", "price": 100.73, "ytm_pct": 5.67, "g_spread_bp": 80.1}, "chg_1w": -14.1, "med_3d_bp": 75.1, "odd_lot_flag": False, "daily": {"2026-12-23": {"g_spread_bp": 80.1}}},
                "AMZN": {"name": "Amazon", "rating": "A1 / AA", "label": "4.80% Jul '31", "note": "", "latest": {"date": "2026-12-23", "price": 97.37, "ytm_pct": 5.46, "g_spread_bp": 59.2}, "chg_1w": 8.6, "med_3d_bp": 60.2, "odd_lot_flag": False, "daily": {"2026-12-23": {"g_spread_bp": 59.2}}},
                "GOOG": {"name": "Alphabet", "rating": "Aa2 / AA+", "label": "4.875% Aug '31", "note": "", "latest": {"date": "2026-12-23", "price": 98.1, "ytm_pct": 5.34, "g_spread_bp": 47.2}, "chg_1w": -2.3, "med_3d_bp": 49.2, "odd_lot_flag": False, "daily": {"2026-12-23": {"g_spread_bp": 47.2}}},
                "MSFT": {"name": "Microsoft", "rating": "Aaa / AAA", "label": "5.20% Nov '31", "note": "", "latest": {"date": "2026-12-23", "price": 100.05, "ytm_pct": 5.18, "g_spread_bp": 31.1}, "chg_1w": -3.1, "med_3d_bp": 32.1, "odd_lot_flag": False, "daily": {"2026-12-23": {"g_spread_bp": 31.1}}},
            },
            "bonds_10y": {
                "ORCL": {"latest": {"date": "2026-12-23", "g_spread_bp": 351.5}},
            },
            "bonds_front": {
                "ORCL": {"label": "4.80% Aug '28", "note": "~2Y", "latest": {"date": "2026-12-23", "price": 96.98, "ytm_pct": 6.81, "g_spread_bp": 215.0}},
                "CRWV": {"label": "9.25% Jun '30", "note": "144A ~3.5Y", "latest": {"date": "2026-12-23", "price": 87.02, "ytm_pct": 14.14, "g_spread_bp": 940.0}},
            },
            "bonds_convert": {
                "CRWV_CV": {"label": "1.75% Dec '31 Conv", "latest": {"date": "2026-12-23", "price": 76.55, "ytm_pct": 7.52, "g_spread_bp": 270.0}},
            },
            "hyp_5y_daily": {"2026-12-23": {"g_spread_bp": 54.4}},
            "hyp_5y_latest": {"date": "2026-12-23", "g_spread_bp": 54.4, "ytm_pct": 5.41},
            "hyp_10y_latest": {"date": "2026-12-23", "g_spread_bp": 87.4},
            "hyp_5y_chg_1w": -2.7,
        }
        proxies = {
            "CRWV": {"price": "57.05", "perf1w": "10.54%", "perf4w": "33.90%", "perfYtd": "-20.33%", "sma200": "-10.0%"},
            "OWL": {"price": "9.60", "perf1w": "7.14%", "perf4w": "5.26%", "perfYtd": "-35.74%", "sma200": "-25.0%"},
            "BIZD": {"price": "12.24", "perf1w": "4.17%", "perf4w": "0.25%", "perfYtd": "-13.68%", "sma200": "-8.0%"},
        }
        md = mac.build_markdown(series_map, peers, bond_data, [], "https://example.com/chart.svg", market_proxies=proxies)
        self.assertIn("**Stress Regime: `ELEVATED (TIGHTENING)`**", md)
        self.assertIn("Ford (`F` — Non-AI BBB-/BB+)", md)
        self.assertIn("Front-End Maturity Wall", md)
        self.assertIn("CRWV` Convertible", md)
        self.assertIn("Credit-vs-Equity Divergence", md)
        self.assertIn("DIVERGENCE", md)


if __name__ == "__main__":
    unittest.main()
