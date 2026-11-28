"""Phase 1 health diagnostics and live Amazon Bedrock smoke-test routes."""

from __future__ import annotations

from datetime import datetime, timezone

from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
from flask import Blueprint, jsonify, request
from pydantic import BaseModel, Field, ValidationError

from app.config.settings import get_settings
from app.services.bedrock.client import (
    check_aws_bedrock_health,
    list_preview_models,
    run_bedrock_test_prompt,
)
from app.utils.db import check_database_health

health_bp = Blueprint("health", __name__, url_prefix="/api/health")


class BedrockTestRequest(BaseModel):
    """Validated payload for Phase 1 live Bedrock test endpoint."""

    prompt: str = Field(..., min_length=1, max_length=4000)
    model_id: str | None = Field(default=None, max_length=256)
    system_prompt: str | None = Field(default=None, max_length=2000)


@health_bp.get("")
def health_status():
    """Report application, PostgreSQL/pgvector, and AWS Bedrock connectivity."""
    settings = get_settings()
    db_health = check_database_health()
    aws_health = check_aws_bedrock_health()

    all_ok = (
        db_health["connected"]
        and db_health["pgvector_installed"]
        and aws_health["credentials_valid"]
        and aws_health["bedrock_reachable"]
    )

    return jsonify(
        {
            "status": "ok" if all_ok else "degraded",
            "environment": settings.app_env,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "database": db_health,
            "aws": aws_health,
        }
    ), (200 if all_ok else 503)


@health_bp.get("/models-preview")
def models_preview():
    """List a preview of real Bedrock models and inference profiles for Phase 1 testing."""
    try:
        models = list_preview_models(limit=40)
        return jsonify({"models": models, "count": len(models)}), 200
    except NoCredentialsError:
        return jsonify({"error": "AWS credentials are not configured."}), 503
    except ClientError as exc:
        err = exc.response.get("Error", {})
        return (
            jsonify(
                {
                    "error": err.get("Message", str(exc)),
                    "code": err.get("Code", "ClientError"),
                }
            ),
            502,
        )
    except BotoCoreError as exc:
        return jsonify({"error": str(exc)}), 502


@health_bp.post("/bedrock-test")
def bedrock_test():
    """Execute a real Amazon Bedrock Converse call for Phase 1 verification."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Request body must be valid JSON."}), 400

    try:
        parsed = BedrockTestRequest.model_validate(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation failed", "details": exc.errors()}), 422

    try:
        result = run_bedrock_test_prompt(
            prompt=parsed.prompt,
            model_id=parsed.model_id,
            system_prompt=parsed.system_prompt,
        )
        return jsonify(result), 200
    except NoCredentialsError:
        return jsonify({"error": "AWS credentials are not configured."}), 503
    except ClientError as exc:
        err = exc.response.get("Error", {})
        return (
            jsonify(
                {
                    "error": err.get("Message", str(exc)),
                    "code": err.get("Code", "ClientError"),
                }
            ),
            502,
        )
    except (BotoCoreError, RuntimeError) as exc:
        return jsonify({"error": str(exc)}), 502
