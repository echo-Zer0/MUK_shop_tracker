"""Tests for mobile API auth, password reset, QR verify, visit pipeline, and retention."""

from __future__ import annotations

import io
from datetime import datetime, timedelta, timezone
from pathlib import Path

from werkzeug.security import generate_password_hash

from shoptracker.cli import cleanup_old_recordings
from shoptracker.extensions import db
from shoptracker.models import Employee, PasswordResetRequest, Shop, Visit
from shoptracker.services.timeutil import to_utc_iso, utc_now, utc_now_iso
from shoptracker.services.tokens import hash_reset_token


def _create_employee(
    email: str = "emp@example.com",
    password: str = "Pass1234!",
    is_active: int = 1,
) -> Employee:
    emp = Employee(
        name="Test Employee",
        email=email,
        phone="01700000000",
        password_hash=generate_password_hash(password),
        extra_info="",
        is_active=is_active,
        token_version=0,
        created_at=utc_now_iso(),
    )
    db.session.add(emp)
    db.session.commit()
    return emp


def _create_shop(
    qr_token: str = "tok_shop_1",
    is_active: int = 1,
    lat: float | None = 23.8000,
    lng: float | None = 90.4000,
    radius_m: int | None = 150,
) -> Shop:
    shop = Shop(
        shop_name="Demo Shop",
        location="Dhaka",
        manager_name="Manager One",
        manager_phone="01800000000",
        manager_details="Near gate",
        lat=lat,
        lng=lng,
        radius_m=radius_m,
        qr_token=qr_token,
        is_active=is_active,
        created_at=utc_now_iso(),
    )
    db.session.add(shop)
    db.session.commit()
    return shop


def _login_employee(client, email: str = "emp@example.com", password: str = "Pass1234!") -> str:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.get_json()["token"]


def _audio_file(name: str = "visit.m4a", content_type: str = "audio/mp4", data: bytes = b"ftypM4A_data"):
    return (io.BytesIO(data), name, content_type)


