#!/usr/bin/env python3
"""Deep SEC filing, earnings deck, financial model, and call audio extractor
powered by Gemini API native File Slicing (zero external pip dependencies).

Uses Python 3.12 standard library only (`urllib.request`, `json`, `mimetypes`).
Supports:
  1. Two-step "Skim-then-Zoom" PDF / Word / PowerPoint slicing:
       - Pass 1: Cheap `PAGE_TEXT` scan to locate trading-critical pages
                 (revenue/guidance, liquidity/debt covenants, CapEx, dilution).
       - Pass 2: `MEDIA_RESOLUTION_HIGH` + `["PAGE_IMAGE", "PAGE_TEXT"]` zoom
                 ONLY on the targeted pages so tables & charts are read cleanly.
  2. Spreadsheet slicing (`.xlsx`, `.xls`, `.ods`) via `spreadsheetMetadata`
     (`sheetIndex`, `visibleCells`, `contentLayers`).
  3. Earnings-call audio/video slicing (`.mp3`, `.wav`, `.mp4`) via
     `videoMetadata` (`startOffset`, `endOffset`).
  4. SEC EDGAR exhibit discovery (`index.json` -> PDF/Office exhibits) with
     targeted HTML section-slicing fallback for standard EDGAR `.htm` filings.

Environment variables:
  GEMINI_API_KEY  - Google AI Studio / Gemini Developer API key (required for API calls)
  GEMINI_MODEL    - Eligible Gemini 4 model (default: gemini-helium)
"""

from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

GEMINI_API_BASE = "https://generativelanguage.googleapis.com"
VERTEX_API_BASE = "https://aiplatform.googleapis.com"
DEFAULT_GEMINI_MODEL = "gemini-helium"

SEC_USER_AGENT = os.getenv(
    "SEC_USER_AGENT",
    "IbkrPortfolioAnalyzer contact@ibkr-analyzer.local",
)

# Extensions supported by Gemini 4 native static file slicing
SLICEABLE_DOC_EXTS = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc": "application/msword",
    ".dotx": "application/vnd.openxmlformats-officedocument.wordprocessingml.template",
    ".odt": "application/vnd.oasis.opendocument.text",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".ppt": "application/vnd.ms-powerpoint",
    ".odp": "application/vnd.oasis.opendocument.presentation",
}

SLICEABLE_SHEET_EXTS = {
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls": "application/vnd.ms-excel",
    ".ods": "application/vnd.oasis.opendocument.spreadsheet",
}

SLICEABLE_MEDIA_EXTS = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
}

ALL_SLICEABLE_EXTS = {
    **SLICEABLE_DOC_EXTS,
    **SLICEABLE_SHEET_EXTS,
    **SLICEABLE_MEDIA_EXTS,
}

# Material SEC forms worth deep AI extraction
DEEP_EXTRACT_FORMS = {
    "10-Q",
    "10-Q/A",
    "10-K",
    "10-K/A",
    "20-F",
    "20-F/A",
    "8-K",
    "8-K/A",
    "6-K",
    "6-K/A",
    "S-1",
    "S-1/A",
    "F-3",
    "F-3ASR",
    "424B4",
    "424B5",
}


def guess_mime_type(filename_or_url: str, fallback: str = "application/pdf") -> str:
    path = urllib.parse.urlparse(filename_or_url).path
    ext = Path(path).suffix.lower()
    if ext in ALL_SLICEABLE_EXTS:
        return ALL_SLICEABLE_EXTS[ext]
    guessed, _ = mimetypes.guess_type(path)
    return guessed or fallback


def merge_page_numbers(pages: list[int], max_pages: int = 8) -> list[tuple[int, int]]:
    """Deduplicate, clamp to >=1, cap total pages, and merge into contiguous (start, end) ranges."""
    cleaned: list[int] = []
    seen: set[int] = set()
    for p in pages:
        try:
            n = int(p)
        except (TypeError, ValueError):
            continue
        if n >= 1 and n not in seen:
            seen.add(n)
            cleaned.append(n)
            if len(cleaned) >= max_pages:
                break

    if not cleaned:
        return []

    cleaned.sort()
    ranges: list[tuple[int, int]] = []
    start = end = cleaned[0]
    for p in cleaned[1:]:
        if p <= end + 1:
            end = p
        else:
            ranges.append((start, end))
            start = end = p
    ranges.append((start, end))
    return ranges


