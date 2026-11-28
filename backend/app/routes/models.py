"""REST routes for Bedrock model discovery, filtering, enablement, and defaults."""

from __future__ import annotations

from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
from flask import Blueprint, g, jsonify, request
from pydantic import BaseModel, ValidationError

from app.services.bedrock.discovery import (
    list_models_from_db,
    sync_models_to_db,
)
from app.utils.auth import require_auth
from app.utils.db import get_db_cursor

models_bp = Blueprint("models", __name__, url_prefix="/api/models")


class ModelPatchRequest(BaseModel):
    """Payload to enable/disable a model or set it as the current user's default."""

    is_enabled: bool | None = None
    set_as_default: bool | None = None


@models_bp.get("")
@require_auth
def get_models():
    """List models with search, provider, capability, and availability filters."""
    search = request.args.get("search")
    provider = request.args.get("provider")
    capability = request.args.get("capability")
    include_unavailable = (
        request.args.get("include_unavailable", "false").lower() == "true"
    )

    try:
        items = list_models_from_db(
            search=search,
            provider=provider,
            capability=capability,
            include_unavailable=include_unavailable,
        )
        providers = sorted({m["provider_name"] for m in items})
        return jsonify(
            {
                "models": items,
                "count": len(items),
                "providers": providers,
            }
        ), 200
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": f"Failed to load models: {exc}"}), 500


@models_bp.post("/sync")
@require_auth
def sync_models():
    """Refresh catalog from Amazon Bedrock ListFoundationModels and ListInferenceProfiles."""
    try:
        summary = sync_models_to_db()
        items = list_models_from_db(
            include_unavailable=(
                request.args.get("include_unavailable", "true").lower() == "true"
            ),
            auto_sync_if_empty=False,
        )
        return jsonify({"summary": summary, "models": items}), 200
    except NoCredentialsError:
        return jsonify({"error": "AWS credentials are not configured."}), 503
    except ClientError as exc:
        err = exc.response.get("Error", {})
        return (
            jsonify(
                {
                    "code": err.get("Code", "ClientError"),
                    "error": err.get("Message", str(exc)),
                }
            ),
            502,
        )
    except BotoCoreError as exc:
        return jsonify({"error": str(exc)}), 502
    except Exception as exc:  # noqa: BLE001
        return (
            jsonify(
                {
                    "error": f"Database or sync error ({type(exc).__name__}): {exc}. Ensure PostgreSQL + pgvector is connected and schemas 001_init.sql and 002_workspace_schema.sql are applied."
                }
            ),
            503,
        )


@models_bp.patch("/<path:model_id>")
@require_auth
def update_model(model_id: str):
    """Enable/disable a model or set it as the user's default model."""
    payload = request.get_json(silent=True) or {}
    try:
        parsed = ModelPatchRequest.model_validate(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation failed", "details": exc.errors()}), 422

    with get_db_cursor(commit=True) as cur:
        cur.execute("SELECT * FROM models WHERE model_id = %s;", (model_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"error": f"Model '{model_id}' not found."}), 404

        if parsed.is_enabled is not None:
            if parsed.is_enabled and row["availability_status"] != "available":
                return (
                    jsonify(
                        {
                            "error": row.get("availability_reason")
                            or "Unavailable models cannot be enabled."
                        }
                    ),
                    400,
                )
            cur.execute(
                """
                UPDATE models
                SET is_enabled = %s, updated_at = NOW()
                WHERE model_id = %s;
                """,
                (parsed.is_enabled, model_id),
            )

        if parsed.set_as_default:
            if row["availability_status"] != "available" or not row["supports_chat"]:
                return (
                    jsonify(
                        {
                            "error": "Only available chat-capable models can be set as default."
                        }
                    ),
                    400,
                )
            cur.execute(
                """
                UPDATE users
                SET default_model_id = %s, updated_at = NOW()
                WHERE id = %s;
                """,
                (model_id, g.current_user_id),
            )

        cur.execute("SELECT * FROM models WHERE model_id = %s;", (model_id,))
        updated = cur.fetchone()

    return jsonify(
        {
            "model_id": updated["model_id"],
            "is_enabled": bool(updated["is_enabled"]),
            "availability_status": updated["availability_status"],
            "is_default_updated": bool(parsed.set_as_default),
        }
    ), 200
