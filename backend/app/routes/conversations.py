"""REST routes for conversations, search, history, and title generation."""

from __future__ import annotations

from typing import Any

from flask import Blueprint, g, jsonify, request
from pydantic import BaseModel, Field, ValidationError

from app.services.bedrock.adapters.base import CapabilityError
from app.services.bedrock.adapters.registry import (
    get_default_chat_model,
    resolve_chat_adapter,
)
from app.services.chat_service import generate_conversation_title
from app.services.storage.s3_service import StorageOperationError, delete_object
from app.utils.auth import require_auth
from app.utils.db import get_db_cursor

conversations_bp = Blueprint(
    "conversations", __name__, url_prefix="/api/conversations"
)


class ConversationCreateRequest(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    project_id: str | None = Field(default=None)
    model_id: str | None = Field(default=None, max_length=256)
    system_prompt: str | None = Field(default=None, max_length=4000)


class ConversationPatchRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    project_id: str | None = Field(default=None)
    active_model_id: str | None = Field(default=None, max_length=256)
    system_prompt: str | None = Field(default=None, max_length=4000)


def _serialize_conversation(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "project_id": str(row["project_id"]) if row.get("project_id") else None,
        "title": row["title"],
        "title_auto_generated": bool(row.get("title_auto_generated", False)),
        "active_model_id": row.get("active_model_id"),
        "system_prompt": row.get("system_prompt"),
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else None,
    }


def _serialize_message(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "conversation_id": str(row["conversation_id"]),
        "role": row["role"],
        "content": row["content"],
        "model_id": row.get("model_id"),
        "input_tokens": row.get("input_tokens"),
        "output_tokens": row.get("output_tokens"),
        "attachment_ids": row.get("attachment_ids") or [],
        "citations": row.get("citations") or [],
        "status": row["status"],
        "error_detail": row.get("error_detail"),
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        "edited_at": row["edited_at"].isoformat() if row.get("edited_at") else None,
    }


def _serialize_attachment(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(row["id"]),
        "conversation_id": str(row["conversation_id"]),
        "original_filename": row["original_filename"],
        "file_ext": row["file_ext"],
        "mime_type": row["mime_type"],
        "byte_size": int(row["byte_size"]),
        "is_image": bool(row["is_image"]),
        "extraction_method": row["extraction_method"],
        "extracted_text_chars": int(row.get("extracted_text_chars") or 0),
        "chunk_count": int(row.get("chunk_count") or 0),
        "status": row["status"],
        "error_message": row.get("error_message"),
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
    }


@conversations_bp.get("")
@require_auth
def list_conversations():
    """List user's conversations with optional project_id and text search."""
    q = (request.args.get("q") or "").strip()
    project_id = (request.args.get("project_id") or "").strip()

    clauses = ["c.user_id = %s", "c.archived_at IS NULL"]
    params: list[Any] = [g.current_user_id]

    if project_id:
        if project_id == "none":
            clauses.append("c.project_id IS NULL")
        else:
            clauses.append("c.project_id = %s")
            params.append(project_id)

    if q:
        like_q = f"%{q}%"
        clauses.append(
            """
            (
                c.title ILIKE %s
                OR EXISTS (
                    SELECT 1 FROM messages m
                    WHERE m.conversation_id = c.id
                      AND m.user_id = c.user_id
                      AND m.content ILIKE %s
                )
            )
            """
        )
        params.extend([like_q, like_q])

    where_sql = " AND ".join(clauses)
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            f"""
            SELECT c.id::text AS id, c.project_id::text AS project_id, c.title,
                   c.title_auto_generated, c.active_model_id, c.system_prompt,
                   c.created_at, c.updated_at
            FROM conversations c
            WHERE {where_sql}
            ORDER BY c.updated_at DESC
            LIMIT 100;
            """,
            params,
        )
        rows = cur.fetchall()

    return jsonify({"conversations": [_serialize_conversation(r) for r in rows]}), 200


