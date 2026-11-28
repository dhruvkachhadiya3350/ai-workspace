"""RAG semantic retrieval using pgvector scoped strictly by user_id and conversation_id."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.config.settings import get_settings
from app.services.bedrock.adapters.embedding_adapter import EmbeddingAdapter
from app.utils.db import get_db_cursor


@dataclass(frozen=True)
class RetrievedChunk:
    """Ranked RAG context chunk with provenance metadata."""

    chunk_id: str
    attachment_id: str
    filename: str
    chunk_index: int
    content: str
    score: float
    metadata: dict[str, Any]

    def to_citation_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "attachment_id": self.attachment_id,
            "filename": self.filename,
            "chunk_index": self.chunk_index,
            "section": self.metadata.get("section"),
            "score": round(self.score, 4),
            "excerpt": self.content[:240] + ("..." if len(self.content) > 240 else ""),
        }


def retrieve_relevant_chunks(
    *,
    user_id: str,
    conversation_id: str,
    query: str,
    attachment_ids: list[str] | None = None,
    top_k: int | None = None,
) -> list[RetrievedChunk]:
    """Retrieve semantically relevant document chunks restricted to user & conversation."""
    settings = get_settings()
    k = top_k or settings.rag_top_k

    # Check attachments first so plain chats without RAG-indexed documents never query document_chunks
    with get_db_cursor(commit=False, register_pgvector=False) as cur:
        if attachment_ids:
            cur.execute(
                """
                SELECT id::text AS attachment_id
                FROM attachments
                WHERE user_id = %s
                  AND conversation_id = %s
                  AND chunk_count > 0
                  AND id = ANY(%s::uuid[]);
                """,
                (user_id, conversation_id, attachment_ids),
            )
        else:
            cur.execute(
                """
                SELECT id::text AS attachment_id
                FROM attachments
                WHERE user_id = %s
                  AND conversation_id = %s
                  AND chunk_count > 0;
                """,
                (user_id, conversation_id),
            )
        active_att_ids = [r["attachment_id"] for r in cur.fetchall()]

    if not active_att_ids:
        return []

    embedder = EmbeddingAdapter()
    query_vec = embedder.embed_text(query, input_type="search_query").vector

    def _run_vector_query(filter_att_ids: list[str] | None, limit_n: int) -> list[dict[str, Any]]:
        with get_db_cursor(commit=False) as cur:
            if filter_att_ids:
                cur.execute(
                    """
                    SELECT
                        dc.id::text AS chunk_id,
                        dc.attachment_id::text AS attachment_id,
                        a.original_filename AS filename,
                        dc.chunk_index,
                        dc.content,
                        dc.metadata,
                        1 - (dc.embedding <=> %s::vector) AS similarity
                    FROM document_chunks dc
                    JOIN attachments a ON a.id = dc.attachment_id
                    WHERE dc.user_id = %s
                      AND dc.conversation_id = %s
                      AND dc.attachment_id = ANY(%s::uuid[])
                    ORDER BY dc.embedding <=> %s::vector
                    LIMIT %s;
                    """,
                    (
                        query_vec,
                        user_id,
                        conversation_id,
                        filter_att_ids,
                        query_vec,
                        limit_n,
                    ),
                )
            else:
                cur.execute(
                    """
                    SELECT
                        dc.id::text AS chunk_id,
                        dc.attachment_id::text AS attachment_id,
                        a.original_filename AS filename,
                        dc.chunk_index,
                        dc.content,
                        dc.metadata,
                        1 - (dc.embedding <=> %s::vector) AS similarity
                    FROM document_chunks dc
                    JOIN attachments a ON a.id = dc.attachment_id
                    WHERE dc.user_id = %s
                      AND dc.conversation_id = %s
                    ORDER BY dc.embedding <=> %s::vector
                    LIMIT %s;
                    """,
                    (query_vec, user_id, conversation_id, query_vec, limit_n),
                )
            return cur.fetchall()

    selected_rows: list[dict[str, Any]] = []
    seen_chunk_ids: set[str] = set()

    # When multiple documents exist (e.g. "Compare two documents"), guarantee top representation per doc
    if len(active_att_ids) > 1:
        per_doc_k = max(1, min(3, k // len(active_att_ids)))
        for att_id in active_att_ids:
            for row in _run_vector_query([att_id], per_doc_k):
                if row["chunk_id"] not in seen_chunk_ids:
                    seen_chunk_ids.add(row["chunk_id"])
                    selected_rows.append(row)

    for row in _run_vector_query(attachment_ids, k):
        if len(selected_rows) >= k:
            break
        if row["chunk_id"] not in seen_chunk_ids:
            seen_chunk_ids.add(row["chunk_id"])
            selected_rows.append(row)

    selected_rows.sort(key=lambda r: float(r["similarity"]), reverse=True)
    return [
        RetrievedChunk(
            chunk_id=r["chunk_id"],
            attachment_id=r["attachment_id"],
            filename=r["filename"],
            chunk_index=int(r["chunk_index"]),
            content=r["content"],
            score=float(r["similarity"]),
            metadata=r.get("metadata") or {},
        )
        for r in selected_rows[:k]
    ]
