"""Unit tests for Phase 2 Bedrock model discovery, classification, and adapters."""

from __future__ import annotations

import json
import pytest

from app.services.bedrock.adapters.base import (
    CapabilityError,
    ChatImageAttachment,
    ChatMessageInput,
    ChatRequest,
    ModelRecord,
)
from app.services.bedrock.adapters.converse_adapter import ConverseAdapter
from app.services.bedrock.adapters.embedding_adapter import EmbeddingAdapter
from app.services.bedrock.discovery import classify_bedrock_inventory


def test_classify_bedrock_inventory_across_providers_and_modalities():
    foundation_models = [
        {
            "modelId": "anthropic.claude-sonnet-4-5-20250929-v1:0",
            "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-sonnet-4-5-20250929-v1:0",
            "modelName": "Claude Sonnet 4.5",
            "providerName": "Anthropic",
            "inputModalities": ["TEXT", "IMAGE"],
            "outputModalities": ["TEXT"],
            "inferenceTypesSupported": ["INFERENCE_PROFILE"],
            "responseStreamingSupported": True,
            "modelLifecycle": {"status": "ACTIVE"},
        },
        {
            "modelId": "deepseek.v3.2",
            "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/deepseek.v3.2",
            "modelName": "DeepSeek V3.2",
            "providerName": "DeepSeek",
            "inputModalities": ["TEXT"],
            "outputModalities": ["TEXT"],
            "inferenceTypesSupported": ["ON_DEMAND"],
            "responseStreamingSupported": True,
            "modelLifecycle": {"status": "ACTIVE"},
        },
        {
            "modelId": "amazon.titan-embed-text-v2:0",
            "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0",
            "modelName": "Titan Text Embeddings V2",
            "providerName": "Amazon",
            "inputModalities": ["TEXT"],
            "outputModalities": ["EMBEDDING"],
            "inferenceTypesSupported": ["ON_DEMAND"],
            "responseStreamingSupported": False,
            "modelLifecycle": {"status": "ACTIVE"},
        },
        {
            "modelId": "stability.stable-image-ultra-v1:1",
            "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/stability.stable-image-ultra-v1:1",
            "modelName": "Stable Image Ultra",
            "providerName": "Stability AI",
            "inputModalities": ["TEXT", "IMAGE"],
            "outputModalities": ["IMAGE"],
            "inferenceTypesSupported": ["ON_DEMAND"],
            "responseStreamingSupported": False,
            "modelLifecycle": {"status": "ACTIVE"},
        },
        {
            "modelId": "twelvelabs.marengo-embed-2-7-v1:0",
            "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/twelvelabs.marengo-embed-2-7-v1:0",
            "modelName": "Marengo Embed",
            "providerName": "TwelveLabs",
            "inputModalities": ["TEXT", "VIDEO"],
            "outputModalities": ["EMBEDDING"],
            "inferenceTypesSupported": ["PROVISIONED"],
            "responseStreamingSupported": False,
            "modelLifecycle": {"status": "ACTIVE"},
        },
        {
            "modelId": "vendor.provisioned-chat-v1:0",
            "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/vendor.provisioned-chat-v1:0",
            "modelName": "Provisioned Chat",
            "providerName": "CustomVendor",
            "inputModalities": ["TEXT"],
            "outputModalities": ["TEXT"],
            "inferenceTypesSupported": ["PROVISIONED"],
            "responseStreamingSupported": True,
            "modelLifecycle": {"status": "ACTIVE"},
        },
    ]

    inference_profiles = [
        {
            "inferenceProfileId": "us.anthropic.claude-sonnet-4-5-20250929-v1:0",
            "inferenceProfileName": "US Claude Sonnet 4.5",
            "inferenceProfileArn": "arn:aws:bedrock:us-east-1:123:inference-profile/us.anthropic.claude-sonnet-4-5-20250929-v1:0",
            "status": "ACTIVE",
            "type": "SYSTEM_DEFINED",
            "models": [
                {
                    "modelArn": "arn:aws:bedrock:us-west-2::foundation-model/anthropic.claude-sonnet-4-5-20250929-v1:0"
                }
            ],
        },
        {
            "inferenceProfileId": "us.anthropic.claude-3-sonnet-20240229-v1:0",
            "inferenceProfileName": "US Claude 3 Sonnet EOL",
            "status": "ACTIVE",
            "type": "SYSTEM_DEFINED",
            "models": [
                {
                    "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-3-sonnet-20240229-v1:0"
                }
            ],
        },
    ]

    catalog = {
        row["model_id"]: row
        for row in classify_bedrock_inventory(
            foundation_models=foundation_models,
            inference_profiles=inference_profiles,
        )
    }

    # Cross-region profile resolved via foundation model ID across us-west-2 ARN
    claude_profile = catalog["us.anthropic.claude-sonnet-4-5-20250929-v1:0"]
    assert claude_profile["supports_chat"] is True
    assert claude_profile["supports_vision"] is True
    assert claude_profile["inference_mode"] == "INFERENCE_PROFILE"
    assert claude_profile["availability_status"] == "available"
    # Raw profile-only FM suppressed when covered by active profile
    assert "anthropic.claude-sonnet-4-5-20250929-v1:0" not in catalog

    # EOL/delisted profile marked unavailable
    eol = catalog["us.anthropic.claude-3-sonnet-20240229-v1:0"]
    assert eol["supports_chat"] is False
    assert eol["is_enabled"] is False
    assert eol["availability_status"] == "legacy_eol"

    # On-demand DeepSeek chat model
    ds = catalog["deepseek.v3.2"]
    assert ds["supports_chat"] is True
    assert ds["supports_vision"] is False
    assert ds["inference_mode"] == "ON_DEMAND"

    # Embedding model excluded from chat
    emb = catalog["amazon.titan-embed-text-v2:0"]
    assert emb["supports_embedding"] is True
    assert emb["supports_chat"] is False

    # Image generation excluded from chat
    img = catalog["stability.stable-image-ultra-v1:1"]
    assert img["supports_chat"] is False
    assert img["availability_status"] == "specialized_non_chat"

    # Provisioned-only chat excluded from on-demand chat
    prov = catalog["vendor.provisioned-chat-v1:0"]
    assert prov["supports_chat"] is False
    assert prov["availability_status"] == "provisioned_only"


