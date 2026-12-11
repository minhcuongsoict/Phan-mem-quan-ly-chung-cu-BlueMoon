"""Mô hình dữ liệu 15 bảng cốt lõi & Trigger bảo toàn dữ liệu cho Hệ thống BlueMoon v1.0."""

from datetime import date, datetime, timezone
import bcrypt
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import Date, bindparam, case, event, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import column_property

db = SQLAlchemy()


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


@event.listens_for(Engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record):
    try:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()
    except Exception:
        pass


# ==============================================================================
# HẰNG SỐ ENUM & NHÃN TIẾNG VIỆT
# ==============================================================================

ROLE_ADMIN = "ADMIN"
ROLE_ACCOUNTANT = "ACCOUNTANT"
ROLE_TREASURER = "TREASURER"
ROLE_STAFF = "STAFF"

ROLE_LABELS = {
    ROLE_ADMIN: "Trưởng BQT (Quản trị & Giám sát)",
    ROLE_ACCOUNTANT: "Kế toán BQT",
    ROLE_TREASURER: "Thủ quỹ (Thu ngân)",
    ROLE_STAFF: "Quản lý Cư dân",
}

UNIT_KIOT = "KIOT"
UNIT_PODIUM = "PODIUM"
UNIT_APARTMENT = "APARTMENT"
UNIT_PENTHOUSE = "PENTHOUSE"

UNIT_TYPE_LABELS = {
    UNIT_KIOT: "Kiot (Tầng 1)",
    UNIT_PODIUM: "Tầng đế (Tầng 2–5)",
    UNIT_APARTMENT: "Căn hộ ở (Tầng 6–29)",
    UNIT_PENTHOUSE: "Penthouse (Tầng 30)",
}

APT_OCCUPIED = "OCCUPIED"
APT_VACANT = "VACANT"

RES_PERMANENT = "PERMANENT"
RES_TEMP_RESIDENCE = "TEMPORARY_RESIDENCE"
RES_TEMP_ABSENCE = "TEMPORARY_ABSENCE"
RES_MOVED_OUT = "MOVED_OUT"
RES_DECEASED = "DECEASED"
REGISTERED_RES_STATUSES = (RES_PERMANENT, RES_TEMP_RESIDENCE)

CALC_PER_M2 = "PER_M2"
CALC_FIXED = "FIXED"
CALC_VOLUNTARY = "VOLUNTARY"

STATUS_ACTIVE = "ACTIVE"
STATUS_CLOSED = "CLOSED"
STATUS_ENDED = "ENDED"

INV_UNPAID = "UNPAID"
INV_PARTIAL = "PARTIAL"
INV_PAID = "PAID"

METHOD_CASH = "CASH"
METHOD_TRANSFER = "TRANSFER"

STATUS_LABELS = {
    APT_OCCUPIED: "Đang có hộ ở",
    APT_VACANT: "Trống",
    RES_PERMANENT: "Thường trú",
    RES_TEMP_RESIDENCE: "Tạm trú",
    RES_TEMP_ABSENCE: "Tạm vắng",
    RES_MOVED_OUT: "Đã chuyển đi",
    RES_DECEASED: "Qua đời",
    CALC_PER_M2: "Theo diện tích (m²)",
    CALC_FIXED: "Cố định theo hộ",
    CALC_VOLUNTARY: "Tự nguyện (tùy tâm)",
    STATUS_ACTIVE: "Đang mở",
    STATUS_CLOSED: "Đã đóng",
    STATUS_ENDED: "Hết hiệu lực",
    INV_UNPAID: "Chưa nộp",
    INV_PARTIAL: "Nộp một phần",
    INV_PAID: "Đã nộp đủ",
    METHOD_CASH: "Tiền mặt",
    METHOD_TRANSFER: "Chuyển khoản",
}


# ==============================================================================
# 1. TÀI KHOẢN & PHÂN QUYỀN (Bảng 01)
# ==============================================================================

class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), default="")
    email = db.Column(db.String(120), default="")
    role = db.Column(db.String(20), nullable=False, default=ROLE_STAFF)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    must_change_password = db.Column(db.Boolean, nullable=False, default=False)
    failed_attempts = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    def set_password(self, raw_password: str) -> None:
        self.password_hash = bcrypt.hashpw(
            raw_password.encode("utf-8"), bcrypt.gensalt(rounds=12)
        ).decode("utf-8")

    def check_password(self, raw_password: str) -> bool:
        try:
            return bcrypt.checkpw(
                raw_password.encode("utf-8"), self.password_hash.encode("utf-8")
            )
        except Exception:
            return False

    @property
    def is_locked(self) -> bool:
        return bool(self.locked_until and self.locked_until > utc_now())

    @property
    def role_label(self) -> str:
        return ROLE_LABELS.get(self.role, self.role)


