"""Daily finance sheet calculations, carry-forward, and persistence."""

from __future__ import annotations

import math
from datetime import date

from shoptracker.extensions import db
from shoptracker.models import Employee, FinanceSheet, FinanceSheetEntry
from shoptracker.services.timeutil import format_date_ddmmyyyy, utc_now_iso

ENTRY_VALUE_FIELDS = (
    "previous",
    "given_1_bl",
    "receive_2_cash",
    "receive_3_bl",
    "receive_4_bl",
    "receive_5_bl",
    "given_by_bank",
    "given_by_crm",
    "given_by_cash",
)

BL_FIELDS = ("given_1_bl", "receive_3_bl", "receive_4_bl", "receive_5_bl")
RECEIVE_FIELDS = ("previous", "given_1_bl", "receive_2_cash", "receive_3_bl", "receive_4_bl", "receive_5_bl")
GIVEN_FIELDS = ("given_by_bank", "given_by_crm", "given_by_cash")

_FIELD_LABELS = {
    "previous": "Previous",
    "given_1_bl": "Given 1 (BL)",
    "receive_2_cash": "Receive 2 (Cash)",
    "receive_3_bl": "Receive 3 (BL)",
    "receive_4_bl": "Receive 4 (BL)",
    "receive_5_bl": "Receive 5 (BL)",
    "given_by_bank": "Given by Bank",
    "given_by_crm": "Given by CRM",
    "given_by_cash": "Given by Cash",
}


class FinanceValidationError(ValueError):
    """Validation error raised while parsing or saving a finance sheet payload."""


def _clean_number(value: object) -> float:
    """Normalize a numeric value to a finite float rounded to 2 decimals."""
    num = round(float(value or 0), 2)
    return 0.0 if num == 0 else num


def _parse_number(raw: object, label: str) -> float:
    """Parse a JSON/form numeric value; blanks are treated as zero."""
    if raw is None:
        return 0.0
    if isinstance(raw, bool):
        raise FinanceValidationError(f"{label} must be a valid number.")
    if isinstance(raw, (int, float)):
        num = float(raw)
    elif isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return 0.0
        try:
            num = float(stripped)
        except ValueError as exc:
            raise FinanceValidationError(f"{label} must be a valid number.") from exc
    else:
        raise FinanceValidationError(f"{label} must be a valid number.")
    if not math.isfinite(num):
        raise FinanceValidationError(f"{label} must be a finite number.")
    return _clean_number(num)


def _entry_values(entry: FinanceSheetEntry | dict) -> dict[str, float]:
    if isinstance(entry, dict):
        return {
            field: _clean_number(entry.get(field, 0)) for field in ENTRY_VALUE_FIELDS
        }
    return {
        field: _clean_number(getattr(entry, field, 0) or 0)
        for field in ENTRY_VALUE_FIELDS
    }


def compute_entry_totals(values: dict[str, float]) -> dict[str, float]:
    """Compute Total Receive, Total Given, Difference, and BL total for one DSR."""
    total_receive = _clean_number(sum(values.get(f, 0) for f in RECEIVE_FIELDS))
    total_given = _clean_number(sum(values.get(f, 0) for f in GIVEN_FIELDS))
    difference = _clean_number(total_receive - total_given)
    bl_total = _clean_number(sum(values.get(f, 0) for f in BL_FIELDS))
    return {
        **{field: _clean_number(values.get(field, 0)) for field in ENTRY_VALUE_FIELDS},
        "total_receive": total_receive,
        "total_given": total_given,
        "difference": difference,
        "bl_total": bl_total,
    }