def test_converse_adapter_rejects_image_for_non_vision_model():
    model = ModelRecord(
        model_id="deepseek.v3.2",
        foundation_model_id="deepseek.v3.2",
        provider_name="DeepSeek",
        display_name="DeepSeek V3.2",
        inference_mode="ON_DEMAND",
        target_invoke_id="deepseek.v3.2",
        inference_profile_arn=None,
        input_modalities=("TEXT",),
        output_modalities=("TEXT",),
        supported_inference_types=("ON_DEMAND",),
        supports_streaming=True,
        supports_vision=False,
        supports_embedding=False,
        supports_chat=True,
        uses_converse_api=True,
        availability_status="available",
        availability_reason=None,
        is_enabled=True,
    )
    req = ChatRequest(
        model=model,
        messages=(
            ChatMessageInput(
                role="user",
                text="Describe this image",
                images=(
                    ChatImageAttachment(
                        filename="test.png", image_format="png", data=b"123"
                    ),
                ),
            ),
        ),
    )
    with pytest.raises(CapabilityError):
        ConverseAdapter().chat(req)


def test_converse_adapter_streams_deltas_and_usage(monkeypatch):
    class FakeRuntime:
        def converse_stream(self, **kwargs):
            assert kwargs["modelId"] == "us.amazon.nova-lite-v1:0"
            return {
                "stream": [
                    {"contentBlockDelta": {"delta": {"text": "Hello "}}},
                    {"contentBlockDelta": {"delta": {"text": "world!"}}},
                    {"messageStop": {"stopReason": "end_turn"}},
                    {
                        "metadata": {
                            "usage": {
                                "inputTokens": 12,
                                "outputTokens": 4,
                                "totalTokens": 16,
                            }
                        }
                    },
                ]
            }

    class FakeSession:
        def client(self, service_name, config=None):
            assert service_name == "bedrock-runtime"
            return FakeRuntime()

    monkeypatch.setattr(
        "app.services.bedrock.adapters.converse_adapter.create_boto_session",
        lambda: FakeSession(),
    )

    model = ModelRecord(
        model_id="us.amazon.nova-lite-v1:0",
        foundation_model_id="amazon.nova-lite-v1:0",
        provider_name="Amazon",
        display_name="Nova Lite",
        inference_mode="INFERENCE_PROFILE",
        target_invoke_id="us.amazon.nova-lite-v1:0",
        inference_profile_arn=None,
        input_modalities=("TEXT",),
        output_modalities=("TEXT",),
        supported_inference_types=("INFERENCE_PROFILE",),
        supports_streaming=True,
        supports_vision=False,
        supports_embedding=False,
        supports_chat=True,
        uses_converse_api=True,
        availability_status="available",
        availability_reason=None,
        is_enabled=True,
    )
    events = list(
        ConverseAdapter().chat_stream(
            ChatRequest(
                model=model,
                messages=(ChatMessageInput(role="user", text="Hi"),),
            )
        )
    )
    deltas = [e.text for e in events if e.event_type == "delta"]
    meta = [e for e in events if e.event_type == "metadata"][0]
    assert "".join(deltas) == "Hello world!"
    assert meta.input_tokens == 12
    assert meta.output_tokens == 4
    assert meta.stop_reason == "end_turn"


