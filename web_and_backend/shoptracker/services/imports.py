"""Two-step server-side validated atomic CSV import service for DSRs and Agents/Shops."""

from __future__ import annotations

import csv
import io
import json
import secrets
from datetime import timedelta

from sqlalchemy import or_
from werkzeug.security import generate_password_hash

from shoptracker.extensions import db
from shoptracker.models import Employee, PendingImport, Shop
from shoptracker.services.timeutil import parse_utc_iso, to_utc_iso, utc_now, utc_now_iso

MAX_IMPORT_ROWS = 1000
PENDING_IMPORT_TTL_HOURS = 1

REQUIRED_CSV_COLUMNS = {
    "dsr_name",
    "dsr_number",
    "dsr_password",
    "dsr_route",
    "agent_number",
    "agent_name",
}


class ImportErrorDetail(Exception):
    """Raised when bulk CSV import parsing or confirmation fails."""


def purge_expired_pending_imports() -> None:
    """Remove pending import previews older than 1 hour."""
    cutoff_iso = to_utc_iso(utc_now() - timedelta(hours=PENDING_IMPORT_TTL_HOURS))
    PendingImport.query.filter(PendingImport.created_at < cutoff_iso).delete()
    db.session.commit()


def _dsr_email_for_number(dsr_number: str) -> str:
    clean = dsr_number.strip().lower()
    if "@" in clean:
        return clean
    return f"{clean}@dsr.local"


def preview_dsr_csv_import(raw_csv_text: str, admin_id: int) -> dict:
    """Validate a DSR/Agent CSV upload and store valid rows server-side for confirmation."""
    purge_expired_pending_imports()

    cleaned_text = raw_csv_text.lstrip("\ufeff").strip()
    if not cleaned_text:
        raise ImportErrorDetail("CSV input is empty.")

    reader = csv.DictReader(io.StringIO(cleaned_text))
    if not reader.fieldnames:
        raise ImportErrorDetail("CSV header row is missing.")

    normalized_headers = [h.strip() for h in reader.fieldnames if h is not None]
    missing_cols = sorted(REQUIRED_CSV_COLUMNS - set(normalized_headers))
    if missing_cols:
        raise ImportErrorDetail(
            f"CSV is missing required column(s): {', '.join(missing_cols)}"
        )

    existing_agents = {
        s.agent_number.strip()
        for s in Shop.query.with_entities(Shop.agent_number).filter(Shop.agent_number.isnot(None)).all()
        if s.agent_number
    }
    existing_dsrs_by_key: dict[str, Employee] = {}
    for emp in Employee.query.all():
        if emp.phone:
            existing_dsrs_by_key[emp.phone.strip().lower()] = emp
        existing_dsrs_by_key[emp.email.strip().lower()] = emp

    seen_agents: set[str] = set()
    valid_rows: list[dict] = []
    duplicate_rows: list[dict] = []
    invalid_rows: list[dict] = []
    dsr_summary: dict[str, dict] = {}

    row_count = 0
    for idx, raw_row in enumerate(reader, start=1):
        row = {(k.strip() if k else ""): (v or "").strip() for k, v in raw_row.items()}
        if all(not val for val in row.values()):
            continue

        row_count += 1
        if row_count > MAX_IMPORT_ROWS:
            raise ImportErrorDetail(f"Import exceeds maximum of {MAX_IMPORT_ROWS} rows.")

        dsr_name = row.get("dsr_name", "")
        dsr_number = row.get("dsr_number", "")
        dsr_password = row.get("dsr_password", "")
        dsr_route = row.get("dsr_route", "")
        agent_number = row.get("agent_number", "")
        agent_name = row.get("agent_name", "")

        if not dsr_number:
            invalid_rows.append({"row_num": idx, "reason": f"Row {idx}: missing 'dsr_number'."})
            continue
        if not agent_number:
            invalid_rows.append({"row_num": idx, "reason": f"Row {idx}: missing 'agent_number'."})
            continue

        dsr_key = dsr_number.lower()
        dsr_email = _dsr_email_for_number(dsr_number)
        existing_dsr = existing_dsrs_by_key.get(dsr_key) or existing_dsrs_by_key.get(dsr_email)

        if existing_dsr is None and len(dsr_password) < 8:
            invalid_rows.append(
                {
                    "row_num": idx,
                    "reason": f"Row {idx}: 'dsr_password' must be at least 8 characters for new DSR '{dsr_number}'.",
                }
            )
            continue

        shop_name = agent_name if agent_name else f"Agent {agent_number}"
        cleaned = {
            "row_num": idx,
            "dsr_name": (dsr_name or f"DSR {dsr_number}")[:255],
            "dsr_number": dsr_number[:64],
            "dsr_email": dsr_email[:255],
            "dsr_password": dsr_password,
            "dsr_route": dsr_route[:255],
            "agent_number": agent_number[:64],
            "agent_name": agent_name[:255],
            "shop_name": shop_name[:255],
            "is_new_dsr": existing_dsr is None,
        }

        if agent_number in existing_agents:
            duplicate_rows.append(
                {**cleaned, "reason": "agent_number already exists in database."}
            )
            continue
        if agent_number in seen_agents:
            duplicate_rows.append(
                {**cleaned, "reason": "Repeated agent_number in this CSV file."}
            )
            continue

        seen_agents.add(agent_number)
        valid_rows.append(cleaned)
        if dsr_key not in dsr_summary:
            dsr_summary[dsr_key] = {
                "dsr_name": cleaned["dsr_name"],
                "dsr_number": dsr_number,
                "dsr_route": dsr_route or "-",
                "is_new": existing_dsr is None,
                "shop_count": 0,
            }
        dsr_summary[dsr_key]["shop_count"] += 1

    if row_count == 0:
        raise ImportErrorDetail("CSV contains no data rows.")

    import_id: str | None = None
    if valid_rows:
        import_id = secrets.token_urlsafe(24)
        pending = PendingImport(
            id=import_id,
            admin_id=admin_id,
            payload_json=json.dumps(valid_rows),
            created_at=utc_now_iso(),
        )
        db.session.add(pending)
        db.session.commit()

    return {
        "import_id": import_id,
        "valid": valid_rows,
        "duplicates": duplicate_rows,
        "invalid": invalid_rows,
        "dsrs": list(dsr_summary.values()),
    }


