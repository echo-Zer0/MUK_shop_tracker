"""Admin web portal routes (Phase 1: authentication and base shell)."""

from __future__ import annotations

from flask import flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from shoptracker.admin import admin_bp
from shoptracker.extensions import db, limiter
from shoptracker.models import Admin
from shoptracker.services.admins import (
    create_admin_account,
    get_current_admin,
    normalize_email,
    require_admin,
)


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

        # Generic confirmation for all subsequent registrations and duplicate emails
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


@admin_bp.get("/")
@require_admin
def dashboard():
    """Admin dashboard."""
    pending_admin_count = 0
    if g.current_admin.is_primary:
        pending_admin_count = Admin.query.filter_by(status="pending").count()
    return render_template(
        "dashboard.html",
        admin=g.current_admin,
        pending_admin_count=pending_admin_count,
    )
