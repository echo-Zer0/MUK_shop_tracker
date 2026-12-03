"""Tests for Flask CLI commands: create-admin, seed-demo, cleanup-recordings."""

from __future__ import annotations

from datetime import timedelta

from shoptracker.extensions import db
from shoptracker.models import Admin, Employee, Shop, Visit
from shoptracker.services.timeutil import to_utc_iso, utc_now


def test_cli_create_admin_seed_demo_and_cleanup(app):
    runner = app.test_cli_runner()

    # 1) create-admin creates primary admin when DB is empty
    res1 = runner.invoke(
        args=["create-admin"],
        input="cli_primary@example.com\nStrongPass1!\nStrongPass1!\n",
    )
    assert res1.exit_code == 0
    assert "primary admin" in res1.output.lower()

    # Second create-admin creates non-primary approved admin
    res2 = runner.invoke(
        args=["create-admin"],
        input="cli_second@example.com\nStrongPass1!\nStrongPass1!\n",
    )
    assert res2.exit_code == 0
    assert "approved admin" in res2.output.lower()

    with app.app_context():
        assert Admin.query.filter_by(is_primary=1).count() == 1
        assert Admin.query.filter_by(status="approved").count() == 2

    # 2) seed-demo creates 3 employees, 10 shops, and prints credentials + QR tokens
    res_seed = runner.invoke(args=["seed-demo"])
    assert res_seed.exit_code == 0
    assert "Demo@1234" in res_seed.output
    assert "rahim@demo.local" in res_seed.output
    assert "SHOPTRACK:" in res_seed.output

    with app.app_context():
        assert Employee.query.count() == 3
        assert Shop.query.count() == 10
        assert Visit.query.count() == 3

        # Make one visit older with an audio file and run cleanup-recordings
        v = Visit.query.first()
        audio_path = app.config["RECORDINGS_DIR"] / "cli_old.m4a"
        audio_path.write_bytes(b"old-audio")
        v.audio_filename = "cli_old.m4a"
        v.visit_time = to_utc_iso(utc_now() - timedelta(days=35))
        db.session.commit()

    res_clean = runner.invoke(args=["cleanup-recordings", "--days", "30"])
    assert res_clean.exit_code == 0
    assert "1 recording" in res_clean.output
