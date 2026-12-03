"""Mobile API blueprint."""

from __future__ import annotations

from flask import Blueprint, jsonify

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.get("/health")
def health():
    """Health check endpoint."""
    return jsonify({"ok": True}), 200
