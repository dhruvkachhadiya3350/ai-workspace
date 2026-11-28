"""Amazon Bedrock client helpers for Phase 1 connectivity and smoke tests."""

from __future__ import annotations

import time
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from app.config.settings import get_settings

BOTO_CONFIG = Config(
    connect_timeout=5,
    read_timeout=60,
    retries={"max_attempts": 2, "mode": "standard"},
)


def create_boto_session() -> boto3.Session:
    """Create a boto3 Session using explicit credentials or an AWS profile."""
    settings = get_settings()
    if settings.aws_access_key_id and settings.aws_secret_access_key:
        return boto3.Session(
            aws_access_key_id=settings.aws_access_key_id,
            aws_secret_access_key=settings.aws_secret_access_key,
            aws_session_token=settings.aws_session_token,
            region_name=settings.aws_region,
        )
    if settings.aws_profile:
        return boto3.Session(
            profile_name=settings.aws_profile,
            region_name=settings.aws_region,
        )
    return boto3.Session(region_name=settings.aws_region)


def _mask_account_id(account_id: str | None) -> str | None:
    if not account_id or len(account_id) < 4:
        return account_id
    return f"****{account_id[-4:]}"


def check_aws_bedrock_health() -> dict[str, Any]:
    """Verify AWS credentials via STS and Bedrock control-plane visibility."""
    settings = get_settings()
    result: dict[str, Any] = {
        "region": settings.aws_region,
        "profile": settings.aws_profile,
        "credentials_valid": False,
        "account_masked": None,
        "bedrock_reachable": False,
        "foundation_models_count": None,
        "inference_profiles_count": None,
        "error": None,
    }

    try:
        session = create_boto_session()
        sts = session.client("sts", config=BOTO_CONFIG)
        identity = sts.get_caller_identity()
        result["credentials_valid"] = True
        result["account_masked"] = _mask_account_id(identity.get("Account"))

        bedrock = session.client("bedrock", config=BOTO_CONFIG)
        fm_resp = bedrock.list_foundation_models()
        result["foundation_models_count"] = len(fm_resp.get("modelSummaries", []))

        ip_resp = bedrock.list_inference_profiles(maxResults=100)
        result["inference_profiles_count"] = len(
            ip_resp.get("inferenceProfileSummaries", [])
        )
        result["bedrock_reachable"] = True
    except NoCredentialsError:
        result["error"] = (
            "No AWS credentials found. Configure AWS_PROFILE or set credentials in backend/.env."
        )
    except ClientError as exc:
        err = exc.response.get("Error", {})
        result["error"] = f"{err.get('Code', 'ClientError')}: {err.get('Message', str(exc))}"
    except BotoCoreError as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {exc}"

    return result


def _build_foundation_model_index(bedrock_client: Any) -> dict[str, dict[str, Any]]:
    """Fetch foundation models indexed by both modelArn and modelId."""
    fm_resp = bedrock_client.list_foundation_models()
    index: dict[str, dict[str, Any]] = {}
    for model in fm_resp.get("modelSummaries", []):
        model_id = model.get("modelId")
        model_arn = model.get("modelArn")
        if model_id:
            index[model_id] = model
        if model_arn:
            index[model_arn] = model
    return index


def _is_active_text_chat_model(model: dict[str, Any]) -> bool:
    """Return True only if foundation model is ACTIVE and supports TEXT in/out."""
    lifecycle = (model.get("modelLifecycle") or {}).get("status", "ACTIVE")
    if lifecycle != "ACTIVE":
        return False
    inputs = set(model.get("inputModalities") or [])
    outputs = set(model.get("outputModalities") or [])
    return "TEXT" in inputs and "TEXT" in outputs


