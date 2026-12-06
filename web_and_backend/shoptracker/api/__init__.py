"""Mobile API blueprint and endpoints."""

from __future__ import annotations

import math
from datetime import timedelta

from flask import Blueprint, current_app, g, jsonify, request
from sqlalchemy import or_
from werkzeug.security import check_password_hash, generate_password_hash

from shoptracker.extensions import db, limiter
from shoptracker.models import DsrReport, Employee, PasswordResetRequest, Shop, Visit
from shoptracker.services.admins import normalize_email
from shoptracker.services.timeutil import (
    local_date_str,
    local_time_str,
    parse_utc_iso,
    to_utc_iso,
    utc_now,
    utc_now_iso,
)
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


def _serialize_dsr(emp: Employee) -> dict:
    return {
        "id": emp.id,
        "name": emp.name,
        "email": emp.email,
        "phone": emp.phone or "",
        "route_name": emp.route_name or "",
    }


def _serialize_dsr_report(report: DsrReport, tz_name: str) -> dict:
    return {
        "id": report.id,
        "employee_id": report.employee_id,
        "dsr_name": report.employee.name if report.employee else "",
        "route_name": report.route_name or "",
        "cash_in": report.cash_in,
        "cash_out": report.cash_out,
        "collection": report.collection,
        "kyc_today": report.kyc_today,
        "kyc_till_date": report.kyc_till_date,
        "today_agent_hit": report.today_agent_hit,
        "total_agent_qt": report.total_agent_qt,
        "total_txn_target": report.total_txn_target,
        "today_txn": report.today_txn,
        "achievement": report.achievement,
        "submitted_at": report.submitted_at,
        "local_date": local_date_str(report.submitted_at, tz_name),
        "local_time": local_time_str(report.submitted_at, tz_name),
    }


@api_bp.get("/health")
def health():
    """Health check endpoint."""
    return jsonify({"ok": True}), 200


@api_bp.post("/auth/login")
@limiter.limit("10 per minute")
def auth_login():
    """Authenticate an active DSR using dsr_number/phone or email and issue a signed JWT."""
    data = request.get_json(silent=True) or {}
    identifier = normalize_email(
        str(data.get("dsr_number") or data.get("email") or data.get("dsr") or "")
    )
    password = str(data.get("password") or "")
    if not identifier or not password:
        return api_error("invalid_input", "DSR number and password are required.", 400)

    employee = Employee.query.filter(
        or_(Employee.phone == identifier, Employee.email == identifier)
    ).first()
    if (
        employee is None
        or not employee.is_active
        or not check_password_hash(employee.password_hash, password)
    ):
        return api_error("invalid_credentials", "Invalid DSR number or password.", 401)

    token = issue_employee_token(employee)
    return jsonify({"token": token, "employee": _serialize_dsr(employee)}), 200


@api_bp.get("/me")
@require_employee_auth
def me():
    """Return the authenticated DSR's profile."""
    return jsonify({"employee": _serialize_dsr(g.current_employee)}), 200


@api_bp.patch("/me")
@require_employee_auth
def update_me():
    """Allow the authenticated DSR to update their own name, route_name, or dsr_number."""
    emp = g.current_employee
    data = request.get_json(silent=True) or {}

    if "name" in data:
        name = str(data.get("name") or "").strip()
        if not name:
            return api_error("invalid_input", "DSR name cannot be empty.", 400)
        emp.name = name[:255]

    if "route_name" in data:
        route_name = str(data.get("route_name") or "").strip()
        emp.route_name = route_name[:255] or None

    if "phone" in data or "dsr_number" in data:
        raw_phone = str(data.get("dsr_number") if "dsr_number" in data else data.get("phone") or "").strip()
        if not raw_phone:
            return api_error("invalid_input", "DSR number cannot be empty.", 400)
        conflict = Employee.query.filter(
            Employee.phone == raw_phone, Employee.id != emp.id
        ).first()
        if conflict is not None:
            return api_error("duplicate_dsr_number", "That DSR number is already in use.", 400)
        emp.phone = raw_phone[:64]

    db.session.commit()
    return jsonify({"employee": _serialize_dsr(emp)}), 200


