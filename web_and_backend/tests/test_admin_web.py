"""Tests for Phase 3 admin web routes: approvals, JSON import atomicity, missed shops, QR, visits."""

from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from shoptracker.extensions import db
from shoptracker.models import Admin, Employee, PasswordResetRequest, Shop, Visit
from shoptracker.services.admins import create_admin_account
from shoptracker.services.imports import confirm_shop_import
from shoptracker.services.timeutil import to_utc_iso, utc_now, utc_now_iso, week_bounds_utc
from tests.conftest import extract_csrf_token


def _login_admin(client, email: str, password: str = "Password123!"):
    page = client.get("/login")
    csrf = extract_csrf_token(page.get_data(as_text=True))
    return client.post(
        "/login",
        data={"csrf_token": csrf, "email": email, "password": password},
        follow_redirects=False,
    )


def _get_csrf(client, path: str) -> str:
    resp = client.get(path)
    assert resp.status_code == 200
    return extract_csrf_token(resp.get_data(as_text=True))


def test_admin_approval_rules_and_primary_protection(client, app):
    with app.app_context():
        primary, _ = create_admin_account("primary@example.com", "Password123!")
        pending, _ = create_admin_account("pending@example.com", "Password123!")
        other, _ = create_admin_account("other@example.com", "Password123!", force_approved=True)
        primary_id, pending_id, other_id = primary.id, pending.id, other.id

    # Non-primary approved admin gets 403 on /admins and all approval actions
    assert _login_admin(client, "other@example.com").status_code == 302
    assert client.get("/admins").status_code == 403

    csrf_dash = _get_csrf(client, "/")
    assert (
        client.post(f"/admins/{pending_id}/approve", data={"csrf_token": csrf_dash}).status_code
        == 403
    )
    assert (
        client.post(f"/admins/{pending_id}/reject", data={"csrf_token": csrf_dash}).status_code
        == 403
    )
    assert (
        client.post(f"/admins/{primary_id}/toggle", data={"csrf_token": csrf_dash}).status_code
        == 403
    )

    # Logout and sign in as primary admin
    client.post("/logout", data={"csrf_token": csrf_dash})
    assert _login_admin(client, "primary@example.com").status_code == 302

    # Dashboard shows pending badge
    dash_html = client.get("/").get_data(as_text=True)
    assert "Pending admin requests: 1" in dash_html

    # Primary admin approves pending admin
    csrf_admins = _get_csrf(client, "/admins")
    ok = client.post(
        f"/admins/{pending_id}/approve",
        data={"csrf_token": csrf_admins},
        follow_redirects=False,
    )
    assert ok.status_code == 302

    with app.app_context():
        p = db.session.get(Admin, pending_id)
        assert p.status == "approved"
        assert p.approved_by == primary_id

    # Primary admin deactivates and reactivates 'other'
    csrf_admins = _get_csrf(client, "/admins")
    client.post(f"/admins/{other_id}/toggle", data={"csrf_token": csrf_admins})
    with app.app_context():
        assert db.session.get(Admin, other_id).is_active == 0

    csrf_admins = _get_csrf(client, "/admins")
    client.post(f"/admins/{other_id}/toggle", data={"csrf_token": csrf_admins})
    with app.app_context():
        assert db.session.get(Admin, other_id).is_active == 1

    # Primary admin can NEVER be rejected or deactivated
    csrf_admins = _get_csrf(client, "/admins")
    r_rej = client.post(f"/admins/{primary_id}/reject", data={"csrf_token": csrf_admins})
    r_tog = client.post(f"/admins/{primary_id}/toggle", data={"csrf_token": csrf_admins})
    assert r_rej.status_code == 400
    assert r_tog.status_code == 400

    with app.app_context():
        prim = db.session.get(Admin, primary_id)
        assert prim.status == "approved"
        assert prim.is_active == 1
        assert prim.is_primary == 1