# ==============================================================================
# 2. CĂN HỘ, CHỦ HỘ, NHÂN KHẨU, BIẾN ĐỘNG, TẠM TRÚ/TẠM VẮNG (Bảng 02..06)
# ==============================================================================

class Apartment(db.Model):
    __tablename__ = "apartments"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False, index=True)
    floor = db.Column(db.Integer, nullable=False)
    unit_type = db.Column(db.String(20), nullable=False, default=UNIT_APARTMENT)
    area_m2 = db.Column(db.Float, nullable=False)
    current_owner_name = db.Column(db.String(120), nullable=False, default="")
    owner_name_unsigned = db.Column(db.String(120), nullable=False, default="", index=True)
    phone = db.Column(db.String(20), nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default=APT_OCCUPIED)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    owner_histories = db.relationship(
        "OwnerHistory", backref="apartment", lazy="dynamic", order_by="OwnerHistory.start_date.desc(), OwnerHistory.id.desc()"
    )
    residents = db.relationship("Resident", backref="apartment", lazy="dynamic")
    invoices = db.relationship("Invoice", backref="apartment", lazy="dynamic")
    payments = db.relationship("Payment", backref="apartment", lazy="dynamic")

    @property
    def active_resident_count(self) -> int:
        return self.residents.filter(
            Resident.status.in_([RES_PERMANENT, RES_TEMP_RESIDENCE, RES_TEMP_ABSENCE])
        ).count()

    @property
    def total_debt(self) -> int:
        rows = self.invoices.filter(Invoice.status.in_([INV_UNPAID, INV_PARTIAL])).all()
        return sum(max(0, inv.amount_due - inv.amount_paid) for inv in rows)

    @property
    def has_transactions(self) -> bool:
        return self.invoices.first() is not None or self.payments.first() is not None


class OwnerHistory(db.Model):
    __tablename__ = "owner_history"

    id = db.Column(db.Integer, primary_key=True)
    apartment_id = db.Column(db.Integer, db.ForeignKey("apartments.id"), nullable=False)
    owner_name = db.Column(db.String(120), nullable=False)
    owner_cccd = db.Column(db.String(12), default="")
    phone = db.Column(db.String(20), default="")
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=True)
    note = db.Column(db.String(255), default="")
    recorded_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)


class Resident(db.Model):
    __tablename__ = "residents"

    id = db.Column(db.Integer, primary_key=True)
    apartment_id = db.Column(db.Integer, db.ForeignKey("apartments.id"), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    dob = db.Column(db.Date, nullable=False)
    gender = db.Column(db.String(10), nullable=False)
    cccd = db.Column(db.String(12), unique=True, nullable=True)
    relationship = db.Column(db.String(50), nullable=False)
    is_owner = db.Column(db.Boolean, nullable=False, default=False)
    occupation = db.Column(db.String(100), default="")
    status = db.Column(db.String(30), nullable=False, default=RES_PERMANENT)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)


class ResidenceChange(db.Model):
    __tablename__ = "residence_changes"

    id = db.Column(db.Integer, primary_key=True)
    resident_id = db.Column(db.Integer, db.ForeignKey("residents.id"), nullable=False)
    apartment_id = db.Column(db.Integer, db.ForeignKey("apartments.id"), nullable=True)
    change_type = db.Column(db.String(40), nullable=False)  # Mới sinh / Chuyển đến / Chuyển đi / Qua đời / Đổi chủ hộ
    effective_date = db.Column(db.Date, nullable=False)
    note = db.Column(db.String(255), default="")
    recorded_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    resident = db.relationship("Resident", backref="changes")
    recorder = db.relationship("User")


class TempResidence(db.Model):
    __tablename__ = "temp_residences"

    id = db.Column(db.Integer, primary_key=True)
    apartment_id = db.Column(db.Integer, db.ForeignKey("apartments.id"), nullable=False)
    resident_id = db.Column(db.Integer, db.ForeignKey("residents.id"), nullable=True)
    type = db.Column(db.String(30), nullable=False)  # TEMPORARY_RESIDENCE / TEMPORARY_ABSENCE
    full_name = db.Column(db.String(120), nullable=False)
    cccd = db.Column(db.String(12), default="")
    address = db.Column(db.String(255), default="")      # Nơi thường trú gốc
    destination = db.Column(db.String(255), default="")  # Phòng tạm trú hoặc nơi đến tạm vắng
    reason = db.Column(db.String(255), default="")
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default=STATUS_ACTIVE)
    recorded_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    apartment = db.relationship("Apartment", backref="temp_residences")
    resident = db.relationship("Resident")

    @property
    def needs_residency_confirmation(self) -> bool:
        # Các phiên bản cũ ghi đè loại cư trú gốc khi mở hồ sơ tạm vắng.
        return (
            self.status == STATUS_ACTIVE and self.type == RES_TEMP_ABSENCE
            and self.resident is not None and self.resident.status == RES_TEMP_ABSENCE
        )

    @property
    def effective_status(self) -> str:
        if self.status == STATUS_ACTIVE and self.end_date < date.today():
            return STATUS_ENDED
        return self.status

    @property
    def is_expiring_soon(self) -> bool:
        if self.effective_status != STATUS_ACTIVE:
            return False
        days_left = (self.end_date - date.today()).days
        return 0 <= days_left <= 7


