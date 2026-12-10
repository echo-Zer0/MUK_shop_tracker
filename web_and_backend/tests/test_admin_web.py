"""Tests for admin web routes: approvals, CSV import atomicity, DSR shops, missed shops, QR, visits."""

from __future__ import annotations

import re
from datetime import timedelta
from pathlib import Path

from shoptracker.extensions import db
from shoptracker.models import Admin, DsrReport, Employee, PasswordResetRequest, Shop, Visit
from shoptracker.services.admins import create_admin_account
from shoptracker.services.timeutil import to_local_dt, to_utc_iso, utc_now, utc_now_iso, week_bounds_utc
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


def test_csv_import_preview_atomic_confirm_and_dsr_shops(client, app):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
        db.session.add(
            Shop(
                shop_name="Existing Agent Shop",
                location="Agent #99999999999",
                agent_number="99999999999",
                qr_token="existing_tok",
                is_active=1,
                created_at=utc_now_iso(),
            )
        )
        db.session.commit()

    _login_admin(client, "primary@example.com")
    csrf = _get_csrf(client, "/dsrs/import-csv")

    csv_payload = "\n".join(
        [
            "dsr_name,dsr_number,dsr_password,dsr_route,agent_number,agent_name",
            "Tuhin Alom,19109152035,dsr-915-2035##2@,Meherpur Sodor,19888738748,IQBAL COMPUTER AND ELECTRONICS",
            "Tuhin Alom,19109152035,dsr-915-2035##2@,Meherpur Sodor,13102006089,",  # empty agent_name allowed
            "Tuhin Alom,19109152035,dsr-915-2035##2@,Meherpur Sodor,99999999999,Dup In DB",  # DB duplicate
            "Tuhin Alom,19109152035,dsr-915-2035##2@,Meherpur Sodor,19888738748,Dup In CSV",  # CSV duplicate
            "Tuhin Alom,19109152035,short,Meherpur Sodor,17836452980,Bad Password",  # invalid password < 8
        ]
    )

    preview_resp = client.post(
        "/dsrs/import-csv",
        data={"csrf_token": csrf, "csv_text": csv_payload},
    )
    assert preview_resp.status_code == 200
    html = preview_resp.get_data(as_text=True)
    assert "Valid Agent Rows: 2" in html
    assert "Duplicates: 2" in html
    assert "Invalid: 1" in html

    m = re.search(r'name="import_id"\s+value="([^"]+)"', html)
    assert m is not None
    import_id = m.group(1)

    confirm_resp = client.post(
        "/dsrs/import-csv/confirm",
        data={"csrf_token": csrf, "import_id": import_id},
        follow_redirects=False,
    )
    assert confirm_resp.status_code == 302

    with app.app_context():
        dsr = Employee.query.filter_by(phone="19109152035").first()
        assert dsr is not None
        assert dsr.name == "Tuhin Alom"
        assert dsr.route_name == "Meherpur Sodor"
        assert len(dsr.shops) == 2
        dsr_id = dsr.id
        shop = Shop.query.filter_by(agent_number="19888738748").first()
        assert shop is not None
        assert shop.dsr_id == dsr_id
        shop_id = shop.id
        db.session.add(
            Visit(
                client_visit_id="dsr-map-visit-1",
                shop_id=shop.id,
                employee_id=dsr_id,
                duration_seconds=55,
                gps_lat=23.8069,
                gps_lng=90.3687,
                flags="",
                received_at=utc_now_iso(),
                visit_time=utc_now_iso(),
                day_of_week="Friday",
            )
        )
        db.session.commit()

    # Clicking DSR shows associated shops AND Google Map link for visits
    dsr_html = client.get(f"/dsrs/{dsr_id}").get_data(as_text=True)
    assert "IQBAL COMPUTER AND ELECTRONICS" in dsr_html
    assert "Agent 13102006089" in dsr_html
    assert "https://maps.google.com/?q=23.8069,90.3687" in dsr_html

    # /visits also displays Google Map link
    visits_html = client.get("/visits").get_data(as_text=True)
    assert "https://maps.google.com/?q=23.8069,90.3687" in visits_html

    # DSR logs in via mobile API using dsr_number
    mob_login = client.post(
        "/api/auth/login",
        json={"dsr_number": "19109152035", "password": "dsr-915-2035##2@"},
    )
    assert mob_login.status_code == 200
    tok = mob_login.get_json()["token"]
    assert mob_login.get_json()["employee"]["phone"] == "19109152035"
    assert mob_login.get_json()["employee"]["route_name"] == "Meherpur Sodor"

    headers = {"Authorization": f"Bearer {tok}"}

    # DSR edits own info and associated agent info
    me_upd = client.patch(
        "/api/me",
        headers=headers,
        json={"name": "Tuhin Alom Updated", "route_name": "Meherpur Sadar"},
    )
    assert me_upd.status_code == 200
    assert me_upd.get_json()["employee"]["route_name"] == "Meherpur Sadar"

    agent_upd = client.patch(
        f"/api/shops/{shop_id}",
        headers=headers,
        json={"shop_name": "Iqbal Telecom Updated"},
    )
    assert agent_upd.status_code == 200
    assert agent_upd.get_json()["shop"]["shop_name"] == "Iqbal Telecom Updated"

    # DSR submits daily report -> visible in the dedicated daily reports section
    rep_resp = client.post(
        "/api/dsr/reports",
        headers=headers,
        json={
            "cash_in": 330000,
            "cash_out": 10000,
            "kyc_today": 5,
            "kyc_till_date": 120,
            "today_agent_hit": 42,
            "retail_merchant_till_date": 131,
            "today_txn_target": 11800000,
            "today_txn_achieved": 480000,
        },
    )
    assert rep_resp.status_code == 201

    dsrs_tab_html = client.get("/dsrs").get_data(as_text=True)
    assert "Today TXN Achieved" not in dsrs_tab_html
    reports_html = client.get(f"/daily-reports?employee_id={dsr_id}").get_data(as_text=True)
    assert "330000" in reports_html
    assert "11800000" in reports_html
    assert "480000" in reports_html
    assert "Retail Merchant Till Date" in reports_html
    download = client.get(f"/daily-reports/download?employee_id={dsr_id}")
    assert download.status_code == 200
    assert download.content_type.startswith("text/csv")
    assert b"Today TXN Achieved" in download.data
    print_view = client.get(f"/daily-reports?employee_id={dsr_id}&print=1")
    assert print_view.status_code == 200
    assert "window.print()" in print_view.get_data(as_text=True)
    assert "Meherpur Sadar" in dsrs_tab_html

    # Atomic rollback test: if an agent_number appears before confirm, ZERO rows are inserted
    csrf2 = _get_csrf(client, "/dsrs/import-csv")
    csv2 = "\n".join(
        [
            "dsr_name,dsr_number,dsr_password,dsr_route,agent_number,agent_name",
            "Second DSR,17332232442,dsr-223-2442##2@,Route B,19819298986,Gamma Agent",
            "Second DSR,17332232442,dsr-223-2442##2@,Route B,18229888077,Delta Agent",
        ]
    )
    p2 = client.post(
        "/dsrs/import-csv",
        data={"csrf_token": csrf2, "csv_text": csv2},
    )
    m2 = re.search(r'name="import_id"\s+value="([^"]+)"', p2.get_data(as_text=True))
    import_id2 = m2.group(1)

    with app.app_context():
        db.session.add(
            Shop(
                shop_name="Race Agent",
                location="Agent #18229888077",
                agent_number="18229888077",
                qr_token="race_tok",
                is_active=1,
                created_at=utc_now_iso(),
            )
        )
        db.session.commit()

    fail_confirm = client.post(
        "/dsrs/import-csv/confirm",
        data={"csrf_token": csrf2, "import_id": import_id2},
    )
    assert fail_confirm.status_code == 400
    with app.app_context():
        assert Shop.query.filter_by(agent_number="19819298986").first() is None
        assert Employee.query.filter_by(phone="17332232442").first() is None


