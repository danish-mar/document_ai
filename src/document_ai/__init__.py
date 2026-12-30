"""Document AI Flask application factory."""

from __future__ import annotations

import os
from typing import Any

from flask import Flask, jsonify

from document_ai import db
from document_ai.config import Config
from document_ai.routes import bp


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create and configure the Flask application."""
    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    app.teardown_appcontext(db.close_db)
    app.register_blueprint(bp)

    @app.errorhandler(413)
    def handle_file_too_large(_err: Any) -> tuple[Any, int]:
        limit_mb = app.config.get("MAX_UPLOAD_MB", 25)
        return jsonify({"error": f"File exceeds maximum upload size of {limit_mb} MB."}), 413

    with app.app_context():
        db.init_db()

    return app


def main() -> None:
    """CLI entrypoint for `uv run document-ai`."""
    app = create_app()
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_ENV", "development") == "development"
    app.run(host="0.0.0.0", port=port, debug=debug)
