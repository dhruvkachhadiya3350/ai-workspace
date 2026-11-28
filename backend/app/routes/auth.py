"""Authentication, registration, session inspection, and user settings routes."""

from __future__ import annotations

import re

from flask import Blueprint, g, jsonify, make_response, request
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, ValidationError, field_validator

from app.config.settings import get_settings
from app.services.bedrock.adapters.registry import get_model_record
from app.utils.auth import (
    AUTH_COOKIE_NAME,
    create_access_token,
    hash_password,
    require_auth,
    resolve_authenticated_user,
    verify_password,
)
from app.utils.db import get_db_cursor
from app.utils.rate_limit import limiter

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    display_name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, val: str) -> str:
        cleaned = val.strip().lower()
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Invalid email address format.")
        return cleaned


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=254)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, val: str) -> str:
        return val.strip().lower()


class SettingsPatchRequest(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    default_model_id: str | None = Field(default=None, max_length=256)
    theme: str | None = Field(default=None, pattern="^(dark|light)$")
    current_password: str | None = Field(default=None, max_length=128)
    new_password: str | None = Field(default=None, min_length=8, max_length=128)


def _serialize_user(row: dict) -> dict:
    return {
        "id": str(row["id"]),
        "email": row["email"],
        "display_name": row["display_name"],
        "default_model_id": row.get("default_model_id"),
        "preferences": row.get("preferences") or {"theme": "dark"},
        "created_at": (
            row["created_at"].isoformat() if row.get("created_at") else None
        ),
    }


def _attach_auth_cookie(response, token: str):
    settings = get_settings()
    response.set_cookie(
        AUTH_COOKIE_NAME,
        token,
        httponly=True,
        samesite="Lax",
        secure=settings.cookie_secure,
        max_age=settings.jwt_expiration_hours * 3600,
        path="/",
    )
    return response


@auth_bp.post("/register")
@limiter.limit("10 per minute")
def register():
    """Register a new user account with Argon2id password hashing."""
    payload = request.get_json(silent=True) or {}
    try:
        parsed = RegisterRequest.model_validate(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation failed", "details": exc.errors()}), 422

    pw_hash = hash_password(parsed.password)
    with get_db_cursor(commit=True) as cur:
        cur.execute("SELECT 1 FROM users WHERE email = %s;", (parsed.email,))
        if cur.fetchone():
            return jsonify({"error": "An account with that email already exists."}), 409

        cur.execute(
            """
            INSERT INTO users (email, display_name, password_hash)
            VALUES (%s, %s, %s)
            RETURNING id::text AS id, email, display_name, default_model_id, preferences, created_at;
            """,
            (parsed.email, parsed.display_name.strip(), pw_hash),
        )
        user_row = cur.fetchone()

    token = create_access_token(user_row["id"], user_row["email"])
    resp = make_response(
        jsonify({"user": _serialize_user(user_row), "token": token}), 201
    )
    return _attach_auth_cookie(resp, token)


@auth_bp.post("/login")
@limiter.limit("15 per minute")
def login():
    """Authenticate an existing user and issue an HTTP-only JWT cookie."""
    payload = request.get_json(silent=True) or {}
    try:
        parsed = LoginRequest.model_validate(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation failed", "details": exc.errors()}), 422

    with get_db_cursor(commit=False) as cur:
        cur.execute(
            """
            SELECT id::text AS id, email, display_name, password_hash, default_model_id, preferences, is_active, created_at
            FROM users
            WHERE email = %s;
            """,
            (parsed.email,),
        )
        user_row = cur.fetchone()

    if (
        not user_row
        or not user_row["is_active"]
        or not verify_password(user_row["password_hash"], parsed.password)
    ):
        return jsonify({"error": "Invalid email or password."}), 401

    token = create_access_token(user_row["id"], user_row["email"])
    resp = make_response(
        jsonify({"user": _serialize_user(user_row), "token": token}), 200
    )
    return _attach_auth_cookie(resp, token)


@auth_bp.post("/logout")
def logout():
    """Clear the authentication cookie."""
    resp = make_response(jsonify({"ok": True}), 200)
    resp.delete_cookie(AUTH_COOKIE_NAME, path="/")
    return resp


@auth_bp.get("/me")
def me():
    """Return current session authentication state and user profile."""
    settings = get_settings()
    try:
        user = resolve_authenticated_user()
    except Exception as exc:  # noqa: BLE001
        return (
            jsonify(
                {
                    "error": f"Database unavailable ({type(exc).__name__}). Verify PostgreSQL port (4444) and schemas.",
                    "authenticated": False,
                    "auth_enabled": settings.auth_enabled,
                    "user": None,
                }
            ),
            503,
        )
    if not user:
        return (
            jsonify(
                {
                    "authenticated": False,
                    "auth_enabled": settings.auth_enabled,
                    "user": None,
                }
            ),
            200,
        )
    return (
        jsonify(
            {
                "authenticated": True,
                "auth_enabled": settings.auth_enabled,
                "user": _serialize_user(user),
            }
        ),
        200,
    )


@auth_bp.patch("/settings")
@require_auth
def update_settings():
    """Update authenticated user's profile, theme preference, default model, or password."""
    payload = request.get_json(silent=True) or {}
    try:
        parsed = SettingsPatchRequest.model_validate(payload)
    except ValidationError as exc:
        return jsonify({"error": "Validation failed", "details": exc.errors()}), 422

    with get_db_cursor(commit=True) as cur:
        cur.execute(
            """
            SELECT id::text AS id, email, display_name, password_hash, default_model_id, preferences, created_at
            FROM users
            WHERE id = %s;
            """,
            (g.current_user_id,),
        )
        current = cur.fetchone()
        if not current:
            return jsonify({"error": "User not found."}), 404

        new_display = (
            parsed.display_name.strip()
            if parsed.display_name is not None
            else current["display_name"]
        )
        new_default_model = current.get("default_model_id")
        if parsed.default_model_id is not None:
            if parsed.default_model_id == "":
                new_default_model = None
            else:
                model_rec = get_model_record(parsed.default_model_id)
                if (
                    not model_rec
                    or model_rec.availability_status != "available"
                    or not model_rec.supports_chat
                ):
                    return (
                        jsonify(
                            {"error": "Selected default model is not an available chat model."}
                        ),
                        400,
                    )
                new_default_model = model_rec.model_id

        prefs = dict(current.get("preferences") or {})
        if parsed.theme is not None:
            prefs["theme"] = parsed.theme

        new_pw_hash = current["password_hash"]
        if parsed.new_password is not None:
            if not parsed.current_password or not verify_password(
                current["password_hash"], parsed.current_password
            ):
                return jsonify({"error": "Current password is incorrect."}), 400
            new_pw_hash = hash_password(parsed.new_password)

        cur.execute(
            """
            UPDATE users
            SET display_name = %s,
                default_model_id = %s,
                preferences = %s,
                password_hash = %s,
                updated_at = NOW()
            WHERE id = %s
            RETURNING id::text AS id, email, display_name, default_model_id, preferences, created_at;
            """,
            (
                new_display,
                new_default_model,
                Jsonb(prefs),
                new_pw_hash,
                g.current_user_id,
            ),
        )
        updated = cur.fetchone()

    return jsonify({"user": _serialize_user(updated)}), 200