def test_json_import_preview_and_atomic_confirm(client, app):
    with app.app_context():
        primary, _ = create_admin_account("primary@example.com", "Password123!")
        admin_id = primary.id
        db.session.add(
            Shop(
                shop_name="Existing Shop",
                location="Existing Loc",
                qr_token="existing_tok",
                is_active=1,
                created_at=utc_now_iso(),
            )
        )
        db.session.commit()

    _login_admin(client, "primary@example.com")
    csrf = _get_csrf(client, "/shops/import-json")

    payload = [
        {"shop_name": "Alpha", "location": "Loc A", "manager_name": "Mgr A", "lat": 23.8, "lng": 90.4},
        {"shop_name": "Beta", "location": "Loc B"},
        {"shop_name": "Existing Shop", "location": "Existing Loc"},  # DB duplicate
        {"shop_name": "Alpha", "location": "Loc A"},  # payload duplicate
        {"shop_name": "", "location": "Missing Name"},  # invalid
    ]
    preview_resp = client.post(
        "/shops/import-json",
        data={"csrf_token": csrf, "json_text": json.dumps(payload)},
    )
    assert preview_resp.status_code == 200
    html = preview_resp.get_data(as_text=True)
    assert "Valid: 2" in html
    assert "Duplicates: 2" in html
    assert "Invalid: 1" in html

    # Extract import_id from hidden form
    import re

    m = re.search(r'name="import_id"\s+value="([^"]+)"', html)
    assert m is not None
    import_id = m.group(1)

    # Confirm atomically
    confirm_resp = client.post(
        "/shops/import-json/confirm",
        data={"csrf_token": csrf, "import_id": import_id},
        follow_redirects=False,
    )
    assert confirm_resp.status_code == 302
    with app.app_context():
        assert Shop.query.count() == 3
        alpha = Shop.query.filter_by(shop_name="Alpha").first()
        assert alpha is not None and len(alpha.qr_token) >= 16

    # Atomic rollback test: if a duplicate appears before confirm, ZERO new shops are inserted
    csrf2 = _get_csrf(client, "/shops/import-json")
    payload2 = [
        {"shop_name": "Gamma", "location": "Loc G"},
        {"shop_name": "Delta", "location": "Loc D"},
    ]
    p2 = client.post(
        "/shops/import-json",
        data={"csrf_token": csrf2, "json_text": json.dumps(payload2)},
    )
    m2 = re.search(r'name="import_id"\s+value="([^"]+)"', p2.get_data(as_text=True))
    import_id2 = m2.group(1)

    # Simulate concurrent creation of Delta before confirm runs
    with app.app_context():
        db.session.add(
            Shop(
                shop_name="Delta",
                location="Loc D",
                qr_token="race_tok",
                is_active=1,
                created_at=utc_now_iso(),
            )
        )
        db.session.commit()

    fail_confirm = client.post(
        "/shops/import-json/confirm",
        data={"csrf_token": csrf2, "import_id": import_id2},
    )
    assert fail_confirm.status_code == 400
    with app.app_context():
        # Gamma must NOT have been inserted either (all-or-nothing rollback)
        assert Shop.query.filter_by(shop_name="Gamma").first() is None
        assert admin_id is not None


def test_json_import_rejects_over_500_rows(client, app):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
    _login_admin(client, "primary@example.com")
    csrf = _get_csrf(client, "/shops/import-json")

    rows = [{"shop_name": f"Shop {i}", "location": f"Loc {i}"} for i in range(501)]
    resp = client.post(
        "/shops/import-json",
        data={"csrf_token": csrf, "json_text": json.dumps(rows)},
    )
    assert resp.status_code == 400
    assert "500" in resp.get_data(as_text=True)


def test_missed_shops_this_week_monday_to_sunday(client, app):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
        emp = Employee(
            name="Emp",
            email="emp@example.com",
            password_hash="hash",
            is_active=1,
            created_at=utc_now_iso(),
        )
        visited_shop = Shop(
            shop_name="Shop Already Visited",
            location="L1",
            qr_token="q1",
            is_active=1,
            created_at=utc_now_iso(),
        )
        last_week_shop = Shop(
            shop_name="Visited Last Week Only",
            location="L2",
            qr_token="q2",
            is_active=1,
            created_at=utc_now_iso(),
        )
        never_shop = Shop(
            shop_name="Never Visited Active",
            location="L3",
            qr_token="q3",
            is_active=1,
            created_at=utc_now_iso(),
        )
        inactive_shop = Shop(
            shop_name="Inactive Shop",
            location="L4",
            qr_token="q4",
            is_active=0,
            created_at=utc_now_iso(),
        )
        db.session.add_all([emp, visited_shop, last_week_shop, never_shop, inactive_shop])
        db.session.flush()

        tz_name = app.config["TIMEZONE"]
        week_start_iso, _ = week_bounds_utc(tz_name)
        from shoptracker.services.timeutil import parse_utc_iso

        week_start_dt = parse_utc_iso(week_start_iso)
        in_this_week = to_utc_iso(week_start_dt + timedelta(hours=1))
        in_last_week = to_utc_iso(week_start_dt - timedelta(minutes=5))

        db.session.add_all(
            [
                Visit(
                    client_visit_id="v-this",
                    shop_id=visited_shop.id,
                    employee_id=emp.id,
                    duration_seconds=10,
                    flags="",
                    received_at=in_this_week,
                    visit_time=in_this_week,
                    day_of_week="Monday",
                ),
                Visit(
                    client_visit_id="v-last",
                    shop_id=last_week_shop.id,
                    employee_id=emp.id,
                    duration_seconds=10,
                    flags="",
                    received_at=in_last_week,
                    visit_time=in_last_week,
                    day_of_week="Sunday",
                ),
            ]
        )
        db.session.commit()

    _login_admin(client, "primary@example.com")
    dash = client.get("/").get_data(as_text=True)
    assert "Shop Already Visited" not in dash
    assert "Visited Last Week Only" in dash
    assert "Never Visited Active" in dash
    assert "Inactive Shop" not in dash


