"""Two-step server-side validated atomic JSON shop import service."""

from __future__ import annotations

import json
import math
import secrets
from datetime import timedelta

from shoptracker.extensions import db
from shoptracker.models import PendingImport, Shop
from shoptracker.services.geo import is_valid_lat_lng
from shoptracker.services.timeutil import parse_utc_iso, to_utc_iso, utc_now, utc_now_iso

MAX_IMPORT_ROWS = 500
PENDING_IMPORT_TTL_HOURS = 1


class ImportErrorDetail(Exception):
    """Raised when bulk JSON import parsing or confirmation fails."""


def purge_expired_pending_imports() -> None:
    """Remove pending import previews older than 1 hour."""
    cutoff_iso = to_utc_iso(utc_now() - timedelta(hours=PENDING_IMPORT_TTL_HOURS))
    PendingImport.query.filter(PendingImport.created_at < cutoff_iso).delete()
    db.session.commit()


def _shop_key(shop_name: str, location: str) -> tuple[str, str]:
    return shop_name.strip().lower(), location.strip().lower()


def _validate_row(idx: int, row: object) -> tuple[dict | None, str | None]:
    if not isinstance(row, dict):
        return None, f"Row {idx}: expected a JSON object."

    shop_name = str(row.get("shop_name") or "").strip()
    location = str(row.get("location") or "").strip()
    if not shop_name:
        return None, f"Row {idx}: missing required 'shop_name'."
    if not location:
        return None, f"Row {idx}: missing required 'location'."
    if len(shop_name) > 255 or len(location) > 255:
        return None, f"Row {idx}: 'shop_name' or 'location' exceeds 255 characters."

    raw_lat = row.get("lat")
    raw_lng = row.get("lng")
    lat: float | None = None
    lng: float | None = None
    if (raw_lat is not None and raw_lat != "") or (raw_lng is not None and raw_lng != ""):
        if raw_lat is None or raw_lat == "" or raw_lng is None or raw_lng == "":
            return None, f"Row {idx}: 'lat' and 'lng' must both be provided together."
        try:
            lat = float(raw_lat)
            lng = float(raw_lng)
        except (TypeError, ValueError):
            return None, f"Row {idx}: 'lat' and 'lng' must be numeric."
        if not is_valid_lat_lng(lat, lng):
            return None, f"Row {idx}: 'lat'/'lng' out of valid WGS84 bounds."

    raw_radius = row.get("radius_m")
    radius_m: int | None = None
    if raw_radius is not None and raw_radius != "":
        try:
            radius_m = int(raw_radius)
        except (TypeError, ValueError):
            return None, f"Row {idx}: 'radius_m' must be an integer."
        if radius_m <= 0 or radius_m > 50000 or not math.isfinite(float(radius_m)):
            return None, f"Row {idx}: 'radius_m' must be between 1 and 50000."

    clean = {
        "row_num": idx,
        "shop_name": shop_name,
        "location": location,
        "manager_name": str(row.get("manager_name") or "").strip()[:255] or None,
        "manager_phone": str(row.get("manager_phone") or "").strip()[:64] or None,
        "manager_details": str(row.get("manager_details") or "").strip() or None,
        "lat": lat,
        "lng": lng,
        "radius_m": radius_m,
    }
    return clean, None


def preview_shop_import(raw_json_text: str, admin_id: int) -> dict:
    """Validate JSON shop payload and persist valid rows server-side for confirmation."""
    purge_expired_pending_imports()

    try:
        parsed = json.loads(raw_json_text)
    except json.JSONDecodeError as exc:
        raise ImportErrorDetail(f"Invalid JSON: {exc.msg}") from exc

    if not isinstance(parsed, list):
        raise ImportErrorDetail("JSON root must be an array of shop objects.")
    if len(parsed) == 0:
        raise ImportErrorDetail("JSON array is empty.")
    if len(parsed) > MAX_IMPORT_ROWS:
        raise ImportErrorDetail(f"Import exceeds maximum of {MAX_IMPORT_ROWS} rows.")

    existing_keys = {
        _shop_key(s.shop_name, s.location) for s in Shop.query.with_entities(Shop.shop_name, Shop.location).all()
    }
    seen_in_payload: set[tuple[str, str]] = set()

    valid_rows: list[dict] = []
    duplicate_rows: list[dict] = []
    invalid_rows: list[dict] = []

    for idx, raw_row in enumerate(parsed, start=1):
        cleaned, err = _validate_row(idx, raw_row)
        if err is not None:
            invalid_rows.append({"row_num": idx, "raw": raw_row, "reason": err})
            continue

        key = _shop_key(cleaned["shop_name"], cleaned["location"])
        if key in existing_keys:
            duplicate_rows.append(
                {**cleaned, "reason": "Already exists in database (same shop_name + location)."}
            )
            continue
        if key in seen_in_payload:
            duplicate_rows.append(
                {**cleaned, "reason": "Repeated earlier in this JSON payload."}
            )
            continue

        seen_in_payload.add(key)
        valid_rows.append(cleaned)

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
    }


def confirm_shop_import(import_id: str, admin_id: int) -> int:
    """Insert all validated rows from a pending import in a single atomic transaction."""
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
        return 0

    try:
        existing_keys = {
            _shop_key(s.shop_name, s.location)
            for s in Shop.query.with_entities(Shop.shop_name, Shop.location).all()
        }
        now_iso = utc_now_iso()
        inserted = 0
        for row in rows:
            key = _shop_key(row["shop_name"], row["location"])
            if key in existing_keys:
                raise ImportErrorDetail(
                    f"Shop '{row['shop_name']}' at '{row['location']}' already exists; import aborted."
                )
            existing_keys.add(key)
            shop = Shop(
                shop_name=row["shop_name"],
                location=row["location"],
                manager_name=row.get("manager_name"),
                manager_phone=row.get("manager_phone"),
                manager_details=row.get("manager_details"),
                lat=row.get("lat"),
                lng=row.get("lng"),
                radius_m=row.get("radius_m"),
                qr_token=secrets.token_urlsafe(16),
                is_active=1,
                created_at=now_iso,
            )
            db.session.add(shop)
            inserted += 1

        db.session.delete(pending)
        db.session.flush()
        db.session.commit()
        return inserted
    except Exception:
        db.session.rollback()
        raise
