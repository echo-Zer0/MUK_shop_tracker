"""Admin web portal routes for auth, dashboard, shops, employees, visits, and approvals."""

from __future__ import annotations

import secrets
import time
import csv
from datetime import timedelta
from io import BytesIO, StringIO
from pathlib import Path

from flask import (
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    session,
    url_for,
)
from sqlalchemy import case, func, inspect
from werkzeug.security import check_password_hash, generate_password_hash

from shoptracker.admin import admin_bp
from shoptracker.cli import cleanup_old_recordings
from shoptracker.extensions import db, limiter
from shoptracker.models import Admin, DsrReport, Employee, PasswordResetRequest, Shop, Visit
from shoptracker.services.admins import (
    create_admin_account,
    get_current_admin,
    normalize_email,
    require_admin,
    require_primary_admin,
)
from shoptracker.services.geo import is_valid_lat_lng
from shoptracker.services.imports import (
    ImportErrorDetail,
    confirm_dsr_csv_import,
    preview_dsr_csv_import,
)
from shoptracker.services.finance import (
    FinanceValidationError,
    get_sheet_payload,
    serialize_finance_history,
    serialize_sheet_payload,
    upsert_finance_sheet,
)
from shoptracker.services.qr import render_shop_qr_png
from shoptracker.services.timeutil import (
    day_bounds_utc,
    format_date_ddmmyyyy,
    format_local,
    local_date_range_to_utc,
    local_today,
    month_bounds_utc,
    parse_date_input,
    parse_utc_iso,
    utc_now,
    utc_now_iso,
    week_bounds_utc,
)


@admin_bp.before_app_request
def _auto_cleanup_recordings() -> None:
    """Automatically purge audio recordings older than RETENTION_DAYS (throttled hourly)."""
    if not current_app.config.get("AUTO_CLEANUP_RECORDINGS", True):
        return
    if current_app.config.get("TESTING") and not current_app.config.get(
        "FORCE_AUTO_CLEANUP_IN_TEST", False
    ):
        return
    if request.endpoint == "static":
        return

    now_ts = time.monotonic()
    last_ts = current_app.extensions.get("last_recording_cleanup_ts")
    if last_ts is not None and (now_ts - last_ts) < 3600:
        return

    current_app.extensions["last_recording_cleanup_ts"] = now_ts
    try:
        if inspect(db.engine).has_table("visits"):
            days = int(current_app.config.get("RETENTION_DAYS", 30))
            cleanup_old_recordings(days)
    except Exception:
        db.session.rollback()


def _parse_shop_form(form) -> tuple[dict | None, str | None]:
    shop_name = (form.get("shop_name") or "").strip()
    location = (form.get("location") or "").strip()
    if not shop_name or not location:
        return None, "Shop name and location are required."

    data: dict = {
        "shop_name": shop_name[:255],
        "location": location[:255],
        "manager_name": (form.get("manager_name") or "").strip()[:255] or None,
        "manager_phone": (form.get("manager_phone") or "").strip()[:64] or None,
        "manager_details": (form.get("manager_details") or "").strip() or None,
    }

    if "lat" in form or "lng" in form:
        raw_lat = (form.get("lat") or "").strip()
        raw_lng = (form.get("lng") or "").strip()
        lat: float | None = None
        lng: float | None = None
        if raw_lat or raw_lng:
            if not (raw_lat and raw_lng):
                return None, "Provide both latitude and longitude, or leave both empty."
            try:
                lat = float(raw_lat)
                lng = float(raw_lng)
            except ValueError:
                return None, "Latitude and longitude must be valid numbers."
            if not is_valid_lat_lng(lat, lng):
                return None, "Latitude or longitude is out of bounds."
        data["lat"] = lat
        data["lng"] = lng

    if "radius_m" in form:
        raw_radius = (form.get("radius_m") or "").strip()
        radius_m: int | None = None
        if raw_radius:
            try:
                radius_m = int(raw_radius)
            except ValueError:
                return None, "Radius must be a whole number of meters."
            if radius_m <= 0 or radius_m > 50000:
                return None, "Radius must be between 1 and 50000 meters."
        data["radius_m"] = radius_m

    if "dsr_id" in form:
        raw_dsr = (form.get("dsr_id") or "").strip()
        if raw_dsr:
            try:
                dsr_id = int(raw_dsr)
            except ValueError:
                return None, "Invalid DSR selection."
            if db.session.get(Employee, dsr_id) is None:
                return None, "Selected DSR was not found."
            data["dsr_id"] = dsr_id
        else:
            data["dsr_id"] = None

    return data, None


