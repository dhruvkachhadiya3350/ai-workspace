"""Model registry resolving Bedrock model records and runtime adapters."""

from __future__ import annotations

from app.services.bedrock.adapters.base import (
    BaseModelAdapter,
    CapabilityError,
    ModelRecord,
)
from app.services.bedrock.adapters.converse_adapter import ConverseAdapter
from app.services.bedrock.adapters.invoke_adapter import SpecializedInvokeAdapter
from app.services.bedrock.discovery import row_to_model_record
from app.utils.db import get_db_cursor


def get_model_record(model_id: str) -> ModelRecord | None:
    """Fetch a single model record from PostgreSQL by model_id or target_invoke_id."""
    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT * FROM models
            WHERE model_id = %s OR target_invoke_id = %s
            LIMIT 1;
            """,
            (model_id, model_id),
        )
        row = cur.fetchone()
    return row_to_model_record(row) if row else None


def resolve_chat_adapter(
    model_id: str, *, has_images: bool = False
) -> tuple[BaseModelAdapter, ModelRecord]:
    """Validate chat & vision capabilities and return the appropriate adapter."""
    record = get_model_record(model_id)
    if not record:
        raise CapabilityError(
            f"Model '{model_id}' was not found in the registry. Sync models from AWS Bedrock first."
        )
    if record.availability_status != "available":
        raise CapabilityError(
            record.availability_reason
            or f"Model '{record.display_name}' is unavailable ({record.availability_status})."
        )
    if not record.supports_chat:
        raise CapabilityError(
            f"Model '{record.display_name}' does not support text chat (modalities: {', '.join(record.output_modalities)})."
        )
    if not record.is_enabled:
        raise CapabilityError(
            f"Model '{record.display_name}' is currently disabled in workspace settings."
        )
    if has_images and not record.supports_vision:
        raise CapabilityError(
            f"Model '{record.display_name}' does not support image inputs. "
            "Select a vision-capable model or attach text/OCR documents instead."
        )

    adapter: BaseModelAdapter = (
        ConverseAdapter() if record.uses_converse_api else SpecializedInvokeAdapter()
    )
    return adapter, record


def get_default_chat_model(preferred_model_id: str | None = None) -> ModelRecord | None:
    """Resolve user default model, or fallback to the first enabled chat-capable model."""
    if preferred_model_id:
        rec = get_model_record(preferred_model_id)
        if (
            rec
            and rec.is_enabled
            and rec.supports_chat
            and rec.availability_status == "available"
        ):
            return rec

    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT * FROM models
            WHERE availability_status = 'available'
              AND supports_chat = TRUE
              AND is_enabled = TRUE
            ORDER BY
              (inference_mode = 'INFERENCE_PROFILE') DESC,
              (provider_name = 'Amazon') DESC,
              display_name ASC
            LIMIT 1;
            """
        )
        row = cur.fetchone()
    return row_to_model_record(row) if row else None
