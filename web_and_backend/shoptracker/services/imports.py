"""Two-step server-side validated atomic CSV import service for DSRs and Shops."""

from __future__ import annotations

import csv
import io
import json
import math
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
    "DSR",
    "DSR Password",
    "SL",
    "Agent Number",
    "Agent Name",
    "Agent Balance",
    "Last Day Agent CI Amt",
    "Last Day Agent CO Amt",
}


class ImportErrorDetail(Exception):
    """Raised when bulk CSV import parsing or confirmation fails."""


def purge_expired_pending_imports() -> None:
    """Remove pending import previews older than 1 hour."""
    cutoff_iso = to_utc_iso(utc_now() - timedelta(hours=PENDING_IMPORT_TTL_HOURS))
    PendingImport.query.filter(PendingImport.created_at < cutoff_iso).delete()
    db.session.commit()


def _parse_float(raw: str, field_name: str, row_num: int) -> tuple[float | None, str | None]:
    val_str = raw.strip()
    if not val_str:
        return 0.0, None
    try:
        val = float(val_str)
    except ValueError:
        return None, f"Row {row_num}: '{field_name}' must be a valid number."
    if not math.isfinite(val):
        return None, f"Row {row_num}: '{field_name}' must be finite."
    return val, None


def _dsr_email_for_code(dsr_code: str) -> str:
    clean = dsr_code.strip().lower()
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

        dsr_code = row.get("DSR", "")
        dsr_password = row.get("DSR Password", "")
        sl_raw = row.get("SL", "")
        agent_number = row.get("Agent Number", "")
        agent_name = row.get("Agent Name", "")

        if not dsr_code:
            invalid_rows.append({"row_num": idx, "reason": f"Row {idx}: missing 'DSR'."})
            continue
        if not agent_number:
            invalid_rows.append({"row_num": idx, "reason": f"Row {idx}: missing 'Agent Number'."})
            continue

        dsr_key = dsr_code.lower()
        dsr_email = _dsr_email_for_code(dsr_code)
        existing_dsr = existing_dsrs_by_key.get(dsr_key) or existing_dsrs_by_key.get(dsr_email)

        if existing_dsr is None and len(dsr_password) < 8:
            invalid_rows.append(
                {
                    "row_num": idx,
                    "reason": f"Row {idx}: 'DSR Password' must be at least 8 characters for new DSR '{dsr_code}'.",
                }
            )
            continue

        sl: int | None = None
        if sl_raw:
            try:
                sl = int(sl_raw)
            except ValueError:
                invalid_rows.append({"row_num": idx, "reason": f"Row {idx}: 'SL' must be an integer."})
                continue

        balance, err = _parse_float(row.get("Agent Balance", ""), "Agent Balance", idx)
        if err:
            invalid_rows.append({"row_num": idx, "reason": err})
            continue
        ci_amt, err = _parse_float(row.get("Last Day Agent CI Amt", ""), "Last Day Agent CI Amt", idx)
        if err:
            invalid_rows.append({"row_num": idx, "reason": err})
            continue
        co_amt, err = _parse_float(row.get("Last Day Agent CO Amt", ""), "Last Day Agent CO Amt", idx)
        if err:
            invalid_rows.append({"row_num": idx, "reason": err})
            continue

        shop_name = agent_name or f"Agent {agent_number}"
        cleaned = {
            "row_num": idx,
            "dsr_code": dsr_code[:64],
            "dsr_email": dsr_email[:255],
            "dsr_password": dsr_password,
            "sl": sl,
            "agent_number": agent_number[:64],
            "shop_name": shop_name[:255],
            "agent_balance": balance,
            "last_day_ci_amt": ci_amt,
            "last_day_co_amt": co_amt,
            "is_new_dsr": existing_dsr is None,
        }

        if agent_number in existing_agents:
            duplicate_rows.append(
                {**cleaned, "reason": "Agent Number already exists in database."}
            )
            continue
        if agent_number in seen_agents:
            duplicate_rows.append(
                {**cleaned, "reason": "Repeated Agent Number in this CSV file."}
            )
            continue

        seen_agents.add(agent_number)
        valid_rows.append(cleaned)
        if dsr_key not in dsr_summary:
            dsr_summary[dsr_key] = {
                "dsr_code": dsr_code,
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
    """Insert new DSRs and associated shops in a single atomic transaction."""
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
                    f"Agent Number '{agent_number}' already exists; import aborted."
                )
            existing_agents.add(agent_number)

            dsr_code = row["dsr_code"]
            dsr_email = row["dsr_email"]
            dsr_key = dsr_code.lower()

            emp = dsr_cache.get(dsr_key)
            if emp is None:
                emp = Employee.query.filter(
                    or_(Employee.phone == dsr_code, Employee.email == dsr_email)
                ).first()
                if emp is None:
                    pw = row["dsr_password"]
                    if len(pw) < 8:
                        raise ImportErrorDetail(
                            f"DSR '{dsr_code}' requires a password of at least 8 characters."
                        )
                    emp = Employee(
                        name=f"DSR {dsr_code}",
                        email=dsr_email,
                        phone=dsr_code,
                        password_hash=generate_password_hash(pw),
                        extra_info="Imported via CSV",
                        is_active=1,
                        token_version=0,
                        created_at=now_iso,
                    )
                    db.session.add(emp)
                    db.session.flush()
                    dsrs_created += 1
                dsr_cache[dsr_key] = emp

            sl_part = f"SL: {row['sl']} | " if row.get("sl") is not None else ""
            details = (
                f"{sl_part}Balance: {row['agent_balance']:.2f} | "
                f"CI: {row['last_day_ci_amt']:.2f} | CO: {row['last_day_co_amt']:.2f}"
            )
            shop = Shop(
                dsr_id=emp.id,
                sl=row.get("sl"),
                agent_number=agent_number,
                agent_balance=row.get("agent_balance"),
                last_day_ci_amt=row.get("last_day_ci_amt"),
                last_day_co_amt=row.get("last_day_co_amt"),
                shop_name=row["shop_name"],
                location=f"Agent #{agent_number}",
                manager_phone=agent_number,
                manager_details=details,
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
