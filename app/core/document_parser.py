"""Commercially permissive multi-format document validation & parser router for VoiceRag.

Supports:
  - PDF (.pdf): page-by-page bounded batches via pdfplumber/pypdf, scanned detection + pypdfium2 Vision/local OCR
  - Spreadsheets (.xlsx, .csv): streaming read_only openpyxl + defusedxml XXE guard, repeated sheet & header chunks
  - Word (.docx): heading hierarchy + prose + interleaved Markdown tables
  - PowerPoint (.pptx): per-slide title, body, tables, speaker notes
  - Text / IT (.md, .txt, .json, .yaml, .yml): structure-aware splitting preserving fenced code blocks
  - Images (.png, .jpg, .jpeg, .webp): Vision / optional local OCR respecting strict_local_only
"""

from __future__ import annotations

import asyncio
import base64
import csv
import gc
import importlib.util
import io
import json
import logging
import os
import re
import time
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Literal, Optional, Tuple

import yaml
from defusedxml import ElementTree as DefusedET
from defusedxml.common import DefusedXmlException
from langchain_text_splitters import Language, RecursiveCharacterTextSplitter
from PIL import Image

from app.config import settings

logger = logging.getLogger("document_parser")

SUPPORTED_EXTENSIONS = (
    ".pdf",
    ".docx",
    ".xlsx",
    ".csv",
    ".pptx",
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
)

LEGACY_UNSUPPORTED_EXTENSIONS = (".doc", ".xls", ".ppt")

EXT_TO_FORMAT_TYPE: Dict[str, str] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".xlsx": "xlsx",
    ".csv": "csv",
    ".pptx": "pptx",
    ".md": "md",
    ".txt": "txt",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
}

OOXML_EXPECTED_PREFIX: Dict[str, str] = {
    ".docx": "word/",
    ".xlsx": "xl/",
    ".pptx": "ppt/",
}

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
PDF_BATCH_SIZE = 25
SPREADSHEET_CHUNK_TARGET_CHARS = 1600
SCANNED_PAGE_MIN_CHARS = 30


class DocumentValidationError(ValueError):
    """Raised when uploaded file fails extension, magic-byte, XXE, or ZIP-bomb checks (HTTP 400)."""


@dataclass
class ParsedSegment:
    text: str
    source_locator: str
    section_path: str = "General"
    page_number: Optional[int] = None
    content_type: Literal["prose", "table", "slide", "ocr", "structured"] = "prose"


@dataclass
class ParsedDocumentResult:
    segments: List[ParsedSegment] = field(default_factory=list)
    format_type: str = "txt"
    needs_ocr: bool = False
    error_message: Optional[str] = None
    ocr_pages_processed: int = 0
    total_pages: Optional[int] = None


def infer_format_type(filename: str) -> str:
    ext = Path((filename or "").strip()).suffix.lower()
    return EXT_TO_FORMAT_TYPE.get(ext, "txt")


def _clean_cell(val: Any) -> str:
    if val is None:
        return ""
    s = str(val).replace("\r\n", " ").replace("\n", " ").replace("\r", " ").strip()
    s = s.replace("|", "\\|")
    return re.sub(r"\s+", " ", s)


def _format_markdown_table(rows: List[List[Any]]) -> str:
    cleaned_rows: List[List[str]] = []
    max_cols = 0
    for row in rows:
        if row is None:
            continue
        cells = [_clean_cell(c) for c in row]
        if any(c for c in cells):
            cleaned_rows.append(cells)
            max_cols = max(max_cols, len(cells))
    if not cleaned_rows or max_cols == 0:
        return ""

    norm_rows = [r + [""] * (max_cols - len(r)) for r in cleaned_rows]
    header = norm_rows[0]
    if not any(header):
        header = [f"Col {i + 1}" for i in range(max_cols)]
        body = norm_rows[1:]
    else:
        body = norm_rows[1:]

    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join("---" for _ in range(max_cols)) + " |",
    ]
    for r in body:
        lines.append("| " + " | ".join(r) + " |")
    return "\n".join(lines)


def _check_ooxml_zip_security(raw_bytes: bytes, ext: str) -> None:
    """Enforce ZIP magic bytes, uncompressed size cap (ZIP-bomb guard), OOXML structure, and XXE guard."""
    if raw_bytes.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        raise DocumentValidationError(
            "File appears to be a legacy binary Office format (.doc/.xls/.ppt) renamed to modern extension. "
            "Please open and re-save as modern .docx, .xlsx, or .pptx."
        )
    if not (raw_bytes.startswith(b"PK\x03\x04") or raw_bytes.startswith(b"PK\x05\x06")):
        raise DocumentValidationError(f"Invalid {ext} archive signature (not a valid OOXML ZIP container).")

    max_uncompressed = max(10, int(getattr(settings, "DOC_ZIP_MAX_UNCOMPRESSED_MB", 200))) * 1024 * 1024
    expected_prefix = OOXML_EXPECTED_PREFIX.get(ext, "")

    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
            infos = zf.infolist()
            if not infos:
                raise DocumentValidationError(f"Empty {ext} archive.")
            total_uncompressed = 0
            names: List[str] = []
            for info in infos:
                if info.file_size < 0 or info.compress_size < 0:
                    raise DocumentValidationError("Malformed ZIP member sizes detected.")
                if ".." in info.filename or info.filename.startswith(("/", "\\")):
                    raise DocumentValidationError("Unsafe path entry inside OOXML archive.")
                total_uncompressed += info.file_size
                if total_uncompressed > max_uncompressed:
                    raise DocumentValidationError(
                        f"Archive uncompressed size exceeds the {max_uncompressed // (1024 * 1024)} MB safety limit."
                    )
                if info.compress_size > 0 and info.file_size > 20 * 1024 * 1024:
                    ratio = info.file_size / float(info.compress_size)
                    if ratio > 150.0:
                        raise DocumentValidationError("Suspicious ZIP compression ratio detected.")
                names.append(info.filename)

            if "[Content_Types].xml" not in names:
                raise DocumentValidationError(f"Invalid {ext} package: missing [Content_Types].xml.")
            if expected_prefix and not any(n.startswith(expected_prefix) for n in names):
                raise DocumentValidationError(f"Invalid {ext} package structure (missing {expected_prefix}).")

            # Scan XML members via defusedxml to block entity-expansion (billion laughs) & XXE
            for info in infos:
                low_name = info.filename.lower()
                if not (low_name.endswith(".xml") or low_name.endswith(".rels")):
                    continue
                if info.file_size > max_uncompressed:
                    raise DocumentValidationError("XML member exceeds maximum allowed size.")
                xml_bytes = zf.read(info.filename)
                if b"<!ENTITY" in xml_bytes.upper() or b"<!DOCTYPE" in xml_bytes.upper():
                    raise DocumentValidationError("Disallowed XML DTD/ENTITY declaration detected inside archive.")
                try:
                    DefusedET.fromstring(
                        xml_bytes,
                        forbid_dtd=True,
                        forbid_entities=True,
                        forbid_external=True,
                    )
                except DefusedXmlException as dxe:
                    raise DocumentValidationError(f"Blocked unsafe XML payload in archive: {dxe}") from dxe
                except Exception:
                    # Non-entity XML syntax errors will be handled by format parser or rejected
                    raise DocumentValidationError(f"Corrupted XML structure inside {ext} archive ({info.filename}).")
    except DocumentValidationError:
        raise
    except zipfile.BadZipFile as exc:
        raise DocumentValidationError(f"Corrupted or invalid {ext} ZIP file: {exc}") from exc