# Giữ loại đăng ký trong residents.status. Chỉ hiển thị tạm vắng trong
# thời hạn của hồ sơ còn mở. Ngày được tính lại mỗi lần thực thi truy vấn.
_today = bindparam("residency_today", callable_=date.today, type_=Date)
_current_absence = select(TempResidence.id).where(
    TempResidence.resident_id == Resident.id,
    TempResidence.type == RES_TEMP_ABSENCE,
    TempResidence.status == STATUS_ACTIVE,
    TempResidence.start_date <= _today,
    TempResidence.end_date >= _today,
).correlate_except(TempResidence).exists()
Resident.effective_status = column_property(case(
    (Resident.status.in_(REGISTERED_RES_STATUSES) & _current_absence, RES_TEMP_ABSENCE),
    else_=Resident.status,
))


# ==============================================================================
# 3. KHOẢN THU, ĐƠN GIÁ, KỲ THU, ĐỢT ĐÓNG GÓP (Bảng 07..09, 11)
# ==============================================================================

class FeeType(db.Model):
    __tablename__ = "fee_types"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), unique=True, nullable=False)
    is_mandatory = db.Column(db.Boolean, nullable=False, default=True)
    calc_method = db.Column(db.String(20), nullable=False, default=CALC_PER_M2)
    description = db.Column(db.String(255), default="")
    status = db.Column(db.String(20), nullable=False, default=STATUS_ACTIVE)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    prices = db.relationship(
        "FeePrice", backref="fee_type", lazy="dynamic", cascade="all, delete-orphan",
        order_by="FeePrice.effective_month.desc(), FeePrice.id.desc()"
    )

    @property
    def has_transactions(self) -> bool:
        return Invoice.query.filter_by(fee_type_id=self.id).first() is not None


class FeePrice(db.Model):
    __tablename__ = "fee_prices"

    id = db.Column(db.Integer, primary_key=True)
    fee_type_id = db.Column(db.Integer, db.ForeignKey("fee_types.id"), nullable=False)
    unit_type = db.Column(db.String(20), nullable=False, default=UNIT_APARTMENT)
    unit_price = db.Column(db.Integer, nullable=False)
    effective_month = db.Column(db.String(7), nullable=False)  # YYYY-MM
    note = db.Column(db.String(255), default="")
    updated_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    editor = db.relationship("User")


class BillingPeriod(db.Model):
    __tablename__ = "billing_periods"

    id = db.Column(db.Integer, primary_key=True)
    period_month = db.Column(db.String(7), unique=True, nullable=False)  # YYYY-MM
    due_date = db.Column(db.Date, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    invoices = db.relationship("Invoice", backref="billing_period", lazy="dynamic")


class Campaign(db.Model):
    __tablename__ = "campaigns"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)
    description = db.Column(db.String(255), default="")
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=True)
    status = db.Column(db.String(20), nullable=False, default=STATUS_ACTIVE)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    @property
    def is_expired(self) -> bool:
        return bool(self.end_date and self.end_date < date.today())

    @property
    def has_started(self) -> bool:
        return self.start_date <= date.today()

    @property
    def is_open_for_donation(self) -> bool:
        return self.status == STATUS_ACTIVE and self.has_started and not self.is_expired

    @classmethod
    def currently_open(cls):
        return [c for c in cls.query.filter_by(status=STATUS_ACTIVE) if c.is_open_for_donation]


# ==============================================================================
# 4. CÔNG NỢ, GIAO DỊCH, PHÂN BỔ FIFO, ĐIỀU CHỈNH & AUDIT LOG (Bảng 10, 12..15)
# ==============================================================================

