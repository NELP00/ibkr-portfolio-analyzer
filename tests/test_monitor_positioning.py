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

    def test_vol_control_flow_details_and_shock_matrix(self):
        flow, _ = mp.compute_vol_control_flow(9.3, 13.8, 0.792)
        self.assertEqual(flow, "MECHANICAL BUYING")
        flow_sell, _ = mp.compute_vol_control_flow(18.0, 12.0, 0.90)
        self.assertEqual(flow_sell, "FORCED SELLING")

        vc = mp.compute_vol_control_details(14.82, 9.3, 13.8, target_vol=10.0)
        self.assertGreater(vc["projected_alloc"], vc["blended_alloc"])
        self.assertGreater(vc["delta_5d_pp"], 0.0)
        self.assertAlmostEqual(vc["breakeven_daily_pct"], 0.87, places=2)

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
            {
                "ticker": "IWM",
                "label": "Russell 2000",
                "pos": {"Price": "268.07", "SMA20": "-0.16%", "SMA50": "-1.57%", "SMA200": "-4.39%"},
                "metrics": mp.compute_cta_metrics({"Price": "268.07", "SMA20": "-0.16%", "SMA50": "-1.57%", "SMA200": "-4.39%"}),
            },
        ]
        eq_cta, w_cta = mp.compute_weighted_cta_score(cta_rows)
        self.assertGreater(w_cta, eq_cta)  # 50% SPY + 35% QQQ outweighs 15% IWM

        matrix = mp.compute_cta_shock_matrix(cta_rows)
        self.assertEqual(len(matrix), 4)
        flat = next(r for r in matrix if "Flat" in r["scenario"])
        self.assertEqual(flat["delta_score"], 0)
        self.assertIn("Hold", flat["flow"])
        down_15 = next(r for r in matrix if "-1.5%" in r["scenario"])
        self.assertLess(down_15["weighted_delta"], -15)
        self.assertIn("SPY breaks 50D", down_15["flips"])
        self.assertIn("SPY breaks 200D", down_15["flips"])
        up_2 = next(r for r in matrix if "+2.0%" in r["scenario"])
        self.assertIn("QQQ reclaims 200D", up_2["flips"])

    def test_dispersion_correlation_and_cboe_options_parsing(self):
        vix = [("2026-12-23", 15.68), ("2026-12-24", 14.82)]
        cor1m = [("2026-12-23", 10.99), ("2026-12-24", 9.70)]
        cor3m = [("2026-12-23", 11.93), ("2026-12-24", 11.51)]
        dspx = [("2026-12-23", 34.31), ("2026-12-24", 33.99)]
        vxn = [("2026-12-24", 20.14)]
        rvx = [("2026-12-24", 16.62)]
        d = mp.analyze_dispersion_correlation(vix, cor1m, cor3m, dspx, vxn, rvx)
        self.assertTrue(d["pinch"])
        self.assertAlmostEqual(d["disp_spread"], 19.2, places=1)
        self.assertAlmostEqual(d["vxn_spread"], 5.32, places=2)

        payload = {
            "ratios": [
                {"name": "TOTAL PUT/CALL RATIO", "value": "0.61"},
                {"name": "EQUITY PUT/CALL RATIO", "value": "0.44"},
                {"name": "INDEX PUT/CALL RATIO", "value": "0.74"},
                {"name": "SPX + SPXW + SPXO PUT/CALL RATIO", "value": "0.82"},
                {"name": "CBOE VOLATILITY INDEX (VIX) PUT/CALL RATIO", "value": "0.38"},
            ],
            "SUM OF ALL PRODUCTS": [
                {"name": "VOLUME", "call": 5585591, "put": 3412085, "total": 8997676},
                {"name": "OPEN INTEREST", "call": 372595522, "put": 271918257, "total": 644513779},
            ],
            "EQUITY OPTIONS": [
                {"name": "VOLUME", "call": 1741844, "put": 774601, "total": 2516445},
                {"name": "OPEN INTEREST", "call": 265346010, "put": 164021664, "total": 429367674},
            ],
            "SPX + SPXW + SPXO": [
                {"name": "VOLUME", "call": 1872598, "put": 1531629, "total": 3404227},
                {"name": "OPEN INTEREST", "call": 9408253, "put": 12900502, "total": 22308755},
            ],
            "CBOE VOLATILITY INDEX (VIX)": [
                {"name": "VOLUME", "call": 402110, "put": 151187, "total": 553297},
                {"name": "OPEN INTEREST", "call": 6695929, "put": 2719233, "total": 9415162},
            ],
        }
        snap = mp.parse_cboe_daily_options_payload("2026-12-24", payload)
        summary = mp.summarize_cboe_options([snap])
        self.assertAlmostEqual(summary["equity_pc"], 0.44, places=2)
        self.assertAlmostEqual(summary["spx_oi_pc"], 1.37, places=2)
        self.assertAlmostEqual(summary["vix_oi_cp"], 2.46, places=2)
        self.assertIn("call froth", summary["read"])

    def test_regime_classification_calendar_and_pm_scorecard(self):
        r1, _ = mp.classify_positioning_regime(27.0, 1.05, -45, 50.0, 30.0)
        self.assertEqual(r1, "MECHANICAL FLUSH")
        r2, _ = mp.classify_positioning_regime(12.0, 0.82, 75, 120.0, 88.0)
        self.assertEqual(r2, "CROWDED / AIR-POCKET")
        r3, _ = mp.classify_positioning_regime(
            14.8, 0.79, -4, 71.0, 44.0, skew=132.0, has_trigger_cliff=True, factor_stress=False, correlation_pinch=True
        )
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

        sc = mp.build_pm_positioning_scorecard(
            {
                "vix_ratio": 0.792, "vix9d_ratio": 0.79, "vix1d": 11.19,
                "cor1m": 9.7, "disp_spread": 19.2, "vxn_spread": 5.3, "corr_pinch": True,
                "skew": 152.4, "vvix": 79.1,
                "equity_pc": 0.44, "equity_pc_5d": 0.53, "spx_pc": 0.82, "vix_oi_cp": 2.46,
                "weighted_cta": 6, "eq_cta": -4, "shock_down15_delta": -29, "has_cliff": True,
                "vol_ctrl_flow": "MECHANICAL BUYING", "vol_ctrl_alloc": 71.0, "vol_ctrl_delta_5d": 6.1, "vol_ctrl_be": 0.87,
                "smh_sma200": -15.2, "mtum_sma200": -7.5, "sphb_splv_1w": -2.81, "rsp_spy_1m": -1.16,
                "es_cot_pct": 44.0, "rty_cot_pct": 88.0, "vix_cot_pct": 42.0, "jpy_lev_net": -18220,
                "spy_rel_vol": 0.29, "real_10y": 2.87, "orcl_cds": 356.5, "crwv_cds": 1154.4,
            }
        )
        self.assertLessEqual(sc["total"], -3)
        self.assertIn("DEFENSIVE", sc["call"])

    def test_build_markdown_v3_dashboard_contract_and_svg(self):
        vix = [("2026-12-22", 18.0), ("2026-12-23", 16.0), ("2026-12-24", 14.82)]
        vix3m = [("2026-12-22", 19.5), ("2026-12-23", 19.0), ("2026-12-24", 18.71)]
        vix9d = [("2026-12-22", 16.0), ("2026-12-23", 13.5), ("2026-12-24", 11.71)]
        vix1d = [("2026-12-24", 11.19)]
        cor1m = [("2026-12-22", 13.1), ("2026-12-23", 11.0), ("2026-12-24", 9.70)]
        cor3m = [("2026-12-24", 11.51)]
        dspx = [("2026-12-22", 35.4), ("2026-12-23", 34.3), ("2026-12-24", 33.99)]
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
                "lev_pct_oi": -20.1, "lev_52w_pct": 44.0, "am_net": 899685, "am_52w_pct": 72.0, "dealer_net": -410000,
                "caveat": "Index hedge/arb vs Asset Mgr long; Roll-week WoW noise",
            },
            {
                "symbol": "VIX", "name": "CBOE VIX Futures", "date": "2026-12-21",
                "lev_net": -15240, "lev_wow": 2662, "lev_4w": -4100,
                "lev_pct_oi": -5.2, "lev_52w_pct": 38.0, "am_net": 19143, "am_52w_pct": 64.0, "dealer_net": 1839,
                "caveat": "Vol carry / tail hedge",
            },
        ]
        options_stats = {
            "total_pc": 0.61, "total_pc_5d": 0.74, "equity_pc": 0.44, "equity_pc_5d": 0.53,
            "spx_pc": 0.82, "spx_pc_5d": 0.92, "vix_pc": 0.38, "vix_pc_5d": 0.49,
            "inst_retail_gap": 0.38, "inst_retail_gap_5d": 0.39,
            "spx_oi_pc": 1.37, "eq_oi_pc": 0.62, "vix_oi_cp": 2.46,
            "spx_oi_m": 22.3, "vix_oi_m": 9.4,
            "read": "**Retail single-stock call froth vs. institutional SPX/VIX hedging**",
        }
        md, hist = mp.build_markdown(
            vix, vix3m, cta_rows, cot_rows,
            dt.datetime(2026, 12, 26, 11, 0, tzinfo=dt.timezone.utc),
            chart_url="https://example.com/positioning-trend.svg",
            vix1d_series=vix1d, vix9d_series=vix9d, vvix_series=vvix, skew_series=skew,
            cor1m_series=cor1m, cor3m_series=cor3m, dspx_series=dspx,
            options_stats=options_stats, factor_rows=factor_rows,
            cross_context={"us10y": 5.04, "real_10y": 2.87, "orcl_cds": 356.5, "crwv_cds": 1154.4, "ford_cds": 173.8},
        )
        # web/server.js extractSummaryMetrics regex contract
        self.assertRegex(md, r"\*\*Positioning Regime:\s*`([^`]+)`\*\*")
        self.assertRegex(md, r"VIX\s+\*\*([\d.]+)\*\*")
        self.assertRegex(md, r"Ratio\s+\*\*([\d.]+)\*\*")
        self.assertRegex(md, r"SKEW\s+\*\*([\d.]+)\*\*")
        self.assertRegex(md, r"Composite Score\s+\*\*([+-]?\d+)\s*/\s*100\*\*")
        self.assertIn("PM Gross / Net Exposure Scorecard", md)
        self.assertIn("EXTREME CORRELATION PINCH", md)
        self.assertIn("Coverage Boundary — What Free Public Data Cannot Observe", md)
        self.assertEqual(hist["regime"], "FRAGILE / TRIGGER CLIFF")
        self.assertEqual(hist["vol_ctrl_flow"], "MECHANICAL BUYING")
        self.assertEqual(hist["cor1m"], "9.70")
        self.assertEqual(hist["pc_equity"], "0.44")

        with tempfile.TemporaryDirectory() as tmp:
            svg_path = Path(tmp) / "trend.svg"
            mp.render_vix_term_svg(vix, vix3m, svg_path, vix9d_series=vix9d, cor1m_series=cor1m, dspx_series=dspx)
            svg_txt = svg_path.read_text(encoding="utf-8")
            self.assertIn("<svg", svg_txt)
            self.assertIn("VIX9D (11.71)", svg_txt)
            self.assertIn("COR1M (9.7%)", svg_txt)


if __name__ == "__main__":
    unittest.main()
