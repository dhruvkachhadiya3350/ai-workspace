"""Application configuration loaded securely from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent

load_dotenv(PROJECT_ROOT / ".env", override=False)
load_dotenv(BACKEND_DIR / ".env", override=True)


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_csv(value: str | None, default: list[str]) -> list[str]:
    if not value:
        return default
    items = [item.strip() for item in value.split(",") if item.strip()]
    return items or default


@dataclass(frozen=True)
class Settings:
    """Immutable application settings."""

    app_env: str
    auth_enabled: bool
    dev_user_id: str
    flask_host: str
    flask_port: int
    flask_debug: bool
    secret_key: str
    jwt_expiration_hours: int
    cookie_secure: bool
    cors_origins: tuple[str, ...]
    rate_limit_default: str
    database_url: str
    aws_region: str
    aws_profile: str | None
    aws_access_key_id: str | None
    aws_secret_access_key: str | None
    aws_session_token: str | None
    bedrock_test_model_id: str | None
    bedrock_title_model_id: str | None
    bedrock_embedding_model_id: str
    embedding_dimension: int
    s3_bucket_name: str | None
    s3_prefix: str
    max_upload_bytes: int
    rag_chunk_size: int
    rag_chunk_overlap: int
    rag_top_k: int
    enable_textract: bool
    enable_cloudwatch: bool
    pricing_catalog_path: str | None

    def safe_database_summary(self) -> str:
        """Return database URL without exposing credentials."""
        if not self.database_url:
            return "<not configured>"
        parsed = urlparse(self.database_url)
        host = parsed.hostname or "localhost"
        port = f":{parsed.port}" if parsed.port else ""
        dbname = parsed.path.lstrip("/") or "<default>"
        return f"{parsed.scheme}://{host}{port}/{dbname}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Build and cache application settings from environment variables."""
    app_env = os.getenv("APP_ENV", "development").strip()
    max_upload_mb = max(1, int(os.getenv("MAX_UPLOAD_MB", "20")))
    return Settings(
        app_env=app_env,
        auth_enabled=_as_bool(os.getenv("AUTH_ENABLED"), default=True),
        dev_user_id=os.getenv(
            "DEV_USER_ID", "00000000-0000-0000-0000-000000000001"
        ).strip(),
        flask_host=os.getenv("FLASK_HOST", "127.0.0.1").strip(),
        flask_port=int(os.getenv("FLASK_PORT", "5000")),
        flask_debug=_as_bool(os.getenv("FLASK_DEBUG"), default=True),
        secret_key=os.getenv("SECRET_KEY", "dev-insecure-change-me").strip(),
        jwt_expiration_hours=max(1, int(os.getenv("JWT_EXPIRATION_HOURS", "24"))),
        cookie_secure=_as_bool(
            os.getenv("COOKIE_SECURE"), default=(app_env == "production")
        ),
        cors_origins=tuple(
            _parse_csv(
                os.getenv("CORS_ORIGINS"),
                ["http://localhost:3000", "http://127.0.0.1:3000"],
            )
        ),
        rate_limit_default=os.getenv("RATE_LIMIT_DEFAULT", "200 per minute").strip(),
        database_url=os.getenv("DATABASE_URL", "").strip(),
        aws_region=os.getenv("AWS_REGION", "us-east-1").strip(),
        aws_profile=(os.getenv("AWS_PROFILE") or "").strip() or None,
        aws_access_key_id=(os.getenv("AWS_ACCESS_KEY_ID") or "").strip() or None,
        aws_secret_access_key=(os.getenv("AWS_SECRET_ACCESS_KEY") or "").strip()
        or None,
        aws_session_token=(os.getenv("AWS_SESSION_TOKEN") or "").strip() or None,
        bedrock_test_model_id=(os.getenv("BEDROCK_TEST_MODEL_ID") or "").strip()
        or None,
        bedrock_title_model_id=(os.getenv("BEDROCK_TITLE_MODEL_ID") or "").strip()
        or None,
        bedrock_embedding_model_id=os.getenv(
            "BEDROCK_EMBEDDING_MODEL_ID", "amazon.titan-embed-text-v2:0"
        ).strip(),
        embedding_dimension=max(64, int(os.getenv("EMBEDDING_DIMENSION", "1024"))),
        s3_bucket_name=(os.getenv("S3_BUCKET_NAME") or "").strip() or None,
        s3_prefix=os.getenv("S3_PREFIX", "workspace-uploads").strip().strip("/")
        or "workspace-uploads",
        max_upload_bytes=max_upload_mb * 1024 * 1024,
        rag_chunk_size=max(200, int(os.getenv("RAG_CHUNK_SIZE", "1200"))),
        rag_chunk_overlap=max(0, int(os.getenv("RAG_CHUNK_OVERLAP", "200"))),
        rag_top_k=max(1, int(os.getenv("RAG_TOP_K", "6"))),
        enable_textract=_as_bool(os.getenv("ENABLE_TEXTRACT"), default=False),
        enable_cloudwatch=_as_bool(os.getenv("ENABLE_CLOUDWATCH"), default=False),
        pricing_catalog_path=(os.getenv("PRICING_CATALOG_PATH") or "").strip() or None,
    )
