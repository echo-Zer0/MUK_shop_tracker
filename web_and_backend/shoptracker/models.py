"""SQLAlchemy models for Shop Visit Tracker."""

from __future__ import annotations

from sqlalchemy import Index, text

from shoptracker.extensions import db
from shoptracker.services.timeutil import utc_now_iso


class Admin(db.Model):
    """Web portal administrator account."""

    __tablename__ = "admins"
    __table_args__ = (
        Index(
            "uq_admins_single_primary",
            "is_primary",
            unique=True,
            sqlite_where=text("is_primary = 1"),
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending")
    is_primary = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Integer, nullable=False, default=1)
    approved_at = db.Column(db.String(40), nullable=True)
    approved_by = db.Column(db.Integer, db.ForeignKey("admins.id"), nullable=True)
    created_at = db.Column(db.String(40), nullable=False, default=utc_now_iso)

    approver = db.relationship("Admin", remote_side=[id], uselist=False)

    @property
    def can_login(self) -> bool:
        """Return True only if the admin is approved and active."""
        return self.status == "approved" and bool(self.is_active)


class Employee(db.Model):
    """Field DSR account used on the mobile app."""

    __tablename__ = "employees"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(255), nullable=False)
    phone = db.Column(db.String(64), nullable=True)
    route_name = db.Column(db.String(255), nullable=True)
    password_hash = db.Column(db.String(255), nullable=False)
    extra_info = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Integer, nullable=False, default=1)
    token_version = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.String(40), nullable=False, default=utc_now_iso)


class PasswordResetRequest(db.Model):
    """DSR password reset request requiring admin approval."""

    __tablename__ = "password_reset_requests"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False, index=True
    )
    token_hash = db.Column(db.String(64), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="pending")
    requested_at = db.Column(db.String(40), nullable=False, default=utc_now_iso)
    reviewed_at = db.Column(db.String(40), nullable=True)
    expires_at = db.Column(db.String(40), nullable=False)

    employee = db.relationship("Employee", backref=db.backref("reset_requests", lazy=True))


class Shop(db.Model):
    """Tracked shop/agent location and QR token, optionally linked to a DSR."""

    __tablename__ = "shops"

    id = db.Column(db.Integer, primary_key=True)
    dsr_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=True, index=True
    )
    sl = db.Column(db.Integer, nullable=True)
    agent_number = db.Column(db.String(64), nullable=True, index=True)
    shop_name = db.Column(db.String(255), nullable=False)
    location = db.Column(db.String(255), nullable=False)
    manager_name = db.Column(db.String(255), nullable=True)
    manager_phone = db.Column(db.String(64), nullable=True)
    manager_details = db.Column(db.Text, nullable=True)
    lat = db.Column(db.Float, nullable=True)
    lng = db.Column(db.Float, nullable=True)
    radius_m = db.Column(db.Integer, nullable=True)
    qr_token = db.Column(db.String(64), unique=True, nullable=False)
    is_active = db.Column(db.Integer, nullable=False, default=1)
    created_at = db.Column(db.String(40), nullable=False, default=utc_now_iso)

    dsr = db.relationship("Employee", backref=db.backref("shops", lazy=True))


class Visit(db.Model):
    """Recorded shop visit with audio and GPS metadata."""

    __tablename__ = "visits"

    id = db.Column(db.Integer, primary_key=True)
    client_visit_id = db.Column(db.String(64), unique=True, nullable=False)
    shop_id = db.Column(db.Integer, db.ForeignKey("shops.id"), nullable=False, index=True)
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False, index=True
    )
    audio_filename = db.Column(db.String(255), nullable=True)
    audio_deleted_at = db.Column(db.String(40), nullable=True)
    duration_seconds = db.Column(db.Integer, nullable=False)
    gps_lat = db.Column(db.Float, nullable=True)
    gps_lng = db.Column(db.Float, nullable=True)
    gps_distance_m = db.Column(db.Float, nullable=True)
    flags = db.Column(db.Text, nullable=False, default="")
    recorded_at_client = db.Column(db.String(40), nullable=True)
    received_at = db.Column(db.String(40), nullable=False, default=utc_now_iso)
    visit_time = db.Column(db.String(40), nullable=False, index=True)
    day_of_week = db.Column(db.String(20), nullable=False)

    shop = db.relationship("Shop", backref=db.backref("visits", lazy=True))
    employee = db.relationship("Employee", backref=db.backref("visits", lazy=True))

    @property
    def flag_list(self) -> list[str]:
        """Return non-empty flag identifiers for this visit."""
        if not self.flags:
            return []
        return [f for f in self.flags.split(",") if f]


