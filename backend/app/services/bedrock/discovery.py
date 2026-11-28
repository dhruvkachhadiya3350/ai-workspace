"""Amazon Bedrock model & inference-profile discovery and PostgreSQL catalog sync."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from psycopg.types.json import Jsonb

from app.config.settings import PROJECT_ROOT, get_settings
from app.services.bedrock.adapters.base import ModelRecord
from app.services.bedrock.client import BOTO_CONFIG, create_boto_session
from app.utils.db import get_db_cursor

NON_CONVERSE_TEXT_PREFIXES = ("ai21.j2-",)


def load_pricing_catalog() -> dict[str, dict[str, Any]]:
    """Load optional verified per-1k-token pricing JSON; never fabricate prices."""
    settings = get_settings()
    if not settings.pricing_catalog_path:
        return {}
    candidate = Path(settings.pricing_catalog_path)
    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate
    if not candidate.exists():
        return {}
    try:
        data = json.loads(candidate.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _extract_model_id_from_arn(arn: str | None) -> str | None:
    if not arn:
        return None
    marker = "::foundation-model/"
    if marker in arn:
        return arn.split(marker, 1)[1].strip() or None
    return None


def _uses_converse(model_id: str) -> bool:
    lower = model_id.lower()
    return not any(lower.startswith(prefix) for prefix in NON_CONVERSE_TEXT_PREFIXES)


def _list_all_inference_profiles(bedrock_client: Any) -> list[dict[str, Any]]:
    profiles: list[dict[str, Any]] = []
    next_token: str | None = None
    while True:
        kwargs: dict[str, Any] = {"maxResults": 100}
        if next_token:
            kwargs["nextToken"] = next_token
        resp = bedrock_client.list_inference_profiles(**kwargs)
        profiles.extend(resp.get("inferenceProfileSummaries", []))
        next_token = resp.get("nextToken")
        if not next_token:
            break
    return profiles


def discover_bedrock_catalog(
    pricing_catalog: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Discover Bedrock foundation models & inference profiles and classify capabilities."""
    session = create_boto_session()
    bedrock = session.client("bedrock", config=BOTO_CONFIG)
    return classify_bedrock_inventory(
        foundation_models=bedrock.list_foundation_models().get("modelSummaries", []),
        inference_profiles=_list_all_inference_profiles(bedrock),
        pricing_catalog=pricing_catalog if pricing_catalog is not None else load_pricing_catalog(),
    )


