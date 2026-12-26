#!/usr/bin/env python3
"""Unit tests for scripts/gemini_file_slicer.py and monitor_stock.py integration."""

from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gemini_file_slicer as gfs
import monitor_stock as ms


class TestGeminiFileSlicerPayloads(unittest.TestCase):
    def test_merge_page_numbers_dedup_sort_and_cap(self) -> None:
        self.assertEqual(gfs.merge_page_numbers([12, 3, 4, 5, 13, 3, 0, -2]), [(3, 5), (12, 13)])
        self.assertEqual(gfs.merge_page_numbers([10, 20, 30, 40], max_pages=2), [(10, 10), (20, 20)])
        self.assertEqual(gfs.merge_page_numbers([]), [])

    def test_build_document_slice_part_skim_and_zoom(self) -> None:
        skim = gfs.build_document_slice_part(
            file_uri="https://generativelanguage.googleapis.com/v1beta/files/abc",
            mime_type="application/pdf",
            start_page=1,
            end_page=50,
            content_layers=["PAGE_TEXT"],
        )
        self.assertEqual(skim["documentMetadata"], {"startPage": 1, "endPage": 50, "contentLayers": ["PAGE_TEXT"]})
        self.assertNotIn("mediaResolution", skim)

        zoom = gfs.build_document_slice_part(
            file_uri="https://generativelanguage.googleapis.com/v1beta/files/abc",
            mime_type="application/pdf",
            start_page=12,
            end_page=14,
            content_layers=["PAGE_IMAGE", "PAGE_TEXT"],
            resolution="HIGH",
        )
        self.assertEqual(
            zoom["documentMetadata"],
            {"startPage": 12, "endPage": 14, "contentLayers": ["PAGE_IMAGE", "PAGE_TEXT"]},
        )
        self.assertEqual(zoom["mediaResolution"], {"level": "MEDIA_RESOLUTION_HIGH"})

    def test_build_spreadsheet_slice_part(self) -> None:
        part = gfs.build_spreadsheet_slice_part(
            file_uri="https://generativelanguage.googleapis.com/v1beta/files/xls1",
            mime_type=gfs.SLICEABLE_SHEET_EXTS[".xlsx"],
            sheet_index=2,
            visible_cells="A1:H40",
            content_layers=["DATA", "FORMULAS"],
        )
        self.assertEqual(
            part["spreadsheetMetadata"],
            {"sheetIndex": 2, "visibleCells": "A1:H40", "contentLayers": ["DATA", "FORMULAS"]},
        )
        self.assertNotIn("mediaResolution", part)

    def test_build_media_slice_part(self) -> None:
        part = gfs.build_media_slice_part(
            file_uri="https://generativelanguage.googleapis.com/v1beta/files/aud1",
            mime_type="audio/mpeg",
            start_offset="1200s",
            end_offset="2400s",
        )
        self.assertEqual(part["videoMetadata"], {"startOffset": "1200s", "endOffset": "2400s"})

    def test_extract_html_key_slices_focuses_on_financial_sections(self) -> None:
        filler = "<p>" + ("Standard legal boilerplate text. " * 400) + "</p>"
        target = "<p>Liquidity and Capital Resources: Cash was $2.4B and CapEx guidance is $1.5B.</p>"
        html = f"<html><body><h1>Form 10-Q Header</h1>{filler}{target}{filler}</body></html>".encode("utf-8")
        sliced = gfs.extract_html_key_slices(html, max_chars=9000)
        self.assertLessEqual(len(sliced), 9000)
        self.assertIn("Form 10-Q Header", sliced)
        self.assertIn("Liquidity and Capital Resources", sliced)
        self.assertIn("$2.4B", sliced)