@admin_bp.route("/register", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def register():
    """Register the first (primary) admin or submit a pending admin request."""
    if get_current_admin() is not None:
        return redirect(url_for("admin.dashboard"))

    has_any_admin = db.session.query(Admin.id).first() is not None

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        if "@" not in email or len(email) < 5:
            flash("Please provide a valid email address.", "error")
            return render_template("auth/register.html", has_any_admin=has_any_admin), 400
        if len(password) < 8:
            flash("Password must be at least 8 characters.", "error")
            return render_template("auth/register.html", has_any_admin=has_any_admin), 400
        if confirm and password != confirm:
            flash("Passwords do not match.", "error")
            return render_template("auth/register.html", has_any_admin=has_any_admin), 400

        admin, created = create_admin_account(email, password, force_approved=False)
        if created and admin.is_primary and admin.can_login:
            session.clear()
            session["admin_id"] = admin.id
            flash("Primary admin account created and signed in.", "success")
            return redirect(url_for("admin.dashboard"))

        flash("Request submitted. Wait for the primary admin's approval.", "info")
        return redirect(url_for("admin.login"))

    return render_template("auth/register.html", has_any_admin=has_any_admin)


@admin_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per minute", methods=["POST"])
def login():
    """Authenticate an approved, active admin."""
    if get_current_admin() is not None:
        return redirect(url_for("admin.dashboard"))

    if request.method == "POST":
        email = normalize_email(request.form.get("email", ""))
        password = request.form.get("password", "")
        admin = Admin.query.filter_by(email=email).first()

        if (
            admin is None
            or not check_password_hash(admin.password_hash, password)
            or not admin.can_login
        ):
            flash("Invalid credentials or account not approved/active.", "error")
            return render_template("auth/login.html"), 401

        session.clear()
        session["admin_id"] = admin.id
        return redirect(url_for("admin.dashboard"))

    return render_template("auth/login.html")


@admin_bp.post("/logout")
def logout():
    """Clear the admin session cookie."""
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("admin.login"))


def get_missed_shops_for_week(tz_name: str, employee_id: int | None = None) -> list[Shop]:
    """Return active shops with zero visits during the current Mon-Sun week in tz_name."""
    week_start, week_end = week_bounds_utc(tz_name)
    visited_shop_ids = db.session.query(Visit.shop_id).filter(
        Visit.visit_time >= week_start, Visit.visit_time < week_end
    )
    if employee_id:
        visited_shop_ids = visited_shop_ids.filter(Visit.employee_id == employee_id)
    query = Shop.query.filter(Shop.is_active == 1, ~Shop.id.in_(visited_shop_ids.distinct()))
    if employee_id:
        query = query.filter(Shop.dsr_id == employee_id)
    return query.order_by(Shop.shop_name.asc()).all()


def _pending_reset_count_for_current_admin() -> int:
    """Count pending reset requests not yet seen in this admin's session."""
    seen_at = session.get("password_resets_seen_at")
    query = PasswordResetRequest.query.filter_by(status="pending")
    if seen_at:
        query = query.filter(PasswordResetRequest.requested_at > str(seen_at))
    return query.count()


@admin_bp.get("/")
@require_admin
def dashboard():
    """Admin dashboard with weekly metrics and shops not visited this week."""
    tz_name = current_app.config["TIMEZONE"]
    today_start, today_end = day_bounds_utc(tz_name)
    week_start, week_end = week_bounds_utc(tz_name)

    visits_today = Visit.query.filter(
        Visit.visit_time >= today_start, Visit.visit_time < today_end
    ).count()
    visits_week = Visit.query.filter(
        Visit.visit_time >= week_start, Visit.visit_time < week_end
    ).count()
    active_employees = Employee.query.filter_by(is_active=1).count()
    selected_emp_id = request.args.get("employee_id", type=int) or None
    missed_shops = get_missed_shops_for_week(tz_name, selected_emp_id)

    pending_admin_count = 0
    if g.current_admin.is_primary:
        pending_admin_count = Admin.query.filter_by(status="pending").count()

    pending_resets_count = _pending_reset_count_for_current_admin()

    month_start, month_end = month_bounds_utc(tz_name)
    employees = Employee.query.order_by(Employee.name.asc()).all()
    summary_mode = "monthly" if request.args.get("summary") == "monthly" else "daily"
    daily_summary = _dsr_report_summary(today_start, today_end, selected_emp_id)
    monthly_summary = _dsr_report_summary(month_start, month_end, selected_emp_id)
    selected_dsr = next((e for e in employees if e.id == selected_emp_id), None)

    return render_template(
        "dashboard.html",
        admin=g.current_admin,
        visits_today=visits_today,
        visits_week=visits_week,
        active_employees=active_employees,
        missed_shops=missed_shops,
        pending_admin_count=pending_admin_count,
        pending_resets_count=pending_resets_count,
        employees=employees,
        filters={"employee_id": selected_emp_id or "", "date_from": "", "date_to": ""},
        summary_mode=summary_mode,
        daily_summary=daily_summary,
        monthly_summary=monthly_summary,
        selected_dsr_name=selected_dsr.name if selected_dsr else "All DSRs",
    )


@admin_bp.get("/admins")
@require_primary_admin
def admins_list():
    """Primary-admin-only list of all admin accounts and pending requests."""
    status_order = case(
        (Admin.status == "pending", 0),
        (Admin.status == "approved", 1),
        else_=2,
    )
    admins = Admin.query.order_by(status_order, Admin.is_primary.desc(), Admin.created_at.desc()).all()
    return render_template("admins.html", admins=admins)


