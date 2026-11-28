"""Amazon Textract OCR helper for scanned PDFs and image text extraction."""

from __future__ import annotations

from dataclasses import dataclass

from botocore.exceptions import BotoCoreError, ClientError

from app.config.settings import get_settings
from app.services.bedrock.client import BOTO_CONFIG, create_boto_session


class OcrError(RuntimeError):
    """Raised when Amazon Textract OCR fails or is disabled."""


@dataclass(frozen=True)
class OcrResult:
    text: str
    line_count: int
    page_count: int


def extract_text_via_textract(raw_bytes: bytes) -> OcrResult:
    """Run Amazon Textract DetectDocumentText on single-page PDF or PNG/JPEG bytes."""
    settings = get_settings()
    if not settings.enable_textract:
        raise OcrError("Amazon Textract OCR is disabled (ENABLE_TEXTRACT=false).")

    client = create_boto_session().client("textract", config=BOTO_CONFIG)
    try:
        response = client.detect_document_text(Document={"Bytes": raw_bytes})
    except (ClientError, BotoCoreError) as exc:
        raise OcrError(f"Textract OCR failed: {exc}") from exc

    lines: list[str] = []
    pages: set[int] = set()
    for block in response.get("Blocks", []):
        if block.get("BlockType") == "LINE" and block.get("Text"):
            lines.append(block["Text"])
            if "Page" in block:
                pages.add(int(block["Page"]))

    return OcrResult(
        text="\n".join(lines).strip(),
        line_count=len(lines),
        page_count=len(pages) or 1,
    )
