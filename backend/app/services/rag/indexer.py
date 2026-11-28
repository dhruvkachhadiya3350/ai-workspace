"""RAG document indexing: chunk text, generate Bedrock embeddings, store in pgvector."""

from __future__ import annotations

from psycopg.types.json import Jsonb

from app.config.settings import get_settings
from app.services.bedrock.adapters.embedding_adapter import EmbeddingAdapter
from app.services.rag.chunker import chunk_document_text
from app.services.usage.tracker import record_usage_log
from app.utils.db import get_db_cursor


def index_attachment_text(
    *,
    attachment_id: str,
    user_id: str,
    conversation_id: str,
    filename: str,
    extracted_text: str,
) -> int:
    """Chunk extracted text, embed via Amazon Bedrock, and persist vectors in pgvector."""
    settings = get_settings()
    chunks = chunk_document_text(
        extracted_text,
        filename=filename,
        chunk_size=settings.rag_chunk_size,
        chunk_overlap=settings.rag_chunk_overlap,
    )
    if not chunks:
        return 0

    adapter = EmbeddingAdapter()
    total_tokens = 0
    rows_to_insert: list[tuple] = []

    for chunk in chunks:
        emb = adapter.embed_text(chunk.content, input_type="search_document")
        if emb.input_tokens:
            total_tokens += emb.input_tokens
        rows_to_insert.append(
            (
                attachment_id,
                user_id,
                conversation_id,
                chunk.chunk_index,
                chunk.content,
                chunk.token_estimate,
                Jsonb(chunk.metadata),
                emb.model_id,
                emb.vector,
            )
        )

    with get_db_cursor(commit=True) as cur:
        cur.execute(
            "DELETE FROM document_chunks WHERE attachment_id = %s;",
            (attachment_id,),
        )
        cur.executemany(
            """
            INSERT INTO document_chunks (
                attachment_id,
                user_id,
                conversation_id,
                chunk_index,
                content,
                token_estimate,
                metadata,
                embedding_model_id,
                embedding
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s);
            """,
            rows_to_insert,
        )

    if total_tokens > 0:
        try:
            record_usage_log(
                user_id=user_id,
                conversation_id=conversation_id,
                attachment_id=attachment_id,
                model_id=adapter.model_id,
                provider_name="Amazon",
                operation_type="embedding",
                input_tokens=total_tokens,
                output_tokens=0,
                request_status="success",
            )
        except Exception:  # noqa: BLE001 — never fail indexing if usage insert fails
            pass

    return len(rows_to_insert)
