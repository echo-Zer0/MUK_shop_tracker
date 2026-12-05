"""Mobile API blueprint and endpoints."""

from __future__ import annotations

from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, request
from sqlalchemy import or_
from werkzeug.security import check_password_hash, generate_password_hash

from shoptracker.extensions import db, limiter
from shoptracker.models import Employee, PasswordResetRequest, Shop, Visit
from shoptracker.services.admins import normalize_email
from shoptracker.services.timeutil import parse_utc_iso, to_utc_iso, utc_now
from shoptracker.services.tokens import (
    api_error,
    generate_reset_token,
    hash_reset_token,
    issue_employee_token,
    require_employee_auth,
)
from shoptracker.services.visits import (
    VisitValidationError,
    process_visit_submission,
    serialize_visit,
)

api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.get("/health")
def health():
    """Health check endpoint."""
    return jsonify({"ok": True}), 200


@api_bp.post("/auth/login")
@limiter.limit("10 per minute")
def auth_login():
    """Authenticate an active DSR using DSR ID/phone or email and issue a signed JWT."""
    data = request.get_json(silent=True) or {}
    identifier = normalize_email(str(data.get("email") or data.get("dsr") or ""))
    password = str(data.get("password") or "")
    if not identifier or not password:
        return api_error("invalid_input", "DSR ID/email and password are required.", 400)

    employee = Employee.query.filter(
        or_(Employee.email == identifier, Employee.phone == identifier)
    ).first()
    if (
        employee is None
        or not employee.is_active
        or not check_password_hash(employee.password_hash, password)
    ):
        return api_error("invalid_credentials", "Invalid DSR credentials.", 401)

    token = issue_employee_token(employee)
    return (
        jsonify(
            {
                "token": token,
                "employee": {
                    "id": employee.id,
                    "name": employee.name,
                    "email": employee.email,
                    "phone": employee.phone or "",
                },
            }
        ),
        200,
    )


@api_bp.get("/me")
@require_employee_auth
def me():
    """Return the authenticated DSR's profile (also validates token)."""
    emp = g.current_employee
    return (
        jsonify(
            {
                "employee": {
                    "id": emp.id,
                    "name": emp.name,
                    "email": emp.email,
                    "phone": emp.phone or "",
                }
            }
        ),
        200,
    )


@api_bp.post("/auth/forgot-password")
@limiter.limit("5 per minute")
def forgot_password():
    """Create a pending reset request for active DSR accounts with anti-enumeration response."""
    data = request.get_json(silent=True) or {}
    identifier = normalize_email(str(data.get("email") or data.get("dsr") or ""))
    if not identifier:
        return api_error("invalid_input", "DSR ID or email address is required.", 400)

    raw_token = generate_reset_token()
    employee = Employee.query.filter(
        or_(Employee.email == identifier, Employee.phone == identifier)
    ).first()
    if employee is not None and employee.is_active:
        now = utc_now()
        window_hours = int(current_app.config["RESET_WINDOW_HOURS"])
        expires = now + timedelta(hours=window_hours)
        req = PasswordResetRequest(
            employee_id=employee.id,
            token_hash=hash_reset_token(raw_token),
            status="pending",
            requested_at=to_utc_iso(now),
            expires_at=to_utc_iso(expires),
        )
        db.session.add(req)
        db.session.commit()

    return (
        jsonify(
            {
                "reset_token": raw_token,
                "message": "If an active account exists, a reset request has been submitted.",
            }
        ),
        200,
    )


@api_bp.post("/auth/reset-status")
def reset_status():
    """Check status of a password reset request by one-time reset_token."""
    data = request.get_json(silent=True) or {}
    raw_token = str(data.get("reset_token") or "").strip()
    if not raw_token:
        return api_error("invalid_input", "reset_token is required.", 400)

    token_hash = hash_reset_token(raw_token)
    req = PasswordResetRequest.query.filter_by(token_hash=token_hash).first()
    if req is None:
        return jsonify({"status": "pending"}), 200

    if req.status == "used":
        status = "used"
    elif utc_now() > parse_utc_iso(req.expires_at):
        status = "expired"
    else:
        status = req.status

    return jsonify({"status": status}), 200


@api_bp.post("/auth/reset-password")
def reset_password():
    """Complete password reset if the request is approved and unexpired."""
    data = request.get_json(silent=True) or {}
    raw_token = str(data.get("reset_token") or "").strip()
    new_password = str(data.get("new_password") or "")

    if not raw_token:
        return api_error("invalid_input", "reset_token is required.", 400)
    if len(new_password) < 8:
        return api_error("weak_password", "Password must be at least 8 characters.", 400)

    req = PasswordResetRequest.query.filter_by(token_hash=hash_reset_token(raw_token)).first()
    if req is None:
        return api_error("invalid_reset_token", "Invalid or unapproved reset token.", 400)
    if req.status == "used":
        return api_error("reset_token_used", "This reset token has already been used.", 400)
    if utc_now() > parse_utc_iso(req.expires_at):
        return api_error("reset_token_expired", "This reset request has expired.", 400)
    if req.status != "approved":
        return api_error(
            "reset_not_approved",
            f"Reset request is currently '{req.status}' and cannot be used.",
            400,
        )
    if not req.employee or not req.employee.is_active:
        return api_error("account_inactive", "Employee account is inactive.", 401)

    req.employee.password_hash = generate_password_hash(new_password)
    req.employee.token_version += 1
    req.status = "used"
    db.session.commit()

    return jsonify({"ok": True, "message": "Password updated. Please log in again."}), 200


@api_bp.post("/qr/verify")
@require_employee_auth
def verify_qr():
    """Verify an active shop by its qr_token (without SHOPTRACK: prefix)."""
    data = request.get_json(silent=True) or {}
    qr_token = str(data.get("qr_token") or "").strip()
    if not qr_token:
        return api_error("invalid_qr", "qr_token is required.", 400)

    shop = Shop.query.filter_by(qr_token=qr_token).first()
    if shop is None or not shop.is_active:
        return api_error("shop_not_found", "Shop QR code is invalid or inactive.", 404)

    return (
        jsonify(
            {
                "shop_id": shop.id,
                "shop_name": shop.shop_name,
                "location": shop.location,
                "manager_name": shop.manager_name or "",
            }
        ),
        200,
    )


@api_bp.post("/visits")
@require_employee_auth
def create_visit():
    """Submit a recorded shop visit with multipart audio and optional GPS."""
    try:
        visit, status_code = process_visit_submission(
            employee=g.current_employee,
            form_data=request.form,
            query_args=request.args,
            audio_file=request.files.get("audio"),
        )
    except VisitValidationError as err:
        return api_error(err.code, err.message, err.status_code)

    tz_name = current_app.config["TIMEZONE"]
    return jsonify({"visit": serialize_visit(visit, tz_name)}), status_code


@api_bp.get("/visits/mine")
@require_employee_auth
def my_visits():
    """Return the authenticated employee's most recent visits."""
    raw_limit = request.args.get("limit", "5")
    try:
        limit = max(1, min(50, int(raw_limit)))
    except ValueError:
        limit = 5

    visits = (
        Visit.query.filter_by(employee_id=g.current_employee.id)
        .order_by(Visit.received_at.desc(), Visit.id.desc())
        .limit(limit)
        .all()
    )
    tz_name = current_app.config["TIMEZONE"]
    return jsonify({"visits": [serialize_visit(v, tz_name) for v in visits]}), 200