@admin_bp.post("/admins/<int:admin_id>/approve")
@require_primary_admin
def admin_approve(admin_id: int):
    """Approve a pending admin request (primary admin only)."""
    target = db.session.get(Admin, admin_id)
    if target is None:
        abort(404)
    if target.is_primary:
        flash("Primary admin is already approved.", "info")
        return redirect(url_for("admin.admins_list"))

    target.status = "approved"
    target.approved_at = utc_now_iso()
    target.approved_by = g.current_admin.id
    db.session.commit()
    flash(f"Approved admin {target.email}.", "success")
    return redirect(url_for("admin.admins_list"))


@admin_bp.post("/admins/<int:admin_id>/reject")
@require_primary_admin
def admin_reject(admin_id: int):
    """Reject a pending admin request; primary admin cannot be rejected."""
    target = db.session.get(Admin, admin_id)
    if target is None:
        abort(404)
    if target.is_primary:
        flash("The primary admin cannot be rejected.", "error")
        return redirect(url_for("admin.admins_list")), 400

    target.status = "rejected"
    db.session.commit()
    flash(f"Rejected admin {target.email}.", "info")
    return redirect(url_for("admin.admins_list"))


@admin_bp.post("/admins/<int:admin_id>/toggle")
@require_primary_admin
def admin_toggle(admin_id: int):
    """Activate or deactivate a non-primary admin."""
    target = db.session.get(Admin, admin_id)
    if target is None:
        abort(404)
    if target.is_primary:
        flash("The primary admin cannot be deactivated.", "error")
        return redirect(url_for("admin.admins_list")), 400

    target.is_active = 0 if target.is_active else 1
    db.session.commit()
    state = "activated" if target.is_active else "deactivated"
    flash(f"Admin {target.email} {state}.", "success")
    return redirect(url_for("admin.admins_list"))


@admin_bp.route("/shops", methods=["GET", "POST"])
@require_admin
def shops_list():
    """List shops or create a new shop."""
    dsrs = Employee.query.order_by(Employee.is_active.desc(), Employee.name.asc()).all()
    if request.method == "POST":
        parsed, err = _parse_shop_form(request.form)
        if err:
            flash(err, "error")
            shops = Shop.query.order_by(Shop.is_active.desc(), Shop.shop_name.asc()).all()
            return render_template("shops/list.html", shops=shops, dsrs=dsrs), 400

        shop = Shop(
            **parsed,
            qr_token=secrets.token_urlsafe(16),
            is_active=1,
            created_at=utc_now_iso(),
        )
        db.session.add(shop)
        db.session.commit()
        flash(f"Created shop '{shop.shop_name}'.", "success")
        return redirect(url_for("admin.shop_detail", shop_id=shop.id))

    shops = Shop.query.order_by(Shop.is_active.desc(), Shop.shop_name.asc()).all()
    return render_template("shops/list.html", shops=shops, dsrs=dsrs)


@admin_bp.get("/shops/qr-print")
@require_admin
def shops_qr_print():
    """Printable A4 grid of QR codes for all active shops."""
    shops = Shop.query.filter_by(is_active=1).order_by(Shop.shop_name.asc()).all()
    return render_template("shops/qr_print.html", shops=shops)


@admin_bp.route("/dsrs/import-csv", methods=["GET", "POST"])
@admin_bp.route("/shops/import-csv", methods=["GET", "POST"])
@require_admin
def dsrs_import_csv():
    """Step 1 of atomic bulk CSV DSR + shop import: validate and preview."""
    preview = None
    raw_csv = ""

    if request.method == "POST":
        uploaded = request.files.get("csv_file")
        if uploaded and uploaded.filename:
            raw_csv = uploaded.read().decode("utf-8", errors="replace")
        else:
            raw_csv = request.form.get("csv_text", "")

        try:
            preview = preview_dsr_csv_import(raw_csv, g.current_admin.id)
        except ImportErrorDetail as err:
            flash(str(err), "error")
            return render_template(
                "dsrs/import_csv.html", preview=None, raw_csv=raw_csv
            ), 400

    return render_template("dsrs/import_csv.html", preview=preview, raw_csv=raw_csv)


@admin_bp.post("/dsrs/import-csv/confirm")
@admin_bp.post("/shops/import-csv/confirm")
@require_admin
def dsrs_import_confirm():
    """Step 2 of atomic bulk CSV DSR + shop import: insert all validated rows."""
    import_id = (request.form.get("import_id") or "").strip()
    if not import_id:
        flash("Missing import preview ID.", "error")
        return redirect(url_for("admin.dsrs_import_csv"))

    try:
        result = confirm_dsr_csv_import(import_id, g.current_admin.id)
    except ImportErrorDetail as err:
        flash(str(err), "error")
        return redirect(url_for("admin.dsrs_import_csv")), 400

    flash(
        f"Imported {result['dsrs_created']} new DSR(s) and {result['shops_created']} shop(s).",
        "success",
    )
    return redirect(url_for("admin.employees_list"))