def compute_sheet_totals(
    entries: list[dict],
    previous_mother_balance: float,
    previous_cash: float,
) -> dict[str, float]:
    """Compute bottom summary values from per-DSR calculated entries."""
    prev_mother = _clean_number(previous_mother_balance)
    prev_cash = _clean_number(previous_cash)
    total_bl = _clean_number(sum(e.get("bl_total", 0) for e in entries))
    return {
        "total_receive": _clean_number(sum(e.get("total_receive", 0) for e in entries)),
        "total_given": _clean_number(sum(e.get("total_given", 0) for e in entries)),
        "dsr_due": _clean_number(sum(e.get("difference", 0) for e in entries)),
        "total_mother": _clean_number(
            sum(e.get("given_by_bank", 0) for e in entries) + prev_mother
        ),
        "total_crm": _clean_number(sum(e.get("given_by_crm", 0) for e in entries)),
        "total_cash": _clean_number(
            sum(e.get("given_by_cash", 0) for e in entries) + prev_cash
        ),
        "remaining_mother_balance": _clean_number(prev_mother - total_bl),
    }


def active_employees() -> list[Employee]:
    """Return active DSRs in stable display order."""
    return (
        Employee.query.filter_by(is_active=1)
        .order_by(Employee.name.asc(), Employee.id.asc())
        .all()
    )


def _display_employees(sheet: FinanceSheet) -> list[Employee]:
    """Return active DSRs plus any employees already recorded on this sheet."""
    by_id = {emp.id: emp for emp in active_employees()}
    for entry in sheet.entries:
        if entry.employee_id not in by_id and entry.employee is not None:
            by_id[entry.employee_id] = entry.employee
    return sorted(by_id.values(), key=lambda emp: (emp.name.lower(), emp.id))


def serialize_sheet_payload(
    sheet: FinanceSheet,
    *,
    saved: bool = True,
    carried_from: str | None = None,
) -> dict:
    """Serialize a persisted FinanceSheet into DD-MM-YYYY API/template data."""
    existing = {entry.employee_id: entry for entry in sheet.entries}
    entries = []
    for emp in _display_employees(sheet):
        entry = existing.get(emp.id)
        values = _entry_values(entry) if entry is not None else {
            field: 0.0 for field in ENTRY_VALUE_FIELDS
        }
        totals = compute_entry_totals(values)
        entries.append(
            {
                "employee_id": emp.id,
                "dsr_name": emp.name,
                **totals,
            }
        )
    previous_mother = _clean_number(sheet.previous_mother_balance)
    previous_cash = _clean_number(sheet.previous_cash)
    return {
        "date": format_date_ddmmyyyy(sheet.sheet_date),
        "iso_date": sheet.sheet_date.isoformat(),
        "saved": saved,
        "carried_from": carried_from,
        "previous_mother_balance": previous_mother,
        "previous_cash": previous_cash,
        "entries": entries,
        "totals": compute_sheet_totals(entries, previous_mother, previous_cash),
        "created_at": sheet.created_at if saved else None,
        "updated_at": sheet.updated_at if saved else None,
    }


def _latest_prior_sheet(target_date: date) -> FinanceSheet | None:
    return (
        FinanceSheet.query.filter(FinanceSheet.sheet_date < target_date)
        .order_by(FinanceSheet.sheet_date.desc())
        .first()
    )


def build_carried_forward_payload(target_date: date) -> dict:
    """Build an unsaved sheet for target_date, carrying forward the last saved day."""
    prior = _latest_prior_sheet(target_date)
    prev_mother = 0.0
    prev_cash = 0.0
    carried_from: str | None = None
    prior_entries: dict[int, dict] = {}
    if prior is not None:
        prior_payload = serialize_sheet_payload(prior, saved=True)
        prev_mother = prior_payload["totals"]["total_mother"]
        prev_cash = prior_payload["totals"]["total_cash"]
        carried_from = prior_payload["date"]
        prior_entries = {e["employee_id"]: e for e in prior_payload["entries"]}

    entries = []
    for emp in active_employees():
        values = {field: 0.0 for field in ENTRY_VALUE_FIELDS}
        prior_entry = prior_entries.get(emp.id)
        if prior_entry is not None:
            values["previous"] = _clean_number(prior_entry.get("difference", 0))
        entries.append(
            {
                "employee_id": emp.id,
                "dsr_name": emp.name,
                **compute_entry_totals(values),
            }
        )

    prev_mother = _clean_number(prev_mother)
    prev_cash = _clean_number(prev_cash)
    return {
        "date": format_date_ddmmyyyy(target_date),
        "iso_date": target_date.isoformat(),
        "saved": False,
        "carried_from": carried_from,
        "previous_mother_balance": prev_mother,
        "previous_cash": prev_cash,
        "entries": entries,
        "totals": compute_sheet_totals(entries, prev_mother, prev_cash),
        "created_at": None,
        "updated_at": None,
    }


