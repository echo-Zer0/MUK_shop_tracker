"""Admin account creation and session authentication helpers."""

from __future__ import annotations

from functools import wraps

from flask import abort, g, redirect, session, url_for
from sqlalchemy.exc import IntegrityError, OperationalError
from werkzeug.security import generate_password_hash

from shoptracker.extensions import db
from shoptracker.models import Admin
from shoptracker.services.timeutil import utc_now_iso


def normalize_email(email: str) -> str:
    """Normalize an email address for storage and lookup."""
    return email.strip().lower()


def create_admin_account(
    email: str, password: str, *, force_approved: bool = False
) -> tuple[Admin, bool]:
    """Create an admin account safely, assigning primary status to the first admin.

    Returns (admin, created_new). If the email already exists, returns
    (existing_admin, False) without modifying it.
    """
    clean_email = normalize_email(email)
    pw_hash = generate_password_hash(password)

    for _ in range(5):
        existing = Admin.query.filter_by(email=clean_email).first()
        if existing is not None:
            return existing, False

        has_primary = (
            db.session.query(Admin.id).filter_by(is_primary=1).first() is not None
        )
        total_admins = db.session.query(Admin.id).count()
        now_iso = utc_now_iso()

        is_first = not has_primary and total_admins == 0
        if is_first:
            admin = Admin(
                email=clean_email,
                password_hash=pw_hash,
                status="approved",
                is_primary=1,
                is_active=1,
                approved_at=now_iso,
                created_at=now_iso,
            )
        else:
            status = "approved" if force_approved else "pending"
            admin = Admin(
                email=clean_email,
                password_hash=pw_hash,
                status=status,
                is_primary=0,
                is_active=1,
                approved_at=now_iso if force_approved else None,
                created_at=now_iso,
            )

        try:
            db.session.add(admin)
            db.session.commit()
            return admin, True
        except (IntegrityError, OperationalError):
            db.session.rollback()

    existing = Admin.query.filter_by(email=clean_email).first()
    if existing is not None:
        return existing, False
    raise RuntimeError("Failed to create admin account due to concurrent database conflict.")


def get_current_admin() -> Admin | None:
    """Return the logged-in admin if still approved and active, else clear session."""
    admin_id = session.get("admin_id")
    if not admin_id:
        return None
    admin = db.session.get(Admin, admin_id)
    if admin is None or not admin.can_login:
        session.pop("admin_id", None)
        return None
    return admin


def require_admin(fn):
    """Decorator requiring an approved, active logged-in admin."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        admin = get_current_admin()
        if admin is None:
            return redirect(url_for("admin.login"))
        g.current_admin = admin
        return fn(*args, **kwargs)

    return wrapper


def require_primary_admin(fn):
    """Decorator requiring the logged-in admin to be the primary admin (403 otherwise)."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        admin = get_current_admin()
        if admin is None:
            return redirect(url_for("admin.login"))
        if not admin.is_primary:
            abort(403)
        g.current_admin = admin
        return fn(*args, **kwargs)

    return wrapper