@admin_bp.route("/shops/<int:shop_id>", methods=["GET", "POST"])
@require_admin
def shop_detail(shop_id: int):
    """Shop detail, edit form, QR preview, and recent visits."""
    shop = db.session.get(Shop, shop_id)
    if shop is None:
        abort(404)

    dsrs = Employee.query.order_by(Employee.is_active.desc(), Employee.name.asc()).all()
    if request.method == "POST":
        parsed, err = _parse_shop_form(request.form)
        if err:
            flash(err, "error")
            recent_visits = (
                Visit.query.filter_by(shop_id=shop.id)
                .order_by(Visit.visit_time.desc())
                .limit(20)
                .all()
            )
            return (
                render_template(
                    "shops/detail.html", shop=shop, dsrs=dsrs, recent_visits=recent_visits
                ),
                400,
            )

        for key, value in parsed.items():
            setattr(shop, key, value)
        db.session.commit()
        flash("Shop details updated.", "success")
        return redirect(url_for("admin.shop_detail", shop_id=shop.id))

    recent_visits = (
        Visit.query.filter_by(shop_id=shop.id)
        .order_by(Visit.visit_time.desc())
        .limit(20)
        .all()
    )
    return render_template("shops/detail.html", shop=shop, dsrs=dsrs, recent_visits=recent_visits)


@admin_bp.post("/shops/<int:shop_id>/toggle")
@require_admin
def shop_toggle(shop_id: int):
    """Activate or deactivate a shop."""
    shop = db.session.get(Shop, shop_id)
    if shop is None:
        abort(404)
    shop.is_active = 0 if shop.is_active else 1
    db.session.commit()
    state = "activated" if shop.is_active else "deactivated"
    flash(f"Shop '{shop.shop_name}' {state}.", "success")
    return redirect(request.referrer or url_for("admin.shops_list"))


@admin_bp.post("/shops/<int:shop_id>/regenerate-qr")
@require_admin
def shop_regenerate_qr(shop_id: int):
    """Regenerate a shop's qr_token after confirmation, invalidating the old QR immediately."""
    shop = db.session.get(Shop, shop_id)
    if shop is None:
        abort(404)
    if request.form.get("confirm_regenerate") != "yes":
        flash("Please confirm QR regeneration before proceeding.", "error")
        return redirect(url_for("admin.shop_detail", shop_id=shop.id)), 400

    shop.qr_token = secrets.token_urlsafe(16)
    db.session.commit()
    flash("QR token regenerated. The previous QR code is now invalid.", "success")
    return redirect(url_for("admin.shop_detail", shop_id=shop.id))


@admin_bp.post("/shops/<int:shop_id>/delete")
@require_admin
def shop_delete(shop_id: int):
    """Delete a shop along with its visit records and audio recordings."""
    shop = db.session.get(Shop, shop_id)
    if shop is None:
        abort(404)

    shop_name = shop.shop_name
    recordings_dir = Path(current_app.config["RECORDINGS_DIR"])
    visits = Visit.query.filter_by(shop_id=shop.id).all()
    audio_files_to_remove = [
        recordings_dir / Path(v.audio_filename).name
        for v in visits
        if v.audio_filename
    ]

    for visit in visits:
        db.session.delete(visit)
    db.session.delete(shop)
    db.session.commit()

    for audio_path in audio_files_to_remove:
        audio_path.unlink(missing_ok=True)

    flash(f"Deleted shop '{shop_name}'.", "success")
    return redirect(url_for("admin.shops_list"))


@admin_bp.get("/shops/<int:shop_id>/qr")
@require_admin
def shop_qr_png(shop_id: int):
    """Return QR PNG with shop name printed below."""
    shop = db.session.get(Shop, shop_id)
    if shop is None:
        abort(404)
    png_bytes = render_shop_qr_png(shop.qr_token, shop.shop_name, shop.location)
    return send_file(BytesIO(png_bytes), mimetype="image/png")


@admin_bp.route("/dsrs", methods=["GET", "POST"])
@admin_bp.route("/employees", methods=["GET", "POST"])
@require_admin
def employees_list():
    """List DSRs or create a new DSR."""
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        phone = (request.form.get("phone") or "").strip()[:64] or None
        route_name = (request.form.get("route_name") or "").strip()[:255] or None
        password = request.form.get("password") or ""
        extra_info = (request.form.get("extra_info") or "").strip() or None

        if not name and phone:
            name = f"DSR {phone}"

        if not name or not phone:
            flash("DSR name and DSR number are required.", "error")
            employees = Employee.query.order_by(Employee.is_active.desc(), Employee.name.asc()).all()
            return render_template("employees/list.html", employees=employees), 400
        if len(password) < 8:
            flash("Initial password must be at least 8 characters.", "error")
            employees = Employee.query.order_by(Employee.is_active.desc(), Employee.name.asc()).all()
            return render_template("employees/list.html", employees=employees), 400
        if phone and Employee.query.filter_by(phone=phone).first() is not None:
            flash("A DSR with that DSR number already exists.", "error")
            employees = Employee.query.order_by(Employee.is_active.desc(), Employee.name.asc()).all()
            return render_template("employees/list.html", employees=employees), 400

        emp = Employee(
            name=name[:255],
            phone=phone,
            route_name=route_name,
            password_hash=generate_password_hash(password),
            extra_info=extra_info,
            is_active=1,
            token_version=0,
            created_at=utc_now_iso(),
        )
        db.session.add(emp)
        db.session.commit()
        flash(f"Created DSR '{emp.name}'.", "success")
        return redirect(url_for("admin.employees_list"))

    employees = Employee.query.order_by(Employee.is_active.desc(), Employee.name.asc()).all()
    return render_template("employees/list.html", employees=employees)