def test_csv_import_rejects_over_1000_rows(client, app):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
    _login_admin(client, "primary@example.com")
    csrf = _get_csrf(client, "/dsrs/import-csv")

    header = "dsr_name,dsr_number,dsr_password,dsr_route,agent_number,agent_name"
    rows = [f"DSR One,19109152035,dsr-915-2035##2@,Route A,{10000000000 + i},Shop {i}" for i in range(1001)]
    resp = client.post(
        "/dsrs/import-csv",
        data={"csrf_token": csrf, "csv_text": "\n".join([header, *rows])},
    )
    assert resp.status_code == 400
    assert "1000" in resp.get_data(as_text=True)


def test_missed_shops_this_week_monday_to_sunday(client, app):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
        emp = Employee(
            name="Emp",
            phone="01700000001",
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
            phone="01700000002",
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
            "phone": "01711111111",
            "password": "InitialPass123!",
            "extra_info": "Zone A",
        },
        follow_redirects=False,
    )
    assert r_emp.status_code == 302

    # Employee logs in on mobile API, then admin resets password -> old token invalid
    mob_login = client.post(
        "/api/auth/login", json={"dsr_number": "01711111111", "password": "InitialPass123!"}
    )
    assert mob_login.status_code == 200
    old_tok = mob_login.get_json()["token"]

    with app.app_context():
        emp_id = Employee.query.filter_by(phone="01711111111").first().id

    csrf = _get_csrf(client, "/employees")
    client.post(
        f"/employees/{emp_id}/reset-password",
        data={"csrf_token": csrf, "new_password": "AdminReset123!"},
    )
    assert client.get("/api/me", headers={"Authorization": f"Bearer {old_tok}"}).status_code == 401

    # Employee requests reset, admin approves via /password-resets
    fg = client.post("/api/auth/forgot-password", json={"dsr_number": "01711111111"})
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
            phone="01700000003",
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


