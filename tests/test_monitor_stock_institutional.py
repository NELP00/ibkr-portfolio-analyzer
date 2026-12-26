#!/usr/bin/env python3
"""Unit tests for institutional NBIS/watchlist upgrades in scripts/monitor_stock.py."""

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

    def test_build_markdown_includes_institutional_tearsheet(self) -> None:
        positioning = {
            "Price": "95.17",
            "Market Cap": "27.88B",
            "Enterprise Value": "36.41B",
            "Sales": "2.19B",
            "P/S": "12.73",
            "P/B": "2.27",
            "Cash/sh": "25.35",
            "Debt/Eq": "1.30",
            "Shs Outstand": "259.60M",
            "Shs Float": "243.83M",
            "52W High": "299.86 -68.26%",
            "SMA50": "-21.58%",
            "Perf Week": "-7.01%",
            "Earnings": "Nov 12 BMO",
            "Short Float": "23.60%",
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
                    "Debt/Eq": "16.45",
                    "Short Float": "26.67%",
                    "Perf Week": "10.54%",
                    "Perf Month": "33.90%",
                    "Perf YTD": "-20.33%",
                    "Earnings": "Nov 10 AMC",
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
        }
        md = ms.build_markdown(
            quote=None,
            positioning=positioning,
            options_flow={},
            sentiment={},
            filings=[],
            news_items=[],
            now_utc=dt.datetime(2026, 12, 26, 10, 0, tzinfo=dt.timezone.utc),
            peer_comps=peers,
            cross_context=cross,
        )
        self.assertIn("**Valuation & EV**", md)
        self.assertIn("EV/Sales **16.6x**", md)
        self.assertIn("**Balance Sheet & Dilution**", md)
        self.assertIn("Est. Cash **~$6.58B**", md)
        self.assertIn("### Institutional Relative Value & Unit Economics", md)
        self.assertIn("| CRWV | $57.05 |", md)
        self.assertIn("GPU Pricing Power (2026-12-26)", md)
        self.assertIn("CRWV 5Y CDS **1,154.4 bp** [ELEVATED (1,000–1,300 bp)]", md)


if __name__ == "__main__":
    unittest.main()