@admin_bp.get("/dsrs/<int:emp_id>")
@admin_bp.get("/employees/<int:emp_id>")
@require_admin
def dsr_detail(emp_id: int):
    """Show DSR details, associated shops, and recent visits."""
    emp = db.session.get(Employee, emp_id)
    if emp is None:
        abort(404)

    associated_shops = (
        Shop.query.filter_by(dsr_id=emp.id)
        .order_by(Shop.sl.asc(), Shop.shop_name.asc())
        .all()
    )
    recent_visits = (
        Visit.query.filter_by(employee_id=emp.id)
        .order_by(Visit.visit_time.desc(), Visit.id.desc())
        .limit(50)
        .all()
    )
    return render_template(
        "dsrs/detail.html",
        dsr=emp,
        associated_shops=associated_shops,
        recent_visits=recent_visits,
    )


@admin_bp.get("/finance-records")
@require_admin
def finance_records():
    """Render a daily finance sheet for a selected date (defaults to today)."""
    tz_name = current_app.config["TIMEZONE"]
    raw_date = (request.args.get("date") or "").strip()
    today = local_today(tz_name)
    try:
        selected_date = parse_date_input(raw_date) or today
    except ValueError:
        flash("Invalid date format; expected DD-MM-YYYY.", "error")
        selected_date = today

    sheet = get_sheet_payload(selected_date)
    return render_template(
        "finance_records.html",
        sheet=sheet,
        date_input=sheet["iso_date"],
        previous_date=format_date_ddmmyyyy(selected_date - timedelta(days=1)),
        next_date=format_date_ddmmyyyy(selected_date + timedelta(days=1)),
        today_date=format_date_ddmmyyyy(today),
    )


@admin_bp.get("/finance-records/api/sheet")
@require_admin
def finance_sheet_api():
    """Return a date's finance sheet (saved or carried-forward) as JSON."""
    tz_name = current_app.config["TIMEZONE"]
    raw_date = (request.args.get("date") or "").strip()
    try:
        target_date = parse_date_input(raw_date) or local_today(tz_name)
    except ValueError as exc:
        return (
            jsonify(
                {
                    "error": {
                        "code": "invalid_date",
                        "message": str(exc),
                    }
                }
            ),
            400,
        )
    return jsonify({"sheet": get_sheet_payload(target_date)}), 200


@admin_bp.get("/finance-records/api/history")
@require_admin
def finance_history_api():
    """Return saved finance sheets newest-first with DD-MM-YYYY date labels."""
    return jsonify({"history": serialize_finance_history()}), 200


@admin_bp.post("/finance-records/api/save")
@require_admin
def finance_save_api():
    """Upsert a date's finance sheet, recomputing every total server-side."""
    tz_name = current_app.config["TIMEZONE"]
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return (
            jsonify(
                {
                    "error": {
                        "code": "invalid_input",
                        "message": "Expected a JSON finance sheet payload.",
                    }
                }
            ),
            400,
        )

    try:
        target_date = parse_date_input(data.get("date")) or local_today(tz_name)
    except ValueError as exc:
        return (
            jsonify({"error": {"code": "invalid_date", "message": str(exc)}}),
            400,
        )

    try:
        sheet = upsert_finance_sheet(target_date, data)
    except FinanceValidationError as exc:
        db.session.rollback()
        return (
            jsonify({"error": {"code": "invalid_input", "message": str(exc)}}),
            400,
        )

    return (
        jsonify(
            {
                "sheet": serialize_sheet_payload(sheet, saved=True),
                "history": serialize_finance_history(),
            }
        ),
        200,
    )


