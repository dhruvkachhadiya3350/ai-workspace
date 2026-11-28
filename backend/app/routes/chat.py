"""SSE streaming chat routes: send message, regenerate response, edit & resend."""

from __future__ import annotations

from flask import Blueprint, Response, g, jsonify, request, stream_with_context
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError

from app.services.chat_service import stream_assistant_response
from app.utils.auth import require_auth
from app.utils.db import get_db_cursor
from app.utils.rate_limit import limiter

chat_bp = Blueprint("chat", __name__, url_prefix="/api/conversations")


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=32000)
    model_id: str | None = Field(default=None, max_length=256)
    attachment_ids: list[str] = Field(default_factory=list)
    use_rag: bool = True
    temperature: float = Field(default=0.5, ge=0.0, le=1.0)
    max_tokens: int = Field(default=2048, ge=64, le=8192)


class RegenerateRequest(BaseModel):
    model_id: str | None = Field(default=None, max_length=256)
    use_rag: bool = True
    temperature: float = Field(default=0.5, ge=0.0, le=1.0)
    max_tokens: int = Field(default=2048, ge=64, le=8192)


class EditMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=32000)
    model_id: str | None = Field(default=None, max_length=256)
    use_rag: bool = True
    temperature: float = Field(default=0.5, ge=0.0, le=1.0)
    max_tokens: int = Field(default=2048, ge=64, le=8192)


def _sse_response(generator) -> Response:
    return Response(
        stream_with_context(generator),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@chat_bp.post("/<uuid:convo_id>/messages")
@require_auth
@limiter.limit("30 per minute")
def send_message(convo_id):
    """Persist user message and stream the Bedrock assistant response via SSE."""
    cid = str(convo_id)
    payload = request.get_json(silent=True) or {}
    try:
        parsed = SendMessageRequest.model_validate(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation failed", "details": exc.errors()}), 422

    with get_db_cursor(commit=True) as cur:
        cur.execute(
            "SELECT 1 FROM conversations WHERE id = %s AND user_id = %s AND archived_at IS NULL;",
            (cid, g.current_user_id),
        )
        if not cur.fetchone():
            return jsonify({"error": "Conversation not found."}), 404

        if parsed.attachment_ids:
            cur.execute(
                """
                SELECT id::text AS id
                FROM attachments
                WHERE user_id = %s
                  AND conversation_id = %s
                  AND id = ANY(%s::uuid[]);
                """,
                (g.current_user_id, cid, parsed.attachment_ids),
            )
            owned_ids = {r["id"] for r in cur.fetchall()}
            if len(owned_ids) != len(set(parsed.attachment_ids)):
                return jsonify({"error": "One or more attachments are invalid."}), 400

        cur.execute(
            """
            INSERT INTO messages (
                conversation_id, user_id, role, content, attachment_ids, status
            )
            VALUES (%s, %s, 'user', %s, %s, 'completed')
            RETURNING id::text AS id;
            """,
            (
                cid,
                g.current_user_id,
                parsed.content.strip(),
                Jsonb(parsed.attachment_ids),
            ),
        )
        user_msg = cur.fetchone()

    return _sse_response(
        stream_assistant_response(
            user_id=g.current_user_id,
            conversation_id=cid,
            user_message_id=user_msg["id"],
            model_id=parsed.model_id,
            use_rag=parsed.use_rag,
            temperature=parsed.temperature,
            max_tokens=parsed.max_tokens,
        )
    )


@chat_bp.post("/<uuid:convo_id>/messages/<uuid:msg_id>/regenerate")
@require_auth
@limiter.limit("30 per minute")
def regenerate_message(convo_id, msg_id):
    """Regenerate an assistant message using its preceding user prompt."""
    cid = str(convo_id)
    mid = str(msg_id)
    payload = request.get_json(silent=True) or {}
    try:
        parsed = RegenerateRequest.model_validate(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation failed", "details": exc.errors()}), 422

    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            SELECT id::text AS id, role, parent_message_id::text AS parent_message_id, created_at
            FROM messages
            WHERE id = %s AND conversation_id = %s AND user_id = %s;
            """,
            (mid, cid, g.current_user_id),
        )
        target = cur.fetchone()
        if not target or target["role"] != "assistant":
            return jsonify({"error": "Assistant message not found."}), 404

        user_msg_id = target.get("parent_message_id")
        if not user_msg_id:
            cur.execute(
                """
                SELECT id::text AS id
                FROM messages
                WHERE conversation_id = %s
                  AND user_id = %s
                  AND role = 'user'
                  AND created_at <= %s
                ORDER BY created_at DESC
                LIMIT 1;
                """,
                (cid, g.current_user_id, target["created_at"]),
            )
            prev_user = cur.fetchone()
            if not prev_user:
                return jsonify({"error": "No preceding user message found."}), 400
            user_msg_id = prev_user["id"]

        # Remove target assistant response and any later messages before regenerating
        cur.execute(
            """
            DELETE FROM messages
            WHERE conversation_id = %s
              AND user_id = %s
              AND created_at >= %s;
            """,
            (cid, g.current_user_id, target["created_at"]),
        )

    return _sse_response(
        stream_assistant_response(
            user_id=g.current_user_id,
            conversation_id=cid,
            user_message_id=user_msg_id,
            model_id=parsed.model_id,
            use_rag=parsed.use_rag,
            temperature=parsed.temperature,
            max_tokens=parsed.max_tokens,
        )
    )


@chat_bp.patch("/<uuid:convo_id>/messages/<uuid:msg_id>")
@require_auth
@limiter.limit("30 per minute")
def edit_and_resend(convo_id, msg_id):
    """Edit an earlier user message, truncate subsequent turns, and stream a new answer."""
    cid = str(convo_id)
    mid = str(msg_id)
    payload = request.get_json(silent=True) or {}
    try:
        parsed = EditMessageRequest.model_validate(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation failed", "details": exc.errors()}), 422

    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            SELECT id::text AS id, role, created_at
            FROM messages
            WHERE id = %s AND conversation_id = %s AND user_id = %s;
            """,
            (mid, cid, g.current_user_id),
        )
        target = cur.fetchone()
        if not target or target["role"] != "user":
            return jsonify({"error": "User message not found."}), 404

        cur.execute(
            """
            DELETE FROM messages
            WHERE conversation_id = %s
              AND user_id = %s
              AND created_at > %s;
            """,
            (cid, g.current_user_id, target["created_at"]),
        )
        cur.execute(
            """
            UPDATE messages
            SET content = %s, edited_at = NOW()
            WHERE id = %s AND user_id = %s;
            """,
            (parsed.content.strip(), mid, g.current_user_id),
        )

    return _sse_response(
        stream_assistant_response(
            user_id=g.current_user_id,
            conversation_id=cid,
            user_message_id=mid,
            model_id=parsed.model_id,
            use_rag=parsed.use_rag,
            temperature=parsed.temperature,
            max_tokens=parsed.max_tokens,
        )
    )
