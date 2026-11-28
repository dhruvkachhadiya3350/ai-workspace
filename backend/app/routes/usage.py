"""REST routes for user-scoped usage and optional cost reporting."""

from __future__ import annotations

from flask import Blueprint, g, jsonify, request

from app.services.usage.tracker import get_usage_summary, list_usage_logs
from app.utils.auth import require_auth

usage_bp = Blueprint("usage", __name__, url_prefix="/api/usage")


@usage_bp.get("/summary")
@require_auth
def usage_summary():
    """Return aggregated token and cost metrics strictly for the current user."""
    return jsonify(get_usage_summary(g.current_user_id)), 200


@usage_bp.get("/logs")
@require_auth
def usage_logs():
    """Return recent request logs strictly for the current user."""
    try:
        limit = int(request.args.get("limit", "50"))
    except ValueError:
        limit = 50
    return jsonify({"logs": list_usage_logs(g.current_user_id, limit=limit)}), 200