def test_qr_png_print_regenerate_and_admin_protected_recordings(client, app):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
        shop = Shop(
            shop_name="QR Shop",
            location="Dhaka",
            qr_token="old_qr_tok",
            is_active=1,
            created_at=utc_now_iso(),
        )
        emp = Employee(
            name="E1",
            email="e1@example.com",
            password_hash="x",
            is_active=1,
            created_at=utc_now_iso(),
        )
        db.session.add_all([shop, emp])
        db.session.flush()

        rec_path = app.config["RECORDINGS_DIR"] / "1_secret.m4a"
        rec_path.write_bytes(b"fake-m4a-audio")
        visit = Visit(
            client_visit_id="rec-visit",
            shop_id=shop.id,
            employee_id=emp.id,
            audio_filename="1_secret.m4a",
            duration_seconds=15,
            flags="",
            received_at=utc_now_iso(),
            visit_time=utc_now_iso(),
            day_of_week="Thursday",
        )
        expired_visit = Visit(
            client_visit_id="expired-visit",
            shop_id=shop.id,
            employee_id=emp.id,
            audio_filename=None,
            audio_deleted_at=utc_now_iso(),
            duration_seconds=15,
            flags="no_gps",
            received_at=utc_now_iso(),
            visit_time=utc_now_iso(),
            day_of_week="Thursday",
        )
        db.session.add_all([visit, expired_visit])
        db.session.commit()
        shop_id = shop.id

    # Unauthenticated access to recording is redirected to /login
    assert client.get("/recordings/1_secret.m4a", follow_redirects=False).status_code == 302

    _login_admin(client, "primary@example.com")

    # QR PNG & print page
    png_resp = client.get(f"/shops/{shop_id}/qr")
    assert png_resp.status_code == 200
    assert png_resp.mimetype == "image/png"
    assert png_resp.data[:8] == b"\x89PNG\r\n\x1a\n"

    print_resp = client.get("/shops/qr-print")
    assert print_resp.status_code == 200
    assert "QR Shop" in print_resp.get_data(as_text=True)

    # Regenerate QR requires confirmation
    csrf = _get_csrf(client, f"/shops/{shop_id}")
    assert (
        client.post(f"/shops/{shop_id}/regenerate-qr", data={"csrf_token": csrf}).status_code
        == 400
    )
    regen_ok = client.post(
        f"/shops/{shop_id}/regenerate-qr",
        data={"csrf_token": csrf, "confirm_regenerate": "yes"},
        follow_redirects=False,
    )
    assert regen_ok.status_code == 302
    with app.app_context():
        assert db.session.get(Shop, shop_id).qr_token != "old_qr_tok"

    # Visits page and recording serve
    visits_html = client.get("/visits").get_data(as_text=True)
    assert "1_secret.m4a" in visits_html
    assert "Recording expired" in visits_html

    rec_resp = client.get("/recordings/1_secret.m4a")
    assert rec_resp.status_code == 200
    assert rec_resp.data == b"fake-m4a-audio"
    assert client.get("/recordings/../db/test.db").status_code == 404