@conversations_bp.post("")
@require_auth
def create_conversation():
    """Create a new conversation thread for the authenticated user."""
    payload = request.get_json(silent=True) or {}
    try:
        parsed = ConversationCreateRequest.model_validate(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation failed", "details": exc.errors()}), 422

    active_model_id = parsed.model_id
    if active_model_id:
        try:
            _, rec = resolve_chat_adapter(active_model_id)
            active_model_id = rec.model_id
        except CapabilityError as exc:
            return jsonify({"error": str(exc)}), 400
    else:
        default_rec = get_default_chat_model(g.current_user.get("default_model_id"))
        active_model_id = default_rec.model_id if default_rec else None

    with get_db_cursor(commit=True) as cur:
        if parsed.project_id:
            cur.execute(
                "SELECT 1 FROM projects WHERE id = %s AND user_id = %s;",
                (parsed.project_id, g.current_user_id),
            )
            if not cur.fetchone():
                return jsonify({"error": "Project not found."}), 404

        cur.execute(
            """
            INSERT INTO conversations (user_id, project_id, title, active_model_id, system_prompt)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id::text AS id, project_id::text AS project_id, title,
                      title_auto_generated, active_model_id, system_prompt,
                      created_at, updated_at;
            """,
            (
                g.current_user_id,
                parsed.project_id,
                (parsed.title or "").strip() or "New Chat",
                active_model_id,
                (parsed.system_prompt or "").strip() or None,
            ),
        )
        row = cur.fetchone()

    return jsonify({"conversation": _serialize_conversation(row)}), 201


@conversations_bp.get("/<uuid:convo_id>")
@require_auth
def get_conversation(convo_id):
    """Fetch a single owned conversation along with its messages and attachments."""
    cid = str(convo_id)
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT id::text AS id, project_id::text AS project_id, title,
                   title_auto_generated, active_model_id, system_prompt,
                   created_at, updated_at
            FROM conversations
            WHERE id = %s AND user_id = %s AND archived_at IS NULL;
            """,
            (cid, g.current_user_id),
        )
        convo = cur.fetchone()
        if not convo:
            return jsonify({"error": "Conversation not found."}), 404

        cur.execute(
            """
            SELECT id::text AS id, conversation_id::text AS conversation_id, role,
                   content, model_id, input_tokens, output_tokens, attachment_ids,
                   citations, status, error_detail, created_at, edited_at
            FROM messages
            WHERE conversation_id = %s AND user_id = %s
            ORDER BY created_at ASC;
            """,
            (cid, g.current_user_id),
        )
        msgs = cur.fetchall()

        cur.execute(
            """
            SELECT id::text AS id, conversation_id::text AS conversation_id,
                   original_filename, file_ext, mime_type, byte_size, is_image,
                   extraction_method, extracted_text_chars, chunk_count,
                   status, error_message, created_at
            FROM attachments
            WHERE conversation_id = %s AND user_id = %s
            ORDER BY created_at ASC;
            """,
            (cid, g.current_user_id),
        )
        atts = cur.fetchall()

    return (
        jsonify(
            {
                "conversation": _serialize_conversation(convo),
                "messages": [_serialize_message(m) for m in msgs],
                "attachments": [_serialize_attachment(a) for a in atts],
            }
        ),
        200,
    )


@conversations_bp.patch("/<uuid:convo_id>")
@require_auth
def update_conversation(convo_id):
    """Rename conversation, switch active model, or update project/system prompt."""
    cid = str(convo_id)
    payload = request.get_json(silent=True) or {}
    try:
        parsed = ConversationPatchRequest.model_validate(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation failed", "details": exc.errors()}), 422

    with get_db_cursor(commit=True) as cur:
        cur.execute(
            "SELECT * FROM conversations WHERE id = %s AND user_id = %s AND archived_at IS NULL;",
            (cid, g.current_user_id),
        )
        existing = cur.fetchone()
        if not existing:
            return jsonify({"error": "Conversation not found."}), 404

        new_model_id = existing.get("active_model_id")
        if parsed.active_model_id is not None:
            try:
                _, rec = resolve_chat_adapter(parsed.active_model_id)
                new_model_id = rec.model_id
            except CapabilityError as exc:
                return jsonify({"error": str(exc)}), 400

        new_project_id = existing.get("project_id")
        if "project_id" in payload:
            if parsed.project_id:
                cur.execute(
                    "SELECT 1 FROM projects WHERE id = %s AND user_id = %s;",
                    (parsed.project_id, g.current_user_id),
                )
                if not cur.fetchone():
                    return jsonify({"error": "Project not found."}), 404
                new_project_id = parsed.project_id
            else:
                new_project_id = None

        cur.execute(
            """
            UPDATE conversations
            SET title = %s,
                project_id = %s,
                active_model_id = %s,
                system_prompt = %s,
                updated_at = NOW()
            WHERE id = %s AND user_id = %s
            RETURNING id::text AS id, project_id::text AS project_id, title,
                      title_auto_generated, active_model_id, system_prompt,
                      created_at, updated_at;
            """,
            (
                parsed.title.strip() if parsed.title is not None else existing["title"],
                new_project_id,
                new_model_id,
                (
                    parsed.system_prompt.strip() or None
                    if parsed.system_prompt is not None
                    else existing.get("system_prompt")
                ),
                cid,
                g.current_user_id,
            ),
        )
        updated = cur.fetchone()

    return jsonify({"conversation": _serialize_conversation(updated)}), 200


@conversations_bp.delete("/<uuid:convo_id>")
@require_auth
def delete_conversation(convo_id):
    """Delete a user-owned conversation and clean up its S3 attachments."""
    cid = str(convo_id)
    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            SELECT s3_bucket, s3_key
            FROM attachments
            WHERE conversation_id = %s AND user_id = %s;
            """,
            (cid, g.current_user_id),
        )
        s3_objects = cur.fetchall()

        cur.execute(
            "DELETE FROM conversations WHERE id = %s AND user_id = %s RETURNING id::text AS id;",
            (cid, g.current_user_id),
        )
        deleted = cur.fetchone()

    if not deleted:
        return jsonify({"error": "Conversation not found."}), 404

    for obj in s3_objects:
        if obj.get("s3_bucket") and obj.get("s3_key"):
            try:
                delete_object(bucket=obj["s3_bucket"], s3_key=obj["s3_key"])
            except StorageOperationError:
                pass

    return jsonify({"deleted_id": deleted["id"]}), 200


@conversations_bp.post("/<uuid:convo_id>/title")
@require_auth
def regenerate_title(convo_id):
    """Generate a concise conversation title from message history via Bedrock."""
    cid = str(convo_id)
    title = generate_conversation_title(user_id=g.current_user_id, conversation_id=cid)
    if not title:
        return jsonify({"error": "Unable to generate title for this conversation."}), 400
    return jsonify({"title": title}), 200
