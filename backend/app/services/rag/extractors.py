"""Document text extraction across PDF, DOCX, TXT, CSV, XLSX, JSON, code, and images."""

from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass

from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader

from app.config.settings import get_settings
from app.services.rag.ocr_service import OcrError, extract_text_via_textract


@dataclass(frozen=True)
class ExtractedDocument:
    """Extracted plain text and method metadata for downstream chunking/prompting."""

    text: str
    extraction_method: str  # "native" | "textract" | "vision_direct" | "none"
    notes: str | None = None


def _extract_pdf(raw_bytes: bytes) -> ExtractedDocument:
    reader = PdfReader(io.BytesIO(raw_bytes))
    page_texts: list[str] = []
    for idx, page in enumerate(reader.pages, start=1):
        txt = (page.extract_text() or "").strip()
        if txt:
            page_texts.append(f"[Page {idx}]\n{txt}")

    joined = "\n\n".join(page_texts).strip()
    non_ws = len("".join(joined.split()))

    if non_ws < 40 and get_settings().enable_textract:
        try:
            ocr = extract_text_via_textract(raw_bytes)
            if ocr.text:
                return ExtractedDocument(
                    text=ocr.text,
                    extraction_method="textract",
                    notes=f"Extracted {ocr.line_count} OCR lines via Amazon Textract.",
                )
        except OcrError as exc:
            return ExtractedDocument(
                text=joined,
                extraction_method="native" if joined else "none",
                notes=f"Scanned PDF detected; Textract fallback unavailable: {exc}",
            )

    if not joined:
        return ExtractedDocument(
            text="",
            extraction_method="none",
            notes="PDF contains little or no embedded text (enable ENABLE_TEXTRACT=true for OCR).",
        )
    return ExtractedDocument(text=joined, extraction_method="native")


def _extract_docx(raw_bytes: bytes) -> ExtractedDocument:
    doc = Document(io.BytesIO(raw_bytes))
    parts: list[str] = []
    for para in doc.paragraphs:
        if para.text.strip():
            parts.append(para.text.strip())
    for t_idx, table in enumerate(doc.tables, start=1):
        table_lines = [f"[Table {t_idx}]"]
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            table_lines.append(" | ".join(cells))
        parts.append("\n".join(table_lines))
    return ExtractedDocument(
        text="\n\n".join(parts).strip(), extraction_method="native"
    )


def _extract_csv(raw_bytes: bytes) -> ExtractedDocument:
    decoded = raw_bytes.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(decoded))
    rows = list(reader)
    if not rows:
        return ExtractedDocument(text="", extraction_method="native")

    headers = rows[0]
    lines = [
        f"CSV Columns ({len(headers)}): {', '.join(headers)}",
        f"Total Rows (excluding header): {max(0, len(rows) - 1)}",
        "",
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows[1:]:
        padded = row + [""] * max(0, len(headers) - len(row))
        lines.append("| " + " | ".join(padded[: len(headers)]) + " |")

    return ExtractedDocument(
        text="\n".join(lines).strip(), extraction_method="native"
    )


def _extract_xlsx(raw_bytes: bytes) -> ExtractedDocument:
    wb = load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
    sections: list[str] = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            sheet_lines = [f"[Sheet: {sheet_name}]"]
            for row in ws.iter_rows(values_only=True):
                if any(cell is not None and str(cell).strip() != "" for cell in row):
                    vals = [
                        "" if cell is None else str(cell).replace("\n", " ").strip()
                        for cell in row
                    ]
                    sheet_lines.append(" | ".join(vals))
            if len(sheet_lines) > 1:
                sections.append("\n".join(sheet_lines))
    finally:
        wb.close()

    return ExtractedDocument(
        text="\n\n".join(sections).strip(), extraction_method="native"
    )


def _extract_json(raw_bytes: bytes) -> ExtractedDocument:
    decoded = raw_bytes.decode("utf-8-sig")
    parsed = json.loads(decoded)
    pretty = json.dumps(parsed, indent=2, ensure_ascii=False)
    return ExtractedDocument(text=pretty, extraction_method="native")


def _extract_text_or_code(raw_bytes: bytes, *, ext: str) -> ExtractedDocument:
    decoded = raw_bytes.decode("utf-8-sig")
    if ext == ".txt" or ext == ".md":
        return ExtractedDocument(text=decoded.strip(), extraction_method="native")

    # Add line numbers for source code readability without ever executing code
    lines = decoded.splitlines()
    numbered = [f"{idx}: {line}" for idx, line in enumerate(lines, start=1)]
    header = f"[Source File ({ext}) — {len(lines)} lines]"
    return ExtractedDocument(
        text=f"{header}\n" + "\n".join(numbered), extraction_method="native"
    )


def extract_document_content(
    *, raw_bytes: bytes, file_ext: str, is_image: bool
) -> ExtractedDocument:
    """Extract text content safely according to validated file extension."""
    ext = file_ext.lower()
    if is_image:
        if get_settings().enable_textract:
            try:
                ocr = extract_text_via_textract(raw_bytes)
                if ocr.text:
                    return ExtractedDocument(
                        text=ocr.text,
                        extraction_method="textract",
                        notes="Image ready for vision models and indexed via Textract OCR.",
                    )
            except OcrError:
                pass
        return ExtractedDocument(
            text="",
            extraction_method="vision_direct",
            notes="Image stored for vision-capable Bedrock models.",
        )

    if ext == ".pdf":
        return _extract_pdf(raw_bytes)
    if ext == ".docx":
        return _extract_docx(raw_bytes)
    if ext == ".csv":
        return _extract_csv(raw_bytes)
    if ext == ".xlsx":
        return _extract_xlsx(raw_bytes)
    if ext == ".json":
        return _extract_json(raw_bytes)
    return _extract_text_or_code(raw_bytes, ext=ext)