def test_employees_resets_visits_filters_and_settings(client, app):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")

    _login_admin(client, "primary@example.com")

    # Create employee via admin UI
    csrf = _get_csrf(client, "/employees")
    r_emp = client.post(
        "/employees",
        data={
            "csrf_token": csrf,
            "name": "Field Worker",
            "email": "worker@example.com",
            "phone": "01711111111",
            "password": "InitialPass123!",
            "extra_info": "Zone A",
        },
        follow_redirects=False,
    )
    assert r_emp.status_code == 302

    # Employee logs in on mobile API, then admin resets password -> old token invalid
    mob_login = client.post(
        "/api/auth/login", json={"email": "worker@example.com", "password": "InitialPass123!"}
    )
    assert mob_login.status_code == 200
    old_tok = mob_login.get_json()["token"]

    with app.app_context():
        emp_id = Employee.query.filter_by(email="worker@example.com").first().id

    csrf = _get_csrf(client, "/employees")
    client.post(
        f"/employees/{emp_id}/reset-password",
        data={"csrf_token": csrf, "new_password": "AdminReset123!"},
    )
    assert client.get("/api/me", headers={"Authorization": f"Bearer {old_tok}"}).status_code == 401

    # Employee requests reset, admin approves via /password-resets
    fg = client.post("/api/auth/forgot-password", json={"email": "worker@example.com"})
    reset_tok = fg.get_json()["reset_token"]
    with app.app_context():
        req_id = PasswordResetRequest.query.filter_by(employee_id=emp_id).first().id

    csrf_pr = _get_csrf(client, "/password-resets")
    client.post(f"/password-resets/{req_id}/approve", data={"csrf_token": csrf_pr})
    st = client.post("/api/auth/reset-status", json={"reset_token": reset_tok}).get_json()["status"]
    assert st == "approved"

    # Admin creates shop & filters visits
    csrf_shop = _get_csrf(client, "/shops")
    client.post(
        "/shops",
        data={"csrf_token": csrf_shop, "shop_name": "Filter Shop", "location": "Dhaka"},
    )
    v_filter = client.get("/visits?day_of_week=Monday")
    assert v_filter.status_code == 200

    # Admin changes own password in /settings
    csrf_set = _get_csrf(client, "/settings")
    r_set = client.post(
        "/settings",
        data={
            "csrf_token": csrf_set,
            "current_password": "Password123!",
            "new_password": "NewAdminPass123!",
            "confirm_password": "NewAdminPass123!",
        },
        follow_redirects=False,
    )
    assert r_set.status_code == 302
    client.post("/logout", data={"csrf_token": csrf_set})
    assert _login_admin(client, "primary@example.com", "NewAdminPass123!").status_code == 302


def test_shop_delete_and_auto_cleanup_and_ui_columns(client, app):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
        shop = Shop(
            shop_name="Delete Me Shop",
            location="Dhaka",
            lat=23.81,
            lng=90.41,
            radius_m=150,
            qr_token="del_tok",
            is_active=1,
            created_at=utc_now_iso(),
        )
        emp = Employee(
            name="E1",
            email="e1@example.com",
            password_hash="x",
            is_active=1,
            created_at=utc_now_iso(),
        )
        db.session.add_all([shop, emp])
        db.session.flush()

        rec_del = app.config["RECORDINGS_DIR"] / "del_audio.m4a"
        rec_del.write_bytes(b"audio-to-delete-on-shop-delete")
        rec_old = app.config["RECORDINGS_DIR"] / "old_auto.m4a"
        rec_old.write_bytes(b"old-audio-auto-expire")

        v_recent = Visit(
            client_visit_id="v-del-1",
            shop_id=shop.id,
            employee_id=emp.id,
            audio_filename="del_audio.m4a",
            duration_seconds=12,
            flags="",
            received_at=utc_now_iso(),
            visit_time=utc_now_iso(),
            day_of_week="Friday",
        )
        old_iso = to_utc_iso(utc_now() - timedelta(days=35))
        v_old = Visit(
            client_visit_id="v-old-auto",
            shop_id=shop.id,
            employee_id=emp.id,
            audio_filename="old_auto.m4a",
            duration_seconds=15,
            flags="",
            received_at=old_iso,
            visit_time=old_iso,
            day_of_week="Monday",
        )
        db.session.add_all([v_recent, v_old])
        db.session.commit()
        shop_id = shop.id

    _login_admin(client, "primary@example.com")

    # Edit shop without lat/lng/radius preserves existing coordinates
    csrf_edit = _get_csrf(client, f"/shops/{shop_id}")
    edit_resp = client.post(
        f"/shops/{shop_id}",
        data={
            "csrf_token": csrf_edit,
            "shop_name": "Updated Name",
            "location": "Dhaka North",
            "manager_name": "Mgr",
        },
        follow_redirects=False,
    )
    assert edit_resp.status_code == 302
    with app.app_context():
        s = db.session.get(Shop, shop_id)
        assert s.lat == 23.81
        assert s.lng == 90.41
        assert s.radius_m == 150

    # Auto-cleanup purges >30d audio automatically on request when enabled
    app.config["FORCE_AUTO_CLEANUP_IN_TEST"] = True
    visits_html = client.get("/visits").get_data(as_text=True)
    assert "automatically deleted after 1 month" in visits_html
    assert "<th>GPS</th>" not in visits_html
    assert "<th>Flags</th>" not in visits_html
    assert "Recording expired" in visits_html
    assert not (app.config["RECORDINGS_DIR"] / "old_auto.m4a").exists()

    # Delete shop removes shop, visits, and remaining audio files
    csrf_del = _get_csrf(client, f"/shops/{shop_id}")
    del_resp = client.post(
        f"/shops/{shop_id}/delete",
        data={"csrf_token": csrf_del},
        follow_redirects=False,
    )
    assert del_resp.status_code == 302
    with app.app_context():
        assert db.session.get(Shop, shop_id) is None
        assert Visit.query.filter_by(shop_id=shop_id).count() == 0
    assert not (app.config["RECORDINGS_DIR"] / "del_audio.m4a").exists()


