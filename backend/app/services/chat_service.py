"""Shared chat orchestration, RAG context assembly, SSE streaming, and title generation."""

from __future__ import annotations

import json
from typing import Any, Iterator

from psycopg.types.json import Jsonb

from app.config.settings import get_settings
from app.services.bedrock.adapters.base import (
    BedrockInvocationError,
    CapabilityError,
    ChatImageAttachment,
    ChatMessageInput,
    ChatRequest,
)
from app.services.bedrock.adapters.registry import (
    get_default_chat_model,
    resolve_chat_adapter,
)
from app.services.rag.retriever import retrieve_relevant_chunks
from app.services.storage.s3_service import StorageOperationError, download_bytes
from app.services.usage.tracker import record_usage_log
from app.utils.db import get_db_cursor
from app.utils.security import append_security_guard, build_document_context_block


def format_sse(event: str, data: dict[str, Any]) -> str:
    """Format a named Server-Sent Event payload."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _load_turn_images(
    *, user_id: str, conversation_id: str, attachment_ids: list[str]
) -> tuple[list[ChatImageAttachment], list[str]]:
    """Load image attachments for vision models and return non-image attachment IDs."""
    if not attachment_ids:
        return [], []

    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT id::text AS id, original_filename, file_ext, s3_bucket, s3_key, is_image
            FROM attachments
            WHERE user_id = %s
              AND conversation_id = %s
              AND id = ANY(%s::uuid[]);
            """,
            (user_id, conversation_id, attachment_ids),
        )
        rows = cur.fetchall()

    images: list[ChatImageAttachment] = []
    doc_ids: list[str] = []
    for row in rows:
        if row["is_image"]:
            raw = download_bytes(bucket=row["s3_bucket"], s3_key=row["s3_key"])
            fmt = "jpeg" if row["file_ext"].lower() in {".jpg", ".jpeg"} else "png"
            images.append(
                ChatImageAttachment(
                    filename=row["original_filename"],
                    image_format=fmt,
                    data=raw,
                )
            )
        else:
            doc_ids.append(row["id"])
    return images, doc_ids


def _safe_record_usage(**kwargs: Any) -> None:
    try:
        record_usage_log(**kwargs)
    except Exception:  # noqa: BLE001 — never fail chat stream on telemetry insert
        pass