def _dsr_report_filters():
    """Return the filtered DSR report query and selected filter values."""
    tz_name = current_app.config["TIMEZONE"]
    employee_id = request.args.get("employee_id", type=int)
    date_from = (request.args.get("date_from") or "").strip()
    date_to = (request.args.get("date_to") or "").strip()

    query = DsrReport.query.join(Employee)
    if employee_id:
        query = query.filter(DsrReport.employee_id == employee_id)

    display_date_from = date_from
    display_date_to = date_to
    iso_date_from = ""
    iso_date_to = ""
    if date_from or date_to:
        try:
            start_utc, end_utc = local_date_range_to_utc(
                date_from or None, date_to or None, tz_name
            )
            parsed_from = parse_date_input(date_from)
            parsed_to = parse_date_input(date_to)
            if parsed_from:
                display_date_from = format_date_ddmmyyyy(parsed_from)
                iso_date_from = parsed_from.isoformat()
            if parsed_to:
                display_date_to = format_date_ddmmyyyy(parsed_to)
                iso_date_to = parsed_to.isoformat()
            if start_utc:
                query = query.filter(DsrReport.submitted_at >= start_utc)
            if end_utc:
                query = query.filter(DsrReport.submitted_at < end_utc)
        except ValueError:
            flash("Invalid date filter format; expected DD-MM-YYYY.", "error")

    return query, {
        "employee_id": employee_id,
        "date_from": display_date_from,
        "date_to": display_date_to,
        "date_from_iso": iso_date_from,
        "date_to_iso": iso_date_to,
    }


def _dsr_report_summary(start_iso: str, end_iso: str, employee_id: int | None = None) -> dict[str, int]:
    """Return aggregated DSR report totals for [start_iso, end_iso), optionally filtered by DSR."""
    query = db.session.query(
        func.count(DsrReport.id),
        func.coalesce(func.sum(DsrReport.cash_in), 0),
        func.coalesce(func.sum(DsrReport.cash_out), 0),
        func.coalesce(func.sum(DsrReport.kyc_today), 0),
        func.coalesce(func.sum(DsrReport.kyc_till_date), 0),
        func.coalesce(func.sum(DsrReport.today_agent_hit), 0),
        func.coalesce(func.sum(DsrReport.retail_merchant_till_date), 0),
        func.coalesce(func.sum(DsrReport.today_txn_target), 0),
        func.coalesce(func.sum(DsrReport.today_txn_achieved), 0),
    ).filter(
        DsrReport.submitted_at >= start_iso,
        DsrReport.submitted_at < end_iso,
    )
    if employee_id:
        query = query.filter(DsrReport.employee_id == employee_id)
    row = query.one()
    visited_q = db.session.query(Visit.shop_id).filter(
        Visit.visit_time >= start_iso,
        Visit.visit_time < end_iso,
    )
    if employee_id:
        visited_q = visited_q.filter(Visit.employee_id == employee_id)
    missed_q = Shop.query.filter(Shop.is_active == 1, ~Shop.id.in_(visited_q.distinct()))
    if employee_id:
        missed_q = missed_q.filter(Shop.dsr_id == employee_id)

    return {
        "report_count": int(row[0] or 0),
        "shops_not_visited": int(missed_q.count()),
        "cash_in": int(row[1] or 0),
        "cash_out": int(row[2] or 0),
        "kyc_today": int(row[3] or 0),
        "kyc_till_date": int(row[4] or 0),
        "today_agent_hit": int(row[5] or 0),
        "retail_merchant_till_date": int(row[6] or 0),
        "today_txn_target": int(row[7] or 0),
        "today_txn_achieved": int(row[8] or 0),
    }


@admin_bp.get("/daily-reports")
@require_admin
def daily_reports():
    """Display submitted DSR reports with DSR and date filters and daily/monthly summaries."""
    query, filters = _dsr_report_filters()
    query = query.order_by(DsrReport.submitted_at.desc(), DsrReport.id.desc())
    employees = Employee.query.order_by(Employee.name.asc()).all()
    print_mode = request.args.get("print") == "1"
    summary_mode = "monthly" if request.args.get("summary") == "monthly" else "daily"

    tz_name = current_app.config["TIMEZONE"]
    day_start, day_end = day_bounds_utc(tz_name)
    month_start, month_end = month_bounds_utc(tz_name)
    selected_emp_id = filters["employee_id"] or None
    daily_summary = _dsr_report_summary(day_start, day_end, selected_emp_id)
    monthly_summary = _dsr_report_summary(month_start, month_end, selected_emp_id)
    selected_dsr = next((e for e in employees if e.id == selected_emp_id), None)

    if print_mode:
        reports = query.all()
        total = len(reports)
        pagination = None
    else:
        pagination = query.paginate(
            page=max(1, request.args.get("page", 1, type=int)),
            per_page=50,
            error_out=False,
        )
        reports = pagination.items
        total = pagination.total

    return render_template(
        "daily_reports.html",
        reports=reports,
        employees=employees,
        filters=filters,
        pagination=pagination,
        total=total,
        print_mode=print_mode,
        summary_mode=summary_mode,
        daily_summary=daily_summary,
        monthly_summary=monthly_summary,
        selected_dsr_name=selected_dsr.name if selected_dsr else "All DSRs",
    )


