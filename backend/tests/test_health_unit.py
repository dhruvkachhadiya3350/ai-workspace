"""Unit tests for Phase 1 Flask routes and settings helpers."""

from __future__ import annotations

from app import create_app


def test_health_endpoint_reports_degraded_without_env(monkeypatch):
    monkeypatch.setattr(
        "app.routes.health.check_database_health",
        lambda: {
            "configured": False,
            "target": "<not configured>",
            "connected": False,
            "postgres_version": None,
            "pgvector_installed": False,
            "pgvector_version": None,
            "migrations": [],
            "error": "DATABASE_URL environment variable is empty.",
        },
    )
    monkeypatch.setattr(
        "app.routes.health.check_aws_bedrock_health",
        lambda: {
            "region": "us-east-1",
            "profile": None,
            "credentials_valid": False,
            "account_masked": None,
            "bedrock_reachable": False,
            "foundation_models_count": None,
            "inference_profiles_count": None,
            "error": "No AWS credentials found.",
        },
    )

    client = create_app().test_client()
    resp = client.get("/api/health")
    assert resp.status_code == 503
    data = resp.get_json()
    assert data["status"] == "degraded"
    assert data["database"]["connected"] is False
    assert data["aws"]["bedrock_reachable"] is False


def test_bedrock_test_validates_payload():
    client = create_app().test_client()
    resp = client.post("/api/health/bedrock-test", json={"prompt": ""})
    assert resp.status_code == 422
    assert resp.get_json()["error"] == "Validation failed"


def test_list_preview_models_filters_legacy_profiles(monkeypatch):
    from app.services.bedrock import client as bedrock_client

    class FakeBedrock:
        def list_foundation_models(self):
            return {
                "modelSummaries": [
                    {
                        "modelId": "anthropic.claude-3-sonnet-20240229-v1:0",
                        "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-3-sonnet-20240229-v1:0",
                        "modelName": "Claude 3 Sonnet",
                        "providerName": "Anthropic",
                        "inputModalities": ["TEXT", "IMAGE"],
                        "outputModalities": ["TEXT"],
                        "inferenceTypesSupported": ["INFERENCE_PROFILE"],
                        "responseStreamingSupported": True,
                        "modelLifecycle": {"status": "LEGACY"},
                    },
                    {
                        "modelId": "amazon.nova-lite-v1:0",
                        "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-lite-v1:0",
                        "modelName": "Nova Lite",
                        "providerName": "Amazon",
                        "inputModalities": ["TEXT", "IMAGE"],
                        "outputModalities": ["TEXT"],
                        "inferenceTypesSupported": ["ON_DEMAND", "INFERENCE_PROFILE"],
                        "responseStreamingSupported": True,
                        "modelLifecycle": {"status": "ACTIVE"},
                    },
                ]
            }

        def list_inference_profiles(self, maxResults=100):
            return {
                "inferenceProfileSummaries": [
                    {
                        "inferenceProfileId": "us.anthropic.claude-3-sonnet-20240229-v1:0",
                        "inferenceProfileName": "US Claude 3 Sonnet",
                        "status": "ACTIVE",
                        "type": "SYSTEM_DEFINED",
                        "models": [
                            {
                                "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-3-sonnet-20240229-v1:0"
                            }
                        ],
                    },
                    {
                        "inferenceProfileId": "us.ghost.eol-model-v1:0",
                        "inferenceProfileName": "US Ghost EOL Model",
                        "status": "ACTIVE",
                        "type": "SYSTEM_DEFINED",
                        "models": [
                            {
                                "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/ghost.eol-model-v1:0"
                            }
                        ],
                    },
                    {
                        "inferenceProfileId": "us.amazon.nova-lite-v1:0",
                        "inferenceProfileName": "US Nova Lite",
                        "status": "ACTIVE",
                        "type": "SYSTEM_DEFINED",
                        "models": [
                            {
                                "modelArn": "arn:aws:bedrock:us-east-1::foundation-model/amazon.nova-lite-v1:0"
                            }
                        ],
                    },
                ]
            }

    class FakeSession:
        def client(self, service_name, config=None):
            assert service_name == "bedrock"
            return FakeBedrock()

    monkeypatch.setattr(bedrock_client, "create_boto_session", lambda: FakeSession())
    models = bedrock_client.list_preview_models(limit=10)
    ids = [m["id"] for m in models]
    assert "us.anthropic.claude-3-sonnet-20240229-v1:0" not in ids
    assert "us.ghost.eol-model-v1:0" not in ids
    assert "us.amazon.nova-lite-v1:0" in ids
    assert models[0]["provider"] == "Amazon"