def test_health_and_auth_failures(client, app):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.get_json() == {"ok": True}

    assert client.get("/api/me").status_code == 401
    bad = client.get("/api/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert bad.status_code == 401
    assert "error" in bad.get_json()
    assert "code" in bad.get_json()["error"]


def test_inactive_employee_and_token_version_invalidation(client, app):
    with app.app_context():
        emp = _create_employee()
        emp_id = emp.id

    token = _login_employee(client)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/me", headers=headers).status_code == 200

    # Bump token_version -> old token rejected
    with app.app_context():
        emp = db.session.get(Employee, emp_id)
        emp.token_version += 1
        db.session.commit()

    revoked = client.get("/api/me", headers=headers)
    assert revoked.status_code == 401
    assert revoked.get_json()["error"]["code"] == "token_revoked"

    # Re-login works, then deactivate -> both login and /api/me fail
    token2 = _login_employee(client)
    with app.app_context():
        emp = db.session.get(Employee, emp_id)
        emp.is_active = 0
        db.session.commit()

    assert client.get("/api/me", headers={"Authorization": f"Bearer {token2}"}).status_code == 401
    assert (
        client.post(
            "/api/auth/login", json={"email": "emp@example.com", "password": "Pass1234!"}
        ).status_code
        == 401
    )


def test_forgot_password_generic_and_reset_flow(client, app):
    with app.app_context():
        emp = _create_employee()
        emp_id = emp.id

    # Unknown email returns indistinguishable 200
    r_unknown = client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"})
    r_known = client.post("/api/auth/forgot-password", json={"email": "emp@example.com"})
    assert r_unknown.status_code == 200
    assert r_known.status_code == 200
    assert set(r_unknown.get_json().keys()) == set(r_known.get_json().keys())

    raw_token = r_known.get_json()["reset_token"]
    token_hash = hash_reset_token(raw_token)

    with app.app_context():
        req = PasswordResetRequest.query.filter_by(employee_id=emp_id).first()
        assert req is not None
        assert req.token_hash == token_hash
        assert req.token_hash != raw_token
        req_id = req.id

    # Login before reset to get a token that should be invalidated on reset
    old_bearer = _login_employee(client)

    # Pending -> cannot reset
    st_pending = client.post("/api/auth/reset-status", json={"reset_token": raw_token})
    assert st_pending.get_json()["status"] == "pending"
    fail_pending = client.post(
        "/api/auth/reset-password",
        json={"reset_token": raw_token, "new_password": "NewPassword123!"},
    )
    assert fail_pending.status_code == 400

    # Approve -> reset succeeds, marks used, bumps token_version
    with app.app_context():
        req = db.session.get(PasswordResetRequest, req_id)
        req.status = "approved"
        db.session.commit()

    assert client.post("/api/auth/reset-status", json={"reset_token": raw_token}).get_json()["status"] == "approved"
    ok_reset = client.post(
        "/api/auth/reset-password",
        json={"reset_token": raw_token, "new_password": "NewPassword123!"},
    )
    assert ok_reset.status_code == 200

    # Old bearer token invalidated
    assert client.get("/api/me", headers={"Authorization": f"Bearer {old_bearer}"}).status_code == 401
    # Old password fails, new password works
    assert (
        client.post("/api/auth/login", json={"email": "emp@example.com", "password": "Pass1234!"}).status_code
        == 401
    )
    _login_employee(client, "emp@example.com", "NewPassword123!")

    # Reused token fails
    assert client.post("/api/auth/reset-status", json={"reset_token": raw_token}).get_json()["status"] == "used"
    reuse = client.post(
        "/api/auth/reset-password",
        json={"reset_token": raw_token, "new_password": "AnotherPassword123!"},
    )
    assert reuse.status_code == 400

    # Expired request reports expired and rejects reset
    r2 = client.post("/api/auth/forgot-password", json={"email": "emp@example.com"})
    tok2 = r2.get_json()["reset_token"]
    with app.app_context():
        req2 = PasswordResetRequest.query.filter_by(token_hash=hash_reset_token(tok2)).first()
        req2.status = "approved"
        req2.expires_at = to_utc_iso(utc_now() - timedelta(hours=1))
        db.session.commit()

    assert client.post("/api/auth/reset-status", json={"reset_token": tok2}).get_json()["status"] == "expired"
    exp_resp = client.post(
        "/api/auth/reset-password",
        json={"reset_token": tok2, "new_password": "AnotherPassword123!"},
    )
    assert exp_resp.status_code == 400
    assert exp_resp.get_json()["error"]["code"] == "reset_token_expired"


def test_qr_verify_active_and_inactive(client, app):
    with app.app_context():
        _create_employee()
        _create_shop("active_qr", is_active=1)
        _create_shop("inactive_qr", is_active=0)

    token = _login_employee(client)
    headers = {"Authorization": f"Bearer {token}"}

    ok = client.post("/api/qr/verify", headers=headers, json={"qr_token": "active_qr"})
    assert ok.status_code == 200
    assert ok.get_json()["shop_name"] == "Demo Shop"

    assert client.post("/api/qr/verify", headers=headers, json={"qr_token": "inactive_qr"}).status_code == 404
    assert client.post("/api/qr/verify", headers=headers, json={"qr_token": "missing"}).status_code == 404


def test_visit_idempotency_shop_id_rejection_and_inactive_shop(client, app):
    with app.app_context():
        _create_employee()
        _create_shop("qr_ok", is_active=1)
        _create_shop("qr_off", is_active=0)

    token = _login_employee(client)
    headers = {"Authorization": f"Bearer {token}"}

    # shop_id is explicitly rejected
    bad_shop_id = client.post(
        "/api/visits",
        headers=headers,
        data={
            "shop_id": "1",
            "qr_token": "qr_ok",
            "client_visit_id": "cid-1",
            "duration_seconds": "15",
            "audio": _audio_file(),
        },
        content_type="multipart/form-data",
    )
    assert bad_shop_id.status_code == 400
    assert bad_shop_id.get_json()["error"]["code"] == "shop_id_not_allowed"

    # Inactive shop rejected
    bad_inactive = client.post(
        "/api/visits",
        headers=headers,
        data={
            "qr_token": "qr_off",
            "client_visit_id": "cid-2",
            "duration_seconds": "15",
            "audio": _audio_file(),
        },
        content_type="multipart/form-data",
    )
    assert bad_inactive.status_code == 400

    # Valid submission -> 201
    r1 = client.post(
        "/api/visits",
        headers=headers,
        data={
            "qr_token": "qr_ok",
            "client_visit_id": "cid-same",
            "duration_seconds": "20",
            "gps_lat": "23.8000",
            "gps_lng": "90.4000",
            "audio": _audio_file(),
        },
        content_type="multipart/form-data",
    )
    assert r1.status_code == 201
    visit_id = r1.get_json()["visit"]["id"]

    # Retry with same client_visit_id -> 200 and same row
    r2 = client.post(
        "/api/visits",
        headers=headers,
        data={
            "qr_token": "qr_ok",
            "client_visit_id": "cid-same",
            "duration_seconds": "20",
            "audio": _audio_file(),
        },
        content_type="multipart/form-data",
    )
    assert r2.status_code == 200
    assert r2.get_json()["visit"]["id"] == visit_id
    with app.app_context():
        assert Visit.query.count() == 1


def test_audio_validation_rules(client, app):
    with app.app_context():
        _create_employee()
        _create_shop("qr_audio", is_active=1)

    token = _login_employee(client)
    headers = {"Authorization": f"Bearer {token}"}

    # Bad extension
    r_ext = client.post(
        "/api/visits",
        headers=headers,
        data={
            "qr_token": "qr_audio",
            "client_visit_id": "a1",
            "duration_seconds": "10",
            "audio": _audio_file(name="clip.mp3", content_type="audio/mpeg"),
        },
        content_type="multipart/form-data",
    )
    assert r_ext.status_code == 400

    # Bad mimetype on .m4a
    r_mime = client.post(
        "/api/visits",
        headers=headers,
        data={
            "qr_token": "qr_audio",
            "client_visit_id": "a2",
            "duration_seconds": "10",
            "audio": _audio_file(name="clip.m4a", content_type="text/plain"),
        },
        content_type="multipart/form-data",
    )
    assert r_mime.status_code == 400

    # Too large (> 2 MB)
    big_bytes = b"0" * (2 * 1024 * 1024 + 10)
    r_big = client.post(
        "/api/visits",
        headers=headers,
        data={
            "qr_token": "qr_audio",
            "client_visit_id": "a3",
            "duration_seconds": "10",
            "audio": _audio_file(data=big_bytes),
        },
        content_type="multipart/form-data",
    )
    assert r_big.status_code == 400
    assert r_big.get_json()["error"]["code"] == "audio_too_large"

    # Duration 60s (1 minute) accepted; outside 3..61 rejected
    ok_60 = client.post(
        "/api/visits",
        headers=headers,
        data={
            "qr_token": "qr_audio",
            "client_visit_id": "d_60_ok",
            "duration_seconds": "60",
            "audio": _audio_file(),
        },
        content_type="multipart/form-data",
    )
    assert ok_60.status_code == 201

    for bad_dur in ("2", "62"):
        r_dur = client.post(
            "/api/visits",
            headers=headers,
            data={
                "qr_token": "qr_audio",
                "client_visit_id": f"d_{bad_dur}",
                "duration_seconds": bad_dur,
                "audio": _audio_file(),
            },
            content_type="multipart/form-data",
        )
        assert r_dur.status_code == 400
        assert r_dur.get_json()["error"]["code"] == "invalid_duration"


def test_flags_gps_duplicate_clock_skew_and_timezone_day_of_week(client, app):
    with app.app_context():
        _create_employee()
        _create_shop("qr_flags", lat=23.8000, lng=90.4000, radius_m=150)

    token = _login_employee(client)
    headers = {"Authorization": f"Bearer {token}"}

    # 1) no_gps + timezone day_of_week near midnight in Asia/Dhaka (UTC+6)
    # 18:30 UTC is 00:30 next day in Asia/Dhaka! Choose a recent timestamp within 7 days.
    now = utc_now()
    two_days_ago = (now - timedelta(days=2)).date()
    midnight_test_utc = datetime(
        two_days_ago.year, two_days_ago.month, two_days_ago.day, 18, 30, 0, tzinfo=timezone.utc
    )
    expected_dhaka_dt = midnight_test_utc + timedelta(hours=6)
    expected_dhaka_day = expected_dhaka_dt.strftime("%A")

    r1 = client.post(
        "/api/visits",
        headers=headers,
        data={
            "qr_token": "qr_flags",
            "client_visit_id": "flag-1",
            "duration_seconds": "15",
            "recorded_at_client": to_utc_iso(midnight_test_utc),
            "audio": _audio_file(),
        },
        content_type="multipart/form-data",
    )
    assert r1.status_code == 201
    v1 = r1.get_json()["visit"]
    assert "no_gps" in v1["flags"]
    assert v1["day_of_week"] == expected_dhaka_day
    assert v1["local_date"] == expected_dhaka_dt.strftime("%d-%m-%Y")
    assert v1["local_time"] == "12:30:00 AM"

    # 2) outside_radius (far from 23.8000, 90.4000)
    r2 = client.post(
        "/api/visits",
        headers=headers,
        data={
            "qr_token": "qr_flags",
            "client_visit_id": "flag-2",
            "duration_seconds": "15",
            "gps_lat": "23.8100",
            "gps_lng": "90.4100",
            "audio": _audio_file(),
        },
        content_type="multipart/form-data",
    )
    assert r2.status_code == 201
    v2 = r2.get_json()["visit"]
    assert "outside_radius" in v2["flags"]
    assert v2["gps_distance_m"] > 150

    # 3) duplicate_window (same employee + shop within 5 minutes of r2)
    r3 = client.post(
        "/api/visits",
        headers=headers,
        data={
            "qr_token": "qr_flags",
            "client_visit_id": "flag-3",
            "duration_seconds": "15",
            "gps_lat": "23.8000",
            "gps_lng": "90.4000",
            "audio": _audio_file(),
        },
        content_type="multipart/form-data",
    )
    assert r3.status_code == 201
    assert "duplicate_window" in r3.get_json()["visit"]["flags"]

    # 4) clock_skew (future timestamp > 5 min)
    future_iso = to_utc_iso(utc_now() + timedelta(hours=2))
    r4 = client.post(
        "/api/visits",
        headers=headers,
        data={
            "qr_token": "qr_flags",
            "client_visit_id": "flag-4",
            "duration_seconds": "15",
            "recorded_at_client": future_iso,
            "gps_lat": "23.8000",
            "gps_lng": "90.4000",
            "audio": _audio_file(),
        },
        content_type="multipart/form-data",
    )
    assert r4.status_code == 201
    v4 = r4.get_json()["visit"]
    assert "clock_skew" in v4["flags"]
    assert v4["visit_time"] == v4["received_at"]


def test_file_cleanup_when_db_commit_fails_and_retention_cleanup(client, app, monkeypatch):
    with app.app_context():
        _create_employee()
        _create_shop("qr_clean", lat=None, lng=None)
        recordings_dir = Path(app.config["RECORDINGS_DIR"])

    token = _login_employee(client)
    headers = {"Authorization": f"Bearer {token}"}

    # Simulate commit failure -> file must be deleted
    orig_commit = db.session.commit

    def failing_commit():
        raise RuntimeError("Simulated DB commit failure")

    monkeypatch.setattr(db.session, "commit", failing_commit)
    try:
        try:
            client.post(
                "/api/visits",
                headers=headers,
                data={
                    "qr_token": "qr_clean",
                    "client_visit_id": "fail-commit-1",
                    "duration_seconds": "12",
                    "audio": _audio_file(),
                },
                content_type="multipart/form-data",
            )
        except RuntimeError:
            pass
    finally:
        monkeypatch.setattr(db.session, "commit", orig_commit)

    assert list(recordings_dir.glob("*.m4a")) == []

    # Normal upload then retention cleanup
    ok = client.post(
        "/api/visits",
        headers=headers,
        data={
            "qr_token": "qr_clean",
            "client_visit_id": "keep-or-clean",
            "duration_seconds": "12",
            "audio": _audio_file(),
        },
        content_type="multipart/form-data",
    )
    assert ok.status_code == 201
    visit_id = ok.get_json()["visit"]["id"]

    with app.app_context():
        v = db.session.get(Visit, visit_id)
        audio_path = recordings_dir / v.audio_filename
        assert audio_path.is_file()
        v.visit_time = to_utc_iso(utc_now() - timedelta(days=45))
        db.session.commit()

        cleaned = cleanup_old_recordings(30)
        assert cleaned == 1

        v_after = db.session.get(Visit, visit_id)
        assert v_after.audio_filename is None
        assert v_after.audio_deleted_at is not None
        assert not audio_path.exists()

    # /api/visits/mine returns the row
    mine = client.get("/api/visits/mine?limit=5", headers=headers)
    assert mine.status_code == 200
    assert len(mine.get_json()["visits"]) == 1