@api_bp.post("/auth/forgot-password")
@limiter.limit("5 per minute")
def forgot_password():
    """Create a pending reset request for active DSR accounts with anti-enumeration response."""
    data = request.get_json(silent=True) or {}
    identifier = normalize_email(
        str(data.get("dsr_number") or data.get("email") or data.get("dsr") or "")
    )
    if not identifier:
        return api_error("invalid_input", "DSR number is required.", 400)

    raw_token = generate_reset_token()
    employee = Employee.query.filter(
        or_(Employee.phone == identifier, Employee.email == identifier)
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
        return api_error("account_inactive", "DSR account is inactive.", 401)

    req.employee.password_hash = generate_password_hash(new_password)
    req.employee.token_version += 1
    req.status = "used"
    db.session.commit()

    return jsonify({"ok": True, "message": "Password updated. Please log in again."}), 200


@api_bp.get("/dsr/shops")
@require_employee_auth
def dsr_shops():
    """List all shops/agents assigned to the authenticated DSR."""
    shops = (
        Shop.query.filter_by(dsr_id=g.current_employee.id)
        .order_by(Shop.sl.asc(), Shop.shop_name.asc())
        .all()
    )
    return (
        jsonify(
            {
                "shops": [
                    {
                        "id": s.id,
                        "shop_name": s.shop_name,
                        "location": s.location,
                        "agent_number": s.agent_number or s.manager_phone or "",
                        "manager_name": s.manager_name or "",
                        "manager_phone": s.manager_phone or "",
                        "manager_details": s.manager_details or "",
                        "is_active": bool(s.is_active),
                    }
                    for s in shops
                ]
            }
        ),
        200,
    )


@api_bp.patch("/shops/<int:shop_id>")
@require_employee_auth
def update_dsr_shop(shop_id: int):
    """Allow a DSR to edit agent/shop details for a shop assigned to them."""
    shop = db.session.get(Shop, shop_id)
    if shop is None:
        return api_error("shop_not_found", "Shop not found.", 404)
    if shop.dsr_id != g.current_employee.id:
        return api_error("forbidden", "You can only edit agents assigned to you.", 403)

    data = request.get_json(silent=True) or {}
    if "shop_name" in data:
        shop_name = str(data.get("shop_name") or "").strip()
        if not shop_name:
            return api_error("invalid_input", "Agent/Shop name cannot be empty.", 400)
        shop.shop_name = shop_name[:255]
    if "location" in data:
        location = str(data.get("location") or "").strip()
        if not location:
            return api_error("invalid_input", "Location cannot be empty.", 400)
        shop.location = location[:255]
    if "agent_number" in data:
        agent_num = str(data.get("agent_number") or "").strip()
        shop.agent_number = agent_num[:64] or None
        shop.manager_phone = agent_num[:64] or None
    if "manager_name" in data:
        shop.manager_name = str(data.get("manager_name") or "").strip()[:255] or None
    if "manager_phone" in data:
        shop.manager_phone = str(data.get("manager_phone") or "").strip()[:64] or None
    if "manager_details" in data:
        shop.manager_details = str(data.get("manager_details") or "").strip() or None

    db.session.commit()
    return (
        jsonify(
            {
                "shop": {
                    "id": shop.id,
                    "shop_name": shop.shop_name,
                    "location": shop.location,
                    "agent_number": shop.agent_number or shop.manager_phone or "",
                    "manager_name": shop.manager_name or "",
                    "manager_phone": shop.manager_phone or "",
                    "manager_details": shop.manager_details or "",
                    "is_active": bool(shop.is_active),
                }
            }
        ),
        200,
    )


@api_bp.post("/dsr/reports")
@require_employee_auth
def create_dsr_report():
    """Submit a daily DSR target/transaction report."""
    data = request.get_json(silent=True) or {}

    float_fields = [
        "cash_in",
        "cash_out",
        "collection",
        "total_txn_target",
        "today_txn",
        "achievement",
    ]
    int_fields = [
        "kyc_today",
        "kyc_till_date",
        "today_agent_hit",
        "total_agent_qt",
    ]

    parsed: dict = {}
    for field in float_fields:
        raw = data.get(field)
        if raw is None or str(raw).strip() == "":
            return api_error("invalid_input", f"{field} is required.", 400)
        try:
            val = float(raw)
        except (TypeError, ValueError):
            return api_error("invalid_input", f"{field} must be a valid number.", 400)
        if not math.isfinite(val) or val < 0:
            return api_error("invalid_input", f"{field} must be a non-negative number.", 400)
        parsed[field] = val

    for field in int_fields:
        raw = data.get(field)
        if raw is None or str(raw).strip() == "":
            return api_error("invalid_input", f"{field} is required.", 400)
        try:
            val_int = int(raw)
        except (TypeError, ValueError):
            return api_error("invalid_input", f"{field} must be a whole number.", 400)
        if val_int < 0:
            return api_error("invalid_input", f"{field} must be non-negative.", 400)
        parsed[field] = val_int

    emp = g.current_employee
    report = DsrReport(
        employee_id=emp.id,
        route_name=emp.route_name,
        submitted_at=utc_now_iso(),
        **parsed,
    )
    db.session.add(report)
    db.session.commit()

    tz_name = current_app.config["TIMEZONE"]
    return jsonify({"report": _serialize_dsr_report(report, tz_name)}), 201


@api_bp.get("/dsr/reports/mine")
@require_employee_auth
def my_dsr_reports():
    """Return the authenticated DSR's recent daily reports."""
    reports = (
        DsrReport.query.filter_by(employee_id=g.current_employee.id)
        .order_by(DsrReport.submitted_at.desc(), DsrReport.id.desc())
        .limit(10)
        .all()
    )
    tz_name = current_app.config["TIMEZONE"]
    return jsonify({"reports": [_serialize_dsr_report(r, tz_name) for r in reports]}), 200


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
    """Return the authenticated DSR's most recent visits."""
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
