"""Text chunking with overlap and section metadata tracking for RAG."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_SECTION_TAG_RE = re.compile(r"^\[(Page \d+|Sheet: [^\]]+|Table \d+)\]", re.MULTILINE)


@dataclass(frozen=True)
class DocumentChunk:
    """Single text chunk ready for embedding and pgvector persistence."""

    chunk_index: int
    content: str
    token_estimate: int
    metadata: dict[str, Any]


def chunk_document_text(
    text: str,
    *,
    filename: str,
    chunk_size: int = 1200,
    chunk_overlap: int = 200,
) -> list[DocumentChunk]:
    """Split document text into overlapping chunks along natural boundaries."""
    cleaned = text.strip()
    if not cleaned:
        return []

    overlap = min(chunk_overlap, max(0, chunk_size // 3))
    chunks: list[DocumentChunk] = []
    start = 0
    total_len = len(cleaned)
    idx = 0

    while start < total_len:
        end = min(total_len, start + chunk_size)
        if end < total_len:
            # Prefer breaking on paragraph, newline, or sentence boundary
            window = cleaned[start:end]
            split_pos = max(
                window.rfind("\n\n"),
                window.rfind("\n"),
                window.rfind(". "),
            )
            if split_pos > chunk_size // 2:
                end = start + split_pos + 1

        chunk_text = cleaned[start:end].strip()
        if chunk_text:
            matches = _SECTION_TAG_RE.findall(cleaned[:end])
            section_label = matches[-1] if matches else None
            chunks.append(
                DocumentChunk(
                    chunk_index=idx,
                    content=chunk_text,
                    token_estimate=max(1, len(chunk_text) // 4),
                    metadata={
                        "filename": filename,
                        "section": section_label,
                        "char_start": start,
                        "char_end": end,
                    },
                )
            )
            idx += 1

        if end >= total_len:
            break
        next_start = end - overlap
        start = next_start if next_start > start else end

    return chunks