def list_preview_models(limit: int = 30) -> list[dict[str, Any]]:
    """Return a concise preview of active Bedrock inference profiles and on-demand text models."""
    session = create_boto_session()
    bedrock = session.client("bedrock", config=BOTO_CONFIG)
    fm_index = _build_foundation_model_index(bedrock)
    preview: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    # Prioritize active inference profiles whose underlying foundation models are ACTIVE text models
    ip_resp = bedrock.list_inference_profiles(maxResults=100)
    for profile in ip_resp.get("inferenceProfileSummaries", []):
        if profile.get("status") != "ACTIVE":
            continue

        underlying_refs = profile.get("models") or []
        resolved_models: list[dict[str, Any]] = []
        for ref in underlying_refs:
            marn = ref.get("modelArn") or ""
            fm = fm_index.get(marn)
            if not fm and "::foundation-model/" in marn:
                fm = fm_index.get(marn.split("::foundation-model/", 1)[1])
            if fm:
                resolved_models.append(fm)

        # Skip system profiles whose backing foundation models are missing (e.g. EOL/delisted)
        # or whose resolved models are LEGACY / non-TEXT chat models.
        if not resolved_models or not all(
            _is_active_text_chat_model(m) for m in resolved_models
        ):
            continue

        provider = resolved_models[0].get("providerName", "Unknown")
        profile_id = profile["inferenceProfileId"]
        seen_ids.add(profile_id)
        preview.append(
            {
                "id": profile_id,
                "name": profile.get("inferenceProfileName", profile_id),
                "provider": provider,
                "inference_mode": "INFERENCE_PROFILE",
                "streaming": bool(
                    resolved_models[0].get("responseStreamingSupported", True)
                ),
            }
        )
        if len(preview) >= limit:
            return preview

    for model in fm_index.values():
        model_id = model.get("modelId")
        if not model_id or model_id in seen_ids:
            continue
        if not _is_active_text_chat_model(model):
            continue
        inf_types = model.get("inferenceTypesSupported") or []
        if "ON_DEMAND" not in inf_types:
            continue

        seen_ids.add(model_id)
        preview.append(
            {
                "id": model_id,
                "name": model.get("modelName", model_id),
                "provider": model.get("providerName", "Unknown"),
                "inference_mode": "ON_DEMAND",
                "streaming": bool(model.get("responseStreamingSupported", False)),
            }
        )
        if len(preview) >= limit:
            break

    return preview


def _resolve_test_model_id(requested_model_id: str | None) -> str:
    """Resolve explicit model ID, env BEDROCK_TEST_MODEL_ID, or first discovered candidate."""
    settings = get_settings()
    if requested_model_id and requested_model_id.strip():
        return requested_model_id.strip()
    if settings.bedrock_test_model_id:
        return settings.bedrock_test_model_id

    candidates = list_preview_models(limit=10)
    if not candidates:
        raise RuntimeError(
            "No active Bedrock text models or inference profiles found in this region. "
            "Specify a model_id explicitly or verify AWS_REGION."
        )
    return candidates[0]["id"]


def run_bedrock_test_prompt(
    prompt: str,
    model_id: str | None = None,
    system_prompt: str | None = None,
) -> dict[str, Any]:
    """Send a real prompt to Amazon Bedrock Converse API and return response + exact usage."""
    target_model_id = _resolve_test_model_id(model_id)
    session = create_boto_session()
    runtime = session.client("bedrock-runtime", config=BOTO_CONFIG)

    kwargs: dict[str, Any] = {
        "modelId": target_model_id,
        "messages": [
            {
                "role": "user",
                "content": [{"text": prompt}],
            }
        ],
        "inferenceConfig": {
            "maxTokens": 512,
            "temperature": 0.4,
        },
    }
    if system_prompt and system_prompt.strip():
        kwargs["system"] = [{"text": system_prompt.strip()}]

    start = time.perf_counter()
    response = runtime.converse(**kwargs)
    latency_ms = round((time.perf_counter() - start) * 1000, 2)

    output_blocks = response.get("output", {}).get("message", {}).get("content", [])
    text_parts = [block["text"] for block in output_blocks if "text" in block]
    reply_text = "\n".join(text_parts).strip()

    usage = response.get("usage", {})
    return {
        "model_id": target_model_id,
        "reply": reply_text,
        "stop_reason": response.get("stopReason"),
        "usage": {
            "input_tokens": usage.get("inputTokens"),
            "output_tokens": usage.get("outputTokens"),
            "total_tokens": usage.get("totalTokens"),
        },
        "latency_ms": latency_ms,
    }