class Invoice(db.Model):
    __tablename__ = "invoices"

    id = db.Column(db.Integer, primary_key=True)
    billing_period_id = db.Column(db.Integer, db.ForeignKey("billing_periods.id"), nullable=False)
    apartment_id = db.Column(db.Integer, db.ForeignKey("apartments.id"), nullable=False)
    fee_type_id = db.Column(db.Integer, db.ForeignKey("fee_types.id"), nullable=False)
    area_snapshot = db.Column(db.Float, nullable=False, default=0.0)
    unit_price_snapshot = db.Column(db.Integer, nullable=False, default=0)
    amount_due = db.Column(db.Integer, nullable=False)
    amount_paid = db.Column(db.Integer, nullable=False, default=0)
    status = db.Column(db.String(20), nullable=False, default=INV_UNPAID)
    version = db.Column(db.Integer, nullable=False, default=1)

    fee_type = db.relationship("FeeType")

    @property
    def remaining_amount(self) -> int:
        return max(0, self.amount_due - self.amount_paid)

    def refresh_status(self) -> None:
        if self.amount_paid <= 0:
            self.amount_paid = 0
            self.status = INV_UNPAID
        elif self.amount_paid >= self.amount_due:
            self.amount_paid = self.amount_due
            self.status = INV_PAID
        else:
            self.status = INV_PARTIAL


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    receipt_no = db.Column(db.String(30), unique=True, nullable=False, index=True)
    apartment_id = db.Column(db.Integer, db.ForeignKey("apartments.id"), nullable=False)
    payer_name = db.Column(db.String(120), nullable=False, default="")
    total_amount = db.Column(db.Integer, nullable=False)
    remaining_debt_snapshot = db.Column(db.Integer, nullable=False, default=0)
    method = db.Column(db.String(20), nullable=False, default=METHOD_CASH)
    bank_ref = db.Column(db.String(80), default="")
    paid_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    collector_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    is_adjusted = db.Column(db.Boolean, nullable=False, default=False)
    note = db.Column(db.String(255), default="")

    collector = db.relationship("User")
    allocations = db.relationship("PaymentAllocation", backref="payment", lazy="dynamic")
    adjustments = db.relationship(
        "PaymentAdjustment", backref="payment", lazy="dynamic", order_by="PaymentAdjustment.adjusted_at.desc()"
    )


class PaymentAllocation(db.Model):
    __tablename__ = "payment_allocations"

    id = db.Column(db.Integer, primary_key=True)
    payment_id = db.Column(db.Integer, db.ForeignKey("payments.id"), nullable=False)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"), nullable=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey("campaigns.id"), nullable=True)
    allocated_amount = db.Column(db.Integer, nullable=False)

    invoice = db.relationship("Invoice")
    campaign = db.relationship("Campaign")


class PaymentAdjustment(db.Model):
    __tablename__ = "payment_adjustments"

    id = db.Column(db.Integer, primary_key=True)
    payment_id = db.Column(db.Integer, db.ForeignKey("payments.id"), nullable=False)
    old_amount = db.Column(db.Integer, nullable=False)
    new_amount = db.Column(db.Integer, nullable=False)
    reason = db.Column(db.String(255), nullable=False)
    adjusted_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    adjusted_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    editor = db.relationship("User")


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.Integer, primary_key=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    action = db.Column(db.String(80), nullable=False, index=True)
    target_table = db.Column(db.String(50), nullable=False)
    target_id = db.Column(db.Integer, nullable=True)
    old_value = db.Column(db.Text, default="")
    new_value = db.Column(db.Text, default="")
    reason = db.Column(db.String(255), default="")
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)

    actor = db.relationship("User")


# ==============================================================================
# SQLITE TRIGGERS BẢO VỆ TÍNH BẤT BIẾN & CHỐNG XÓA CỨNG (NFR-006, US-06, US-15)
# ==============================================================================

SQLITE_TRIGGERS = [
    """
    CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_update
    BEFORE UPDATE ON audit_logs
    FOR EACH ROW
    BEGIN
        SELECT RAISE(ABORT, 'Audit Log la bat bien, khong duoc phep sua (NFR-006)');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete
    BEFORE DELETE ON audit_logs
    FOR EACH ROW
    BEGIN
        SELECT RAISE(ABORT, 'Audit Log la bat bien, khong duoc phep xoa (NFR-006)');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_apt_no_hard_delete
    BEFORE DELETE ON apartments
    FOR EACH ROW
    WHEN EXISTS (SELECT 1 FROM invoices WHERE apartment_id = OLD.id)
      OR EXISTS (SELECT 1 FROM payments WHERE apartment_id = OLD.id)
    BEGIN
        SELECT RAISE(ABORT, 'Khong duoc xoa cung can ho da phat sinh ky thu hoac giao dich (US-06 AC5)');
    END;
    """,
    """
    CREATE TRIGGER IF NOT EXISTS trg_fee_cat_no_hard_delete
    BEFORE DELETE ON fee_types
    FOR EACH ROW
    WHEN EXISTS (SELECT 1 FROM invoices WHERE fee_type_id = OLD.id)
    BEGIN
        SELECT RAISE(ABORT, 'Khong duoc xoa cung khoan thu da phat sinh giao dich; hay dung Dong khoan thu (US-15)');
    END;
    """,
]


@event.listens_for(db.metadata, "after_create")
def _install_sqlite_triggers(_target, connection, **_kwargs):
    if connection.dialect.name != "sqlite":
        return
    for sql in SQLITE_TRIGGERS:
        connection.execute(text(sql))