class DsrReport(db.Model):
    """Daily DSR target/transaction report submitted from the mobile app."""

    __tablename__ = "dsr_reports"

    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=False, index=True
    )
    route_name = db.Column(db.String(255), nullable=True)
    cash_in = db.Column(db.Float, nullable=False)
    cash_out = db.Column(db.Float, nullable=False)
    kyc_today = db.Column(db.Integer, nullable=False)
    kyc_till_date = db.Column(db.Integer, nullable=False)
    today_agent_hit = db.Column(db.Integer, nullable=False)
    retail_merchant_till_date = db.Column(db.Integer, nullable=False)
    today_txn_target = db.Column(db.Float, nullable=False)
    today_txn_achieved = db.Column(db.Float, nullable=False)
    submitted_at = db.Column(db.String(40), nullable=False, default=utc_now_iso, index=True)

    employee = db.relationship("Employee", backref=db.backref("reports", lazy=True))


class PendingImport(db.Model):
    """Server-side storage for two-step CSV import previews."""

    __tablename__ = "pending_imports"

    id = db.Column(db.String(64), primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey("admins.id"), nullable=False, index=True)
    payload_json = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.String(40), nullable=False, default=utc_now_iso)


class FinanceSheet(db.Model):
    """Daily finance sheet keyed by calendar date (stored as canonical ISO date)."""

    __tablename__ = "finance_sheets"

    id = db.Column(db.Integer, primary_key=True)
    sheet_date = db.Column(db.Date, nullable=False, unique=True, index=True)
    previous_mother_balance = db.Column(db.Float, nullable=False, default=0.0)
    previous_cash = db.Column(db.Float, nullable=False, default=0.0)
    created_at = db.Column(db.String(40), nullable=False, default=utc_now_iso)
    updated_at = db.Column(db.String(40), nullable=False, default=utc_now_iso)

    entries = db.relationship(
        "FinanceSheetEntry",
        back_populates="sheet",
        cascade="all, delete-orphan",
        lazy="selectin",
    )


class FinanceSheetEntry(db.Model):
    """Per-column balance and transaction line items for a daily finance sheet."""

    __tablename__ = "finance_sheet_entries"
    __table_args__ = (
        db.UniqueConstraint(
            "sheet_id", "employee_id", name="uq_finance_entry_sheet_employee"
        ),
        db.UniqueConstraint(
            "sheet_id", "column_key", name="uq_finance_entry_sheet_column"
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    sheet_id = db.Column(
        db.Integer, db.ForeignKey("finance_sheets.id"), nullable=False, index=True
    )
    employee_id = db.Column(
        db.Integer, db.ForeignKey("employees.id"), nullable=True, index=True
    )
    column_key = db.Column(db.String(32), nullable=True)
    dsr_name = db.Column(db.String(255), nullable=True)
    previous = db.Column(db.Float, nullable=False, default=0.0)
    given_1_bl = db.Column(db.Float, nullable=False, default=0.0)
    given_2_cash = db.Column(db.Float, nullable=False, default=0.0)
    given_3_bl = db.Column(db.Float, nullable=False, default=0.0)
    given_4_bl = db.Column(db.Float, nullable=False, default=0.0)
    given_5_bl = db.Column(db.Float, nullable=False, default=0.0)
    given_6_bl = db.Column(db.Float, nullable=False, default=0.0)
    receive_by_bank = db.Column(db.Float, nullable=False, default=0.0)
    receive_by_crm = db.Column(db.Float, nullable=False, default=0.0)
    receive_by_payment = db.Column(db.Float, nullable=False, default=0.0)
    receive_by_balance = db.Column(db.Float, nullable=False, default=0.0)
    receive_by_cash = db.Column(db.Float, nullable=False, default=0.0)

    sheet = db.relationship("FinanceSheet", back_populates="entries")
    employee = db.relationship(
        "Employee", backref=db.backref("finance_entries", lazy=True)
    )
