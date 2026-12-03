"""Bearer token issuance/verification and reset token hashing helpers."""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from functools import wraps

import jwt
from flask import current_app, g, jsonify, request

from shoptracker.extensions import db
from shoptracker.models import Employee
from shoptracker.services.timeutil import utc_now


def api_error(code: str, message: str, status: int):
    """Build a consistent JSON API error response."""
    return jsonify({"error": {"code": code, "message": message}}), status


def hash_reset_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of a one-time password reset token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_reset_token() -> str:
    """Generate a high-entropy URL-safe one-time reset token."""
    return secrets.token_urlsafe(32)


def issue_employee_token(employee: Employee) -> str:
    """Create a signed JWT carrying employee_id, token_version, and expiry."""
    now = utc_now()
    expiry_days = int(current_app.config["TOKEN_EXPIRY_DAYS"])
    payload = {
        "sub": str(employee.id),
        "employee_id": employee.id,
        "token_version": employee.token_version,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=expiry_days)).timestamp()),
    }
    return jwt.encode(payload, current_app.config["SECRET_KEY"], algorithm="HS256")


def decode_employee_token(token: str) -> dict:
    """Decode and validate signature/expiry of an employee JWT."""
    return jwt.decode(
        token,
        current_app.config["SECRET_KEY"],
        algorithms=["HS256"],
    )


def verify_employee_bearer() -> tuple[Employee | None, tuple | None]:
    """Authenticate the current request's Bearer token against DB state."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None, api_error("unauthorized", "Missing or invalid Authorization header.", 401)
    token = auth_header[7:].strip()
    if not token:
        return None, api_error("unauthorized", "Empty bearer token.", 401)

    try:
        payload = decode_employee_token(token)
    except jwt.ExpiredSignatureError:
        return None, api_error("token_expired", "Session expired. Please log in again.", 401)
    except jwt.InvalidTokenError:
        return None, api_error("unauthorized", "Invalid authentication token.", 401)

    employee_id = payload.get("employee_id")
    token_version = payload.get("token_version")
    if employee_id is None or token_version is None:
        return None, api_error("unauthorized", "Malformed token claims.", 401)

    employee = db.session.get(Employee, employee_id)
    if employee is None:
        return None, api_error("unauthorized", "Account not found.", 401)
    if not employee.is_active:
        return None, api_error("account_inactive", "Employee account is deactivated.", 401)
    if employee.token_version != token_version:
        return None, api_error("token_revoked", "Session invalidated. Please log in again.", 401)

    return employee, None


def require_employee_auth(fn):
    """Decorator enforcing valid active employee bearer auth on API endpoints."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        employee, err = verify_employee_bearer()
        if err is not None:
            return err
        g.current_employee = employee
        return fn(*args, **kwargs)

    return wrapper
