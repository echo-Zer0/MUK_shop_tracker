"""Tests for admin registration, first-admin race safety, login rules, and rate limits."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from werkzeug.security import generate_password_hash

from shoptracker import create_app
from shoptracker.extensions import db
from shoptracker.models import Admin
from shoptracker.services.admins import create_admin_account
from shoptracker.services.timeutil import utc_now_iso
from tests.conftest import extract_csrf_token


def test_first_admin_register_becomes_primary_and_logged_in(client, app):
    page = client.get("/register")
    assert page.status_code == 200
    csrf = extract_csrf_token(page.get_data(as_text=True))

    resp = client.post(
        "/register",
        data={
            "csrf_token": csrf,
            "email": "primary@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/")

    with app.app_context():
        admin = Admin.query.filter_by(email="primary@example.com").first()
        assert admin is not None
        assert admin.status == "approved"
        assert admin.is_primary == 1
        assert admin.is_active == 1

    # Already logged in -> dashboard accessible
    dash = client.get("/")
    assert dash.status_code == 200
    assert b"primary@example.com" in dash.data


def test_second_admin_stays_pending_and_duplicate_email_generic_message(client, app):
    with app.app_context():
        create_admin_account("first@example.com", "Password123!")

    # Second distinct email registers
    page = client.get("/register")
    csrf = extract_csrf_token(page.get_data(as_text=True))
    resp = client.post(
        "/register",
        data={
            "csrf_token": csrf,
            "email": "second@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
        follow_redirects=True,
    )
    assert resp.status_code == 200
    msg_second = resp.get_data(as_text=True)
    assert "Request submitted. Wait for the primary admin&#39;s approval." in msg_second or (
        "Wait for the primary admin" in msg_second
    )

    with app.app_context():
        second = Admin.query.filter_by(email="second@example.com").first()
        assert second is not None
        assert second.status == "pending"
        assert second.is_primary == 0

    # Duplicate email gets the exact same generic message
    page2 = client.get("/register")
    csrf2 = extract_csrf_token(page2.get_data(as_text=True))
    resp_dup = client.post(
        "/register",
        data={
            "csrf_token": csrf2,
            "email": "second@example.com",
            "password": "Password123!",
            "confirm_password": "Password123!",
        },
        follow_redirects=True,
    )
    assert resp_dup.status_code == 200
    assert "Wait for the primary admin" in resp_dup.get_data(as_text=True)


def test_pending_rejected_inactive_admin_login_blocked_and_session_revoked(client, app):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
        create_admin_account("pending@example.com", "Password123!")
        rejected = Admin(
            email="rejected@example.com",
            password_hash=generate_password_hash("Password123!"),
            status="rejected",
            is_primary=0,
            is_active=1,
            created_at=utc_now_iso(),
        )
        inactive = Admin(
            email="inactive@example.com",
            password_hash=generate_password_hash("Password123!"),
            status="approved",
            is_primary=0,
            is_active=0,
            created_at=utc_now_iso(),
        )
        active_other = Admin(
            email="other@example.com",
            password_hash=generate_password_hash("Password123!"),
            status="approved",
            is_primary=0,
            is_active=1,
            created_at=utc_now_iso(),
        )
        db.session.add_all([rejected, inactive, active_other])
        db.session.commit()

    for email in ("pending@example.com", "rejected@example.com", "inactive@example.com"):
        login_page = client.get("/login")
        csrf = extract_csrf_token(login_page.get_data(as_text=True))
        resp = client.post(
            "/login",
            data={"csrf_token": csrf, "email": email, "password": "Password123!"},
        )
        assert resp.status_code == 401

    # Approved active admin logs in, then gets deactivated -> next request blocked
    login_page = client.get("/login")
    csrf = extract_csrf_token(login_page.get_data(as_text=True))
    ok = client.post(
        "/login",
        data={"csrf_token": csrf, "email": "other@example.com", "password": "Password123!"},
        follow_redirects=False,
    )
    assert ok.status_code == 302
    assert client.get("/").status_code == 200

    with app.app_context():
        other = Admin.query.filter_by(email="other@example.com").first()
        other.is_active = 0
        db.session.commit()

    revoked = client.get("/", follow_redirects=False)
    assert revoked.status_code == 302
    assert "/login" in revoked.headers["Location"]


def test_first_admin_creation_is_race_safe(app):
    def worker(idx: int):
        with app.app_context():
            return create_admin_account(f"race{idx}@example.com", "Password123!")

    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(worker, i) for i in range(6)]
        results = [f.result() for f in futures]

    assert all(created for _, created in results)
    with app.app_context():
        primaries = Admin.query.filter_by(is_primary=1).all()
        approved = Admin.query.filter_by(status="approved").all()
        pending = Admin.query.filter_by(status="pending").all()
        assert len(primaries) == 1
        assert len(approved) == 1
        assert len(pending) == 5


def test_csrf_enforced_on_admin_forms(client):
    resp = client.post(
        "/login",
        data={"email": "x@example.com", "password": "Password123!"},
    )
    assert resp.status_code == 400


def test_rate_limit_blocks_excessive_login_attempts(tmp_path):
    storage_dir = tmp_path / "rl_storage"
    rl_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "rl-secret",
            "STORAGE_DIR": storage_dir,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{storage_dir / 'db' / 'rl.db'}",
            "RATELIMIT_ENABLED": True,
            "WTF_CSRF_ENABLED": False,
        }
    )
    with rl_app.app_context():
        db.create_all()
        c = rl_app.test_client()
        statuses = [
            c.post("/login", data={"email": "a@b.com", "password": "wrong"}).status_code
            for _ in range(12)
        ]
        assert 429 in statuses
        db.session.remove()
        db.drop_all()