@admin_bp.get("/daily-reports/download")
@require_admin
def daily_reports_download():
    """Download filtered DSR reports as a CSV file."""
    query, _filters = _dsr_report_filters()
    reports = query.order_by(DsrReport.submitted_at.desc(), DsrReport.id.desc()).all()
    tz_name = current_app.config["TIMEZONE"]
    csv_text = BytesIO()
    text_stream = StringIO()
    writer = csv.writer(text_stream)
    writer.writerow(
        [
            "Submitted At", "DSR", "DSR Number", "Route", "Cash In", "Cash Out",
            "KYC Today", "KYC Till Date", "Today Agent Hit",
            "Retail Merchant Till Date", "Today TXN Target", "Today TXN Achieved",
        ]
    )
    for report in reports:
        writer.writerow(
            [
                format_local(report.submitted_at, tz_name, "%d-%m-%Y %H:%M:%S"),
                report.employee.name,
                report.employee.phone or "",
                report.route_name or report.employee.route_name or "",
                report.cash_in, report.cash_out, report.kyc_today,
                report.kyc_till_date, report.today_agent_hit,
                report.retail_merchant_till_date, report.today_txn_target,
                report.today_txn_achieved,
            ]
        )
    csv_text.write(text_stream.getvalue().encode("utf-8-sig"))
    csv_text.seek(0)
    return send_file(
        csv_text,
        mimetype="text/csv",
        as_attachment=True,
        download_name="dsr-reports.csv",
    )


@admin_bp.post("/dsrs/<int:emp_id>")
@admin_bp.post("/employees/<int:emp_id>")
@require_admin
def employee_edit(emp_id: int):
    """Update a DSR's profile fields."""
    emp = db.session.get(Employee, emp_id)
    if emp is None:
        abort(404)

    name = (request.form.get("name") or "").strip()
    phone = (request.form.get("phone") or "").strip()[:64] or None
    route_name = (request.form.get("route_name") or "").strip()[:255] or None
    extra_info = (request.form.get("extra_info") or "").strip() or None

    if not name or not phone:
        flash("DSR name and DSR number are required.", "error")
        return redirect(request.referrer or url_for("admin.employees_list"))

    duplicate = Employee.query.filter(Employee.phone == phone, Employee.id != emp.id).first()
    if duplicate is not None:
        flash("Another DSR already uses that DSR number.", "error")
        return redirect(request.referrer or url_for("admin.employees_list"))

    emp.name = name[:255]
    emp.phone = phone
    emp.route_name = route_name
    emp.extra_info = extra_info
    db.session.commit()
    flash(f"Updated DSR '{emp.name}'.", "success")
    return redirect(request.referrer or url_for("admin.dsr_detail", emp_id=emp.id))


@admin_bp.post("/dsrs/<int:emp_id>/toggle")
@admin_bp.post("/employees/<int:emp_id>/toggle")
@require_admin
def employee_toggle(emp_id: int):
    """Activate or deactivate a DSR."""
    emp = db.session.get(Employee, emp_id)
    if emp is None:
        abort(404)
    emp.is_active = 0 if emp.is_active else 1
    db.session.commit()
    state = "activated" if emp.is_active else "deactivated"
    flash(f"DSR '{emp.name}' {state}.", "success")
    return redirect(request.referrer or url_for("admin.employees_list"))


@admin_bp.post("/dsrs/<int:emp_id>/reset-password")
@admin_bp.post("/employees/<int:emp_id>/reset-password")
@require_admin
def employee_reset_password(emp_id: int):
    """Manually reset a DSR password and invalidate existing tokens."""
    emp = db.session.get(Employee, emp_id)
    if emp is None:
        abort(404)
    new_password = request.form.get("new_password") or ""
    if len(new_password) < 8:
        flash("Password must be at least 8 characters.", "error")
        return redirect(request.referrer or url_for("admin.employees_list"))

    emp.password_hash = generate_password_hash(new_password)
    emp.token_version += 1
    db.session.commit()
    flash(f"Password reset for '{emp.name}'. Existing mobile sessions invalidated.", "success")
    return redirect(request.referrer or url_for("admin.dsr_detail", emp_id=emp.id))


@admin_bp.get("/password-resets")
@require_admin
def password_resets_list():
    """List employee password reset requests with pending requests first."""
    status_order = case((PasswordResetRequest.status == "pending", 0), else_=1)
    requests_q = (
        PasswordResetRequest.query.order_by(
            status_order, PasswordResetRequest.requested_at.desc()
        ).all()
    )
    now = utc_now()
    rows = []
    for req in requests_q:
        is_expired = req.status != "used" and now > parse_utc_iso(req.expires_at)
        display_status = "expired" if is_expired else req.status
        rows.append({"req": req, "display_status": display_status})
    # Mark the currently displayed queue as seen. New requests have a later
    # requested_at value and will make the dashboard notification reappear.
    session["password_resets_seen_at"] = utc_now_iso()
    return render_template("password_resets.html", rows=rows)


@admin_bp.post("/password-resets/<int:req_id>/approve")
@require_admin
def password_reset_approve(req_id: int):
    """Approve an unexpired pending password reset request."""
    req = db.session.get(PasswordResetRequest, req_id)
    if req is None:
        abort(404)
    if req.status != "pending":
        flash("Only pending requests can be approved.", "error")
        return redirect(url_for("admin.password_resets_list"))
    if utc_now() > parse_utc_iso(req.expires_at):
        flash("This reset request has already expired.", "error")
        return redirect(url_for("admin.password_resets_list"))

    req.status = "approved"
    req.reviewed_at = utc_now_iso()
    db.session.commit()
    flash(f"Approved password reset for {req.employee.name}.", "success")
    return redirect(url_for("admin.password_resets_list"))


