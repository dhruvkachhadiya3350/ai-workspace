"""File upload validation: allowlists, max sizes, magic-byte & image/UTF-8 verification."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import filetype
from PIL import Image, UnidentifiedImageError

from app.config.settings import get_settings
from app.utils.security import sanitize_filename

DOCUMENT_EXTENSIONS = {".pdf", ".docx", ".txt", ".csv", ".xlsx", ".json"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg"}
CODE_EXTENSIONS = {
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".java",
    ".go",
    ".rs",
    ".c",
    ".cpp",
    ".h",
    ".cs",
    ".rb",
    ".php",
    ".sh",
    ".sql",
    ".html",
    ".css",
    ".md",
    ".yaml",
    ".yml",
    ".xml",
    ".toml",
}
ALLOWED_EXTENSIONS = DOCUMENT_EXTENSIONS | IMAGE_EXTENSIONS | CODE_EXTENSIONS

TEXT_LIKE_EXTENSIONS = {".txt", ".csv", ".json"} | CODE_EXTENSIONS


class FileValidationError(ValueError):
    """Raised when an uploaded file fails security or format checks."""


@dataclass(frozen=True)
class ValidatedUpload:
    """Result of strict pre-storage upload validation."""

    original_filename: str
    sanitized_filename: str
    file_ext: str
    mime_type: str
    byte_size: int
    sha256_hash: str
    is_image: bool
    image_format: str | None
    data: bytes


def validate_uploaded_file(filename: str | None, raw_bytes: bytes) -> ValidatedUpload:
    """Validate extension, size, magic bytes, and content safety before S3 upload."""
    if not filename or not filename.strip():
        raise FileValidationError("Filename is required.")

    settings = get_settings()
    byte_size = len(raw_bytes)
    if byte_size == 0:
        raise FileValidationError("Uploaded file is empty.")
    if byte_size > settings.max_upload_bytes:
        max_mb = settings.max_upload_bytes // (1024 * 1024)
        raise FileValidationError(
            f"File exceeds maximum allowed size of {max_mb} MB."
        )

    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise FileValidationError(
            f"Unsupported file type '{ext or '<none>'}'. Allowed: PDF, DOCX, TXT, CSV, XLSX, JSON, PNG, JPG, and supported source code files."
        )

    guessed = filetype.guess(raw_bytes[:4096])
    guessed_mime = guessed.mime if guessed else None

    is_image = ext in IMAGE_EXTENSIONS
    image_format: str | None = None
    mime_type = "application/octet-stream"

    if is_image:
        if guessed_mime not in {"image/png", "image/jpeg"}:
            raise FileValidationError(
                "File content does not match a valid PNG or JPEG image."
            )
        try:
            with Image.open(BytesIO(raw_bytes)) as img:
                img.verify()
                detected_fmt = (img.format or "").lower()
        except (UnidentifiedImageError, OSError, SyntaxError) as exc:
            raise FileValidationError(f"Invalid or corrupted image file: {exc}") from exc

        if detected_fmt not in {"png", "jpeg"}:
            raise FileValidationError(
                f"Unsupported image encoding '{detected_fmt}'. Only PNG and JPEG are allowed."
            )
        image_format = detected_fmt
        mime_type = f"image/{detected_fmt}"

    elif ext == ".pdf":
        if b"%PDF-" not in raw_bytes[:1024]:
            raise FileValidationError("File content is not a valid PDF header.")
        mime_type = "application/pdf"

    elif ext in {".docx", ".xlsx"}:
        if not raw_bytes.startswith(b"PK\x03\x04"):
            raise FileValidationError(
                f"File content is not a valid Office Open XML ({ext}) archive."
            )
        mime_type = (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            if ext == ".docx"
            else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    elif ext in TEXT_LIKE_EXTENSIONS:
        # Reject disguised binaries or executables
        if b"\x00" in raw_bytes[:8192]:
            raise FileValidationError(
                "Binary NUL bytes detected inside text/code file."
            )
        if guessed_mime and not guessed_mime.startswith("text/"):
            raise FileValidationError(
                f"Unexpected binary signature ({guessed_mime}) in text/code file."
            )
        try:
            raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise FileValidationError(
                "Text or source code file must be valid UTF-8 encoded."
            ) from exc

        mime_map = {
            ".csv": "text/csv",
            ".json": "application/json",
            ".md": "text/markdown",
            ".html": "text/html",
            ".css": "text/css",
        }
        mime_type = mime_map.get(ext, "text/plain")

    digest = hashlib.sha256(raw_bytes).hexdigest()
    return ValidatedUpload(
        original_filename=filename.strip(),
        sanitized_filename=safe_name,
        file_ext=ext,
        mime_type=mime_type,
        byte_size=byte_size,
        sha256_hash=digest,
        is_image=is_image,
        image_format=image_format,
        data=raw_bytes,
    )
