"""Attachment upload, validation, S3 storage, extraction, RAG indexing, and download routes."""

from __future__ import annotations

import uuid

from flask import Blueprint, Response, g, jsonify, request

from app.routes.conversations import _serialize_attachment
from app.services.rag.extractors import extract_document_content
from app.services.rag.indexer import index_attachment_text
from app.services.storage.s3_service import (
    StorageConfigError,
    StorageOperationError,
    build_s3_key,
    delete_object,
    download_bytes,
    upload_bytes,
)
from app.services.storage.validators import (
    FileValidationError,
    validate_uploaded_file,
)
from app.utils.auth import require_auth
from app.utils.db import get_db_cursor
from app.utils.rate_limit import limiter

attachments_bp = Blueprint("attachments", __name__, url_prefix="/api")


@attachments_bp.get("/conversations/<uuid:convo_id>/attachments")
@require_auth
def list_attachments(convo_id):
    """List attachments scoped to the user's conversation."""
    cid = str(convo_id)
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            "SELECT 1 FROM conversations WHERE id = %s AND user_id = %s;",
            (cid, g.current_user_id),
        )
        if not cur.fetchone():
            return jsonify({"error": "Conversation not found."}), 404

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
        rows = cur.fetchall()
    return jsonify({"attachments": [_serialize_attachment(r) for r in rows]}), 200


