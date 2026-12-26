#!/usr/bin/env python3
"""Unit tests for institutional watchlist v2 upgrades in scripts/monitor_stock.py."""

from __future__ import annotations

import datetime as dt
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import monitor_stock as ms


class TestInstitutionalStockMonitor(unittest.TestCase):
    def test_parse_human_number_and_ev_sales(self) -> None:
        self.assertAlmostEqual(ms._parse_human_number("36.41B") or 0.0, 36.41e9)
        self.assertAlmostEqual(ms._parse_human_number("259.60M") or 0.0, 259.6e6)
        self.assertIsNone(ms._parse_human_number("-"))
        self.assertEqual(
            ms.compute_ev_sales({"Enterprise Value": "36.41B", "Sales": "2.19B"}),
            "16.6x",
        )

    def test_sotp_catalyst_tag_matches_nbis_assets(self) -> None:
        sotp_pattern = dict(ms.CATALYST_RULES)["SOTP / ASSETS"]
        self.assertIsNotNone(sotp_pattern.search("ClickHouse valuation jumps in secondary sale"))
        self.assertIsNotNone(sotp_pattern.search("Avride expands autonomous robotaxi fleet"))
        self.assertIsNone(sotp_pattern.search("Standard quarterly conference call scheduled"))

    def test_earnings_label_execution_math_and_13d_fix(self) -> None:
        past_lbl, past_bin = ms.format_earnings_label("Nov 12 BMO", dt.date(2026, 12, 26))
        self.assertIn("past — awaiting next date", past_lbl)
        self.assertFalse(past_bin)

        soon_lbl, soon_bin = ms.format_earnings_label("Jan 07 AMC", dt.date(2026, 12, 26))
        self.assertIn("upcoming binary event", soon_lbl)
        self.assertTrue(soon_bin)

        em = ms.compute_execution_metrics(
            95.17,
            {"SMA50": "-21.58%", "SMA200": "-47.01%", "Volatility": "6.5% 8.5%", "ATR (14)": "8.40", "Target Price": "204.96"},
            {"iv_30d": "85.1%"},
        )
        self.assertAlmostEqual(em["dma50"], 95.17 / (1 - 0.2158), places=2)
        self.assertGreater(em["wk_move_usd"], 10.0)
        self.assertGreater(em["target_upside_pct"], 100.0)
        self.assertIn("iv_read", em)

        xml_13d = b"<edgarSubmission><reportingPersonName>Daniel Gilbert</reportingPersonName><classPercent>55.0</classPercent></edgarSubmission>"
        self.assertIn("active/control stake", ms.summarize_13g_xml(xml_13d, form="SCHEDULE 13D/A") or "")
        self.assertIn("passive stake", ms.summarize_13g_xml(xml_13d, form="SCHEDULE 13G") or "")

        rkt_excl = ms.TICKER_EXCLUDE_PATTERNS["RKT"]
        self.assertIsNotNone(rkt_excl.search("How Investors May Respond To Reckitt Benckiser Group (LSE:RKT)"))
        self.assertIsNone(rkt_excl.search("Rocket Companies (NYSE:RKT) Joins S&P 500"))

    def test_scorecard_flags_cluster_selling_and_macro(self) -> None:
        filings = [
            {"form": "4", "date": "2026-12-22", "description": "COO sold 100,000 shares"},
            {"form": "4", "date": "2026-12-22", "description": "GC sold 12,500 shares"},
            {"form": "4", "date": "2026-12-22", "description": "CFO disposed 125,000 shares"},
            {"form": "S-8", "date": "2026-12-18", "description": "Employee equity plan"},
        ]
        trend, flags = ms.synthesize_stock_scorecard(
            "EROC",
            {"SMA50": "-10.0%", "SMA200": "-25.0%", "Short Float": "56.02%"},
            {"iv_30d": "116.9%"},
            filings,
            {"fedwatch": {"us10y": "5.04", "real_10y": "2.87"}, "positioning": {"regime": "FRAGILE / TRIGGER CLIFF"}},
            dt.date(2026, 12, 26),
        )
        self.assertEqual(trend, "DOWNTREND (<50D & <200D)")
        joined = " ".join(flags)
        self.assertIn("EXTREME SHORT CROWDING", joined)
        self.assertIn("CLUSTER INSIDER SELLING", joined)
        self.assertIn("DILUTION / EQUITY FILING", joined)
        self.assertIn("REAL-RATE HEADWIND", joined)

    def test_build_markdown_includes_institutional_tearsheet(self) -> None:
        positioning = {
            "Price": "95.17",
            "Market Cap": "27.88B",
            "Enterprise Value": "36.41B",
            "Sales": "2.19B",
            "P/S": "12.73",
            "P/B": "2.27",
            "Forward P/E": "45.0",
            "Sales Q/Q": "185.0%",
            "Gross Margin": "62.0%",
            "Oper. Margin": "-18.0%",
            "Current Ratio": "3.20",
            "Cash/sh": "25.35",
            "Debt/Eq": "1.30",
            "Shs Outstand": "259.60M",
            "Shs Float": "243.83M",
            "52W High": "299.86 -68.26%",
            "SMA50": "-21.58%",
            "SMA200": "-47.01%",
            "Perf Week": "-7.01%",
            "Earnings": "Nov 12 BMO",
            "Short Float": "23.60%",
            "Target Price": "204.96",
            "Volatility": "6.5% 8.5%",
        }
        peers = [
            {
                "ticker": "CRWV",
                "name": "CoreWeave",
                "pos": {
                    "Price": "57.05",
                    "Market Cap": "32.13B",
                    "Enterprise Value": "92.76B",
                    "Sales": "9.89B",
                    "Sales Q/Q": "120.0%",
                    "Gross Margin": "58.0%",
                    "Debt/Eq": "16.45",
                    "Short Float": "26.67%",
                    "Perf Week": "10.54%",
                    "Perf Month": "33.90%",
                    "Perf YTD": "-20.33%",
                },
            }
        ]
        cross = {
            "gpu": {
                "date": "2026-12-26",
                "nebius_b300": "9.50",
                "settle_b300": "8.08",
                "coreweave_b300": "18.80",
            },
            "credit": {
                "date": "2026-12-24",
                "crwv_5y_bp": "1154.4",
                "crwv_bond_5y_bp": "1065.1",
                "orcl_5y_bp": "356.5",
                "hyperscaler_bond_5y_bp": "54.4",
            },
            "fedwatch": {"date": "2026-12-24", "us10y": "5.04", "real_10y": "2.87", "be_10y": "2.17", "regime": "REAL-RATE SHOCK (5%+ UST)"},
            "positioning": {"date": "2026-12-24", "regime": "FRAGILE / TRIGGER CLIFF", "vix": "14.82", "skew": "152.37", "cta_score": "-4"},
        }
        md = ms.build_markdown(
            quote=None,
            positioning=positioning,
            options_flow={"iv_30d": "85.1%", "iv_rank": "14"},
            sentiment={},
            filings=[],
            news_items=[],
            now_utc=dt.datetime(2026, 12, 26, 10, 0, tzinfo=dt.timezone.utc),
            peer_comps=peers,
            cross_context=cross,
        )
        self.assertIn("**Setup Trend: `DOWNTREND (<50D & <200D)`**", md)
        self.assertIn("**Valuation & EV**", md)
        self.assertIn("**Growth & Margins**", md)
        self.assertIn("**Execution & Risk Sizing**", md)
        self.assertIn("EV/Sales **16.6x**", md)
        self.assertIn("**Balance Sheet & Dilution**", md)
        self.assertIn("Est. Cash **~$6.58B**", md)
        self.assertIn("### Institutional Relative Value & Macro Read-Across", md)
        self.assertIn("| CRWV | $57.05 |", md)
        self.assertIn("GPU Pricing Power (2026-12-26)", md)
        self.assertIn("CRWV 5Y CDS **1,154.4 bp** [ELEVATED (1,000–1,300 bp)]", md)
        self.assertIn("Rates & Discount-Rate Backdrop", md)
        self.assertIn("Systematic Positioning Gate", md)


if __name__ == "__main__":
    unittest.main()
