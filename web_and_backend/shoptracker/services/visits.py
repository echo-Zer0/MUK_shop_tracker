"""Visit submission validation, flag evaluation, and persistence pipeline."""

from __future__ import annotations

import os
import secrets
from datetime import timedelta
from pathlib import Path

from flask import current_app
from sqlalchemy.exc import IntegrityError
from werkzeug.datastructures import FileStorage

from shoptracker.extensions import db
from shoptracker.models import Employee, Shop, Visit
from shoptracker.services.geo import haversine_distance_m, is_valid_lat_lng
from shoptracker.services.timeutil import (
    local_date_str,
    local_day_of_week,
    local_time_str,
    parse_utc_iso,
    to_utc_iso,
    utc_now,
)

ALLOWED_AUDIO_EXTENSIONS = {".m4a"}
ALLOWED_AUDIO_MIMETYPES = {"audio/mp4", "audio/m4a", "audio/x-m4a"}


class VisitValidationError(Exception):
    """Structured domain validation error mapped to API error responses."""

    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def serialize_visit(visit: Visit, tz_name: str) -> dict:
    """Serialize a Visit row into the mobile API summary dictionary."""
    return {
        "id": visit.id,
        "client_visit_id": visit.client_visit_id,
        "shop_id": visit.shop_id,
        "shop_name": visit.shop.shop_name if visit.shop else "",
        "location": visit.shop.location if visit.shop else "",
        "duration_seconds": visit.duration_seconds,
        "gps_lat": visit.gps_lat,
        "gps_lng": visit.gps_lng,
        "gps_distance_m": visit.gps_distance_m,
        "flags": visit.flag_list,
        "recorded_at_client": visit.recorded_at_client,
        "received_at": visit.received_at,
        "visit_time": visit.visit_time,
        "day_of_week": visit.day_of_week,
        "local_date": local_date_str(visit.visit_time, tz_name),
        "local_time": local_time_str(visit.visit_time, tz_name),
    }


def _parse_optional_gps(
    raw_lat: str | None, raw_lng: str | None
) -> tuple[float | None, float | None]:
    has_lat = raw_lat is not None and raw_lat.strip() != ""
    has_lng = raw_lng is not None and raw_lng.strip() != ""
    if not has_lat and not has_lng:
        return None, None
    if has_lat != has_lng:
        raise VisitValidationError("invalid_gps", "Both gps_lat and gps_lng are required together.", 400)
    try:
        lat = float(raw_lat)
        lng = float(raw_lng)
    except ValueError as exc:
        raise VisitValidationError("invalid_gps", "GPS coordinates must be numeric.", 400) from exc
    if not is_valid_lat_lng(lat, lng):
        raise VisitValidationError("invalid_gps", "GPS coordinates are out of bounds.", 400)
    return lat, lng


def _validate_audio(audio: FileStorage | None, max_audio_mb: float) -> int:
    if audio is None or not audio.filename:
        raise VisitValidationError("missing_audio", "Audio recording file is required.", 400)

    ext = Path(audio.filename).suffix.lower()
    if ext not in ALLOWED_AUDIO_EXTENSIONS:
        raise VisitValidationError(
            "invalid_audio_type", "Audio file must be an .m4a (audio/mp4) recording.", 400
        )

    mimetype = (audio.mimetype or "").split(";")[0].strip().lower()
    if mimetype and mimetype not in ALLOWED_AUDIO_MIMETYPES:
        raise VisitValidationError(
            "invalid_audio_type", "Unsupported audio MIME type; expected audio/mp4.", 400
        )

    audio.stream.seek(0, os.SEEK_END)
    size_bytes = audio.stream.tell()
    audio.stream.seek(0)

    if size_bytes <= 0:
        raise VisitValidationError("empty_audio", "Audio recording file is empty.", 400)
    max_bytes = int(max_audio_mb * 1024 * 1024)
    if size_bytes > max_bytes:
        raise VisitValidationError(
            "audio_too_large",
            f"Audio file exceeds the {max_audio_mb:g} MB limit.",
            400,
        )
    return size_bytes