@attachments_bp.post("/conversations/<uuid:convo_id>/attachments")
@require_auth
@limiter.limit("20 per minute")
def upload_attachment(convo_id):
    """Validate, store in S3, extract content, and index into pgvector."""
    cid = str(convo_id)
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            "SELECT 1 FROM conversations WHERE id = %s AND user_id = %s AND archived_at IS NULL;",
            (cid, g.current_user_id),
        )
        if not cur.fetchone():
            return jsonify({"error": "Conversation not found."}), 404

    uploaded = request.files.get("file")
    if not uploaded:
        return jsonify({"error": "Multipart form field 'file' is required."}), 400

    raw_bytes = uploaded.read()
    try:
        validated = validate_uploaded_file(uploaded.filename, raw_bytes)
    except FileValidationError as exc:
        return jsonify({"error": str(exc)}), 400

    attachment_id = str(uuid.uuid4())
    s3_key = build_s3_key(
        user_id=g.current_user_id,
        conversation_id=cid,
        attachment_id=attachment_id,
        sanitized_filename=validated.sanitized_filename,
    )

    try:
        bucket = upload_bytes(
            s3_key=s3_key,
            data=validated.data,
            content_type=validated.mime_type,
        )
    except StorageConfigError as exc:
        return jsonify({"error": str(exc)}), 503
    except StorageOperationError as exc:
        return jsonify({"error": str(exc)}), 502

    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO attachments (
                id, user_id, conversation_id, original_filename, sanitized_filename,
                file_ext, mime_type, byte_size, sha256_hash, s3_bucket, s3_key,
                is_image, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'extracting');
            """,
            (
                attachment_id,
                g.current_user_id,
                cid,
                validated.original_filename,
                validated.sanitized_filename,
                validated.file_ext,
                validated.mime_type,
                validated.byte_size,
                validated.sha256_hash,
                bucket,
                s3_key,
                validated.is_image,
            ),
        )

    # Extract text (and optionally OCR via Textract)
    try:
        extracted = extract_document_content(
            raw_bytes=validated.data,
            file_ext=validated.file_ext,
            is_image=validated.is_image,
        )
        extracted_text = extracted.text
        extraction_method = extracted.extraction_method
        notes = extracted.notes
    except Exception as exc:  # noqa: BLE001
        with get_db_cursor(commit=True) as cur:
            cur.execute(
                """
                UPDATE attachments
                SET status = 'failed', error_message = %s, updated_at = NOW()
                WHERE id = %s;
                """,
                (f"Extraction error: {exc}", attachment_id),
            )
            cur.execute("SELECT * FROM attachments WHERE id = %s;", (attachment_id,))
            failed_row = cur.fetchone()
        return jsonify({"attachment": _serialize_attachment(failed_row)}), 201

    chunk_count = 0
    final_status = "ready"
    error_message = notes

    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            UPDATE attachments
            SET extraction_method = %s,
                extracted_text = %s,
                extracted_text_chars = %s,
                status = %s,
                error_message = %s,
                updated_at = NOW()
            WHERE id = %s;
            """,
            (
                extraction_method,
                extracted_text,
                len(extracted_text),
                "embedding" if extracted_text else "ready",
                notes,
                attachment_id,
            ),
        )

    if extracted_text:
        try:
            chunk_count = index_attachment_text(
                attachment_id=attachment_id,
                user_id=g.current_user_id,
                conversation_id=cid,
                filename=validated.original_filename,
                extracted_text=extracted_text,
            )
            final_status = "ready"
        except Exception as exc:  # noqa: BLE001
            # Keep extracted_text stored; report exact RAG embedding failure honestly
            final_status = "failed"
            error_message = f"Embedding indexing failed: {exc}"

    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            UPDATE attachments
            SET chunk_count = %s,
                status = %s,
                error_message = %s,
                updated_at = NOW()
            WHERE id = %s
            RETURNING id::text AS id, conversation_id::text AS conversation_id,
                      original_filename, file_ext, mime_type, byte_size, is_image,
                      extraction_method, extracted_text_chars, chunk_count,
                      status, error_message, created_at;
            """,
            (chunk_count, final_status, error_message, attachment_id),
        )
        row = cur.fetchone()

    return jsonify({"attachment": _serialize_attachment(row)}), 201


@attachments_bp.post("/attachments/<uuid:att_id>/reindex")
@require_auth
def reindex_attachment(att_id):
    """Retry pgvector embedding indexing for an existing extracted attachment."""
    aid = str(att_id)
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT id::text AS id, conversation_id::text AS conversation_id,
                   original_filename, extracted_text
            FROM attachments
            WHERE id = %s AND user_id = %s;
            """,
            (aid, g.current_user_id),
        )
        row = cur.fetchone()
    if not row:
        return jsonify({"error": "Attachment not found."}), 404
    if not row.get("extracted_text"):
        return jsonify({"error": "Attachment has no extracted text to index."}), 400

    try:
        chunk_count = index_attachment_text(
            attachment_id=aid,
            user_id=g.current_user_id,
            conversation_id=row["conversation_id"],
            filename=row["original_filename"],
            extracted_text=row["extracted_text"],
        )
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": f"Reindexing failed: {exc}"}), 502

    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            UPDATE attachments
            SET chunk_count = %s, status = 'ready', error_message = NULL, updated_at = NOW()
            WHERE id = %s
            RETURNING id::text AS id, conversation_id::text AS conversation_id,
                      original_filename, file_ext, mime_type, byte_size, is_image,
                      extraction_method, extracted_text_chars, chunk_count,
                      status, error_message, created_at;
            """,
            (chunk_count, aid),
        )
        updated = cur.fetchone()
    return jsonify({"attachment": _serialize_attachment(updated)}), 200


@attachments_bp.get("/attachments/<uuid:att_id>/download")
@require_auth
def download_attachment(att_id):
    """Download an attachment from S3 strictly after user ownership verification."""
    aid = str(att_id)
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT original_filename, mime_type, s3_bucket, s3_key
            FROM attachments
            WHERE id = %s AND user_id = %s;
            """,
            (aid, g.current_user_id),
        )
        row = cur.fetchone()
    if not row:
        return jsonify({"error": "Attachment not found."}), 404

    try:
        data = download_bytes(bucket=row["s3_bucket"], s3_key=row["s3_key"])
    except StorageOperationError as exc:
        return jsonify({"error": str(exc)}), 502

    return Response(
        data,
        mimetype=row["mime_type"],
        headers={
            "Content-Disposition": f'inline; filename="{row["original_filename"]}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@attachments_bp.delete("/attachments/<uuid:att_id>")
@require_auth
def delete_attachment(att_id):
    """Delete an attachment, its vector chunks, and its S3 object."""
    aid = str(att_id)
    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            DELETE FROM attachments
            WHERE id = %s AND user_id = %s
            RETURNING id::text AS id, s3_bucket, s3_key;
            """,
            (aid, g.current_user_id),
        )
        deleted = cur.fetchone()
    if not deleted:
        return jsonify({"error": "Attachment not found."}), 404

    try:
        delete_object(bucket=deleted["s3_bucket"], s3_key=deleted["s3_key"])
    except StorageOperationError:
        pass

    return jsonify({"deleted_id": deleted["id"]}), 200
