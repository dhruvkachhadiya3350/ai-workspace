"""REST routes for user-scoped workspace projects."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request
from pydantic import BaseModel, Field, ValidationError

from app.utils.auth import require_auth
from app.utils.db import get_db_cursor

projects_bp = Blueprint("projects", __name__, url_prefix="/api/projects")


class ProjectCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    system_prompt: str | None = Field(default=None, max_length=4000)


class ProjectPatchRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    system_prompt: str | None = Field(default=None, max_length=4000)


def _serialize_project(row: dict) -> dict:
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "description": row.get("description"),
        "system_prompt": row.get("system_prompt"),
        "conversation_count": int(row.get("conversation_count") or 0),
        "created_at": row["created_at"].isoformat() if row.get("created_at") else None,
        "updated_at": row["updated_at"].isoformat() if row.get("updated_at") else None,
    }


@projects_bp.get("")
@require_auth
def list_projects():
    """List all projects owned by the authenticated user."""
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT
                p.id::text AS id,
                p.name,
                p.description,
                p.system_prompt,
                p.created_at,
                p.updated_at,
                COUNT(c.id) FILTER (WHERE c.archived_at IS NULL) AS conversation_count
            FROM projects p
            LEFT JOIN conversations c ON c.project_id = p.id AND c.user_id = p.user_id
            WHERE p.user_id = %s
            GROUP BY p.id
            ORDER BY p.updated_at DESC;
            """,
            (g.current_user_id,),
        )
        rows = cur.fetchall()
    return jsonify({"projects": [_serialize_project(r) for r in rows]}), 200


@projects_bp.post("")
@require_auth
def create_project():
    """Create a project owned by the authenticated user."""
    payload = request.get_json(silent=True) or {}
    try:
        parsed = ProjectCreateRequest.model_validate(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation failed", "details": exc.errors()}), 422

    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            INSERT INTO projects (user_id, name, description, system_prompt)
            VALUES (%s, %s, %s, %s)
            RETURNING id::text AS id, name, description, system_prompt, created_at, updated_at;
            """,
            (
                g.current_user_id,
                parsed.name.strip(),
                (parsed.description or "").strip() or None,
                (parsed.system_prompt or "").strip() or None,
            ),
        )
        row = cur.fetchone()
    return jsonify({"project": _serialize_project(row)}), 201


@projects_bp.patch("/<uuid:project_id>")
@require_auth
def update_project(project_id):
    """Update a user-owned project."""
    payload = request.get_json(silent=True) or {}
    try:
        parsed = ProjectPatchRequest.model_validate(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation failed", "details": exc.errors()}), 422

    with get_db_cursor(commit=True) as cur:
        cur.execute(
            "SELECT * FROM projects WHERE id = %s AND user_id = %s;",
            (str(project_id), g.current_user_id),
        )
        existing = cur.fetchone()
        if not existing:
            return jsonify({"error": "Project not found."}), 404

        cur.execute(
            """
            UPDATE projects
            SET name = %s,
                description = %s,
                system_prompt = %s,
                updated_at = NOW()
            WHERE id = %s AND user_id = %s
            RETURNING id::text AS id, name, description, system_prompt, created_at, updated_at;
            """,
            (
                parsed.name.strip() if parsed.name is not None else existing["name"],
                (
                    parsed.description.strip() or None
                    if parsed.description is not None
                    else existing.get("description")
                ),
                (
                    parsed.system_prompt.strip() or None
                    if parsed.system_prompt is not None
                    else existing.get("system_prompt")
                ),
                str(project_id),
                g.current_user_id,
            ),
        )
        updated = cur.fetchone()
    return jsonify({"project": _serialize_project(updated)}), 200


@projects_bp.delete("/<uuid:project_id>")
@require_auth
def delete_project(project_id):
    """Delete a user-owned project (conversations remain ungrouped)."""
    with get_db_cursor(commit=True) as cur:
        cur.execute(
            "DELETE FROM projects WHERE id = %s AND user_id = %s RETURNING id::text AS id;",
            (str(project_id), g.current_user_id),
        )
        deleted = cur.fetchone()
    if not deleted:
        return jsonify({"error": "Project not found."}), 404
    return jsonify({"deleted_id": deleted["id"]}), 200