def process_visit_submission(
    *,
    employee: Employee,
    form_data,
    query_args,
    audio_file: FileStorage | None,
) -> tuple[Visit, int]:
    """Validate and persist a visit submission, returning (Visit, HTTP status)."""
    if "shop_id" in form_data or "shop_id" in query_args:
        raise VisitValidationError(
            "shop_id_not_allowed",
            "shop_id is not accepted; submit qr_token instead.",
            400,
        )

    client_visit_id = (form_data.get("client_visit_id") or "").strip()
    if not client_visit_id or len(client_visit_id) > 64:
        raise VisitValidationError(
            "invalid_client_visit_id", "A valid client_visit_id is required.", 400
        )

    # Step 2: Idempotency check before any heavy validation or file write
    existing = Visit.query.filter_by(client_visit_id=client_visit_id).first()
    if existing is not None:
        if existing.employee_id != employee.id:
            raise VisitValidationError(
                "client_visit_id_conflict",
                "client_visit_id belongs to another submission.",
                409,
            )
        return existing, 200

    # Step 3: Resolve active shop by qr_token only
    qr_token = (form_data.get("qr_token") or "").strip()
    if not qr_token:
        raise VisitValidationError("missing_qr_token", "qr_token is required.", 400)

    shop = Shop.query.filter_by(qr_token=qr_token).first()
    if shop is None:
        raise VisitValidationError("shop_not_found", "Unknown shop QR code.", 404)
    if not shop.is_active:
        raise VisitValidationError("shop_inactive", "This shop is currently inactive.", 400)

    # Step 4: Validate duration and audio
    raw_duration = (form_data.get("duration_seconds") or "").strip()
    try:
        duration_seconds = int(raw_duration)
    except ValueError as exc:
        raise VisitValidationError(
            "invalid_duration", "duration_seconds must be an integer.", 400
        ) from exc

    if duration_seconds < 3 or duration_seconds > 31:
        raise VisitValidationError(
            "invalid_duration", "Recording duration must be between 3 and 31 seconds.", 400
        )

    _validate_audio(audio_file, float(current_app.config["MAX_AUDIO_MB"]))

    # Step 5: Compute visit_time, day_of_week, and clock_skew flag
    tz_name = current_app.config["TIMEZONE"]
    received_dt = utc_now()
    received_at = to_utc_iso(received_dt)
    flags: list[str] = []

    raw_recorded_at = (form_data.get("recorded_at_client") or "").strip()
    recorded_at_client_val: str | None = None
    if raw_recorded_at:
        try:
            client_dt = parse_utc_iso(raw_recorded_at)
            recorded_at_client_val = to_utc_iso(client_dt)
            too_future = client_dt > received_dt + timedelta(minutes=5)
            too_old = client_dt < received_dt - timedelta(days=7)
            if too_future or too_old:
                flags.append("clock_skew")
                visit_dt = received_dt
            else:
                visit_dt = client_dt
        except ValueError:
            flags.append("clock_skew")
            recorded_at_client_val = raw_recorded_at[:40]
            visit_dt = received_dt
    else:
        visit_dt = received_dt

    visit_time = to_utc_iso(visit_dt)
    day_of_week = local_day_of_week(visit_time, tz_name)

    # Step 6: GPS distance and flags
    gps_lat, gps_lng = _parse_optional_gps(
        form_data.get("gps_lat"), form_data.get("gps_lng")
    )
    gps_distance_m: float | None = None
    if shop.lat is not None and shop.lng is not None:
        if gps_lat is None or gps_lng is None:
            flags.append("no_gps")
        else:
            gps_distance_m = round(
                haversine_distance_m(gps_lat, gps_lng, shop.lat, shop.lng), 2
            )
            radius_m = (
                shop.radius_m
                if shop.radius_m is not None
                else int(current_app.config["GPS_RADIUS_DEFAULT_M"])
            )
            if gps_distance_m > radius_m:
                flags.append("outside_radius")

    # Step 7: Duplicate window check (same employee + shop within N minutes)
    dup_minutes = int(current_app.config["DUPLICATE_WINDOW_MINUTES"])
    win_start = to_utc_iso(visit_dt - timedelta(minutes=dup_minutes))
    win_end = to_utc_iso(visit_dt + timedelta(minutes=dup_minutes))
    recent_same = (
        db.session.query(Visit.id)
        .filter(
            Visit.employee_id == employee.id,
            Visit.shop_id == shop.id,
            Visit.visit_time >= win_start,
            Visit.visit_time <= win_end,
        )
        .first()
    )
    if recent_same is not None:
        flags.append("duplicate_window")

    # Step 8: Save file with server-generated random name, insert row, commit atomically
    recordings_dir = Path(current_app.config["RECORDINGS_DIR"])
    recordings_dir.mkdir(parents=True, exist_ok=True)
    saved_path: Path | None = None

    visit = Visit(
        client_visit_id=client_visit_id,
        shop_id=shop.id,
        employee_id=employee.id,
        audio_filename=None,
        audio_deleted_at=None,
        duration_seconds=duration_seconds,
        gps_lat=gps_lat,
        gps_lng=gps_lng,
        gps_distance_m=gps_distance_m,
        flags=",".join(flags),
        recorded_at_client=recorded_at_client_val,
        received_at=received_at,
        visit_time=visit_time,
        day_of_week=day_of_week,
    )

    try:
        db.session.add(visit)
        db.session.flush()

        filename = f"{visit.id}_{secrets.token_hex(12)}.m4a"
        saved_path = recordings_dir / filename
        audio_file.stream.seek(0)
        audio_file.save(saved_path)

        visit.audio_filename = filename
        db.session.commit()
        return visit, 201
    except IntegrityError:
        db.session.rollback()
        if saved_path is not None and saved_path.exists():
            saved_path.unlink(missing_ok=True)
        race_existing = Visit.query.filter_by(client_visit_id=client_visit_id).first()
        if race_existing is not None and race_existing.employee_id == employee.id:
            return race_existing, 200
        raise
    except Exception:
        db.session.rollback()
        if saved_path is not None and saved_path.exists():
            saved_path.unlink(missing_ok=True)
        raise