def _make_media_source_field(
    mime_type: str,
    file_uri: str | None = None,
    inline_b64: str | None = None,
) -> dict[str, Any]:
    if file_uri:
        return {"fileData": {"fileUri": file_uri, "mimeType": mime_type}}
    if inline_b64:
        return {"inlineData": {"mimeType": mime_type, "data": inline_b64}}
    raise ValueError("Either file_uri or inline_b64 must be provided")


def build_document_slice_part(
    file_uri: str | None,
    mime_type: str,
    start_page: int,
    end_page: int,
    content_layers: list[str] | None = None,
    resolution: str | None = None,
    inline_b64: str | None = None,
) -> dict[str, Any]:
    """Build a GenerateContent Part with Gemini API static documentMetadata slicing."""
    if start_page < 1:
        raise ValueError("start_page must be >= 1")
    if end_page < start_page:
        raise ValueError("end_page must be >= start_page")

    layers = content_layers or ["PAGE_TEXT"]
    part = _make_media_source_field(mime_type, file_uri=file_uri, inline_b64=inline_b64)
    part["documentMetadata"] = {
        "startPage": start_page,
        "endPage": end_page,
        "contentLayers": layers,
    }
    if resolution:
        level = resolution.upper()
        if not level.startswith("MEDIA_RESOLUTION_"):
            level = f"MEDIA_RESOLUTION_{level}"
        part["mediaResolution"] = {"level": level}
    return part


def build_spreadsheet_slice_part(
    file_uri: str | None,
    mime_type: str,
    sheet_index: int | None = None,
    visible_cells: str | None = None,
    content_layers: list[str] | None = None,
    resolution: str | None = None,
    inline_b64: str | None = None,
) -> dict[str, Any]:
    """Build a GenerateContent Part with Gemini API static spreadsheetMetadata slicing."""
    meta: dict[str, Any] = {
        "contentLayers": content_layers or ["DATA", "FORMULAS"],
    }
    if sheet_index is not None:
        if sheet_index < 1:
            raise ValueError("sheet_index must be >= 1")
        meta["sheetIndex"] = sheet_index
    if visible_cells:
        meta["visibleCells"] = visible_cells

    part = _make_media_source_field(mime_type, file_uri=file_uri, inline_b64=inline_b64)
    part["spreadsheetMetadata"] = meta
    if resolution and "VISUAL" in meta["contentLayers"]:
        level = resolution.upper()
        if not level.startswith("MEDIA_RESOLUTION_"):
            level = f"MEDIA_RESOLUTION_{level}"
        part["mediaResolution"] = {"level": level}
    return part


def build_media_slice_part(
    file_uri: str | None,
    mime_type: str,
    start_offset: str | None = None,
    end_offset: str | None = None,
    inline_b64: str | None = None,
) -> dict[str, Any]:
    """Build a GenerateContent Part with videoMetadata time-interval slicing."""
    part = _make_media_source_field(mime_type, file_uri=file_uri, inline_b64=inline_b64)
    video_meta: dict[str, str] = {}
    if start_offset:
        video_meta["startOffset"] = start_offset
    if end_offset:
        video_meta["endOffset"] = end_offset
    if video_meta:
        part["videoMetadata"] = video_meta
    return part


