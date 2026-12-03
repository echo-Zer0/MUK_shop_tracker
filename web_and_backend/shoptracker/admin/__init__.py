"""Admin web portal blueprint."""

from __future__ import annotations

from flask import Blueprint

admin_bp = Blueprint("admin", __name__)

from shoptracker.admin import routes  # noqa: E402, F401