def validate_ooxml_file_on_disk(file_path: str, ext: str) -> None:
    """Re-verify OOXML ZIP & XML entity-expansion safety directly from file_path before parsing."""
    with open(file_path, "rb") as f:
        raw = f.read()
    _check_ooxml_zip_security(raw, ext)


def validate_upload_bytes(filename: str, content: bytes) -> str:
    """Validate extension, size, magic bytes, ZIP-bomb & XML XXE safety. Returns canonical format_type."""
    clean_name = os.path.basename((filename or "").strip())
    if not clean_name:
        raise DocumentValidationError("Filename cannot be empty.")

    ext = Path(clean_name).suffix.lower()
    if ext in LEGACY_UNSUPPORTED_EXTENSIONS:
        raise DocumentValidationError(
            f"Legacy binary Office format '{ext}' is not supported. "
            "Please save the document as modern .docx, .xlsx, or .pptx and re-upload."
        )
    if ext not in EXT_TO_FORMAT_TYPE:
        supported_str = ", ".join(SUPPORTED_EXTENSIONS)
        raise DocumentValidationError(f"Unsupported file format '{ext or 'none'}'. Supported formats: {supported_str}.")

    if not content:
        raise DocumentValidationError("Uploaded file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise DocumentValidationError("Uploaded file exceeds 50 MB limit.")

    fmt = EXT_TO_FORMAT_TYPE[ext]

    if fmt == "pdf":
        if b"%PDF-" not in content[:1024]:
            raise DocumentValidationError("Invalid PDF file: missing %PDF- header.")
    elif fmt == "image":
        if ext == ".png" and not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise DocumentValidationError("Invalid PNG file: magic bytes mismatch.")
        elif ext in (".jpg", ".jpeg") and not content.startswith(b"\xff\xd8\xff"):
            raise DocumentValidationError("Invalid JPEG file: magic bytes mismatch.")
        elif ext == ".webp" and not (len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP"):
            raise DocumentValidationError("Invalid WEBP file: magic bytes mismatch.")
        try:
            with Image.open(io.BytesIO(content)) as img:
                img.verify()
        except Exception as exc:
            raise DocumentValidationError(f"Corrupted image file: {exc}") from exc
    elif ext in (".docx", ".xlsx", ".pptx"):
        _check_ooxml_zip_security(content, ext)
    else:
        # Text-based formats (.md, .txt, .csv, .json, .yaml, .yml)
        if b"\x00" in content[:4096]:
            raise DocumentValidationError(f"Binary NUL bytes detected in text format '{ext}'.")
        head = content[:16]
        if (
            b"%PDF-" in content[:64]
            or head.startswith(b"PK\x03\x04")
            or head.startswith(b"\xd0\xcf\x11\xe0")
            or head.startswith(b"\x89PNG")
            or head.startswith(b"\xff\xd8\xff")
        ):
            raise DocumentValidationError(f"File content signature does not match text extension '{ext}'.")
        try:
            decoded = content.decode("utf-8")
        except UnicodeDecodeError:
            if fmt in ("json", "yaml"):
                raise DocumentValidationError(f"{ext} files must be valid UTF-8 text.")
            decoded = content.decode("utf-8", errors="replace")

        if fmt == "json":
            try:
                json.loads(decoded)
            except Exception as exc:
                raise DocumentValidationError(f"Invalid JSON syntax: {exc}") from exc
        elif fmt == "yaml":
            try:
                list(yaml.safe_load_all(decoded))
            except Exception as exc:
                raise DocumentValidationError(f"Invalid YAML syntax: {exc}") from exc

    return fmt


def _has_cloud_vision_provider() -> Optional[str]:
    if (getattr(settings, "GEMINI_API_KEY", "") or "").strip():
        return "gemini"
    if (getattr(settings, "OPENAI_API_KEY", "") or "").strip():
        return "openai"
    return None


def _has_local_rapidocr() -> bool:
    return importlib.util.find_spec("rapidocr_onnxruntime") is not None


async def _ocr_image_bytes(
    image_bytes: bytes,
    mime_type: str = "image/png",
    *,
    strict_local_only: bool = False,
    user_id: Optional[str] = None,
    locator: str = "Image",
) -> str:
    """Run OCR on an image respecting strict_local_only and recording telemetry under operation='kb_ocr'."""
    if not getattr(settings, "ENABLE_DOCUMENT_OCR", True):
        return ""

    if not strict_local_only:
        cloud_prov = _has_cloud_vision_provider()
        if cloud_prov == "gemini":
            t0 = time.perf_counter()
            model_id = getattr(settings, "GEMINI_FAST_MODEL", None) or "gemini-2.5-flash"
            try:
                from google import genai
                from google.genai import types
                from app.core.database import record_usage_background

                client = genai.Client(api_key=settings.GEMINI_API_KEY)
                prompt = (
                    "Extract all readable text, headings, numbers, prices, dates, and tables from this document image "
                    "verbatim. Format any tables cleanly in GitHub Markdown table syntax. Do not add commentary."
                )
                resp = await client.aio.models.generate_content(
                    model=model_id,
                    contents=[
                        types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                        types.Part.from_text(text=prompt),
                    ],
                )
                txt = (getattr(resp, "text", None) or "").strip()
                usage = getattr(resp, "usage_metadata", None)
                in_tok = int(getattr(usage, "prompt_token_count", 0) or 300) if usage else 300
                out_tok = int(getattr(usage, "candidates_token_count", 0) or max(1, len(txt) // 4)) if usage else max(1, len(txt) // 4)
                record_usage_background(
                    request_id=str(uuid.uuid4()),
                    user_id=user_id,
                    channel="ingestion",
                    capability="llm",
                    operation="kb_ocr",
                    provider="gemini",
                    model_id=model_id,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    usage_source="provider_exact" if usage else "estimated",
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    status="success",
                    metadata_json={"locator": locator},
                )
                if txt:
                    return txt
            except Exception as exc:
                logger.warning(f"[OCR][Gemini] Vision OCR failed for {locator}: {exc}")

        elif cloud_prov == "openai":
            t0 = time.perf_counter()
            model_id = getattr(settings, "OPENAI_FAST_MODEL", None) or getattr(settings, "OPENAI_CHAT_MODEL", None) or "gpt-4o-mini"
            try:
                import httpx
                from app.core.database import record_usage_background

                base_url = (getattr(settings, "OPENAI_BASE_URL", None) or "https://api.openai.com/v1").rstrip("/")
                b64 = base64.b64encode(image_bytes).decode("ascii")
                async with httpx.AsyncClient(timeout=45.0) as client:
                    resp = await client.post(
                        f"{base_url}/chat/completions",
                        headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
                        json={
                            "model": model_id,
                            "messages": [
                                {
                                    "role": "user",
                                    "content": [
                                        {
                                            "type": "text",
                                            "text": (
                                                "Extract all readable text, headings, numbers, prices, dates, and tables from this document image "
                                                "verbatim. Format any tables cleanly in GitHub Markdown table syntax. Do not add commentary."
                                            ),
                                        },
                                        {
                                            "type": "image_url",
                                            "image_url": {"url": f"data:{mime_type};base64,{b64}"},
                                        },
                                    ],
                                }
                            ],
                            "temperature": 0.0,
                        },
                    )
                    if resp.status_code != 200:
                        raise RuntimeError(f"OpenAI OCR HTTP {resp.status_code}: {resp.text[:200]}")
                    data = resp.json()
                txt = (
                    ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                ).strip()
                usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
                in_tok = int(usage.get("prompt_tokens") or 300)
                out_tok = int(usage.get("completion_tokens") or max(1, len(txt) // 4))
                record_usage_background(
                    request_id=str(uuid.uuid4()),
                    user_id=user_id,
                    channel="ingestion",
                    capability="llm",
                    operation="kb_ocr",
                    provider="openai",
                    model_id=model_id,
                    input_tokens=in_tok,
                    output_tokens=out_tok,
                    usage_source="provider_exact" if usage else "estimated",
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    status="success",
                    metadata_json={"locator": locator},
                )
                if txt:
                    return txt
            except Exception as exc:
                logger.warning(f"[OCR][OpenAI] Vision OCR failed for {locator}: {exc}")

    # Optional local RapidOCR fallback (works under both strict_local_only=True and False)
    if _has_local_rapidocr():
        try:
            def _run_rapidocr() -> str:
                from rapidocr_onnxruntime import RapidOCR
                engine = RapidOCR()
                res, _ = engine(image_bytes)
                if not res:
                    return ""
                return "\n".join(str(item[1]).strip() for item in res if len(item) >= 2 and str(item[1]).strip())

            return await asyncio.to_thread(_run_rapidocr)
        except Exception as exc:
            logger.warning(f"[OCR][RapidOCR] Local OCR failed for {locator}: {exc}")

    return ""


def _extract_pdf_batches_sync(file_path: str) -> Tuple[List[ParsedSegment], List[int], int]:
    """Read a PDF page-by-page in bounded batches, flushing caches and closing pdfplumber per batch."""
    import pdfplumber
    from pypdf import PdfReader

    reader = PdfReader(file_path)
    total_pages = len(reader.pages)
    segments: List[ParsedSegment] = []
    scanned_pages: List[int] = []

    for batch_start in range(0, total_pages, PDF_BATCH_SIZE):
        batch_end = min(total_pages, batch_start + PDF_BATCH_SIZE)
        with pdfplumber.open(file_path) as pdf:
            for page_idx in range(batch_start, batch_end):
                page_num = page_idx + 1
                page = pdf.pages[page_idx]
                try:
                    raw_tables = page.extract_tables() or []
                    md_tables: List[str] = []
                    for tbl in raw_tables:
                        md = _format_markdown_table(tbl)
                        if md:
                            md_tables.append(md)

                    prose_text = ""
                    if md_tables:
                        try:
                            found_tables = page.find_tables() or []
                            bboxes = [t.bbox for t in found_tables if getattr(t, "bbox", None)]
                            if bboxes:
                                def _not_inside_tables(obj: Dict[str, Any], _bboxes=bboxes) -> bool:
                                    x0 = float(obj.get("x0", 0))
                                    top = float(obj.get("top", 0))
                                    for bx0, btop, bx1, bbottom in _bboxes:
                                        if bx0 <= x0 <= bx1 and btop <= top <= bbottom:
                                            return False
                                    return True

                                prose_text = (page.filter(_not_inside_tables).extract_text() or "").strip()
                            else:
                                prose_text = (page.extract_text() or "").strip()
                        except Exception:
                            prose_text = (page.extract_text() or "").strip()
                    else:
                        prose_text = (page.extract_text() or "").strip()

                    if not prose_text and not md_tables:
                        try:
                            prose_text = (reader.pages[page_idx].extract_text() or "").strip()
                        except Exception:
                            prose_text = ""

                    combined_len = len(re.sub(r"\s+", "", prose_text)) + sum(len(t) for t in md_tables)
                    if prose_text:
                        segments.append(
                            ParsedSegment(
                                text=prose_text,
                                source_locator=f"Page {page_num}",
                                section_path=f"Page {page_num}",
                                page_number=page_num,
                                content_type="prose",
                            )
                        )
                    for tbl_md in md_tables:
                        segments.append(
                            ParsedSegment(
                                text=tbl_md,
                                source_locator=f"Page {page_num}",
                                section_path=f"Page {page_num} (Table)",
                                page_number=page_num,
                                content_type="table",
                            )
                        )
                    if combined_len < SCANNED_PAGE_MIN_CHARS and not md_tables:
                        scanned_pages.append(page_num)
                finally:
                    try:
                        page.flush_cache()
                    except Exception:
                        pass
        gc.collect()

    return segments, scanned_pages, total_pages


def _render_pdf_pages_for_ocr(file_path: str, page_numbers: List[int]) -> List[Tuple[int, bytes]]:
    import pypdfium2 as pdfium

    rendered: List[Tuple[int, bytes]] = []
    pdf = pdfium.PdfDocument(file_path)
    try:
        for pnum in page_numbers:
            idx = pnum - 1
            if idx < 0 or idx >= len(pdf):
                continue
            page = pdf[idx]
            bitmap = None
            pil_img = None
            try:
                bitmap = page.render(scale=2.0)
                pil_img = bitmap.to_pil()
                buf = io.BytesIO()
                pil_img.save(buf, format="PNG")
                rendered.append((pnum, buf.getvalue()))
            finally:
                if pil_img is not None:
                    pil_img.close()
                if bitmap is not None and hasattr(bitmap, "close"):
                    bitmap.close()
                page.close()
    finally:
        pdf.close()
    return rendered


async def _parse_pdf(
    file_path: str,
    *,
    strict_local_only: bool = False,
    user_id: Optional[str] = None,
) -> ParsedDocumentResult:
    segments, scanned_pages, total_pages = await asyncio.to_thread(_extract_pdf_batches_sync, file_path)
    ocr_processed = 0

    if scanned_pages and getattr(settings, "ENABLE_DOCUMENT_OCR", True):
        max_ocr_pages = max(1, int(getattr(settings, "DOCUMENT_OCR_MAX_PAGES", 25)))
        target_pages = scanned_pages[:max_ocr_pages]
        can_try_ocr = (not strict_local_only and _has_cloud_vision_provider() is not None) or _has_local_rapidocr()
        if can_try_ocr and target_pages:
            rendered_pages = await asyncio.to_thread(_render_pdf_pages_for_ocr, file_path, target_pages)
            ocr_sem = asyncio.Semaphore(3)

            async def _run_page_ocr(pnum: int, png_bytes: bytes) -> Tuple[int, str]:
                async with ocr_sem:
                    txt = await _ocr_image_bytes(
                        png_bytes,
                        "image/png",
                        strict_local_only=strict_local_only,
                        user_id=user_id,
                        locator=f"Page {pnum}",
                    )
                    return pnum, txt

            ocr_results = await asyncio.gather(*(_run_page_ocr(pnum, png) for pnum, png in rendered_pages))
            for pnum, ocr_txt in sorted(ocr_results, key=lambda x: x[0]):
                if ocr_txt and ocr_txt.strip():
                    ocr_processed += 1
                    segments.append(
                        ParsedSegment(
                            text=ocr_txt.strip(),
                            source_locator=f"Page {pnum} (OCR)",
                            section_path=f"Page {pnum} (OCR)",
                            page_number=pnum,
                            content_type="ocr",
                        )
                    )

    if not segments:
        if scanned_pages or ocr_processed == 0:
            if strict_local_only and not _has_local_rapidocr():
                msg = (
                    f"PDF has {len(scanned_pages) or total_pages} scanned page(s) with no embedded text. "
                    "Strict Local-Only mode blocks cloud Vision OCR and rapidocr-onnxruntime is not installed."
                )
            else:
                msg = (
                    f"PDF has {len(scanned_pages) or total_pages} scanned/image-only page(s) and yielded 0 usable chunks. "
                    "Enable Vision OCR (Gemini/OpenAI API key) or upload a text-searchable PDF."
                )
            return ParsedDocumentResult(
                segments=[],
                format_type="pdf",
                needs_ocr=True,
                error_message=msg,
                ocr_pages_processed=ocr_processed,
                total_pages=total_pages,
            )
        return ParsedDocumentResult(
            segments=[],
            format_type="pdf",
            needs_ocr=False,
            error_message="PDF contains no extractable text or table content.",
            total_pages=total_pages,
        )

    segments.sort(key=lambda s: (s.page_number or 0, 0 if s.content_type != "table" else 1))
    return ParsedDocumentResult(
        segments=segments,
        format_type="pdf",
        needs_ocr=False,
        ocr_pages_processed=ocr_processed,
        total_pages=total_pages,
    )


def _chunk_tabular_rows(
    *,
    header: List[str],
    data_rows: Iterable[Tuple[int, List[str]]],
    sheet_label: str,
    locator_prefix: str,
    target_chars: int = SPREADSHEET_CHUNK_TARGET_CHARS,
) -> List[ParsedSegment]:
    """Emit ~1400-1800 char Markdown table segments repeating header & sheet name on EVERY chunk."""
    col_count = len(header)
    header_line = "| " + " | ".join(header) + " |"
    sep_line = "| " + " | ".join("---" for _ in range(col_count)) + " |"
    prefix_block = f"### {sheet_label}\n{header_line}\n{sep_line}"
    base_len = len(prefix_block)

    segments: List[ParsedSegment] = []
    cur_lines: List[str] = []
    cur_len = base_len
    start_row: Optional[int] = None
    end_row: Optional[int] = None

    def _flush():
        nonlocal cur_lines, cur_len, start_row, end_row
        if not cur_lines or start_row is None or end_row is None:
            return
        body = prefix_block + "\n" + "\n".join(cur_lines)
        segments.append(
            ParsedSegment(
                text=body,
                source_locator=f"{locator_prefix}, Rows {start_row}-{end_row}",
                section_path=sheet_label,
                page_number=None,
                content_type="table",
            )
        )
        cur_lines = []
        cur_len = base_len
        start_row = None
        end_row = None

    for row_num, cells in data_rows:
        norm_cells = (cells + [""] * (col_count - len(cells)))[:col_count]
        row_line = "| " + " | ".join(norm_cells) + " |"
        if cur_lines and cur_len + 1 + len(row_line) > target_chars:
            _flush()
        if start_row is None:
            start_row = row_num
        end_row = row_num
        cur_lines.append(row_line)
        cur_len += 1 + len(row_line)

    _flush()
    return segments


def _parse_xlsx_sync(file_path: str) -> ParsedDocumentResult:
    validate_ooxml_file_on_disk(file_path, ".xlsx")
    import openpyxl

    wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
    segments: List[ParsedSegment] = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            header: Optional[List[str]] = None
            data_rows: List[Tuple[int, List[str]]] = []
            for r_idx, raw_row in enumerate(ws.iter_rows(values_only=True), start=1):
                cells = [_clean_cell(c) for c in (raw_row or ())]
                while cells and cells[-1] == "":
                    cells.pop()
                if not any(cells):
                    continue
                if header is None:
                    header = [c if c else f"Column {i + 1}" for i, c in enumerate(cells)]
                    continue
                data_rows.append((r_idx, cells))

            if header is not None:
                if not data_rows:
                    segments.append(
                        ParsedSegment(
                            text=f"### Sheet: '{sheet_name}'\n| " + " | ".join(header) + " |",
                            source_locator=f"Sheet '{sheet_name}', Row 1",
                            section_path=f"Sheet: '{sheet_name}'",
                            content_type="table",
                        )
                    )
                else:
                    segments.extend(
                        _chunk_tabular_rows(
                            header=header,
                            data_rows=data_rows,
                            sheet_label=f"Sheet: '{sheet_name}'",
                            locator_prefix=f"Sheet '{sheet_name}'",
                        )
                    )
    finally:
        try:
            wb.close()
        except Exception:
            pass

    if not segments:
        return ParsedDocumentResult(segments=[], format_type="xlsx", error_message="Workbook contains no non-empty rows.")
    return ParsedDocumentResult(segments=segments, format_type="xlsx")


def _parse_csv_sync(file_path: str) -> ParsedDocumentResult:
    raw_bytes = Path(file_path).read_bytes()
    decoded: Optional[str] = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            decoded = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if decoded is None:
        decoded = raw_bytes.decode("utf-8", errors="replace")

    reader = csv.reader(io.StringIO(decoded))
    header: Optional[List[str]] = None
    data_rows: List[Tuple[int, List[str]]] = []
    for r_idx, raw_row in enumerate(reader, start=1):
        cells = [_clean_cell(c) for c in raw_row]
        while cells and cells[-1] == "":
            cells.pop()
        if not any(cells):
            continue
        if header is None:
            header = [c if c else f"Column {i + 1}" for i, c in enumerate(cells)]
            continue
        data_rows.append((r_idx, cells))

    if header is None:
        return ParsedDocumentResult(segments=[], format_type="csv", error_message="CSV file contains no rows.")
    if not data_rows:
        return ParsedDocumentResult(
            segments=[
                ParsedSegment(
                    text="### CSV Table\n| " + " | ".join(header) + " |",
                    source_locator="CSV Row 1",
                    section_path="CSV Table",
                    content_type="table",
                )
            ],
            format_type="csv",
        )
    segments = _chunk_tabular_rows(
        header=header,
        data_rows=data_rows,
        sheet_label="CSV Table",
        locator_prefix="CSV",
    )
    return ParsedDocumentResult(segments=segments, format_type="csv")


def _parse_docx_sync(file_path: str) -> ParsedDocumentResult:
    validate_ooxml_file_on_disk(file_path, ".docx")
    import docx
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = docx.Document(file_path)
    segments: List[ParsedSegment] = []
    heading_stack: List[Tuple[int, str]] = []
    prose_buffer: List[str] = []

    def _current_section() -> str:
        return " > ".join(h[1] for h in heading_stack) if heading_stack else "Document Overview"

    def _flush_prose():
        nonlocal prose_buffer
        txt = "\n\n".join(prose_buffer).strip()
        if txt:
            sec = _current_section()
            segments.append(
                ParsedSegment(
                    text=txt,
                    source_locator=f"Section: {sec}",
                    section_path=sec,
                    content_type="prose",
                )
            )
        prose_buffer = []

    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            para = Paragraph(child, doc)
            text = (para.text or "").strip()
            if not text:
                continue
            style_name = (para.style.name if para.style and para.style.name else "")
            m_head = re.match(r"^Heading\s+(\d+)$", style_name, re.IGNORECASE)
            if m_head:
                _flush_prose()
                lvl = int(m_head.group(1))
                while heading_stack and heading_stack[-1][0] >= lvl:
                    heading_stack.pop()
                heading_stack.append((lvl, text))
                prose_buffer.append(f"{'#' * min(4, lvl)} {text}")
            elif style_name.lower() == "title":
                _flush_prose()
                heading_stack = [(1, text)]
                prose_buffer.append(f"# {text}")
            else:
                prose_buffer.append(text)
        elif isinstance(child, CT_Tbl):
            _flush_prose()
            tbl = Table(child, doc)
            rows = [[cell.text for cell in row.cells] for row in tbl.rows]
            md_tbl = _format_markdown_table(rows)
            if md_tbl:
                sec = _current_section()
                segments.append(
                    ParsedSegment(
                        text=md_tbl,
                        source_locator=f"Section: {sec} (Table)",
                        section_path=sec,
                        content_type="table",
                    )
                )

    _flush_prose()
    if not segments:
        return ParsedDocumentResult(segments=[], format_type="docx", error_message="Word document contains no extractable text.")
    return ParsedDocumentResult(segments=segments, format_type="docx")


def _parse_pptx_sync(file_path: str) -> ParsedDocumentResult:
    validate_ooxml_file_on_disk(file_path, ".pptx")
    from pptx import Presentation

    prs = Presentation(file_path)
    segments: List[ParsedSegment] = []

    for slide_num, slide in enumerate(prs.slides, start=1):
        title_txt = ""
        if slide.shapes.title and slide.shapes.title.has_text_frame:
            title_txt = (slide.shapes.title.text_frame.text or "").strip()

        parts: List[str] = []
        if title_txt:
            parts.append(f"## Slide {slide_num}: {title_txt}")
        else:
            parts.append(f"## Slide {slide_num}")

        for shape in slide.shapes:
            if shape == slide.shapes.title:
                continue
            if getattr(shape, "has_table", False):
                rows = [[cell.text for cell in r.cells] for r in shape.table.rows]
                md_tbl = _format_markdown_table(rows)
                if md_tbl:
                    parts.append(md_tbl)
            elif getattr(shape, "has_text_frame", False):
                lines = [p.text.strip() for p in shape.text_frame.paragraphs if p.text and p.text.strip()]
                if lines:
                    parts.append("\n".join(lines))

        if getattr(slide, "has_notes_slide", False) and slide.notes_slide and slide.notes_slide.notes_text_frame:
            notes = (slide.notes_slide.notes_text_frame.text or "").strip()
            if notes:
                parts.append(f"**Speaker Notes:**\n{notes}")

        body = "\n\n".join(parts).strip()
        if len(body) > len(f"## Slide {slide_num}"):
            sec = f"Slide {slide_num}: {title_txt}" if title_txt else f"Slide {slide_num}"
            segments.append(
                ParsedSegment(
                    text=body,
                    source_locator=f"Slide {slide_num}",
                    section_path=sec,
                    page_number=slide_num,
                    content_type="slide",
                )
            )

    if not segments:
        return ParsedDocumentResult(segments=[], format_type="pptx", error_message="Presentation contains no extractable slide content.")
    return ParsedDocumentResult(segments=segments, format_type="pptx", total_pages=len(prs.slides))


def _parse_markdown_sync(file_path: str) -> ParsedDocumentResult:
    raw = Path(file_path).read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        return ParsedDocumentResult(segments=[], format_type="md", error_message="Markdown file is empty.")

    lines = raw.splitlines()
    segments: List[ParsedSegment] = []
    heading_stack: List[Tuple[int, str]] = []
    cur_lines: List[str] = []
    in_fence = False
    fence_marker = ""

    def _sec() -> str:
        return " > ".join(h[1] for h in heading_stack) if heading_stack else "General Overview"

    def _flush():
        nonlocal cur_lines
        body = "\n".join(cur_lines).strip()
        if body:
            sec = _sec()
            segments.append(
                ParsedSegment(
                    text=body,
                    source_locator=f"Section: {sec}",
                    section_path=sec,
                    content_type="prose",
                )
            )
        cur_lines = []

    for line in lines:
        stripped = line.lstrip()
        m_fence = re.match(r"^(```+|~~~+)", stripped)
        if m_fence:
            marker = m_fence.group(1)[:3]
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif stripped.startswith(fence_marker):
                in_fence = False
                fence_marker = ""
            cur_lines.append(line)
            continue

        if not in_fence:
            m_head = re.match(r"^(#{1,4})\s+(.+)$", stripped)
            if m_head:
                _flush()
                lvl = len(m_head.group(1))
                title = m_head.group(2).replace("**", "").replace("__", "").strip()
                while heading_stack and heading_stack[-1][0] >= lvl:
                    heading_stack.pop()
                heading_stack.append((lvl, title))
                cur_lines.append(line)
                continue

        cur_lines.append(line)

    _flush()
    return ParsedDocumentResult(segments=segments, format_type="md")


def _parse_text_sync(file_path: str) -> ParsedDocumentResult:
    raw = Path(file_path).read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        return ParsedDocumentResult(segments=[], format_type="txt", error_message="Text file is empty.")
    return ParsedDocumentResult(
        segments=[
            ParsedSegment(
                text=raw.strip(),
                source_locator="Document Text",
                section_path="Document Text",
                content_type="prose",
            )
        ],
        format_type="txt",
    )


def _format_structured_value(key: str, val: Any, fmt: str) -> str:
    if fmt == "yaml":
        dumped = yaml.safe_dump({key: val}, sort_keys=False, allow_unicode=True).strip()
        return f"### {key}\n```yaml\n{dumped}\n```"
    dumped = json.dumps({key: val}, indent=2, ensure_ascii=False)
    return f"### {key}\n```json\n{dumped}\n```"


def _parse_json_sync(file_path: str) -> ParsedDocumentResult:
    raw = Path(file_path).read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        return ParsedDocumentResult(segments=[], format_type="json", error_message="JSON file is empty.")
    data = json.loads(raw)
    segments: List[ParsedSegment] = []
    if isinstance(data, dict):
        for k, v in data.items():
            key_str = str(k)
            segments.append(
                ParsedSegment(
                    text=_format_structured_value(key_str, v, "json"),
                    source_locator=f"Key: {key_str}",
                    section_path=f"JSON > {key_str}",
                    content_type="structured",
                )
            )
    elif isinstance(data, list):
        step = 10
        for start in range(0, len(data), step):
            chunk_slice = data[start : start + step]
            end = start + len(chunk_slice)
            dumped = json.dumps(chunk_slice, indent=2, ensure_ascii=False)
            segments.append(
                ParsedSegment(
                    text=f"### Items {start + 1}-{end}\n```json\n{dumped}\n```",
                    source_locator=f"Items {start + 1}-{end}",
                    section_path=f"JSON > Items {start + 1}-{end}",
                    content_type="structured",
                )
            )
    else:
        segments.append(
            ParsedSegment(
                text=json.dumps(data, indent=2, ensure_ascii=False),
                source_locator="JSON Value",
                section_path="JSON Root",
                content_type="structured",
            )
        )
    if not segments:
        return ParsedDocumentResult(segments=[], format_type="json", error_message="JSON document contains no entries.")
    return ParsedDocumentResult(segments=segments, format_type="json")


def _parse_yaml_sync(file_path: str) -> ParsedDocumentResult:
    raw = Path(file_path).read_text(encoding="utf-8", errors="replace")
    if not raw.strip():
        return ParsedDocumentResult(segments=[], format_type="yaml", error_message="YAML file is empty.")
    docs = [d for d in yaml.safe_load_all(raw) if d is not None]
    segments: List[ParsedSegment] = []
    for doc_idx, doc_obj in enumerate(docs, start=1):
        prefix = "" if len(docs) == 1 else f"Doc {doc_idx} > "
        if isinstance(doc_obj, dict):
            for k, v in doc_obj.items():
                key_str = str(k)
                segments.append(
                    ParsedSegment(
                        text=_format_structured_value(key_str, v, "yaml"),
                        source_locator=f"Key: {prefix}{key_str}",
                        section_path=f"YAML > {prefix}{key_str}",
                        content_type="structured",
                    )
                )
        else:
            dumped = yaml.safe_dump(doc_obj, sort_keys=False, allow_unicode=True).strip()
            segments.append(
                ParsedSegment(
                    text=f"```yaml\n{dumped}\n```",
                    source_locator=f"YAML Document {doc_idx}",
                    section_path=f"YAML > Document {doc_idx}",
                    content_type="structured",
                )
            )
    if not segments:
        return ParsedDocumentResult(segments=[], format_type="yaml", error_message="YAML document contains no entries.")
    return ParsedDocumentResult(segments=segments, format_type="yaml")


async def _parse_image(
    file_path: str,
    *,
    strict_local_only: bool = False,
    user_id: Optional[str] = None,
) -> ParsedDocumentResult:
    ext = Path(file_path).suffix.lower()
    mime_map = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }
    mime = mime_map.get(ext, "image/png")
    img_bytes = await asyncio.to_thread(Path(file_path).read_bytes)

    if not getattr(settings, "ENABLE_DOCUMENT_OCR", True):
        return ParsedDocumentResult(
            segments=[],
            format_type="image",
            needs_ocr=True,
            error_message="Document OCR is disabled in settings.",
        )

    ocr_txt = await _ocr_image_bytes(
        img_bytes,
        mime,
        strict_local_only=strict_local_only,
        user_id=user_id,
        locator="Image OCR",
    )
    if not ocr_txt or not ocr_txt.strip():
        if strict_local_only and not _has_local_rapidocr():
            msg = (
                "Image OCR blocked by Strict Local-Only setting (cloud Vision OCR disallowed and "
                "rapidocr-onnxruntime is not installed)."
            )
        else:
            msg = "Image yielded no extractable text via OCR. Configure Gemini/OpenAI Vision key or local OCR."
        return ParsedDocumentResult(
            segments=[],
            format_type="image",
            needs_ocr=True,
            error_message=msg,
        )

    return ParsedDocumentResult(
        segments=[
            ParsedSegment(
                text=ocr_txt.strip(),
                source_locator="Image OCR",
                section_path="Image OCR",
                content_type="ocr",
            )
        ],
        format_type="image",
        needs_ocr=False,
        ocr_pages_processed=1,
    )


async def parse_document(
    file_path: str,
    *,
    filename: Optional[str] = None,
    strict_local_only: bool = False,
    user_id: Optional[str] = None,
) -> ParsedDocumentResult:
    """Route any supported file format through its commercially permissive parser."""
    target_name = filename or os.path.basename(file_path)
    ext = Path(target_name).suffix.lower() or Path(file_path).suffix.lower()
    if ext in LEGACY_UNSUPPORTED_EXTENSIONS:
        raise DocumentValidationError(
            f"Legacy binary Office format '{ext}' is not supported. Save as .docx/.xlsx/.pptx."
        )

    fmt = EXT_TO_FORMAT_TYPE.get(ext)
    if not fmt:
        raise DocumentValidationError(f"Unsupported file format '{ext}'.")

    if fmt == "pdf":
        return await _parse_pdf(file_path, strict_local_only=strict_local_only, user_id=user_id)
    if fmt == "xlsx":
        return await asyncio.to_thread(_parse_xlsx_sync, file_path)
    if fmt == "csv":
        return await asyncio.to_thread(_parse_csv_sync, file_path)
    if fmt == "docx":
        return await asyncio.to_thread(_parse_docx_sync, file_path)
    if fmt == "pptx":
        return await asyncio.to_thread(_parse_pptx_sync, file_path)
    if fmt == "md":
        return await asyncio.to_thread(_parse_markdown_sync, file_path)
    if fmt == "txt":
        return await asyncio.to_thread(_parse_text_sync, file_path)
    if fmt == "json":
        return await asyncio.to_thread(_parse_json_sync, file_path)
    if fmt == "yaml":
        return await asyncio.to_thread(_parse_yaml_sync, file_path)
    if fmt == "image":
        return await _parse_image(file_path, strict_local_only=strict_local_only, user_id=user_id)

    raise DocumentValidationError(f"Unsupported format type '{fmt}'.")


def _split_preserving_code_blocks(text: str, chunk_size: int, overlap: int) -> List[str]:
    """Split text cleanly while attempting never to bisect fenced ```/~~~ code blocks under chunk_size*1.5."""
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    if "```" in cleaned or "~~~" in cleaned:
        # Split on fence boundaries first so code blocks remain self-contained when reasonable
        parts = re.split(r"(?m)(^(?:```|~~~)[^\n]*\n[\s\S]*?^(?:```|~~~)\s*$)", cleaned)
        merged: List[str] = []
        buf = ""
        splitter = RecursiveCharacterTextSplitter.from_language(
            language=Language.MARKDOWN,
            chunk_size=chunk_size,
            chunk_overlap=overlap,
        )
        for part in parts:
            if not part or not part.strip():
                continue
            p_str = part.strip()
            is_fence = p_str.startswith("```") or p_str.startswith("~~~")
            if is_fence and len(p_str) <= int(chunk_size * 1.4):
                if buf and len(buf) + 2 + len(p_str) <= chunk_size:
                    buf = f"{buf}\n\n{p_str}"
                else:
                    if buf:
                        merged.append(buf)
                    buf = p_str
            else:
                if buf:
                    merged.append(buf)
                    buf = ""
                if len(p_str) <= chunk_size:
                    merged.append(p_str)
                else:
                    merged.extend(sc.strip() for sc in splitter.split_text(p_str) if sc.strip())
        if buf:
            merged.append(buf)
        if merged:
            return merged

    splitter = RecursiveCharacterTextSplitter.from_language(
        language=Language.MARKDOWN,
        chunk_size=chunk_size,
        chunk_overlap=overlap,
    )
    return [sc.strip() for sc in splitter.split_text(cleaned) if sc.strip()]


_MAJOR_HEADING_KEYWORDS_RX = re.compile(
    r"^(?:#{1,4}\s+.+|"
    r"(?:\*\*)?(?:OPD\s+SUMMARY|HISTORY|CHIEF\s+COMPLAINTS?|OPHTHALMIC\s+HISTORY|SYSTEMIC\s+HISTORY|"
    r"MEDICAL\s+HISTORY|SURGICAL\s+HISTORY|ALLERGIES|REFRACTION|DRY\s+REFRACTION|SQUINT\s+EXAMINATION|"
    r"EXAMINATION|DIAGNOSIS|INVESTIGATIONS|OPHTHAL\s+INVESTIGATIONS|PROCEDURE|ADVICE|"
    r"MEDICATION(?:\s*\(RX\))?|MANAGEMENT\s+PLAN|FOLLOW\s*UP|PATIENT\s+DETAILS|"
    r"TERMS\s+AND\s+CONDITIONS|SCOPE\s+OF\s+SERVICES|EXECUTIVE\s+SUMMARY|"
    r"(?:SECTION|CLAUSE|ARTICLE)\s+\d+(?:\.\d+)*(?:\s*[-:.].+)?)"
    r"\s*:?(?:\*\*)?)$",
    re.IGNORECASE,
)


def _is_table_divider_row(line: str) -> bool:
    s = line.strip()
    if not (s.startswith("|") and s.endswith("|")):
        return False
    cells = [c.strip() for c in s[1:-1].split("|")]
    return bool(cells) and all(bool(re.match(r"^:?-{2,}:?$", c)) for c in cells)


def _table_row_has_content(line: str) -> bool:
    s = line.strip()
    if not (s.startswith("|") and s.endswith("|")):
        return True
    cells = [c.strip() for c in s[1:-1].split("|")]
    for c in cells:
        if c and not re.match(r"^-+$", c):
            return True
    return False


def clean_empty_table_rows(text: str) -> str:
    """Strip placeholder/empty table rows (`| -- | -- |`, `| | | |`) that dilute embeddings."""
    if "|" not in (text or ""):
        return text or ""

    lines = text.splitlines()
    out: List[str] = []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if s.startswith("|") and s.endswith("|"):
            block: List[str] = []
            while i < len(lines) and lines[i].strip().startswith("|") and lines[i].strip().endswith("|"):
                block.append(lines[i])
                i += 1
            if len(block) >= 2 and _is_table_divider_row(block[1]):
                header = block[0]
                divider = block[1]
                data_rows = [r for r in block[2:] if _table_row_has_content(r)]
                if data_rows:
                    out.append(header)
                    out.append(divider)
                    out.extend(data_rows)
                elif _table_row_has_content(header) and len([c for c in header[1:-1].split("|") if c.strip()]) >= 2:
                    # Drop completely empty placeholder grids (e.g. Auto Refraction with zero values)
                    pass
            else:
                for r in block:
                    if _is_table_divider_row(r) or _table_row_has_content(r):
                        out.append(r)
        else:
            out.append(lines[i])
            i += 1
    return "\n".join(out)


def _detect_heading_line(line: str, *, in_fence: bool) -> Optional[str]:
    if in_fence:
        return None
    s = line.strip()
    if not s or s.startswith("|"):
        return None
    m_md = re.match(r"^#{1,4}\s+(.+)$", s)
    if m_md:
        return re.sub(r"[*_`]+", "", m_md.group(1)).strip(" :")
    if _MAJOR_HEADING_KEYWORDS_RX.match(s):
        return re.sub(r"[*_#]+", "", s).strip(" :")
    # Standalone ALL-CAPS section titles (e.g., "CLINICAL FINDINGS", "FEES & BILLING")
    if (
        3 <= len(s) <= 44
        and not s.endswith(".")
        and re.match(r"^[A-Z][A-Z0-9\s/&()'()-]+:?$", s)
        and len(s.split()) <= 5
        and not re.match(r"^(?:R/OD|L/OS|OD|OS|OU|DOB|ID|SW|CZMI|ZEISS)\b", s)
    ):
        return s.strip(" :")
    return None


def split_segment_by_headings(seg: ParsedSegment) -> List[ParsedSegment]:
    """Split prose/OCR segments on major section headings and drop empty table dilution."""
    cleaned = clean_empty_table_rows(seg.text or "").strip()
    if not cleaned:
        return []
    if seg.content_type not in ("prose", "ocr"):
        return [
            ParsedSegment(
                text=cleaned,
                source_locator=seg.source_locator,
                section_path=seg.section_path,
                page_number=seg.page_number,
                content_type=seg.content_type,
            )
        ]

    lines = cleaned.splitlines()
    raw_sections: List[Tuple[str, List[str]]] = []
    cur_title = ""
    cur_lines: List[str] = []
    in_fence = False
    fence_marker = ""

    for line in lines:
        stripped = line.lstrip()
        m_fence = re.match(r"^(```+|~~~+)", stripped)
        if m_fence:
            marker = m_fence.group(1)[:3]
            if not in_fence:
                in_fence = True
                fence_marker = marker
            elif stripped.startswith(fence_marker):
                in_fence = False
                fence_marker = ""
            cur_lines.append(line)
            continue

        heading = _detect_heading_line(line, in_fence=in_fence)
        if heading:
            if cur_lines and any(l.strip() for l in cur_lines):
                raw_sections.append((cur_title, cur_lines))
            cur_title = heading
            cur_lines = [line]
        else:
            cur_lines.append(line)

    if cur_lines and any(l.strip() for l in cur_lines):
        raw_sections.append((cur_title, cur_lines))

    if len(raw_sections) <= 1:
        sec_title = raw_sections[0][0] if raw_sections and raw_sections[0][0] else ""
        eff_sec = f"{seg.section_path} > {sec_title}" if (sec_title and sec_title.lower() not in (seg.section_path or "").lower()) else (seg.section_path or sec_title or "General")
        return [
            ParsedSegment(
                text=cleaned,
                source_locator=seg.source_locator,
                section_path=eff_sec,
                page_number=seg.page_number,
                content_type=seg.content_type,
            )
        ]

    # Merge empty/stub parent headings (< 10 chars body, e.g., bare "# HISTORY" right before "# Chief Complaints")
    merged: List[Tuple[str, str]] = []
    carry_title = ""
    carry_lines: List[str] = []
    for title, sec_lines in raw_sections:
        body_chars = sum(len(l.strip()) for l in sec_lines[1:]) if title else sum(len(l.strip()) for l in sec_lines)
        combined_title = f"{carry_title} > {title}".strip(" >") if carry_title else title
        combined_lines = carry_lines + sec_lines
        if body_chars < 10 and title and seg.content_type == "ocr":
            carry_title = combined_title
            carry_lines = combined_lines
            continue
        carry_title = ""
        carry_lines = []
        txt = "\n".join(combined_lines).strip()
        if txt:
            merged.append((combined_title, txt))

    if carry_lines:
        tail_txt = "\n".join(carry_lines).strip()
        if merged:
            prev_t, prev_body = merged[-1]
            merged[-1] = (prev_t, f"{prev_body}\n\n{tail_txt}")
        elif tail_txt:
            merged.append((carry_title, tail_txt))

    out: List[ParsedSegment] = []
    base_sec = seg.section_path or "General"
    for sub_title, sub_text in merged:
        if sub_title and sub_title.lower() not in base_sec.lower():
            sec_label = f"{base_sec} > {sub_title}"
        else:
            sec_label = base_sec
        out.append(
            ParsedSegment(
                text=sub_text,
                source_locator=seg.source_locator,
                section_path=sec_label,
                page_number=seg.page_number,
                content_type=seg.content_type,
            )
        )
    return out


_ENTITY_LINE_RX = re.compile(
    r"\b(?:patient|name|doctor|dr\.|hospital|clinic|facility|mr\s*no|patient\s*id|"
    r"client|company|firm|case|matter|contract|agreement|property|address|account|id)\b",
    re.IGNORECASE,
)


def extract_document_context_header(
    segments: List[ParsedSegment],
    display_name: Optional[str] = None,
    *,
    max_chars: int = 200,
) -> str:
    """Extract compact opening document/entity header (~<=200 chars) for cross-page propagation."""
    if not segments:
        return f"[Document: {display_name}]" if display_name else ""

    opening_text = "\n".join(s.text for s in segments[:2] if s.text)[:1200]
    candidate_lines: List[str] = []
    for raw_ln in opening_text.splitlines():
        ln = re.sub(r"\s+", " ", raw_ln).strip()
        if not ln or ln.startswith("|") or ln.startswith("---"):
            continue
        if re.match(r"^\[.*\]$", ln):
            continue
        # Stop before body headings after identity block
        if re.match(r"^(?:HISTORY|REFRACTION|EXAMINATION|DIAGNOSIS|Chief Complaints)\b", ln, re.IGNORECASE):
            break
        ln_clean = re.sub(r"^#+\s*", "", ln).replace("**", "").strip()
        if len(ln_clean) < 3 or len(ln_clean) > 100:
            continue
        candidate_lines.append(ln_clean)
        if len(candidate_lines) >= 8:
            break

    prioritized = [ln for ln in candidate_lines if _ENTITY_LINE_RX.search(ln)]
    if not prioritized:
        prioritized = candidate_lines[:3]
    else:
        # Include opening org line (e.g., Dr. Agarwal's Eye Hospital) if distinct
        if candidate_lines and candidate_lines[0] not in prioritized:
            prioritized.insert(0, candidate_lines[0])

    parts: List[str] = []
    total_len = 0
    for ln in prioritized:
        add_len = len(ln) + (3 if parts else 0)
        if parts and total_len + add_len > max_chars:
            break
        parts.append(ln[:max_chars])
        total_len += add_len
        if len(parts) >= 4:
            break

    header_summary = " | ".join(parts).strip()
    if display_name and header_summary:
        return f"[Document: {display_name} | Header: {header_summary}]"
    if display_name:
        return f"[Document: {display_name}]"
    if header_summary:
        return f"[Header: {header_summary}]"
    return ""


def chunk_parsed_segments(
    segments: List[ParsedSegment],
    chunk_size: int = 1200,
    overlap: int = 250,
    *,
    display_name: Optional[str] = None,
    include_doc_header: bool = True,
) -> List[Dict[str, Any]]:
    """Convert ParsedSegments into cohesive, section-split, header-propagated retrieval chunks."""
    if not segments:
        return []

    expanded_segments: List[ParsedSegment] = []
    for seg in segments:
        if not (seg.text or "").strip():
            continue
        if seg.content_type in ("prose", "ocr"):
            expanded_segments.extend(split_segment_by_headings(seg))
        else:
            cleaned_txt = clean_empty_table_rows(seg.text) if seg.content_type == "table" else (seg.text or "").strip()
            if cleaned_txt.strip():
                expanded_segments.append(
                    ParsedSegment(
                        text=cleaned_txt,
                        source_locator=seg.source_locator,
                        section_path=seg.section_path,
                        page_number=seg.page_number,
                        content_type=seg.content_type,
                    )
                )

    page_nums = {s.page_number for s in expanded_segments if s.page_number is not None}
    has_only_tabular = all(s.content_type == "table" for s in expanded_segments)
    is_multi_page = len(page_nums) > 1 and not has_only_tabular

    doc_header = ""
    if include_doc_header and is_multi_page:
        doc_header = extract_document_context_header(expanded_segments, display_name=display_name)

    chunks: List[Dict[str, Any]] = []
    idx = 0

    for seg in expanded_segments:
        txt = (seg.text or "").strip()
        if not txt:
            continue
        sec = (seg.section_path or "General").strip()
        loc = (seg.source_locator or sec).strip()

        # Pre-chunked spreadsheet tables already carry Sheet + Header repeated per chunk
        if seg.content_type == "table" and len(txt) <= int(chunk_size * 1.6):
            body = txt
            if doc_header and doc_header.lower() not in body.lower():
                body = f"{doc_header}\n{body}"
            chunks.append(
                {
                    "text": body,
                    "section_path": sec,
                    "source_locator": loc,
                    "page_number": seg.page_number,
                    "content_type": seg.content_type,
                    "chunk_index": idx,
                }
            )
            idx += 1
            continue

        pieces = _split_preserving_code_blocks(txt, chunk_size=chunk_size, overlap=overlap)
        header_tag = f"[{sec}]"
        for piece in pieces:
            body = piece.strip()
            if not body:
                continue
            if sec and sec != "General" and not body.startswith("#") and header_tag.lower() not in body.lower():
                body = f"{header_tag}\n{body}"
            if doc_header and doc_header.lower() not in body.lower():
                body = f"{doc_header}\n{body}"
            chunks.append(
                {
                    "text": body,
                    "section_path": sec,
                    "source_locator": loc,
                    "page_number": seg.page_number,
                    "content_type": seg.content_type,
                    "chunk_index": idx,
                }
            )
            idx += 1

    return chunks