class GeminiFileSlicerClient:
    """Zero-dependency REST client for Gemini API File Slicing.

    Supports both:
      - Google Cloud Gemini platform (Vertex AI, works in Hong Kong & globally):
        set `backend="vertex"` (or set `VERTEX_API_KEY` / `GOOGLE_CLOUD_PROJECT` / `GOOGLE_ACCESS_TOKEN`).
        Uses `inlineData` (up to 256 MB) directly with `documentMetadata` / `spreadsheetMetadata` / `videoMetadata`.
      - Google AI Studio (`generativelanguage.googleapis.com`):
        set `GEMINI_API_KEY` (without Vertex env vars). Uses Files API resumable upload + `fileData`.
    """

    def __init__(
        self,
        api_key: str = "",
        model: str | None = None,
        timeout: int = 90,
        backend: str | None = None,
        project_id: str | None = None,
        location: str | None = None,
        access_token: str | None = None,
    ) -> None:
        self.api_key = (api_key or os.getenv("VERTEX_API_KEY") or os.getenv("GEMINI_API_KEY") or "").strip()
        self.access_token = (access_token or os.getenv("GOOGLE_ACCESS_TOKEN") or "").strip()
        self.project_id = (project_id or os.getenv("GOOGLE_CLOUD_PROJECT") or "").strip()
        self.location = (location or os.getenv("GOOGLE_CLOUD_LOCATION") or "global").strip()

        resolved_backend = (backend or os.getenv("GEMINI_BACKEND") or "").strip().lower()
        if not resolved_backend:
            if os.getenv("VERTEX_API_KEY") or self.project_id or self.access_token:
                resolved_backend = "vertex"
            else:
                resolved_backend = "aistudio"
        if resolved_backend not in ("vertex", "aistudio"):
            raise ValueError(f"Unsupported GEMINI_BACKEND: {resolved_backend!r} (use 'vertex' or 'aistudio')")
        self.backend = resolved_backend

        if not self.api_key and not self.access_token:
            raise ValueError("Set VERTEX_API_KEY (or GOOGLE_ACCESS_TOKEN) for Google Cloud, or GEMINI_API_KEY for AI Studio")

        self.model = (model or os.getenv("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
        self.timeout = timeout

    def _auth_headers(self) -> dict[str, str]:
        if self.access_token:
            return {"Authorization": f"Bearer {self.access_token}"}
        return {"x-goog-api-key": self.api_key}

    def generate_content_url(self) -> str:
        model_q = urllib.parse.quote(self.model)
        if self.backend == "vertex":
            host = (
                VERTEX_API_BASE
                if self.location == "global"
                else f"https://{self.location}-aiplatform.googleapis.com"
            )
            if self.project_id:
                proj_q = urllib.parse.quote(self.project_id)
                loc_q = urllib.parse.quote(self.location)
                return f"{host}/v1/projects/{proj_q}/locations/{loc_q}/publishers/google/models/{model_q}:generateContent"
            # Express Mode (project-less global endpoint)
            return f"{VERTEX_API_BASE}/v1/publishers/google/models/{model_q}:generateContent"
        return f"{GEMINI_API_BASE}/v1beta/models/{model_q}:generateContent"

    def _request_json(
        self,
        url: str,
        method: str = "GET",
        payload: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        req_headers = self._auth_headers()
        if headers:
            req_headers.update(headers)
        data = None
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json; charset=utf-8")

        req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read()
                return json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"Gemini API HTTP {exc.code}: {err_body}") from exc

    def prepare_file(self, content: bytes, mime_type: str, display_name: str) -> dict[str, str | None]:
        """Prepare media input for slicing: inlineData on Vertex AI, or Files API upload on AI Studio."""
        if self.backend == "vertex":
            return {
                "file_uri": None,
                "file_name": None,
                "inline_b64": base64.b64encode(content).decode("ascii"),
            }
        uploaded = self.upload_bytes(content, mime_type, display_name)
        file_uri = uploaded.get("uri", "")
        if not file_uri:
            raise RuntimeError("Uploaded file did not return a file URI")
        return {
            "file_uri": file_uri,
            "file_name": uploaded.get("name", ""),
            "inline_b64": None,
        }

    def upload_bytes(self, content: bytes, mime_type: str, display_name: str) -> dict[str, Any]:
        """Upload raw bytes to Gemini Files API via resumable upload and wait until ACTIVE."""
        start_url = f"{GEMINI_API_BASE}/upload/v1beta/files"
        meta_bytes = json.dumps({"file": {"display_name": display_name}}).encode("utf-8")
        start_req = urllib.request.Request(
            start_url,
            data=meta_bytes,
            headers={
                **self._auth_headers(),
                "X-Goog-Upload-Protocol": "resumable",
                "X-Goog-Upload-Command": "start",
                "X-Goog-Upload-Header-Content-Length": str(len(content)),
                "X-Goog-Upload-Header-Content-Type": mime_type,
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(start_req, timeout=self.timeout) as resp:
                upload_url = resp.headers.get("X-Goog-Upload-URL") or resp.headers.get("x-goog-upload-url")
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"Gemini Files upload start failed (HTTP {exc.code}): {err_body}") from exc

        if not upload_url:
            raise RuntimeError("Gemini Files API did not return an upload URL")

        upload_req = urllib.request.Request(
            upload_url,
            data=content,
            headers={
                "Content-Length": str(len(content)),
                "X-Goog-Upload-Offset": "0",
                "X-Goog-Upload-Command": "upload, finalize",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(upload_req, timeout=self.timeout) as resp:
                file_info = json.loads(resp.read().decode("utf-8")).get("file", {})
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"Gemini Files upload finalize failed (HTTP {exc.code}): {err_body}") from exc

        file_name = file_info.get("name", "")
        state = file_info.get("state", "ACTIVE")
        deadline = time.monotonic() + 60.0
        while state == "PROCESSING" and file_name and time.monotonic() < deadline:
            time.sleep(2.0)
            status = self._request_json(f"{GEMINI_API_BASE}/v1beta/{file_name}")
            file_info = status.get("file", status)
            state = file_info.get("state", "ACTIVE")

        if state == "FAILED":
            raise RuntimeError(f"Gemini Files API processing failed for {display_name}")

        return file_info

    def delete_file(self, file_name: str | None) -> None:
        """Best-effort cleanup of an uploaded file from Gemini Files API."""
        if not file_name or self.backend == "vertex":
            return
        try:
            self._request_json(f"{GEMINI_API_BASE}/v1beta/{file_name}", method="DELETE")
        except Exception as exc:
            print(f"[warn] Could not delete Gemini file {file_name}: {exc}", file=sys.stderr)

    def generate_content(
        self,
        parts: list[dict[str, Any]],
        response_mime_type: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int = 2048,
    ) -> tuple[str, dict[str, int]]:
        """Invoke generateContent and return (text, usage_metadata)."""
        url = self.generate_content_url()
        gen_config: dict[str, Any] = {
            "temperature": temperature,
            "maxOutputTokens": max_output_tokens,
        }
        if response_mime_type:
            gen_config["responseMimeType"] = response_mime_type

        payload = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": gen_config,
        }
        data = self._request_json(url, method="POST", payload=payload)
        candidates = data.get("candidates") or []
        text_chunks: list[str] = []
        if candidates:
            content_parts = candidates[0].get("content", {}).get("parts") or []
            for p in content_parts:
                if isinstance(p, dict) and p.get("text"):
                    text_chunks.append(p["text"])
        usage_raw = data.get("usageMetadata") or {}
        usage = {
            "prompt_tokens": int(usage_raw.get("promptTokenCount", 0)),
            "output_tokens": int(usage_raw.get("candidatesTokenCount", 0)),
            "total_tokens": int(usage_raw.get("totalTokenCount", 0)),
        }
        return "\n".join(text_chunks).strip(), usage


def analyze_document_sliced(
    client: GeminiFileSlicerClient,
    content: bytes,
    mime_type: str,
    display_name: str,
    ticker: str,
    form_type: str = "Filing / Deck",
    skim_end_page: int = 120,
    max_zoom_pages: int = 8,
    explicit_pages: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """Run 2-step Gemini File Slicing (cheap PAGE_TEXT skim -> high-res PAGE_IMAGE zoom).

    If `explicit_pages=(start, end)` is provided, skips Pass 1 and zooms directly into that range.
    """
    media = client.prepare_file(content, mime_type, display_name)
    file_uri = media["file_uri"]
    file_name = media["file_name"]
    inline_b64 = media["inline_b64"]

    total_usage = {"prompt_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    selected_ranges: list[tuple[int, int]] = []
    skim_notes = ""

    try:
        if explicit_pages:
            selected_ranges = [explicit_pages]
        else:
            # Pass 1: Cheap PAGE_TEXT skim to locate high-value pages
            skim_part = build_document_slice_part(
                file_uri=file_uri,
                inline_b64=inline_b64,
                mime_type=mime_type,
                start_page=1,
                end_page=skim_end_page,
                content_layers=["PAGE_TEXT"],
            )
            skim_prompt = (
                f"You are an institutional equity research analyst scanning a {form_type} for {ticker}. "
                f"Identify up to {max_zoom_pages} specific 1-indexed page numbers that contain the highest-signal "
                "financial tables, charts, or disclosures for: "
                "(1) Revenue, margins, EPS, or guidance; "
                "(2) Cash, debt, credit facilities, covenants, or liquidity runway; "
                "(3) CapEx, data-center/capacity buildout, or backlog/RPO; "
                "(4) Equity dilution, convertibles, warrants, ATM/shelf offerings, or share count; "
                "(5) Material risk changes or M&A/contract terms. "
                'Return strictly valid JSON: {"pages": [1, 2], "rationale": "brief 1-sentence reason"}.'
            )
            skim_text, skim_usage = client.generate_content(
                parts=[skim_part, {"text": skim_prompt}],
                response_mime_type="application/json",
                temperature=0.1,
                max_output_tokens=512,
            )
            for k in total_usage:
                total_usage[k] += skim_usage[k]

            try:
                parsed = json.loads(skim_text)
                raw_pages = parsed.get("pages") if isinstance(parsed, dict) else []
                skim_notes = str(parsed.get("rationale") or "") if isinstance(parsed, dict) else ""
                selected_ranges = merge_page_numbers(raw_pages or [], max_pages=max_zoom_pages)
            except Exception:
                selected_ranges = []

            if not selected_ranges:
                selected_ranges = [(1, min(5, max_zoom_pages))]

        # Pass 2: High-res PAGE_IMAGE + PAGE_TEXT zoom ONLY on the selected slices
        zoom_parts: list[dict[str, Any]] = []
        for start_p, end_p in selected_ranges:
            zoom_parts.append(
                build_document_slice_part(
                    file_uri=file_uri,
                    inline_b64=inline_b64,
                    mime_type=mime_type,
                    start_page=start_p,
                    end_page=end_p,
                    content_layers=["PAGE_IMAGE", "PAGE_TEXT"],
                    resolution="HIGH",
                )
            )

        page_label = ", ".join(f"p.{s}-{e}" if s != e else f"p.{s}" for s, e in selected_ranges)
        zoom_prompt = (
            f"You are analyzing {ticker} ({form_type}) using high-resolution slices ({page_label}). "
            "Extract ONLY verified facts directly from these pages—never invent numbers. "
            "Respond in concise Markdown bullets (max 6 bullets total) covering whichever of these appear:\n"
            "- **Key Financials / Guidance:** revenue, margins, EPS, backlog/RPO, or outlook changes\n"
            "- **Liquidity & Debt:** cash & equivalents, total debt, maturities, covenants, or credit lines\n"
            "- **CapEx & Capacity:** capital expenditure, buildout timelines, or unit economics\n"
            "- **Dilution & Financing:** share issuance, ATM/shelf size, convertibles, warrants, or lockups\n"
            "- **Trading Takeaway:** 1-line bull vs. bear implication for the stock.\n"
            "Include page citations like `(p. 12)` next to key figures."
        )
        zoom_text, zoom_usage = client.generate_content(
            parts=zoom_parts + [{"text": zoom_prompt}],
            temperature=0.1,
            max_output_tokens=1024,
        )
        for k in total_usage:
            total_usage[k] += zoom_usage[k]

        return {
            "summary": zoom_text,
            "sliced_pages": page_label,
            "skim_rationale": skim_notes,
            "usage": total_usage,
            "model": client.model,
            "mode": "native-file-slicing",
        }
    finally:
        client.delete_file(file_name)


def analyze_spreadsheet_sliced(
    client: GeminiFileSlicerClient,
    content: bytes,
    mime_type: str,
    display_name: str,
    ticker: str,
    sheet_index: int = 1,
    visible_cells: str | None = None,
    include_visual: bool = False,
) -> dict[str, Any]:
    """Slice a specific worksheet/cell range of an Excel/ODS financial workbook."""
    media = client.prepare_file(content, mime_type, display_name)
    file_uri = media["file_uri"]
    file_name = media["file_name"]
    inline_b64 = media["inline_b64"]

    try:
        layers = ["DATA", "FORMULAS"] + (["VISUAL"] if include_visual else [])
        part = build_spreadsheet_slice_part(
            file_uri=file_uri,
            inline_b64=inline_b64,
            mime_type=mime_type,
            sheet_index=sheet_index,
            visible_cells=visible_cells,
            content_layers=layers,
            resolution="HIGH" if include_visual else None,
        )
        scope = f"Sheet {sheet_index}" + (f" ({visible_cells})" if visible_cells else "")
        prompt = (
            f"Analyze {ticker} financial workbook slice ({scope}). "
            "Summarize key metrics, QoQ/YoY trends, formula assumptions, and any anomalies or guidance revisions "
            "in concise Markdown bullets (max 6 bullets)."
        )
        text, usage = client.generate_content(parts=[part, {"text": prompt}], temperature=0.1, max_output_tokens=1024)
        return {
            "summary": text,
            "sliced_pages": scope,
            "usage": usage,
            "model": client.model,
            "mode": "spreadsheet-slicing",
        }
    finally:
        client.delete_file(file_name)


def analyze_media_sliced(
    client: GeminiFileSlicerClient,
    content: bytes,
    mime_type: str,
    display_name: str,
    ticker: str,
    start_offset: str | None = None,
    end_offset: str | None = None,
) -> dict[str, Any]:
    """Slice a specific time window of an earnings call audio/video recording."""
    media = client.prepare_file(content, mime_type, display_name)
    file_uri = media["file_uri"]
    file_name = media["file_name"]
    inline_b64 = media["inline_b64"]

    try:
        part = build_media_slice_part(
            file_uri=file_uri,
            inline_b64=inline_b64,
            mime_type=mime_type,
            start_offset=start_offset,
            end_offset=end_offset,
        )
        window = f"{start_offset or '0s'} – {end_offset or 'end'}"
        prompt = (
            f"Analyze this {ticker} earnings call segment ({window}). "
            "Extract management guidance changes, CapEx/demand commentary, analyst pushback in Q&A, "
            "and tone shifts in concise Markdown bullets (max 6 bullets)."
        )
        text, usage = client.generate_content(parts=[part, {"text": prompt}], temperature=0.1, max_output_tokens=1024)
        return {
            "summary": text,
            "sliced_pages": window,
            "usage": usage,
            "model": client.model,
            "mode": "media-slicing",
        }
    finally:
        client.delete_file(file_name)


# --- SEC EDGAR Helpers ---

_SECTION_KEYWORDS = re.compile(
    r"(liquidity\s+and\s+capital\s+resources|credit\s+facilit|indebtedness|convertible\s+notes|"
    r"capital\s+expenditure|capex|guidance|outlook|item\s+1\.01|item\s+2\.02|item\s+3\.02|"
    r"item\s+5\.02|item\s+7\.01|item\s+8\.01|warrants|at-the-market|shelf\s+registration|"
    r"results\s+of\s+operations|consolidated\s+statements?\s+of\s+operations|"
    r"consolidated\s+balance\s+sheets?|backlog|remaining\s+performance\s+obligations)",
    re.IGNORECASE,
)


def extract_html_key_slices(html_bytes: bytes, max_chars: int = 24000) -> str:
    """Strip HTML tags and extract targeted high-signal windows from large SEC EDGAR HTML filings."""
    text = html_bytes.decode("utf-8", errors="replace")
    text = re.sub(r"<(script|style|ix:hidden)[^>]*>.*?</\1>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", "\n", text)
    text = re.sub(r"&nbsp;|&#160;", " ", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"&quot;", '"', text)
    lines = [" ".join(ln.split()) for ln in text.splitlines()]
    lines = [ln for ln in lines if len(ln) >= 3]
    full_text = "\n".join(lines)

    if len(full_text) <= max_chars:
        return full_text

    # Always keep opening executive header/summary (first 6,000 chars)
    slices: list[str] = [full_text[:6000]]
    used = 6000
    seen_spans: list[tuple[int, int]] = [(0, 6000)]

    for match in _SECTION_KEYWORDS.finditer(full_text, 6000):
        if used >= max_chars:
            break
        start = max(6000, match.start() - 300)
        end = min(len(full_text), match.end() + 2700)
        # Skip if heavily overlapping an already captured window
        if any(s <= start <= e for s, e in seen_spans):
            continue
        chunk = full_text[start:end]
        slices.append(f"\n[... SECTION SLICE ...]\n{chunk}")
        seen_spans.append((start, end))
        used += len(chunk)

    return "\n".join(slices)[:max_chars]


def find_sec_sliceable_exhibits(filing_url: str, timeout: int = 12) -> list[dict[str, str]]:
    """Inspect an SEC EDGAR filing directory's index.json for native PDF/Office exhibits."""
    if "sec.gov/Archives/edgar/data/" not in filing_url:
        return []
    base_dir = filing_url.rsplit("/", 1)[0]
    index_json_url = f"{base_dir}/index.json"
    req = urllib.request.Request(
        index_json_url,
        headers={"User-Agent": SEC_USER_AGENT, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:
        return []

    items = data.get("directory", {}).get("item", [])
    exhibits: list[dict[str, str]] = []
    for item in items:
        name = str(item.get("name") or "")
        ext = Path(name).suffix.lower()
        if ext in SLICEABLE_DOC_EXTS or ext in SLICEABLE_SHEET_EXTS:
            exhibits.append(
                {
                    "name": name,
                    "url": f"{base_dir}/{name}",
                    "mime_type": ALL_SLICEABLE_EXTS[ext],
                    "kind": "spreadsheet" if ext in SLICEABLE_SHEET_EXTS else "document",
                }
            )
    return exhibits


def analyze_sec_filing_deep(
    client: GeminiFileSlicerClient,
    ticker: str,
    form: str,
    filing_date: str,
    report_url: str,
    filing_url: str = "",
) -> dict[str, Any]:
    """Deep-extract a material SEC filing.

    Prefers native Gemini API File Slicing if the EDGAR filing directory contains PDF/Office
    exhibits (e.g., earnings presentations, press release PDFs, supplemental Excel workbooks).
    Falls back to targeted section-sliced HTML extraction for standard EDGAR `.htm` filings.
    """
    inspect_url = report_url or filing_url
    exhibits = find_sec_sliceable_exhibits(inspect_url)

    # 1. Native Gemini API File Slicing on attached PDF / Office exhibit when available
    if exhibits:
        exhibit = exhibits[0]
        req = urllib.request.Request(
            exhibit["url"],
            headers={"User-Agent": SEC_USER_AGENT, "Accept": "*/*"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read()
        if exhibit["kind"] == "spreadsheet":
            return analyze_spreadsheet_sliced(
                client=client,
                content=raw,
                mime_type=exhibit["mime_type"],
                display_name=f"{ticker}_{form}_{exhibit['name']}",
                ticker=ticker,
            )
        return analyze_document_sliced(
            client=client,
            content=raw,
            mime_type=exhibit["mime_type"],
            display_name=f"{ticker}_{form}_{exhibit['name']}",
            ticker=ticker,
            form_type=f"SEC {form} ({filing_date}) exhibit {exhibit['name']}",
        )

    # 2. Targeted HTML section-slicing fallback for standard EDGAR .htm filings
    if not report_url:
        raise ValueError("No report_url available for SEC filing analysis")

    req = urllib.request.Request(
        report_url,
        headers={"User-Agent": SEC_USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*"},
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw_html = resp.read()

    sliced_text = extract_html_key_slices(raw_html)
    prompt = (
        f"You are an equity research analyst reviewing an SEC {form} filed on {filing_date} for {ticker}.\n"
        "Using ONLY the extracted filing slices below, produce 3 to 5 ultra-concise Markdown bullets "
        "covering material trading facts (skip boilerplate): "
        "key financials/guidance, liquidity/debt/covenants, CapEx/contracts, dilution/financing terms, "
        "and a 1-line Bull/Bear trading implication.\n\n"
        f"--- SEC {form} SLICES ---\n{sliced_text}"
    )
    text, usage = client.generate_content(
        parts=[{"text": prompt}],
        temperature=0.1,
        max_output_tokens=768,
    )
    return {
        "summary": text,
        "sliced_pages": f"HTML section slices ({len(sliced_text):,} chars)",
        "usage": usage,
        "model": client.model,
        "mode": "html-section-slicing",
    }


def _load_source_bytes(file_path: str | None, url: str | None) -> tuple[bytes, str, str]:
    if file_path:
        p = Path(file_path)
        return p.read_bytes(), guess_mime_type(p.name), p.name
    if url:
        ua = SEC_USER_AGENT if "sec.gov" in url else "Mozilla/5.0"
        req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip()
        name = Path(urllib.parse.urlparse(url).path).name or "document.pdf"
        mime = ctype if ctype and ctype != "application/octet-stream" else guess_mime_type(url)
        return raw, mime, name
    raise ValueError("Provide either --file or --url")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract trading-critical insights from SEC filings, earnings decks, spreadsheets, or call audio using Gemini API File Slicing."
    )
    parser.add_argument("--file", help="Local path to PDF, DOCX, PPTX, XLSX, ODS, MP3, WAV, or MP4")
    parser.add_argument("--url", help="Public URL (including SEC EDGAR filing or PDF exhibit URL)")
    parser.add_argument("--ticker", default="TICKER", help="Stock ticker symbol (e.g. NBIS)")
    parser.add_argument("--form", default="Earnings / Filing", help="Document type label (e.g. 10-Q, 20-F, Q4 Deck)")
    parser.add_argument("--model", default=None, help=f"Gemini model ID (default: {DEFAULT_GEMINI_MODEL})")
    parser.add_argument("--backend", choices=["vertex", "aistudio"], default=None, help="API backend (auto-detects vertex when VERTEX_API_KEY / GOOGLE_CLOUD_PROJECT / GOOGLE_ACCESS_TOKEN is set)")
    parser.add_argument("--project", default=None, help="Google Cloud project ID for Vertex AI global endpoint")
    parser.add_argument("--location", default=None, help="Google Cloud location (default: global)")
    parser.add_argument("--start-page", type=int, default=None, help="Explicit 1-indexed start page (skips Pass 1 skim)")
    parser.add_argument("--end-page", type=int, default=None, help="Explicit 1-indexed end page (skips Pass 1 skim)")
    parser.add_argument("--max-zoom-pages", type=int, default=8, help="Max high-res pages in Pass 2 (default: 8)")
    parser.add_argument("--sheet", type=int, default=1, help="1-indexed worksheet for Excel/ODS files")
    parser.add_argument("--cells", default=None, help="A1 cell range for Excel/ODS files (e.g. A1:H50)")
    parser.add_argument("--start-offset", default=None, help="Audio/video start offset (e.g. 1800s)")
    parser.add_argument("--end-offset", default=None, help="Audio/video end offset (e.g. 3600s)")
    parser.add_argument("--output", "-o", help="Optional Markdown output file path")
    args = parser.parse_args()

    try:
        client = GeminiFileSlicerClient(
            model=args.model,
            backend=args.backend,
            project_id=args.project,
            location=args.location,
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.url and "sec.gov/Archives/edgar/data/" in args.url and args.url.lower().endswith((".htm", ".html")):
        result = analyze_sec_filing_deep(
            client=client,
            ticker=args.ticker.upper(),
            form=args.form,
            filing_date="latest",
            report_url=args.url,
        )
    else:
        raw, mime, name = _load_source_bytes(args.file, args.url)
        ext = Path(name).suffix.lower()
        if ext in SLICEABLE_SHEET_EXTS or "spreadsheet" in mime or "excel" in mime:
            result = analyze_spreadsheet_sliced(
                client=client,
                content=raw,
                mime_type=mime,
                display_name=name,
                ticker=args.ticker.upper(),
                sheet_index=args.sheet,
                visible_cells=args.cells,
            )
        elif ext in SLICEABLE_MEDIA_EXTS or mime.startswith(("audio/", "video/")):
            result = analyze_media_sliced(
                client=client,
                content=raw,
                mime_type=mime,
                display_name=name,
                ticker=args.ticker.upper(),
                start_offset=args.start_offset,
                end_offset=args.end_offset,
            )
        else:
            explicit = (args.start_page, args.end_page) if (args.start_page and args.end_page) else None
            result = analyze_document_sliced(
                client=client,
                content=raw,
                mime_type=mime,
                display_name=name,
                ticker=args.ticker.upper(),
                form_type=args.form,
                max_zoom_pages=args.max_zoom_pages,
                explicit_pages=explicit,
            )

    usage = result.get("usage", {})
    md = (
        f"## {args.ticker.upper()} Deep Extraction — {args.form}\n\n"
        f"_Model: `{result['model']}` · Mode: `{result['mode']}` · "
        f"Slices: `{result.get('sliced_pages', 'n/a')}` · "
        f"Tokens: {usage.get('prompt_tokens', 0):,} in / {usage.get('output_tokens', 0):,} out_\n\n"
        f"{result['summary']}\n"
    )
    if args.output:
        Path(args.output).write_text(md, encoding="utf-8")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