class TestTwoStepDocumentSlicing(unittest.TestCase):
    def test_two_step_skim_then_zoom_and_cleanup(self) -> None:
        client = gfs.GeminiFileSlicerClient(api_key="test-key", model="gemini-helium")
        captured_parts: list[list[dict]] = []

        def fake_generate(parts, response_mime_type=None, temperature=0.2, max_output_tokens=2048):
            captured_parts.append(parts)
            if len(captured_parts) == 1:
                return (
                    json.dumps({"pages": [4, 5, 19], "rationale": "Income statement & debt footnote"}),
                    {"prompt_tokens": 1200, "output_tokens": 40, "total_tokens": 1240},
                )
            return (
                "- **Liquidity & Debt:** $2.4B cash, $500M convertible notes (p. 19).",
                {"prompt_tokens": 2100, "output_tokens": 85, "total_tokens": 2185},
            )

        with (
            mock.patch.object(
                client,
                "upload_bytes",
                return_value={"uri": "https://generativelanguage.googleapis.com/v1beta/files/f1", "name": "files/f1"},
            ) as mock_upload,
            mock.patch.object(client, "generate_content", side_effect=fake_generate),
            mock.patch.object(client, "delete_file") as mock_delete,
        ):
            res = gfs.analyze_document_sliced(
                client=client,
                content=b"%PDF-1.4 dummy",
                mime_type="application/pdf",
                display_name="NBIS_Q3_Deck.pdf",
                ticker="NBIS",
                form_type="Q3 Deck",
            )

        mock_upload.assert_called_once()
        mock_delete.assert_called_once_with("files/f1")
        self.assertEqual(len(captured_parts), 2)
        # Pass 1 used PAGE_TEXT only
        self.assertEqual(captured_parts[0][0]["documentMetadata"]["contentLayers"], ["PAGE_TEXT"])
        # Pass 2 zoomed into merged ranges (4-5) and (19) at HIGH resolution
        self.assertEqual(captured_parts[1][0]["documentMetadata"]["startPage"], 4)
        self.assertEqual(captured_parts[1][0]["documentMetadata"]["endPage"], 5)
        self.assertEqual(captured_parts[1][0]["mediaResolution"], {"level": "MEDIA_RESOLUTION_HIGH"})
        self.assertEqual(captured_parts[1][1]["documentMetadata"]["startPage"], 19)
        self.assertEqual(captured_parts[1][1]["documentMetadata"]["endPage"], 19)
        self.assertEqual(res["sliced_pages"], "p.4-5, p.19")
        self.assertEqual(res["usage"]["prompt_tokens"], 3300)
        self.assertEqual(res["usage"]["output_tokens"], 125)

    def test_vertex_backend_uses_global_project_url_and_inline_data(self) -> None:
        client = gfs.GeminiFileSlicerClient(
            api_key="vertex-key",
            model="gemini-helium",
            backend="vertex",
            project_id="my-gcp-project",
            location="global",
        )
        self.assertEqual(
            client.generate_content_url(),
            "https://aiplatform.googleapis.com/v1/projects/my-gcp-project/locations/global/publishers/google/models/gemini-helium:generateContent",
        )

        express_client = gfs.GeminiFileSlicerClient(
            api_key="express-key",
            model="gemini-helium",
            backend="vertex",
        )
        self.assertEqual(
            express_client.generate_content_url(),
            "https://aiplatform.googleapis.com/v1/publishers/google/models/gemini-helium:generateContent",
        )

        captured_parts: list[list[dict]] = []

        def fake_generate(parts, response_mime_type=None, temperature=0.2, max_output_tokens=2048):
            captured_parts.append(parts)
            return ("- **Takeaway:** Solid liquidity.", {"prompt_tokens": 900, "output_tokens": 50, "total_tokens": 950})

        with mock.patch.object(client, "generate_content", side_effect=fake_generate):
            res = gfs.analyze_document_sliced(
                client=client,
                content=b"%PDF-1.4 vertex",
                mime_type="application/pdf",
                display_name="NBIS_10Q.pdf",
                ticker="NBIS",
                explicit_pages=(2, 4),
            )

        self.assertEqual(len(captured_parts), 1)
        part = captured_parts[0][0]
        self.assertIn("inlineData", part)
        self.assertNotIn("fileData", part)
        self.assertEqual(part["documentMetadata"]["startPage"], 2)
        self.assertEqual(part["documentMetadata"]["endPage"], 4)
        self.assertEqual(res["sliced_pages"], "p.2-4")


class TestMonitorStockIntegration(unittest.TestCase):
    def test_enrich_filings_uses_cache_and_skips_form4(self) -> None:
        filings = [
            {
                "form": "4",
                "date": "2026-12-20",
                "description": "Insider sold 100 shares",
                "url": "https://www.sec.gov/Archives/edgar/data/1/a/form4.htm",
                "report_url": "https://www.sec.gov/Archives/edgar/data/1/a/form4.xml",
            },
            {
                "form": "10-Q",
                "date": "2026-11-15",
                "description": "Quarterly Report (10-Q)",
                "url": "https://www.sec.gov/Archives/edgar/data/1/b/q3.htm",
                "report_url": "https://www.sec.gov/Archives/edgar/data/1/b/q3.htm",
            },
        ]

        fake_digest = {
            "summary": "- **Key Financials:** Revenue +85% YoY.",
            "sliced_pages": "p.3-5",
            "usage": {"prompt_tokens": 1800, "output_tokens": 90, "total_tokens": 1890},
            "model": "gemini-helium",
            "mode": "native-file-slicing",
        }

        with tempfile.TemporaryDirectory() as tmp:
            cache_file = str(Path(tmp) / "filing-cache.json")
            with mock.patch("gemini_file_slicer.analyze_sec_filing_deep", return_value=fake_digest) as mock_deep:
                first = ms.enrich_filings_with_gemini(
                    ticker="NBIS",
                    filings=[dict(f) for f in filings],
                    api_key="test-key",
                    cache_path=cache_file,
                )
                self.assertEqual(mock_deep.call_count, 1)
                self.assertNotIn("ai_digest", first[0])
                self.assertEqual(first[1]["ai_digest"]["summary"], fake_digest["summary"])

                # Second run should hit cache and make 0 API calls
                second = ms.enrich_filings_with_gemini(
                    ticker="NBIS",
                    filings=[dict(f) for f in filings],
                    api_key="test-key",
                    cache_path=cache_file,
                )
                self.assertEqual(mock_deep.call_count, 1)
                self.assertEqual(second[1]["ai_digest"]["sliced_pages"], "p.3-5")

            # Verify Markdown output renders the deep extraction section
            md = ms.build_markdown(
                quote=None,
                positioning={},
                options_flow={},
                sentiment={},
                filings=second,
                news_items=[],
                now_utc=dt.datetime(2026, 12, 26, 0, 0, tzinfo=dt.timezone.utc),
            )
            self.assertIn("#### Deep SEC Filing Extraction (Gemini File Slicing)", md)
            self.assertIn("Revenue +85% YoY.", md)
            self.assertIn("1,800 in / 90 out tokens", md)

    def test_noop_without_api_key(self) -> None:
        filings = [{"form": "10-Q", "date": "2026-11-15", "description": "10-Q", "url": "https://example.com"}]
        out = ms.enrich_filings_with_gemini(ticker="NBIS", filings=filings, api_key="")
        self.assertNotIn("ai_digest", out[0])


if __name__ == "__main__":
    unittest.main()
