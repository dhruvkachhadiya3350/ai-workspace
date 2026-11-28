"""Authentication, Argon2id password hashing, JWT tokens, and @require_auth guard."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import wraps
from typing import Any, Callable

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from flask import g, jsonify, request

from app.config.settings import get_settings
from app.utils.db import get_db_cursor

AUTH_COOKIE_NAME = "ai_workspace_token"
_password_hasher = PasswordHasher()


def hash_password(plain_password: str) -> str:
    """Hash a password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(password_hash: str, plain_password: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    if not password_hash or password_hash.startswith("!"):
        return False
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False


def create_access_token(user_id: str, email: str) -> str:
    """Create a signed HS256 JWT token."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user_id,
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.jwt_expiration_hours)).timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm="HS256")


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Decode and validate an access token; returns payload or None."""
    settings = get_settings()
    try:
        return jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None


def extract_token_from_request() -> str | None:
    """Read JWT from HTTP-only cookie or Authorization: Bearer header."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    cookie_token = request.cookies.get(AUTH_COOKIE_NAME)
    return cookie_token.strip() if cookie_token else None


def resolve_authenticated_user() -> dict[str, Any] | None:
    """Return active user dict if authenticated (or dev fallback when AUTH_ENABLED=false)."""
    settings = get_settings()
    token = extract_token_from_request()
    if token:
        payload = decode_access_token(token)
        if payload and payload.get("sub"):
            with get_db_cursor(commit=False) as cur:
                cur.execute(
                    """
                    SELECT id::text AS id, email, display_name, default_model_id, preferences, is_active, created_at
                    FROM users
                    WHERE id = %s AND is_active = TRUE;
                    """,
                    (payload["sub"],),
                )
                user = cur.fetchone()
            if user:
                return user

    if not settings.auth_enabled and settings.app_env == "development":
        with get_db_cursor(commit=False) as cur:
            cur.execute(
                """
                SELECT id::text AS id, email, display_name, default_model_id, preferences, is_active, created_at
                FROM users
                WHERE id = %s AND is_active = TRUE;
                """,
                (settings.dev_user_id,),
            )
            return cur.fetchone()

    return None


def require_auth(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Protect an API endpoint, injecting g.current_user and g.current_user_id."""

    @wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        user = resolve_authenticated_user()
        if not user:
            return jsonify({"error": "Authentication required."}), 401
        g.current_user = user
        g.current_user_id = user["id"]
        return fn(*args, **kwargs)

    return wrapper
