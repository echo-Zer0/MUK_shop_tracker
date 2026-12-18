"""Tests for Finance Records sheets and DD-MM-YYYY date handling."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from shoptracker.extensions import db
from shoptracker.models import DsrReport, Employee, FinanceSheet
from shoptracker.services.admins import create_admin_account
from shoptracker.services.timeutil import (
    format_date_ddmmyyyy,
    format_local,
    local_date_range_to_utc,
    local_today,
    parse_date_input,
    parse_utc_iso,
    utc_now,
    utc_now_iso,
)
from tests.conftest import extract_csrf_token


def _login_admin(client, email: str = "primary@example.com", password: str = "Password123!"):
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


def test_date_helpers_accept_ddmmyyyy_and_iso_fallback():
    assert parse_date_input("18-12-2026") == date(2026, 12, 18)
    assert parse_date_input("2026-12-18") == date(2026, 12, 18)
    assert parse_date_input("") is None
    assert format_date_ddmmyyyy(date(2026, 12, 18)) == "18-12-2026"
    assert format_date_ddmmyyyy("2026-12-18") == "18-12-2026"

    for bad in ("18/12/2026", "12-18-2026", "31-02-2026", "2026/12/18"):
        with pytest.raises(ValueError):
            parse_date_input(bad)

    start, end = local_date_range_to_utc("18-12-2026", "18-12-2026", "Asia/Dhaka")
    assert parse_utc_iso(start) == parse_utc_iso("2026-12-17T18:00:00Z")
    assert parse_utc_iso(end) == parse_utc_iso("2026-12-18T18:00:00Z")


def test_finance_page_requires_admin_and_defaults_to_today(client, app):
    assert client.get("/finance-records").status_code == 302

    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
        db.session.add_all(
            [
                Employee(name="DSR Alpha", phone="01711000101", password_hash="x"),
                Employee(name="DSR Beta", phone="01711000102", password_hash="x"),
            ]
        )
        db.session.commit()
        today_display = format_date_ddmmyyyy(local_today("Asia/Dhaka"))

    assert _login_admin(client).status_code == 302
    resp = client.get("/finance-records")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)

    assert "Finance Records" in html
    assert 'href="/finance-records"' in html
    assert "Sheet Date (DD-MM-YYYY)" in html
    assert f'value="{today_display}"' in html
    assert 'type="date"' not in html
    assert "Previous Mother Balance" in html
    assert "Previous Cash" in html
    assert "Remaining Mother Balance" in html
    assert "DSR Alpha" in html and "DSR Beta" in html
    assert "date-format.js" in html


def test_finance_save_recomputes_totals_history_and_carry_forward(client, app):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
        dsr1 = Employee(name="DSR One", phone="01711000101", password_hash="x")
        dsr2 = Employee(name="DSR Two", phone="01711000102", password_hash="x")
        dsr3 = Employee(name="DSR Three", phone="01711000103", password_hash="x")
        db.session.add_all([dsr1, dsr2, dsr3])
        db.session.commit()
        dsr1_id, dsr2_id, dsr3_id = dsr1.id, dsr2.id, dsr3.id

    assert _login_admin(client).status_code == 302
    csrf = _get_csrf(client, "/finance-records")

    payload = {
        "date": "17-12-2026",
        "previous_mother_balance": 0,
        "previous_cash": 0,
        "totals": {"total_mother": 999999, "dsr_due": 123456},
        "entries": [
            {
                "employee_id": dsr1_id,
                "previous": 808,
                "given_1_bl": "",
                "receive_2_cash": 80000,
                "receive_3_bl": 56218,
                "receive_4_bl": 50000,
                "receive_5_bl": 0,
                "given_by_bank": 118310,
                "given_by_crm": 0,
                "given_by_cash": 100000,
                "total_receive": 1,
            },
            {
                "employee_id": dsr2_id,
                "previous": 0,
                "receive_2_cash": 100000,
                "receive_3_bl": 80000,
                "given_by_bank": 76500,
                "given_by_crm": 105000,
                "given_by_cash": 0,
            },
            {
                "employee_id": dsr3_id,
                "previous": 4509,
                "receive_2_cash": 20000,
                "receive_3_bl": 11207,
                "receive_4_bl": 200000,
                "given_by_bank": 0,
                "given_by_crm": 161000,
                "given_by_cash": 0,
            },
        ],
    }
    save_resp = client.post(
        "/finance-records/api/save",
        json=payload,
        headers={"X-CSRFToken": csrf},
    )
    assert save_resp.status_code == 200
    body = save_resp.get_json()
    sheet = body["sheet"]
    assert sheet["date"] == "17-12-2026"
    assert sheet["iso_date"] == "2026-12-17"
    assert sheet["saved"] is True

    entries = {entry["employee_id"]: entry for entry in sheet["entries"]}
    assert entries[dsr1_id]["total_receive"] == 187026
    assert entries[dsr1_id]["total_given"] == 218310
    assert entries[dsr1_id]["difference"] == -31284
    assert entries[dsr2_id]["total_receive"] == 180000
    assert entries[dsr2_id]["total_given"] == 181500
    assert entries[dsr2_id]["difference"] == -1500
    assert entries[dsr3_id]["total_receive"] == 235716
    assert entries[dsr3_id]["total_given"] == 161000
    assert entries[dsr3_id]["difference"] == 74716

    assert sheet["totals"] == {
        "total_receive": 602742,
        "total_given": 560810,
        "dsr_due": 41932,
        "total_mother": 194810,
        "total_crm": 266000,
        "total_cash": 100000,
        "remaining_mother_balance": -397425,
    }
    assert [row["date"] for row in body["history"]] == ["17-12-2026"]

    with app.app_context():
        saved = FinanceSheet.query.filter_by(sheet_date=date(2026, 12, 17)).one()
        assert len(saved.entries) == 3

    page_html = client.get("/finance-records?date=2026-12-17").get_data(as_text=True)
    assert 'value="17-12-2026"' in page_html
    assert "Saved record for 17-12-2026." in page_html
    assert "187026" in page_html
    assert "17-12-2026" in page_html

    # Fetch accepts DD-MM-YYYY and ISO fallback; response date stays DD-MM-YYYY.
    for query_date in ("17-12-2026", "2026-12-17"):
        fetched = client.get(f"/finance-records/api/sheet?date={query_date}")
        assert fetched.status_code == 200
        assert fetched.get_json()["sheet"]["date"] == "17-12-2026"

    history_resp = client.get("/finance-records/api/history")
    assert history_resp.status_code == 200
    assert history_resp.get_json()["history"][0]["date"] == "17-12-2026"

    # Unsaved next day carries forward closing balances and each DSR's difference.
    next_resp = client.get("/finance-records/api/sheet?date=18-12-2026")
    assert next_resp.status_code == 200
    next_sheet = next_resp.get_json()["sheet"]
    assert next_sheet["saved"] is False
    assert next_sheet["carried_from"] == "17-12-2026"
    assert next_sheet["previous_mother_balance"] == 194810
    assert next_sheet["previous_cash"] == 100000
    next_entries = {entry["employee_id"]: entry for entry in next_sheet["entries"]}
    assert next_entries[dsr1_id]["previous"] == -31284
    assert next_entries[dsr2_id]["previous"] == -1500
    assert next_entries[dsr3_id]["previous"] == 74716

    # Saving a later day with manual overrides upserts and history stays newest-first.
    next_payload = {
        "date": "18-12-2026",
        "previous_mother_balance": 500000,
        "previous_cash": 250000,
        "entries": [
            {
                "employee_id": dsr1_id,
                "previous": -31284,
                "given_by_bank": 1000,
            }
        ],
    }
    later_resp = client.post(
        "/finance-records/api/save",
        json=next_payload,
        headers={"X-CSRFToken": csrf},
    )
    assert later_resp.status_code == 200
    later_sheet = later_resp.get_json()["sheet"]
    assert later_sheet["date"] == "18-12-2026"
    assert later_sheet["totals"]["total_mother"] == 501000
    assert later_sheet["totals"]["total_cash"] == 250000
    later_entries = {entry["employee_id"]: entry for entry in later_sheet["entries"]}
    assert later_entries[dsr1_id]["given_by_bank"] == 1000
    assert later_entries[dsr2_id]["given_by_bank"] == 0
    with app.app_context():
        later_saved = FinanceSheet.query.filter_by(sheet_date=date(2026, 12, 18)).one()
        assert len(later_saved.entries) == 1
    assert [row["date"] for row in later_resp.get_json()["history"]] == [
        "18-12-2026",
        "17-12-2026",
    ]


def test_finance_api_validation_errors(client, app):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
        emp = Employee(name="DSR One", phone="01711000101", password_hash="x")
        db.session.add(emp)
        db.session.commit()
        emp_id = emp.id

    assert _login_admin(client).status_code == 302
    csrf = _get_csrf(client, "/finance-records")

    bad_date = client.get("/finance-records/api/sheet?date=31-02-2026")
    assert bad_date.status_code == 400
    assert bad_date.get_json()["error"]["code"] == "invalid_date"

    bad_payload = client.post(
        "/finance-records/api/save",
        json={
            "date": "18/12/2026",
            "entries": [{"employee_id": emp_id, "previous": 10}],
        },
        headers={"X-CSRFToken": csrf},
    )
    assert bad_payload.status_code == 400
    assert bad_payload.get_json()["error"]["code"] == "invalid_date"

    bad_number = client.post(
        "/finance-records/api/save",
        json={
            "date": "18-12-2026",
            "entries": [{"employee_id": emp_id, "given_by_bank": "not-a-number"}],
        },
        headers={"X-CSRFToken": csrf},
    )
    assert bad_number.status_code == 400
    assert bad_number.get_json()["error"]["code"] == "invalid_input"


def test_web_date_filters_accept_ddmmyyyy_and_csv_uses_ddmmyyyy(client, app):
    with app.app_context():
        create_admin_account("primary@example.com", "Password123!")
        emp = Employee(name="DSR Alpha", phone="01711000101", password_hash="x")
        db.session.add(emp)
        db.session.flush()
        submitted_at = utc_now_iso()
        db.session.add(
            DsrReport(
                employee_id=emp.id,
                route_name="Route A",
                cash_in=1000,
                cash_out=200,
                kyc_today=5,
                kyc_till_date=50,
                today_agent_hit=10,
                retail_merchant_till_date=20,
                today_txn_target=5000,
                today_txn_achieved=4000,
                submitted_at=submitted_at,
            )
        )
        db.session.commit()
        emp_id = emp.id
        today_display = format_date_ddmmyyyy(local_today("Asia/Dhaka"))
        expected_row_date = format_local(submitted_at, "Asia/Dhaka", "%d-%m-%Y")

    assert _login_admin(client).status_code == 302

    reports = client.get(f"/daily-reports?date_from={today_display}&date_to={today_display}")
    assert reports.status_code == 200
    reports_html = reports.get_data(as_text=True)
    assert "DSR Alpha" in reports_html
    assert f'value="{today_display}"' in reports_html
    assert 'type="date"' not in reports_html

    # ISO fallback query values are normalized back to DD-MM-YYYY for display.
    iso_today = local_today("Asia/Dhaka").isoformat()
    iso_reports = client.get(f"/daily-reports?date_from={iso_today}&date_to={iso_today}")
    assert f'value="{today_display}"' in iso_reports.get_data(as_text=True)

    csv_resp = client.get(
        f"/daily-reports/download?employee_id={emp_id}&date_from={today_display}&date_to={today_display}"
    )
    assert csv_resp.status_code == 200
    csv_text = csv_resp.get_data(as_text=True)
    assert expected_row_date in csv_text
    assert ",1000.0," in csv_text

    visits = client.get(f"/visits?date_from={today_display}&date_to={today_display}")
    assert visits.status_code == 200
    visits_html = visits.get_data(as_text=True)
    assert f'value="{today_display}"' in visits_html
    assert 'type="date"' not in visits_html

    bad_filter = client.get("/visits?date_from=12-18-2026")
    assert bad_filter.status_code == 200
    assert "expected DD-MM-YYYY" in bad_filter.get_data(as_text=True)