def confirm_dsr_csv_import(import_id: str, admin_id: int) -> dict[str, int]:
    """Insert new DSRs and associated shops/agents in a single atomic transaction."""
    pending = db.session.get(PendingImport, import_id)
    if pending is None or pending.admin_id != admin_id:
        raise ImportErrorDetail("Pending import not found or does not belong to you.")

    created_dt = parse_utc_iso(pending.created_at)
    if utc_now() - created_dt > timedelta(hours=PENDING_IMPORT_TTL_HOURS):
        db.session.delete(pending)
        db.session.commit()
        raise ImportErrorDetail("Import preview expired (older than 1 hour). Please re-upload.")

    rows = json.loads(pending.payload_json)
    if not rows:
        db.session.delete(pending)
        db.session.commit()
        return {"dsrs_created": 0, "shops_created": 0}

    try:
        existing_agents = {
            s.agent_number.strip()
            for s in Shop.query.with_entities(Shop.agent_number).filter(Shop.agent_number.isnot(None)).all()
            if s.agent_number
        }
        dsr_cache: dict[str, Employee] = {}
        now_iso = utc_now_iso()
        dsrs_created = 0
        shops_created = 0

        for row in rows:
            agent_number = row["agent_number"]
            if agent_number in existing_agents:
                raise ImportErrorDetail(
                    f"agent_number '{agent_number}' already exists; import aborted."
                )
            existing_agents.add(agent_number)

            dsr_number = row["dsr_number"]
            dsr_email = row["dsr_email"]
            dsr_key = dsr_number.lower()

            emp = dsr_cache.get(dsr_key)
            if emp is None:
                emp = Employee.query.filter(
                    or_(Employee.phone == dsr_number, Employee.email == dsr_email)
                ).first()
                if emp is None:
                    pw = row["dsr_password"]
                    if len(pw) < 8:
                        raise ImportErrorDetail(
                            f"DSR '{dsr_number}' requires a password of at least 8 characters."
                        )
                    emp = Employee(
                        name=row["dsr_name"],
                        email=dsr_email,
                        phone=dsr_number,
                        route_name=row.get("dsr_route") or None,
                        password_hash=generate_password_hash(pw),
                        extra_info="Imported via CSV",
                        is_active=1,
                        token_version=0,
                        created_at=now_iso,
                    )
                    db.session.add(emp)
                    db.session.flush()
                    dsrs_created += 1
                else:
                    if row.get("dsr_route") and not emp.route_name:
                        emp.route_name = row["dsr_route"]
                dsr_cache[dsr_key] = emp

            shop = Shop(
                dsr_id=emp.id,
                agent_number=agent_number,
                shop_name=row["shop_name"],
                location=row.get("dsr_route") or f"Agent #{agent_number}",
                manager_name=row.get("agent_name") or None,
                manager_phone=agent_number,
                manager_details=None,
                qr_token=secrets.token_urlsafe(16),
                is_active=1,
                created_at=now_iso,
            )
            db.session.add(shop)
            shops_created += 1

        db.session.delete(pending)
        db.session.flush()
        db.session.commit()
        return {"dsrs_created": dsrs_created, "shops_created": shops_created}
    except Exception:
        db.session.rollback()
        raise