def _assemble_rag_context(
    *,
    user_id: str,
    conversation_id: str,
    query: str,
    requested_attachment_ids: list[str] | None,
) -> tuple[str, list[dict[str, Any]]]:
    """Retrieve semantic RAG chunks (with safe fallback to short extracted docs)."""
    with get_db_cursor(commit=False, register_pgvector=False) as cur:
        cur.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM attachments
                WHERE user_id = %s AND conversation_id = %s
            ) AS has_attachments;
            """,
            (user_id, conversation_id),
        )
        row = cur.fetchone()
    if not row or not row["has_attachments"]:
        return "", []

    chunks = retrieve_relevant_chunks(
        user_id=user_id,
        conversation_id=conversation_id,
        query=query,
        attachment_ids=requested_attachment_ids or None,
    )
    if chunks:
        blocks = [
            build_document_context_block(
                filename=ch.filename,
                chunk_index=ch.chunk_index,
                metadata_label=ch.metadata.get("section"),
                text=ch.content,
            )
            for ch in chunks
        ]
        return "\n\n".join(blocks), [ch.to_citation_dict() for ch in chunks]

    # Fallback: if attachments have extracted_text but 0 vector chunks (e.g., short text or indexing pending)
    with get_db_cursor(commit=False) as cur:
        if requested_attachment_ids:
            cur.execute(
                """
                SELECT id::text AS id, original_filename, extracted_text
                FROM attachments
                WHERE user_id = %s
                  AND conversation_id = %s
                  AND id = ANY(%s::uuid[])
                  AND COALESCE(extracted_text, '') <> ''
                ORDER BY created_at DESC
                LIMIT 4;
                """,
                (user_id, conversation_id, requested_attachment_ids),
            )
        else:
            cur.execute(
                """
                SELECT id::text AS id, original_filename, extracted_text
                FROM attachments
                WHERE user_id = %s
                  AND conversation_id = %s
                  AND COALESCE(extracted_text, '') <> ''
                ORDER BY created_at DESC
                LIMIT 3;
                """,
                (user_id, conversation_id),
            )
        fallback_docs = cur.fetchall()

    if not fallback_docs:
        return "", []

    blocks = []
    citations = []
    for doc in fallback_docs:
        snippet = doc["extracted_text"][:8000]
        blocks.append(
            build_document_context_block(
                filename=doc["original_filename"],
                chunk_index=0,
                text=snippet,
            )
        )
        citations.append(
            {
                "chunk_id": doc["id"],
                "attachment_id": doc["id"],
                "filename": doc["original_filename"],
                "chunk_index": 0,
                "section": "full_excerpt",
                "score": 1.0,
                "excerpt": snippet[:240] + ("..." if len(snippet) > 240 else ""),
            }
        )
    return "\n\n".join(blocks), citations


def generate_conversation_title(
    *, user_id: str, conversation_id: str
) -> str | None:
    """Auto-generate a short title for a conversation from its first user/assistant turns."""
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT active_model_id FROM conversations
            WHERE id = %s AND user_id = %s;
            """,
            (conversation_id, user_id),
        )
        convo = cur.fetchone()
        if not convo:
            return None

        cur.execute(
            """
            SELECT role, content
            FROM messages
            WHERE conversation_id = %s AND user_id = %s AND status = 'completed'
            ORDER BY created_at ASC
            LIMIT 4;
            """,
            (conversation_id, user_id),
        )
        msgs = cur.fetchall()

    if not msgs:
        return None

    settings = get_settings()
    candidate_ids = [
        settings.bedrock_title_model_id,
        convo.get("active_model_id"),
    ]
    adapter = None
    model_rec = None
    for cid in candidate_ids:
        if not cid:
            continue
        try:
            adapter, model_rec = resolve_chat_adapter(cid)
            break
        except CapabilityError:
            continue

    if not adapter or not model_rec:
        fallback = get_default_chat_model()
        if not fallback:
            return None
        adapter, model_rec = resolve_chat_adapter(fallback.model_id)

    excerpt_lines = [
        f"{m['role'].upper()}: {m['content'][:400]}" for m in msgs
    ]
    prompt = (
        "Summarize this conversation into a concise 3 to 6 word title. "
        "Return ONLY the title text with no quotes or punctuation at the end.\n\n"
        + "\n".join(excerpt_lines)
    )

    try:
        res = adapter.chat(
            ChatRequest(
                model=model_rec,
                messages=(ChatMessageInput(role="user", text=prompt),),
                max_tokens=32,
                temperature=0.2,
            )
        )
        title = res.text.strip().strip('"').strip("'")[:120]
        if not title:
            return None

        with get_db_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE conversations
                SET title = %s, title_auto_generated = TRUE, updated_at = NOW()
                WHERE id = %s AND user_id = %s;
                """,
                (title, conversation_id, user_id),
            )
        record_usage_log(
            user_id=user_id,
            conversation_id=conversation_id,
            model_id=model_rec.model_id,
            provider_name=model_rec.provider_name,
            operation_type="title",
            input_tokens=res.input_tokens,
            output_tokens=res.output_tokens,
            pricing_meta=model_rec.pricing_meta,
            request_status="success",
            latency_ms=res.latency_ms,
        )
        return title
    except Exception:  # noqa: BLE001 — title generation must never break chat
        return None


def stream_assistant_response(
    *,
    user_id: str,
    conversation_id: str,
    user_message_id: str,
    model_id: str | None = None,
    use_rag: bool = True,
    temperature: float = 0.5,
    max_tokens: int = 2048,
) -> Iterator[str]:
    """Stream a Bedrock assistant response as SSE frames and persist tokens/usage."""
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT c.id::text AS id, c.active_model_id, c.system_prompt,
                   c.title_auto_generated, p.system_prompt AS project_system_prompt
            FROM conversations c
            LEFT JOIN projects p ON p.id = c.project_id
            WHERE c.id = %s AND c.user_id = %s;
            """,
            (conversation_id, user_id),
        )
        convo = cur.fetchone()
        if not convo:
            yield format_sse("error", {"error": "Conversation not found."})
            return

        cur.execute(
            """
            SELECT id::text AS id, role, content, attachment_ids, created_at
            FROM messages
            WHERE conversation_id = %s AND user_id = %s
              AND status IN ('completed', 'stopped')
            ORDER BY created_at ASC;
            """,
            (conversation_id, user_id),
        )
        history_rows = cur.fetchall()

    target_model_id = model_id or convo.get("active_model_id")
    if not target_model_id:
        default_rec = get_default_chat_model()
        if not default_rec:
            yield format_sse(
                "error",
                {
                    "error": "No enabled chat models available. Sync models from AWS Bedrock first."
                },
            )
            return
        target_model_id = default_rec.model_id

    # Locate the current user message (latest matching user_message_id)
    current_user_row = next(
        (m for m in history_rows if m["id"] == user_message_id), None
    )
    if not current_user_row:
        yield format_sse("error", {"error": "User message not found."})
        return

    turn_attachment_ids = [
        str(aid) for aid in (current_user_row.get("attachment_ids") or [])
    ]

    try:
        turn_images, turn_doc_ids = _load_turn_images(
            user_id=user_id,
            conversation_id=conversation_id,
            attachment_ids=turn_attachment_ids,
        )
        adapter, model_rec = resolve_chat_adapter(
            target_model_id, has_images=bool(turn_images)
        )
    except (CapabilityError, StorageOperationError) as exc:
        yield format_sse("error", {"error": str(exc)})
        return

    # Assemble RAG / document context safely
    rag_context = ""
    citations: list[dict[str, Any]] = []
    if use_rag:
        try:
            rag_context, citations = _assemble_rag_context(
                user_id=user_id,
                conversation_id=conversation_id,
                query=current_user_row["content"],
                requested_attachment_ids=turn_doc_ids or None,
            )
        except Exception as exc:  # noqa: BLE001 — surface clear RAG error cleanly
            yield format_sse("error", {"error": f"Document retrieval error: {exc}"})
            return

    # Build history inputs up through user_message_id
    chat_messages: list[ChatMessageInput] = []
    for row in history_rows:
        text_val = row["content"]
        imgs: tuple[ChatImageAttachment, ...] = ()
        if row["id"] == user_message_id:
            imgs = tuple(turn_images)
            if rag_context:
                text_val = (
                    f"{rag_context}\n\n"
                    f"User question:\n{row['content']}"
                )
        chat_messages.append(
            ChatMessageInput(role=row["role"], text=text_val, images=imgs)
        )
        if row["id"] == user_message_id:
            break

    combined_system = "\n\n".join(
        part
        for part in (
            convo.get("project_system_prompt"),
            convo.get("system_prompt"),
        )
        if part
    )
    final_system = append_security_guard(
        combined_system, has_documents=bool(rag_context)
    )

    # Create assistant placeholder message & update active_model_id on conversation
    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO messages (
                conversation_id, user_id, parent_message_id, role, content,
                model_id, citations, status
            )
            VALUES (%s, %s, %s, 'assistant', '', %s, %s, 'streaming')
            RETURNING id::text AS id, created_at;
            """,
            (
                conversation_id,
                user_id,
                user_message_id,
                model_rec.model_id,
                Jsonb(citations),
            ),
        )
        assistant_row = cur.fetchone()
        assistant_id = assistant_row["id"]

        cur.execute(
            """
            UPDATE conversations
            SET active_model_id = %s, updated_at = NOW()
            WHERE id = %s AND user_id = %s;
            """,
            (model_rec.model_id, conversation_id, user_id),
        )

    yield format_sse(
        "message_start",
        {
            "assistant_message_id": assistant_id,
            "user_message_id": user_message_id,
            "model_id": model_rec.model_id,
            "provider_name": model_rec.provider_name,
            "created_at": assistant_row["created_at"].isoformat(),
        },
    )

    if citations:
        yield format_sse("sources", {"citations": citations})

    accumulated_parts: list[str] = []
    input_tokens: int | None = None
    output_tokens: int | None = None
    stop_reason: str | None = None
    latency_ms: int | None = None
    finalized = False

    try:
        req = ChatRequest(
            model=model_rec,
            messages=tuple(chat_messages),
            system_prompt=final_system,
            max_tokens=max_tokens,
            temperature=temperature,
        )
        for event in adapter.chat_stream(req):
            if event.event_type == "delta" and event.text:
                accumulated_parts.append(event.text)
                yield format_sse("delta", {"text": event.text})
            elif event.event_type == "reasoning" and event.text:
                yield format_sse("reasoning", {"text": event.text})
            elif event.event_type == "metadata":
                input_tokens = event.input_tokens
                output_tokens = event.output_tokens
                stop_reason = event.stop_reason
                latency_ms = event.latency_ms
                yield format_sse(
                    "metadata",
                    {
                        "model_id": model_rec.model_id,
                        "input_tokens": input_tokens,
                        "output_tokens": output_tokens,
                        "total_tokens": event.total_tokens,
                        "stop_reason": stop_reason,
                        "latency_ms": latency_ms,
                    },
                )

        full_text = "".join(accumulated_parts)
        with get_db_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE messages
                SET content = %s,
                    input_tokens = %s,
                    output_tokens = %s,
                    status = 'completed'
                WHERE id = %s AND user_id = %s;
                """,
                (full_text, input_tokens, output_tokens, assistant_id, user_id),
            )
            cur.execute(
                "UPDATE conversations SET updated_at = NOW() WHERE id = %s;",
                (conversation_id,),
            )

        _safe_record_usage(
            user_id=user_id,
            conversation_id=conversation_id,
            message_id=assistant_id,
            model_id=model_rec.model_id,
            provider_name=model_rec.provider_name,
            operation_type="chat",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            pricing_meta=model_rec.pricing_meta,
            request_status="success",
            latency_ms=latency_ms,
        )
        finalized = True

        if not convo.get("title_auto_generated"):
            new_title = generate_conversation_title(
                user_id=user_id, conversation_id=conversation_id
            )
            if new_title:
                yield format_sse("title", {"title": new_title})

        yield format_sse(
            "done",
            {
                "assistant_message_id": assistant_id,
                "status": "completed",
            },
        )
    except GeneratorExit:
        # Browser aborted stream (Stop Generation clicked)
        partial_text = "".join(accumulated_parts)
        with get_db_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE messages
                SET content = %s,
                    input_tokens = %s,
                    output_tokens = %s,
                    status = 'stopped'
                WHERE id = %s AND user_id = %s;
                """,
                (partial_text, input_tokens, output_tokens, assistant_id, user_id),
            )
        _safe_record_usage(
            user_id=user_id,
            conversation_id=conversation_id,
            message_id=assistant_id,
            model_id=model_rec.model_id,
            provider_name=model_rec.provider_name,
            operation_type="chat",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            pricing_meta=model_rec.pricing_meta,
            request_status="stopped",
            latency_ms=latency_ms,
        )
        finalized = True
        raise
    except (CapabilityError, BedrockInvocationError) as exc:
        err_code = getattr(exc, "code", "CapabilityError")
        partial_text = "".join(accumulated_parts)
        with get_db_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE messages
                SET content = %s,
                    status = 'error',
                    error_detail = %s
                WHERE id = %s AND user_id = %s;
                """,
                (partial_text, f"[{err_code}] {exc}", assistant_id, user_id),
            )
        _safe_record_usage(
            user_id=user_id,
            conversation_id=conversation_id,
            message_id=assistant_id,
            model_id=model_rec.model_id,
            provider_name=model_rec.provider_name,
            operation_type="chat",
            request_status="error",
            error_code=err_code,
        )
        finalized = True
        yield format_sse("error", {"code": err_code, "error": str(exc)})
    except Exception as exc:  # noqa: BLE001
        if not finalized:
            with get_db_cursor(commit=True) as cur:
                cur.execute(
                    """
                    UPDATE messages
                    SET content = %s,
                        status = 'error',
                        error_detail = %s
                    WHERE id = %s AND user_id = %s;
                    """,
                    ("".join(accumulated_parts), str(exc), assistant_id, user_id),
                )
        yield format_sse("error", {"error": f"Unexpected chat error: {exc}"})