def test_settings_hosts_password_resets_and_admins_links(app, client):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
        emp = Employee(
            name="DSR Reset",
            phone="01711000011",
            password_hash="x",
        )
        db.session.add(emp)
        db.session.flush()
        db.session.add(
            PasswordResetRequest(
                employee_id=emp.id,
                token_hash="dummyhash",
                requested_at=utc_now_iso(),
                expires_at=to_utc_iso(utc_now() + timedelta(hours=24)),
                status="pending",
            )
        )
        db.session.commit()

    _login_admin(client, "primary@example.com")
    dash_html = client.get("/").get_data(as_text=True)
    nav_match = re.search(r"<nav[^>]*>(.*?)</nav>", dash_html, re.DOTALL)
    assert nav_match is not None
    nav_html = nav_match.group(1)
    # Top nav no longer renders separate Password Resets / Admins links
    assert 'href="/password-resets"' not in nav_html
    assert 'href="/admins"' not in nav_html
    assert 'href="/settings"' in nav_html

    settings_html = client.get("/settings").get_data(as_text=True)
    assert 'href="/password-resets"' in settings_html
    assert 'href="/admins"' in settings_html
    assert "Change Password" in settings_html


def test_daily_reports_summary_toggle_dsr_filter_and_date_download(app, client):
    now_iso = utc_now_iso()
    local_today = to_local_dt(now_iso, app.config["TIMEZONE"]).date()
    # Pick an earlier date in the same month (or same day if day==1, still tests filtering)
    same_month_earlier = local_today - timedelta(days=1) if local_today.day > 1 else local_today
    earlier_iso = to_utc_iso(utc_now() - timedelta(days=1)) if local_today.day > 1 else now_iso

    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
        dsr1 = Employee(
            name="DSR Alpha",
            phone="01711000101",
            route_name="Route A",
            password_hash="x",
        )
        dsr2 = Employee(
            name="DSR Beta",
            phone="01711000102",
            route_name="Route B",
            password_hash="x",
        )
        db.session.add_all([dsr1, dsr2])
        db.session.flush()
        dsr1_id, dsr2_id = dsr1.id, dsr2.id

        db.session.add_all(
            [
                DsrReport(
                    employee_id=dsr1_id,
                    route_name="Route A",
                    cash_in=1000,
                    cash_out=200,
                    kyc_today=5,
                    kyc_till_date=50,
                    today_agent_hit=10,
                    retail_merchant_till_date=20,
                    today_txn_target=5000,
                    today_txn_achieved=4000,
                    submitted_at=now_iso,
                ),
                DsrReport(
                    employee_id=dsr2_id,
                    route_name="Route B",
                    cash_in=2500,
                    cash_out=300,
                    kyc_today=7,
                    kyc_till_date=70,
                    today_agent_hit=15,
                    retail_merchant_till_date=30,
                    today_txn_target=8000,
                    today_txn_achieved=7500,
                    submitted_at=now_iso,
                ),
                DsrReport(
                    employee_id=dsr1_id,
                    route_name="Route A",
                    cash_in=400,
                    cash_out=50,
                    kyc_today=2,
                    kyc_till_date=45,
                    today_agent_hit=4,
                    retail_merchant_till_date=18,
                    today_txn_target=3000,
                    today_txn_achieved=2500,
                    submitted_at=earlier_iso,
                ),
            ]
        )
        s1 = Shop(
            shop_name="Alpha Visited",
            location="Loc A",
            qr_token="qr-alpha-1",
            dsr_id=dsr1_id,
            lat=23.8,
            lng=90.4,
            radius_m=150,
        )
        s2 = Shop(
            shop_name="Alpha Missed",
            location="Loc A2",
            qr_token="qr-alpha-2",
            dsr_id=dsr1_id,
            lat=23.8,
            lng=90.4,
            radius_m=150,
        )
        s3 = Shop(
            shop_name="Beta Missed",
            location="Loc B",
            qr_token="qr-beta-1",
            dsr_id=dsr2_id,
            lat=23.8,
            lng=90.4,
            radius_m=150,
        )
        db.session.add_all([s1, s2, s3])
        db.session.flush()
        db.session.add(
            Visit(
                client_visit_id="visit-summary-1",
                employee_id=dsr1_id,
                shop_id=s1.id,
                visit_time=now_iso,
                day_of_week="Thursday",
                audio_filename="x.m4a",
                duration_seconds=10,
                flags="",
                received_at=now_iso,
            )
        )
        db.session.commit()

    _login_admin(client, "primary@example.com")

    # Daily Reports page keeps one top download button and an auto-applied DSR filter.
    reports_html = client.get("/daily-reports").get_data(as_text=True)
    assert "Download CSV" in reports_html
    assert "Download Report by Date" not in reports_html
    assert 'onchange="this.form.submit()"' in reports_html
    assert "summary-panel-daily" not in reports_html
    assert "capsule-toggle" not in reports_html
    assert ">Apply Filters</button>" in reports_html

    # Dashboard shows All DSRs daily summary (2 unvisited shops: s2 + s3)
    dash_all_html = client.get("/").get_data(as_text=True)
    assert "Active DSRs" not in dash_all_html
    assert "Today's Summary" in dash_all_html
    assert "Showing aggregated totals for All DSRs." in dash_all_html
    assert "capsule-toggle" in dash_all_html
    assert "Visits Today" in dash_all_html
    assert "Shops Not Visited This Week (2)" in dash_all_html
    if local_today.day > 1:
        assert '<div class="summary-label">Total Cash In</div><div class="summary-value">3500</div>' in dash_all_html

    # Dashboard filtered by DSR Alpha + Monthly toggle mode (1 unvisited shop: s2)
    dash_dsr1_html = client.get(f"/?employee_id={dsr1_id}&summary=monthly").get_data(as_text=True)
    assert "Monthly Summary" in dash_dsr1_html
    assert "Showing aggregated totals for DSR Alpha." in dash_dsr1_html
    assert '<div class="summary-label">Total Cash In</div><div class="summary-value">1400</div>' in dash_dsr1_html
    assert "Shops Not Visited This Week (1)" in dash_dsr1_html
    assert '<div id="summary-panel-daily" class="summary-grid" hidden>' in dash_dsr1_html

    # Date-range CSV download filtered to today and DSR Alpha
    today_str = local_today.isoformat()
    dl_resp = client.get(
        f"/daily-reports/download?employee_id={dsr1_id}&date_from={today_str}&date_to={today_str}"
    )
    assert dl_resp.status_code == 200
    assert dl_resp.mimetype == "text/csv"
    csv_body = dl_resp.get_data(as_text=True)
    assert "DSR Alpha" in csv_body
    assert "DSR Beta" not in csv_body
    if same_month_earlier != local_today:
        assert len(csv_body.strip().splitlines()) == 2
        assert ",1000.0," in csv_body
        assert ",400.0," not in csv_body