def classify_bedrock_inventory(
    *,
    foundation_models: list[dict[str, Any]],
    inference_profiles: list[dict[str, Any]],
    pricing_catalog: dict[str, dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Pure classification logic converting raw Bedrock API payloads into catalog rows."""
    pricing = pricing_catalog or {}
    fm_by_id: dict[str, dict[str, Any]] = {}
    fm_by_arn: dict[str, dict[str, Any]] = {}
    for fm in foundation_models:
        mid = fm.get("modelId")
        marn = fm.get("modelArn")
        if mid:
            fm_by_id[mid] = fm
        if marn:
            fm_by_arn[marn] = fm

    catalog: dict[str, dict[str, Any]] = {}
    covered_profile_only_fm_ids: set[str] = set()

    # 1. Process Inference Profiles (cross-region / system / application profiles)
    for profile in inference_profiles:
        profile_id = profile.get("inferenceProfileId")
        if not profile_id:
            continue
        profile_status = profile.get("status", "ACTIVE")
        underlying_refs = profile.get("models") or []
        resolved_fms: list[dict[str, Any]] = []
        extracted_fm_ids: list[str] = []

        for ref in underlying_refs:
            marn = ref.get("modelArn")
            extracted_id = _extract_model_id_from_arn(marn)
            if extracted_id:
                extracted_fm_ids.append(extracted_id)
            fm = fm_by_arn.get(marn) or (fm_by_id.get(extracted_id) if extracted_id else None)
            if fm:
                resolved_fms.append(fm)

        base_fm = resolved_fms[0] if resolved_fms else None
        base_fm_id = (
            base_fm.get("modelId")
            if base_fm
            else (extracted_fm_ids[0] if extracted_fm_ids else None)
        )

        if profile_status != "ACTIVE" or not resolved_fms:
            catalog[profile_id] = {
                "model_id": profile_id,
                "foundation_model_id": base_fm_id,
                "provider_name": (
                    base_fm.get("providerName", "Unknown")
                    if base_fm
                    else profile.get("type", "AWS")
                ),
                "display_name": profile.get("inferenceProfileName", profile_id),
                "inference_mode": "UNAVAILABLE",
                "target_invoke_id": profile_id,
                "inference_profile_arn": profile.get("inferenceProfileArn"),
                "input_modalities": (base_fm or {}).get("inputModalities", []),
                "output_modalities": (base_fm or {}).get("outputModalities", []),
                "supported_inference_types": ["INFERENCE_PROFILE"],
                "supports_streaming": False,
                "supports_vision": False,
                "supports_embedding": False,
                "supports_chat": False,
                "uses_converse_api": True,
                "availability_status": "legacy_eol",
                "availability_reason": "Underlying foundation model is legacy/EOL or unavailable in this region.",
                "is_enabled": False,
                "pricing_meta": pricing.get(profile_id) or pricing.get(base_fm_id or ""),
                "raw_metadata": profile,
            }
            continue

        lifecycle_ok = all(
            ((fm.get("modelLifecycle") or {}).get("status", "ACTIVE") == "ACTIVE")
            for fm in resolved_fms
        )
        inputs = list(base_fm.get("inputModalities") or [])
        outputs = list(base_fm.get("outputModalities") or [])
        is_text_chat = "TEXT" in inputs and "TEXT" in outputs
        is_embedding = "EMBEDDING" in outputs

        if not lifecycle_ok:
            avail_status = "legacy_eol"
            avail_reason = "Foundation model lifecycle status is LEGACY."
            supports_chat = False
            inference_mode = "UNAVAILABLE"
        elif is_embedding:
            avail_status = "available"
            avail_reason = "Embedding model (used only for RAG indexing)."
            supports_chat = False
            inference_mode = "INFERENCE_PROFILE"
        elif not is_text_chat:
            avail_status = "specialized_non_chat"
            avail_reason = f"Specialized output modalities ({', '.join(outputs) or 'non-text'}); excluded from text chat."
            supports_chat = False
            inference_mode = "SPECIALIZED"
        else:
            avail_status = "available"
            avail_reason = None
            supports_chat = True
            inference_mode = "INFERENCE_PROFILE"

        if base_fm_id and "ON_DEMAND" not in (base_fm.get("inferenceTypesSupported") or []):
            covered_profile_only_fm_ids.add(base_fm_id)

        catalog[profile_id] = {
            "model_id": profile_id,
            "foundation_model_id": base_fm_id,
            "provider_name": base_fm.get("providerName", "Unknown"),
            "display_name": profile.get("inferenceProfileName", profile_id),
            "inference_mode": inference_mode,
            "target_invoke_id": profile_id,
            "inference_profile_arn": profile.get("inferenceProfileArn"),
            "input_modalities": inputs,
            "output_modalities": outputs,
            "supported_inference_types": ["INFERENCE_PROFILE"],
            "supports_streaming": bool(base_fm.get("responseStreamingSupported", True)),
            "supports_vision": supports_chat and ("IMAGE" in inputs),
            "supports_embedding": is_embedding,
            "supports_chat": supports_chat,
            "uses_converse_api": _uses_converse(base_fm_id or profile_id) and supports_chat,
            "availability_status": avail_status,
            "availability_reason": avail_reason,
            "is_enabled": (avail_status == "available"),
            "pricing_meta": pricing.get(profile_id) or pricing.get(base_fm_id or ""),
            "raw_metadata": {"profile": profile, "foundation_model": base_fm},
        }

    # 2. Process Foundation Models
    for fm in foundation_models:
        model_id = fm.get("modelId")
        if not model_id or model_id in catalog:
            continue

        inf_types = list(fm.get("inferenceTypesSupported") or [])
        inputs = list(fm.get("inputModalities") or [])
        outputs = list(fm.get("outputModalities") or [])
        lifecycle = (fm.get("modelLifecycle") or {}).get("status", "ACTIVE")

        # Skip redundant raw FM entry when it is profile-only and already represented by an active profile
        if model_id in covered_profile_only_fm_ids and "ON_DEMAND" not in inf_types:
            continue

        is_embedding = "EMBEDDING" in outputs
        is_text_chat = "TEXT" in inputs and "TEXT" in outputs

        if lifecycle != "ACTIVE":
            inference_mode = "UNAVAILABLE"
            avail_status = "legacy_eol"
            avail_reason = f"Model lifecycle status is {lifecycle}."
            supports_chat = False
            is_enabled = False
        elif is_embedding:
            inference_mode = "ON_DEMAND" if "ON_DEMAND" in inf_types else "SPECIALIZED"
            avail_status = "available" if "ON_DEMAND" in inf_types else "provisioned_only"
            avail_reason = "Embedding model (for RAG indexing; excluded from text chat)."
            supports_chat = False
            is_enabled = avail_status == "available"
        elif not is_text_chat:
            inference_mode = "SPECIALIZED"
            avail_status = "specialized_non_chat"
            avail_reason = f"Specialized non-chat modality ({', '.join(outputs) or 'unknown'}); excluded from text chat."
            supports_chat = False
            is_enabled = False
        elif "ON_DEMAND" in inf_types:
            inference_mode = "ON_DEMAND"
            avail_status = "available"
            avail_reason = None
            supports_chat = True
            is_enabled = True
        elif "INFERENCE_PROFILE" in inf_types:
            inference_mode = "UNAVAILABLE"
            avail_status = "requires_inference_profile_unavailable"
            avail_reason = "Requires an active inference profile, none found in this region."
            supports_chat = False
            is_enabled = False
        else:
            inference_mode = "PROVISIONED"
            avail_status = "provisioned_only"
            avail_reason = "Requires Provisioned Throughput (on-demand inference not supported)."
            supports_chat = False
            is_enabled = False

        catalog[model_id] = {
            "model_id": model_id,
            "foundation_model_id": model_id,
            "provider_name": fm.get("providerName", "Unknown"),
            "display_name": fm.get("modelName", model_id),
            "inference_mode": inference_mode,
            "target_invoke_id": model_id,
            "inference_profile_arn": None,
            "input_modalities": inputs,
            "output_modalities": outputs,
            "supported_inference_types": inf_types,
            "supports_streaming": bool(fm.get("responseStreamingSupported", False)),
            "supports_vision": supports_chat and ("IMAGE" in inputs),
            "supports_embedding": is_embedding,
            "supports_chat": supports_chat,
            "uses_converse_api": _uses_converse(model_id) and supports_chat,
            "availability_status": avail_status,
            "availability_reason": avail_reason,
            "is_enabled": is_enabled,
            "pricing_meta": pricing.get(model_id),
            "raw_metadata": fm,
        }

    return list(catalog.values())


def sync_models_to_db() -> dict[str, int]:
    """Discover Bedrock models/profiles and upsert them into PostgreSQL."""
    rows = discover_bedrock_catalog()
    inserted_or_updated = 0
    chat_available = 0

    upsert_sql = """
        INSERT INTO models (
            model_id,
            foundation_model_id,
            provider_name,
            display_name,
            inference_mode,
            target_invoke_id,
            inference_profile_arn,
            input_modalities,
            output_modalities,
            supported_inference_types,
            supports_streaming,
            supports_vision,
            supports_embedding,
            supports_chat,
            uses_converse_api,
            availability_status,
            availability_reason,
            is_enabled,
            pricing_meta,
            raw_metadata,
            last_synced_at,
            updated_at
        )
        VALUES (
            %(model_id)s,
            %(foundation_model_id)s,
            %(provider_name)s,
            %(display_name)s,
            %(inference_mode)s,
            %(target_invoke_id)s,
            %(inference_profile_arn)s,
            %(input_modalities)s,
            %(output_modalities)s,
            %(supported_inference_types)s,
            %(supports_streaming)s,
            %(supports_vision)s,
            %(supports_embedding)s,
            %(supports_chat)s,
            %(uses_converse_api)s,
            %(availability_status)s,
            %(availability_reason)s,
            %(is_enabled)s,
            %(pricing_meta)s,
            %(raw_metadata)s,
            NOW(),
            NOW()
        )
        ON CONFLICT (model_id) DO UPDATE SET
            foundation_model_id = EXCLUDED.foundation_model_id,
            provider_name = EXCLUDED.provider_name,
            display_name = EXCLUDED.display_name,
            inference_mode = EXCLUDED.inference_mode,
            target_invoke_id = EXCLUDED.target_invoke_id,
            inference_profile_arn = EXCLUDED.inference_profile_arn,
            input_modalities = EXCLUDED.input_modalities,
            output_modalities = EXCLUDED.output_modalities,
            supported_inference_types = EXCLUDED.supported_inference_types,
            supports_streaming = EXCLUDED.supports_streaming,
            supports_vision = EXCLUDED.supports_vision,
            supports_embedding = EXCLUDED.supports_embedding,
            supports_chat = EXCLUDED.supports_chat,
            uses_converse_api = EXCLUDED.uses_converse_api,
            availability_status = EXCLUDED.availability_status,
            availability_reason = EXCLUDED.availability_reason,
            is_enabled = CASE
                WHEN EXCLUDED.availability_status <> 'available' THEN FALSE
                ELSE models.is_enabled
            END,
            pricing_meta = COALESCE(EXCLUDED.pricing_meta, models.pricing_meta),
            raw_metadata = EXCLUDED.raw_metadata,
            last_synced_at = NOW(),
            updated_at = NOW();
    """

    with get_db_cursor(commit=True) as cur:
        for row in rows:
            safe_raw = json.loads(json.dumps(row["raw_metadata"], default=str))
            params = {
                **row,
                "input_modalities": Jsonb(row["input_modalities"]),
                "output_modalities": Jsonb(row["output_modalities"]),
                "supported_inference_types": Jsonb(row["supported_inference_types"]),
                "pricing_meta": Jsonb(row["pricing_meta"])
                if row["pricing_meta"] is not None
                else None,
                "raw_metadata": Jsonb(safe_raw),
            }
            cur.execute(upsert_sql, params)
            inserted_or_updated += 1
            if row["supports_chat"] and row["availability_status"] == "available":
                chat_available += 1

    return {
        "total_synced": inserted_or_updated,
        "chat_available": chat_available,
    }


def row_to_model_record(row: dict[str, Any]) -> ModelRecord:
    """Convert a PostgreSQL models row dict into a typed ModelRecord."""
    return ModelRecord(
        model_id=row["model_id"],
        foundation_model_id=row.get("foundation_model_id"),
        provider_name=row["provider_name"],
        display_name=row["display_name"],
        inference_mode=row["inference_mode"],
        target_invoke_id=row["target_invoke_id"],
        inference_profile_arn=row.get("inference_profile_arn"),
        input_modalities=tuple(row.get("input_modalities") or ()),
        output_modalities=tuple(row.get("output_modalities") or ()),
        supported_inference_types=tuple(row.get("supported_inference_types") or ()),
        supports_streaming=bool(row["supports_streaming"]),
        supports_vision=bool(row["supports_vision"]),
        supports_embedding=bool(row["supports_embedding"]),
        supports_chat=bool(row["supports_chat"]),
        uses_converse_api=bool(row["uses_converse_api"]),
        availability_status=row["availability_status"],
        availability_reason=row.get("availability_reason"),
        is_enabled=bool(row["is_enabled"]),
        pricing_meta=row.get("pricing_meta"),
    )


def serialize_model_row(row: dict[str, Any]) -> dict[str, Any]:
    """Serialize a models DB row for REST API responses (omit heavy raw_metadata)."""
    return {
        "model_id": row["model_id"],
        "foundation_model_id": row.get("foundation_model_id"),
        "provider_name": row["provider_name"],
        "display_name": row["display_name"],
        "inference_mode": row["inference_mode"],
        "target_invoke_id": row["target_invoke_id"],
        "inference_profile_arn": row.get("inference_profile_arn"),
        "input_modalities": row.get("input_modalities") or [],
        "output_modalities": row.get("output_modalities") or [],
        "supported_inference_types": row.get("supported_inference_types") or [],
        "supports_streaming": bool(row["supports_streaming"]),
        "supports_vision": bool(row["supports_vision"]),
        "supports_embedding": bool(row["supports_embedding"]),
        "supports_chat": bool(row["supports_chat"]),
        "uses_converse_api": bool(row["uses_converse_api"]),
        "availability_status": row["availability_status"],
        "availability_reason": row.get("availability_reason"),
        "is_enabled": bool(row["is_enabled"]),
        "pricing_meta": row.get("pricing_meta"),
        "last_synced_at": (
            row["last_synced_at"].isoformat() if row.get("last_synced_at") else None
        ),
    }


def list_models_from_db(
    *,
    search: str | None = None,
    provider: str | None = None,
    capability: str | None = None,
    include_unavailable: bool = False,
    auto_sync_if_empty: bool = True,
) -> list[dict[str, Any]]:
    """Query models catalog with search, provider, and capability filtering."""
    with get_db_cursor(commit=False) as cur:
        cur.execute("SELECT COUNT(*) AS cnt FROM models;")
        count_row = cur.fetchone()
        is_empty = (count_row["cnt"] == 0) if count_row else True

    if is_empty and auto_sync_if_empty:
        try:
            sync_models_to_db()
        except Exception:  # noqa: BLE001 — allow returning empty list if AWS not ready
            pass

    clauses: list[str] = []
    params: list[Any] = []

    if not include_unavailable:
        clauses.append("availability_status = 'available'")
        clauses.append("supports_chat = TRUE")

    if search and search.strip():
        clauses.append(
            "(display_name ILIKE %s OR model_id ILIKE %s OR provider_name ILIKE %s)"
        )
        like_q = f"%{search.strip()}%"
        params.extend([like_q, like_q, like_q])

    if provider and provider.strip() and provider.strip().lower() != "all":
        clauses.append("LOWER(provider_name) = LOWER(%s)")
        params.append(provider.strip())

    if capability:
        cap = capability.strip().lower()
        if cap == "vision":
            clauses.append("supports_vision = TRUE")
        elif cap == "streaming":
            clauses.append("supports_streaming = TRUE")
        elif cap == "embedding":
            clauses.append("supports_embedding = TRUE")
        elif cap == "chat":
            clauses.append("supports_chat = TRUE")

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT *
        FROM models
        {where_sql}
        ORDER BY
            (availability_status = 'available' AND supports_chat) DESC,
            is_enabled DESC,
            provider_name ASC,
            display_name ASC;
    """
    with get_db_cursor(commit=False) as cur:
        cur.execute(sql, params)
        return [serialize_model_row(r) for r in cur.fetchall()]
