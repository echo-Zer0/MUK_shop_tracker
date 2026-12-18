"""Flask application factory for Shop Visit Tracker."""

from __future__ import annotations

from pathlib import Path

from flask import Flask, jsonify, request

from shoptracker.cli import register_cli_commands
from shoptracker.config import Config
from shoptracker.extensions import csrf, db, limiter, migrate
from shoptracker.services.admins import get_current_admin
from shoptracker.services.timeutil import (
    format_date_ddmmyyyy,
    format_local,
    local_date_str,
    local_time_str,
)


def create_app(test_config: dict | None = None) -> Flask:
    """Create and configure the Flask application instance."""
    app = Flask(__name__)
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    storage_dir = Path(app.config["STORAGE_DIR"])
    db_dir = storage_dir / "db"
    recordings_dir = storage_dir / "recordings"
    qr_dir = storage_dir / "qr"

    app.config.setdefault("RECORDINGS_DIR", recordings_dir)
    app.config.setdefault("QR_DIR", qr_dir)
    app.config.setdefault("DB_PATH", db_dir / "shop_tracker.db")

    for directory in (db_dir, Path(app.config["RECORDINGS_DIR"]), Path(app.config["QR_DIR"])):
        directory.mkdir(parents=True, exist_ok=True)

    if "SQLALCHEMY_DATABASE_URI" not in (test_config or {}):
        if "STORAGE_DIR" in (test_config or {}):
            app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{db_dir / 'shop_tracker.db'}"

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    limiter.init_app(app)

    from shoptracker import models  # noqa: F401
    from shoptracker.admin import admin_bp
    from shoptracker.api import api_bp

    csrf.exempt(api_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(admin_bp)

    register_cli_commands(app)

    @app.context_processor
    def inject_template_globals():
        tz_name = app.config["TIMEZONE"]
        return {
            "current_admin": get_current_admin(),
            "app_timezone": tz_name,
            "view_functions": app.view_functions,
            "format_local": lambda iso, fmt="%d-%m-%Y %I:%M %p": format_local(iso, tz_name, fmt),
            "format_date": format_date_ddmmyyyy,
            "local_date": lambda iso: local_date_str(iso, tz_name),
            "local_time": lambda iso: local_time_str(iso, tz_name),
            "fmt_num": lambda n: str(int(n)) if float(n).is_integer() else f"{float(n):.2f}",
        }

    @app.errorhandler(429)
    def handle_rate_limit(_err):
        if request.path.startswith("/api/"):
            return (
                jsonify(
                    {
                        "error": {
                            "code": "rate_limited",
                            "message": "Too many requests. Please try again later.",
                        }
                    }
                ),
                429,
            )
        return "Too many requests. Please try again later.", 429

    @app.errorhandler(413)
    def handle_payload_too_large(_err):
        if request.path.startswith("/api/"):
            max_mb = app.config["MAX_AUDIO_MB"]
            return (
                jsonify(
                    {
                        "error": {
                            "code": "audio_too_large",
                            "message": f"Uploaded file exceeds {max_mb} MB limit.",
                        }
                    }
                ),
                413,
            )
        return "Uploaded payload is too large.", 413

    return app