def test_embedding_adapter_validates_dimension(monkeypatch):
    class FakeBody:
        def __init__(self, payload: bytes):
            self._payload = payload

        def read(self):
            return self._payload

    class FakeRuntime:
        def invoke_model(self, **kwargs):
            return {
                "body": FakeBody(
                    json.dumps(
                        {"embedding": [0.1] * 1024, "inputTextTokenCount": 5}
                    ).encode("utf-8")
                )
            }

    class FakeSession:
        def client(self, service_name, config=None):
            return FakeRuntime()

    monkeypatch.setattr(
        "app.services.bedrock.adapters.embedding_adapter.create_boto_session",
        lambda: FakeSession(),
    )

    res = EmbeddingAdapter(
        model_id="amazon.titan-embed-text-v2:0", expected_dimension=1024
    ).embed_text("Sample chunk text")
    assert res.dimensions == 1024
    assert res.input_tokens == 5


def test_sync_models_to_db_handles_datetime_in_raw_metadata(monkeypatch):
    from contextlib import contextmanager
    from datetime import datetime, timezone
    from app.services.bedrock import discovery

    captured_params = []

    class FakeCursor:
        def execute(self, _sql, params):
            # Force standard json.dumps to verify datetime does not raise TypeError
            json.dumps(params["raw_metadata"].obj)
            captured_params.append(params)

    @contextmanager
    def fake_cursor(*, commit=True, register_pgvector=True):
        yield FakeCursor()

    monkeypatch.setattr(discovery, "get_db_cursor", fake_cursor)
    monkeypatch.setattr(
        discovery,
        "discover_bedrock_catalog",
        lambda: [
            {
                "model_id": "us.amazon.nova-lite-v1:0",
                "foundation_model_id": "amazon.nova-lite-v1:0",
                "provider_name": "Amazon",
                "display_name": "US Nova Lite",
                "inference_mode": "INFERENCE_PROFILE",
                "target_invoke_id": "us.amazon.nova-lite-v1:0",
                "inference_profile_arn": "arn:aws:bedrock:us-east-1:123:inference-profile/us.amazon.nova-lite-v1:0",
                "input_modalities": ["TEXT"],
                "output_modalities": ["TEXT"],
                "supported_inference_types": ["INFERENCE_PROFILE"],
                "supports_streaming": True,
                "supports_vision": False,
                "supports_embedding": False,
                "supports_chat": True,
                "uses_converse_api": True,
                "availability_status": "available",
                "availability_reason": None,
                "is_enabled": True,
                "pricing_meta": None,
                "raw_metadata": {
                    "createdAt": datetime.now(timezone.utc),
                },
            }
        ],
    )

    summary = discovery.sync_models_to_db()
    assert summary["total_synced"] == 1
    assert summary["chat_available"] == 1
    assert isinstance(captured_params[0]["raw_metadata"].obj["createdAt"], str)
