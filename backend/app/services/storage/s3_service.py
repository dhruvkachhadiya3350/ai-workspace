"""Amazon S3 storage helper for private encrypted workspace attachments."""

from __future__ import annotations

from botocore.exceptions import BotoCoreError, ClientError

from app.config.settings import get_settings
from app.services.bedrock.client import BOTO_CONFIG, create_boto_session


class StorageConfigError(RuntimeError):
    """Raised when Amazon S3 bucket configuration is missing."""


class StorageOperationError(RuntimeError):
    """Raised when an S3 read/write/delete fails."""


def build_s3_key(
    *,
    user_id: str,
    conversation_id: str,
    attachment_id: str,
    sanitized_filename: str,
) -> str:
    """Build a strictly user- and conversation-scoped S3 object key."""
    prefix = get_settings().s3_prefix
    return f"{prefix}/{user_id}/{conversation_id}/{attachment_id}_{sanitized_filename}"


def _get_bucket_and_client():
    settings = get_settings()
    if not settings.s3_bucket_name:
        raise StorageConfigError(
            "S3_BUCKET_NAME is not configured in .env. Set a private Amazon S3 bucket name for document uploads."
        )
    client = create_boto_session().client("s3", config=BOTO_CONFIG)
    return settings.s3_bucket_name, client


def upload_bytes(*, s3_key: str, data: bytes, content_type: str) -> str:
    """Upload validated file bytes to Amazon S3 with AES256 server-side encryption."""
    bucket, s3 = _get_bucket_and_client()
    try:
        s3.put_object(
            Bucket=bucket,
            Key=s3_key,
            Body=data,
            ContentType=content_type,
            ServerSideEncryption="AES256",
        )
        return bucket
    except (ClientError, BotoCoreError) as exc:
        raise StorageOperationError(f"S3 upload failed: {exc}") from exc


def download_bytes(*, bucket: str, s3_key: str) -> bytes:
    """Download object bytes from Amazon S3 after backend ownership verification."""
    client = create_boto_session().client("s3", config=BOTO_CONFIG)
    try:
        response = client.get_object(Bucket=bucket, Key=s3_key)
        return response["Body"].read()
    except (ClientError, BotoCoreError) as exc:
        raise StorageOperationError(f"S3 download failed: {exc}") from exc


def delete_object(*, bucket: str, s3_key: str) -> None:
    """Delete object from Amazon S3 (best-effort cleanup on attachment/chat deletion)."""
    client = create_boto_session().client("s3", config=BOTO_CONFIG)
    try:
        client.delete_object(Bucket=bucket, Key=s3_key)
    except (ClientError, BotoCoreError) as exc:
        raise StorageOperationError(f"S3 delete failed: {exc}") from exc
