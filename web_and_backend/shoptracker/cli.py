"""Flask CLI commands for admin setup, retention cleanup, and demo seeding."""

from __future__ import annotations

import secrets
from datetime import timedelta
from pathlib import Path

import click
from flask import current_app
from werkzeug.security import generate_password_hash

from shoptracker.extensions import db
from shoptracker.models import Employee, Shop, Visit
from shoptracker.services.admins import create_admin_account
from shoptracker.services.timeutil import local_day_of_week, to_utc_iso, utc_now, utc_now_iso


def register_cli_commands(app) -> None:
    """Attach custom management CLI commands to the Flask app."""

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True, help="Admin email address.")
    @click.option(
        "--password",
        prompt=True,
        hide_input=True,
        confirmation_prompt=True,
        help="Admin password (minimum 8 characters).",
    )
    def create_admin_cmd(email: str, password: str) -> None:
        """Create an approved admin account (primary if no primary exists yet)."""
        clean_email = email.strip().lower()
        if "@" not in clean_email or len(clean_email) < 5:
            raise click.ClickException("Please enter a valid email address.")
        if len(password) < 8:
            raise click.ClickException("Password must be at least 8 characters.")

        admin, created = create_admin_account(clean_email, password, force_approved=True)
        if not created:
            click.echo(f"Admin with email {clean_email} already exists (status={admin.status}).")
            return
        role_label = "primary admin" if admin.is_primary else "approved admin"
        click.echo(f"Created {role_label}: {admin.email}")

    @app.cli.command("cleanup-recordings")
    @click.option(
        "--days",
        type=int,
        default=None,
        help="Delete audio files older than N days (default: RETENTION_DAYS).",
    )
    def cleanup_recordings_cmd(days: int | None) -> None:
        """Delete expired audio files while retaining visit database rows."""
        retention_days = days if days is not None else int(current_app.config["RETENTION_DAYS"])
        if retention_days < 0:
            raise click.ClickException("--days must be >= 0.")

        count = cleanup_old_recordings(retention_days)
        click.echo(f"Cleaned up {count} recording(s) older than {retention_days} day(s).")

    @app.cli.command("seed-demo")
    def seed_demo_cmd() -> None:
        """Seed 3 demo employees, 10 demo shops, and sample visits."""
        demo_password = "Demo@1234"
        employees_data = [
            ("Rahim Uddin", "rahim@demo.local", "01711000001", "North Dhaka route"),
            ("Karim Hasan", "karim@demo.local", "01711000002", "Central Dhaka route"),
            ("Fatema Akter", "fatema@demo.local", "01711000003", "South Dhaka route"),
        ]
        created_employees = []
        for name, email, phone, extra in employees_data:
            emp = Employee.query.filter_by(email=email).first()
            if emp is None:
                emp = Employee(
                    name=name,
                    email=email,
                    phone=phone,
                    password_hash=generate_password_hash(demo_password),
                    extra_info=extra,
                    is_active=1,
                    token_version=0,
                    created_at=utc_now_iso(),
                )
                db.session.add(emp)
            created_employees.append(emp)

        shops_data = [
            ("Bismillah Store", "Mirpur 10, Dhaka", "Abdul Malek", "01811000101", "Main road corner", 23.8069, 90.3687),
            ("Mayer Doa Mart", "Dhanmondi 27, Dhaka", "Kamrul Islam", "01811000102", "Beside bus stand", 23.7511, 90.3742),
            ("Bhai Bhai Grocery", "Uttara Sector 7, Dhaka", "Sajjad Hossain", "01811000103", "Road 12, House 4", 23.8759, 90.3995),
            ("Shapla Departmental", "Gulshan 1, Dhaka", "Nusrat Jahan", "01811000104", "Circle market", 23.7808, 90.4161),
            ("Padma Traders", "Motijheel, Dhaka", "Rafiqul Islam", "01811000105", "Commercial lane", 23.7330, 90.4172),
            ("Green Valley Shop", "Banani Road 11, Dhaka", "Tareq Aziz", "01811000106", "Ground floor", 23.7937, 90.4066),
            ("Jamuna General Store", "Badda Link Road, Dhaka", "Mizanur Rahman", "01811000107", "Opposite hospital", 23.7805, 90.4267),
            ("Al-Amin Variety", "Mohammadpur, Dhaka", "Sohel Rana", "01811000108", "Town Hall market", 23.7655, 90.3627),
            ("Sonali Super Shop", "Farmgate, Dhaka", "Farhana Yasmin", "01811000109", "Overbridge east", 23.7561, 90.3872),
            ("Noor Enterprise", "Jatrabari, Dhaka", "Habibur Rahman", "01811000110", "Main intersection", 23.7104, 90.4349),
        ]
        created_shops = []
        for shop_name, location, mgr_name, mgr_phone, mgr_details, lat, lng in shops_data:
            shop = Shop.query.filter_by(shop_name=shop_name, location=location).first()
            if shop is None:
                shop = Shop(
                    shop_name=shop_name,
                    location=location,
                    manager_name=mgr_name,
                    manager_phone=mgr_phone,
                    manager_details=mgr_details,
                    lat=lat,
                    lng=lng,
                    radius_m=150,
                    qr_token=secrets.token_urlsafe(16),
                    is_active=1,
                    created_at=utc_now_iso(),
                )
                db.session.add(shop)
            created_shops.append(shop)

        db.session.flush()

        # Seed 3 sample visits for the first 3 shops (leaving 7 unvisited this week)
        tz_name = current_app.config["TIMEZONE"]
        now = utc_now()
        sample_specs = [
            ("demo-visit-0001", created_shops[0], created_employees[0], 18, now - timedelta(hours=2), "", 12.4),
            ("demo-visit-0002", created_shops[1], created_employees[1], 25, now - timedelta(hours=1), "outside_radius", 245.0),
            ("demo-visit-0003", created_shops[2], created_employees[2], 30, now - timedelta(minutes=30), "no_gps", None),
        ]
        for client_id, shop, emp, dur, v_dt, flags, dist in sample_specs:
            if Visit.query.filter_by(client_visit_id=client_id).first() is None:
                v_iso = to_utc_iso(v_dt)
                visit = Visit(
                    client_visit_id=client_id,
                    shop_id=shop.id,
                    employee_id=emp.id,
                    audio_filename=None,
                    audio_deleted_at=None,
                    duration_seconds=dur,
                    gps_lat=shop.lat if dist is not None else None,
                    gps_lng=shop.lng if dist is not None else None,
                    gps_distance_m=dist,
                    flags=flags,
                    recorded_at_client=v_iso,
                    received_at=v_iso,
                    visit_time=v_iso,
                    day_of_week=local_day_of_week(v_iso, tz_name),
                )
                db.session.add(visit)

        db.session.commit()

        click.echo("=== Demo Employees (password: Demo@1234) ===")
        for emp in created_employees:
            click.echo(f"  - {emp.name}: {emp.email}")
        click.echo("\n=== Demo Shops (10 total; print all at /shops/qr-print) ===")
        for shop in created_shops:
            click.echo(
                f"  - [{shop.id}] {shop.shop_name} ({shop.location}) | QR: SHOPTRACK:{shop.qr_token}"
            )


def cleanup_old_recordings(retention_days: int) -> int:
    """Delete audio files older than retention_days while preserving visit rows."""
    recordings_dir = Path(current_app.config["RECORDINGS_DIR"])
    cutoff_iso = to_utc_iso(utc_now() - timedelta(days=retention_days))
    now_iso = utc_now_iso()

    visits = Visit.query.filter(
        Visit.audio_filename.isnot(None),
        Visit.visit_time < cutoff_iso,
    ).all()

    cleaned = 0
    for visit in visits:
        safe_name = Path(visit.audio_filename).name
        file_path = recordings_dir / safe_name
        if file_path.is_file():
            file_path.unlink(missing_ok=True)
        visit.audio_filename = None
        visit.audio_deleted_at = now_iso
        cleaned += 1

    db.session.commit()
    return cleaned