@admin_bp.post("/password-resets/<int:req_id>/reject")
@require_admin
def password_reset_reject(req_id: int):
    """Reject a pending password reset request."""
    req = db.session.get(PasswordResetRequest, req_id)
    if req is None:
        abort(404)
    if req.status != "pending":
        flash("Only pending requests can be rejected.", "error")
        return redirect(url_for("admin.password_resets_list"))

    req.status = "rejected"
    req.reviewed_at = utc_now_iso()
    db.session.commit()
    flash(f"Rejected password reset for {req.employee.name}.", "info")
    return redirect(url_for("admin.password_resets_list"))


@admin_bp.get("/visits")
@require_admin
def visits_list():
    """Filterable, paginated visit log (50 per page)."""
    tz_name = current_app.config["TIMEZONE"]
    shop_id = request.args.get("shop_id", type=int)
    employee_id = request.args.get("employee_id", type=int)
    date_from = (request.args.get("date_from") or "").strip()
    date_to = (request.args.get("date_to") or "").strip()
    day_of_week = (request.args.get("day_of_week") or "").strip()
    page = max(1, request.args.get("page", 1, type=int))

    query = Visit.query
    if shop_id:
        query = query.filter(Visit.shop_id == shop_id)
    if employee_id:
        query = query.filter(Visit.employee_id == employee_id)
    if day_of_week:
        query = query.filter(Visit.day_of_week == day_of_week)

    display_date_from = date_from
    display_date_to = date_to
    iso_date_from = ""
    iso_date_to = ""
    if date_from or date_to:
        try:
            start_utc, end_utc = local_date_range_to_utc(
                date_from or None, date_to or None, tz_name
            )
            parsed_from = parse_date_input(date_from)
            parsed_to = parse_date_input(date_to)
            if parsed_from:
                display_date_from = format_date_ddmmyyyy(parsed_from)
                iso_date_from = parsed_from.isoformat()
            if parsed_to:
                display_date_to = format_date_ddmmyyyy(parsed_to)
                iso_date_to = parsed_to.isoformat()
            if start_utc:
                query = query.filter(Visit.visit_time >= start_utc)
            if end_utc:
                query = query.filter(Visit.visit_time < end_utc)
        except ValueError:
            flash("Invalid date filter format; expected DD-MM-YYYY.", "error")

    pagination = query.order_by(Visit.visit_time.desc(), Visit.id.desc()).paginate(
        page=page, per_page=50, error_out=False
    )
    shops = Shop.query.order_by(Shop.shop_name.asc()).all()
    employees = Employee.query.order_by(Employee.name.asc()).all()
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    return render_template(
        "visits.html",
        pagination=pagination,
        visits=pagination.items,
        shops=shops,
        employees=employees,
        days=days,
        filters={
            "shop_id": shop_id,
            "employee_id": employee_id,
            "date_from": display_date_from,
            "date_to": display_date_to,
            "date_from_iso": iso_date_from,
            "date_to_iso": iso_date_to,
            "day_of_week": day_of_week,
        },
    )


@admin_bp.get("/recordings/<path:filename>")
@require_admin
def serve_recording(filename: str):
    """Serve visit audio files exclusively to logged-in admins."""
    safe_name = Path(filename).name
    if safe_name != filename or "/" in filename or "\\" in filename:
        abort(404)
    recordings_dir = Path(current_app.config["RECORDINGS_DIR"])
    return send_from_directory(recordings_dir, safe_name, mimetype="audio/mp4")


@admin_bp.route("/settings", methods=["GET", "POST"])
@require_admin
def settings():
    """Allow the logged-in admin to change their own password and access reset/admin queues."""
    pending_resets_count = _pending_reset_count_for_current_admin()
    pending_admins_count = (
        Admin.query.filter_by(status="pending").count()
        if g.current_admin.is_primary
        else 0
    )
    ctx = {
        "pending_resets_count": pending_resets_count,
        "pending_admins_count": pending_admins_count,
    }
    if request.method == "POST":
        current_pw = request.form.get("current_password") or ""
        new_pw = request.form.get("new_password") or ""
        confirm_pw = request.form.get("confirm_password") or ""

        if not check_password_hash(g.current_admin.password_hash, current_pw):
            flash("Current password is incorrect.", "error")
            return render_template("settings.html", **ctx), 400
        if len(new_pw) < 8:
            flash("New password must be at least 8 characters.", "error")
            return render_template("settings.html", **ctx), 400
        if new_pw != confirm_pw:
            flash("New passwords do not match.", "error")
            return render_template("settings.html", **ctx), 400

        g.current_admin.password_hash = generate_password_hash(new_pw)
        db.session.commit()
        flash("Password updated.", "success")
        return redirect(url_for("admin.settings"))

    return render_template("settings.html", **ctx)
