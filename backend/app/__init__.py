"""Flask application factory for AI Workspace."""

from __future__ import annotations

from flask import Flask, jsonify
from flask_cors import CORS

from app.config.settings import get_settings
from app.routes.attachments import attachments_bp
from app.routes.auth import auth_bp
from app.routes.chat import chat_bp
from app.routes.conversations import conversations_bp
from app.routes.health import health_bp
from app.routes.models import models_bp
from app.routes.projects import projects_bp
from app.routes.usage import usage_bp
from app.utils.rate_limit import limiter


def create_app(*, testing: bool = False) -> Flask:
    """Create and configure the Flask application."""
    settings = get_settings()
    app = Flask(__name__)
    app.config["SECRET_KEY"] = settings.secret_key
    app.config["MAX_CONTENT_LENGTH"] = settings.max_upload_bytes + (1024 * 1024)
    app.config["RATELIMIT_DEFAULT"] = settings.rate_limit_default
    app.config["RATELIMIT_ENABLED"] = not testing
    app.config["TESTING"] = testing

    CORS(
        app,
        resources={r"/api/*": {"origins": list(settings.cors_origins)}},
        supports_credentials=True,
    )
    limiter.init_app(app)

    app.register_blueprint(health_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(models_bp)
    app.register_blueprint(projects_bp)
    app.register_blueprint(conversations_bp)
    app.register_blueprint(chat_bp)
    app.register_blueprint(attachments_bp)
    app.register_blueprint(usage_bp)

    @app.errorhandler(404)
    def not_found(_err):
        return jsonify({"error": "Resource not found."}), 404

    @app.errorhandler(405)
    def method_not_allowed(_err):
        return jsonify({"error": "Method not allowed."}), 405

    @app.errorhandler(413)
    def payload_too_large(_err):
        max_mb = settings.max_upload_bytes // (1024 * 1024)
        return (
            jsonify({"error": f"Uploaded payload exceeds {max_mb} MB limit."}),
            413,
        )

    @app.errorhandler(429)
    def rate_limit_exceeded(_err):
        return jsonify({"error": "Rate limit exceeded. Please try again shortly."}), 429

    @app.errorhandler(500)
    def internal_error(_err):
        return jsonify({"error": "Internal server error."}), 500

    return app