def get_sheet_payload(target_date: date) -> dict:
    """Return the saved sheet for target_date, or a carried-forward fresh sheet."""
    sheet = FinanceSheet.query.filter_by(sheet_date=target_date).first()
    if sheet is not None:
        return serialize_sheet_payload(sheet, saved=True)
    return build_carried_forward_payload(target_date)


def serialize_finance_history() -> list[dict]:
    """Return saved sheets newest-first with DD-MM-YYYY date labels."""
    sheets = FinanceSheet.query.order_by(FinanceSheet.sheet_date.desc()).all()
    rows = []
    for sheet in sheets:
        payload = serialize_sheet_payload(sheet, saved=True)
        rows.append(
            {
                "date": payload["date"],
                "iso_date": payload["iso_date"],
                "total_mother": payload["totals"]["total_mother"],
                "total_cash": payload["totals"]["total_cash"],
                "dsr_due": payload["totals"]["dsr_due"],
                "updated_at": payload["updated_at"],
            }
        )
    return rows


def upsert_finance_sheet(target_date: date, payload: dict) -> FinanceSheet:
    """Create or replace a date's sheet, recomputing all totals server-side."""
    if not isinstance(payload, dict):
        raise FinanceValidationError("Invalid finance sheet payload.")

    prev_mother = _parse_number(
        payload.get("previous_mother_balance"), "Previous Mother Balance"
    )
    prev_cash = _parse_number(payload.get("previous_cash"), "Previous Cash")

    raw_entries = payload.get("entries") or []
    if isinstance(raw_entries, dict):
        raw_entries = [
            {**value, "employee_id": emp_id}
            for emp_id, value in raw_entries.items()
            if isinstance(value, dict)
        ]
    if not isinstance(raw_entries, list):
        raise FinanceValidationError("Entries must be a list.")

    normalized: list[tuple[Employee, dict[str, float]]] = []
    seen_ids: set[int] = set()
    for raw in raw_entries:
        if not isinstance(raw, dict):
            raise FinanceValidationError("Each entry must be an object.")
        try:
            employee_id = int(raw.get("employee_id"))
        except (TypeError, ValueError) as exc:
            raise FinanceValidationError("Each entry requires a valid employee_id.") from exc
        if employee_id in seen_ids:
            raise FinanceValidationError("Duplicate employee entry in sheet.")
        seen_ids.add(employee_id)
        employee = db.session.get(Employee, employee_id)
        if employee is None:
            raise FinanceValidationError(f"DSR {employee_id} was not found.")
        values = {
            field: _parse_number(raw.get(field), _FIELD_LABELS[field])
            for field in ENTRY_VALUE_FIELDS
        }
        normalized.append((employee, values))

    now = utc_now_iso()
    sheet = FinanceSheet.query.filter_by(sheet_date=target_date).first()
    if sheet is None:
        sheet = FinanceSheet(
            sheet_date=target_date,
            created_at=now,
            updated_at=now,
        )
        db.session.add(sheet)
        existing_entries: dict[int, FinanceSheetEntry] = {}
    else:
        existing_entries = {entry.employee_id: entry for entry in sheet.entries}

    sheet.previous_mother_balance = prev_mother
    sheet.previous_cash = prev_cash
    sheet.updated_at = now

    for employee, values in normalized:
        entry = existing_entries.pop(employee.id, None)
        if entry is None:
            entry = FinanceSheetEntry(employee_id=employee.id)
            sheet.entries.append(entry)
        entry.dsr_name = employee.name
        for field, value in values.items():
            setattr(entry, field, value)

    for stale in existing_entries.values():
        sheet.entries.remove(stale)

    db.session.commit()
    return sheet
