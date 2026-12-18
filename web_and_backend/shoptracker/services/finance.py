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
    "given_2_cash",
    "given_3_bl",
    "given_4_bl",
    "given_5_bl",
    "given_6_bl",
    "receive_by_bank",
    "receive_by_crm",
    "receive_by_payment",
    "receive_by_balance",
    "receive_by_cash",
)

GIVEN_FIELDS = (
    "previous",
    "given_1_bl",
    "given_2_cash",
    "given_3_bl",
    "given_4_bl",
    "given_5_bl",
    "given_6_bl",
)
RECEIVE_FIELDS = (
    "receive_by_bank",
    "receive_by_crm",
    "receive_by_payment",
    "receive_by_balance",
    "receive_by_cash",
)

# Fixed non-DSR columns that are always present on every sheet.
DEFAULT_COLUMNS = {
    "sagor": "Sagor(Default)",
}

_FIELD_LABELS = {
    "previous": "Previous",
    "given_1_bl": "Given 1 (BL)",
    "given_2_cash": "Given 2 (Cash)",
    "given_3_bl": "Given 3 (BL)",
    "given_4_bl": "Given 4 (BL)",
    "given_5_bl": "Given 5 (BL)",
    "given_6_bl": "Given 6 (BL)",
    "receive_by_bank": "Receive by Bank",
    "receive_by_crm": "Receive by CRM",
    "receive_by_payment": "Receive by Payment",
    "receive_by_balance": "Receive by Balance",
    "receive_by_cash": "Receive by Cash",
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
    """Compute Total Given, Total Receive, and Difference for one sheet column."""
    total_given = _clean_number(sum(values.get(f, 0) for f in GIVEN_FIELDS))
    total_receive = _clean_number(sum(values.get(f, 0) for f in RECEIVE_FIELDS))
    difference = _clean_number(total_given - total_receive)
    return {
        **{field: _clean_number(values.get(field, 0)) for field in ENTRY_VALUE_FIELDS},
        "total_given": total_given,
        "total_receive": total_receive,
        "difference": difference,
    }


def compute_sheet_totals(
    entries: list[dict],
    previous_mother_balance: float,
    previous_cash: float,
) -> dict[str, float]:
    """Compute bottom summary values from per-DSR calculated entries."""
    prev_mother = _clean_number(previous_mother_balance)
    prev_cash = _clean_number(previous_cash)
    dsr_entries = [e for e in entries if not e.get("is_default")]
    return {
        "total_given": _clean_number(sum(e.get("total_given", 0) for e in dsr_entries)),
        "total_receive": _clean_number(
            sum(e.get("total_receive", 0) for e in dsr_entries)
        ),
        "dsr_due": _clean_number(sum(e.get("difference", 0) for e in dsr_entries)),
        "total_mother": _clean_number(
            sum(e.get("receive_by_bank", 0) for e in dsr_entries) + prev_mother
        ),
        "total_crm": _clean_number(
            sum(e.get("receive_by_crm", 0) for e in dsr_entries)
        ),
        "total_cash": _clean_number(
            sum(e.get("receive_by_cash", 0) for e in dsr_entries) + prev_cash
        ),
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
        if (
            entry.employee_id is not None
            and entry.employee_id not in by_id
            and entry.employee is not None
        ):
            by_id[entry.employee_id] = entry.employee
    return sorted(by_id.values(), key=lambda emp: (emp.name.lower(), emp.id))


def _empty_values() -> dict[str, float]:
    return {field: 0.0 for field in ENTRY_VALUE_FIELDS}


def serialize_sheet_payload(
    sheet: FinanceSheet,
    *,
    saved: bool = True,
    carried_from: str | None = None,
) -> dict:
    """Serialize a persisted FinanceSheet into DD-MM-YYYY API/template data."""
    existing_dsr = {
        entry.employee_id: entry for entry in sheet.entries if entry.column_key is None
    }
    existing_default = {
        entry.column_key: entry for entry in sheet.entries if entry.column_key
    }
    entries = []
    for emp in _display_employees(sheet):
        entry = existing_dsr.get(emp.id)
        values = _entry_values(entry) if entry is not None else _empty_values()
        entries.append(
            {
                "key": f"dsr_{emp.id}",
                "employee_id": emp.id,
                "column_key": None,
                "is_default": False,
                "dsr_name": emp.name,
                "column_label": emp.name,
                **compute_entry_totals(values),
            }
        )
    for column_key, label in DEFAULT_COLUMNS.items():
        entry = existing_default.get(column_key)
        values = _entry_values(entry) if entry is not None else _empty_values()
        entries.append(
            {
                "key": column_key,
                "employee_id": None,
                "column_key": column_key,
                "is_default": True,
                "dsr_name": label,
                "column_label": label,
                **compute_entry_totals(values),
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
    prior_entries: dict[str, dict] = {}
    if prior is not None:
        prior_payload = serialize_sheet_payload(prior, saved=True)
        prev_mother = prior_payload["totals"]["total_mother"]
        prev_cash = prior_payload["totals"]["total_cash"]
        carried_from = prior_payload["date"]
        prior_entries = {e["key"]: e for e in prior_payload["entries"]}

    entries = []
    for emp in active_employees():
        values = _empty_values()
        prior_entry = prior_entries.get(f"dsr_{emp.id}")
        if prior_entry is not None:
            values["previous"] = _clean_number(prior_entry.get("difference", 0))
        entries.append(
            {
                "key": f"dsr_{emp.id}",
                "employee_id": emp.id,
                "column_key": None,
                "is_default": False,
                "dsr_name": emp.name,
                "column_label": emp.name,
                **compute_entry_totals(values),
            }
        )
    for column_key, label in DEFAULT_COLUMNS.items():
        values = _empty_values()
        prior_entry = prior_entries.get(column_key)
        if prior_entry is not None:
            values["previous"] = _clean_number(prior_entry.get("difference", 0))
        entries.append(
            {
                "key": column_key,
                "employee_id": None,
                "column_key": column_key,
                "is_default": True,
                "dsr_name": label,
                "column_label": label,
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

    normalized: list[tuple[tuple[str, int | str], dict[str, float]]] = []
    seen_keys: set[tuple[str, int | str]] = set()
    for raw in raw_entries:
        if not isinstance(raw, dict):
            raise FinanceValidationError("Each entry must be an object.")
        column_key = raw.get("column_key")
        if column_key is None and raw.get("employee_id") in (None, ""):
            candidate = raw.get("key")
            if candidate in DEFAULT_COLUMNS:
                column_key = candidate
        if column_key is not None:
            if column_key not in DEFAULT_COLUMNS:
                raise FinanceValidationError(f"Unknown finance column {column_key}.")
            entry_key: tuple[str, int | str] = ("column", column_key)
        else:
            try:
                employee_id = int(raw.get("employee_id"))
            except (TypeError, ValueError) as exc:
                raise FinanceValidationError(
                    "Each entry requires a valid employee_id."
                ) from exc
            if db.session.get(Employee, employee_id) is None:
                raise FinanceValidationError(f"DSR {employee_id} was not found.")
            entry_key = ("dsr", employee_id)
        if entry_key in seen_keys:
            raise FinanceValidationError("Duplicate entry in sheet.")
        seen_keys.add(entry_key)
        values = {
            field: _parse_number(raw.get(field), _FIELD_LABELS[field])
            for field in ENTRY_VALUE_FIELDS
        }
        normalized.append((entry_key, values))

    now = utc_now_iso()
    sheet = FinanceSheet.query.filter_by(sheet_date=target_date).first()
    if sheet is None:
        sheet = FinanceSheet(
            sheet_date=target_date,
            created_at=now,
            updated_at=now,
        )
        db.session.add(sheet)
        existing_entries: dict[tuple[str, int | str], FinanceSheetEntry] = {}
    else:
        existing_entries = {}
        for entry in sheet.entries:
            if entry.column_key:
                existing_entries[("column", entry.column_key)] = entry
            elif entry.employee_id is not None:
                existing_entries[("dsr", entry.employee_id)] = entry

    sheet.previous_mother_balance = prev_mother
    sheet.previous_cash = prev_cash
    sheet.updated_at = now

    for entry_key, values in normalized:
        kind, target = entry_key
        entry = existing_entries.pop(entry_key, None)
        if entry is None:
            if kind == "column":
                entry = FinanceSheetEntry(column_key=str(target))
            else:
                entry = FinanceSheetEntry(employee_id=int(target))
            sheet.entries.append(entry)
        if kind == "column":
            entry.column_key = str(target)
            entry.employee_id = None
            entry.dsr_name = DEFAULT_COLUMNS[str(target)]
        else:
            employee = db.session.get(Employee, int(target))
            entry.employee_id = int(target)
            entry.column_key = None
            entry.dsr_name = employee.name if employee is not None else None
        for field, value in values.items():
            setattr(entry, field, value)

    for stale in existing_entries.values():
        sheet.entries.remove(stale)

    db.session.commit()
    return sheet
