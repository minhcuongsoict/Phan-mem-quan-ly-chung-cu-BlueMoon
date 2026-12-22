"""Kiểm thử v2: Hóa đơn Điện/Nước/Internet (validation, chống trùng, đồng bộ kỳ) & Gộp bảng kê hộ Mẫu 01."""

from datetime import date

import pytest

from app import create_app
from app.models import (
    APT_OCCUPIED,
    Apartment,
    AuditLog,
    BillingPeriod,
    CALC_PER_M2,
    FeePrice,
    FeeType,
    INV_PAID,
    INV_UNPAID,
    Invoice,
    ROLE_ACCOUNTANT,
    ROLE_ADMIN,
    ROLE_STAFF,
    ROLE_TREASURER,
    STATUS_ACTIVE,
    UNIT_APARTMENT,
    UTIL_ELECTRICITY,
    UTIL_INTERNET,
    UTIL_WATER,
    User,
    UtilityBill,
    VEHICLE_MOTORBIKE,
    Vehicle,
    db,
)


@pytest.fixture
def util_client():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "WTF_CSRF_ENABLED": False,
    })
    with app.app_context():
        db.create_all()
        for uname, role in [
            ("admin", ROLE_ADMIN),
            ("ketoan", ROLE_ACCOUNTANT),
            ("thuquy", ROLE_TREASURER),
            ("canbo", ROLE_STAFF),
        ]:
            db.session.add(User(username=uname, password_hash="unused", full_name=uname, role=role))
        apt1 = Apartment(
            code="12A05", floor=13, unit_type=UNIT_APARTMENT, area_m2=85.0,
            current_owner_name="Đỗ Quang Khải", owner_name_unsigned="do quang khai",
            phone="0912001205", status=APT_OCCUPIED,
        )
        apt2 = Apartment(
            code="1501", floor=15, unit_type=UNIT_APARTMENT, area_m2=78.0,
            current_owner_name="Bùi Anh Đức", owner_name_unsigned="bui anh duc",
            phone="0912001501", status=APT_OCCUPIED,
        )
        db.session.add_all([apt1, apt2])
        ft_srv = FeeType(name="Phí dịch vụ chung cư", is_mandatory=True, calc_method=CALC_PER_M2)
        db.session.add(ft_srv)
        db.session.flush()
        db.session.add(
            FeePrice(fee_type_id=ft_srv.id, unit_type=UNIT_APARTMENT, unit_price=5000, effective_month="2026-01")
        )
        db.session.add(
            Vehicle(
                apartment_id=apt1.id, vehicle_type=VEHICLE_MOTORBIKE,
                license_plate="29H1-12501", status=STATUS_ACTIVE, registered_date=date(2026, 1, 1),
            )
        )
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as sess:
            sess["user_id"] = User.query.filter_by(role=ROLE_ACCOUNTANT).one().id
        yield client


def test_utility_bill_validation_and_duplicate_blocking(util_client):
    apt1 = Apartment.query.filter_by(code="12A05").one()
    apt2 = Apartment.query.filter_by(code="1501").one()

    # Dữ liệu thiếu / số tiền không hợp lệ bị chặn
    invalid_cases = [
        {"apartment_id": apt1.id, "service_type": UTIL_ELECTRICITY, "period_month": "2026-12", "bill_ref": "", "due_date": "2026-12-25", "amount": "500000"},
        {"apartment_id": apt1.id, "service_type": UTIL_ELECTRICITY, "period_month": "2026-12", "bill_ref": "EVN-01", "due_date": "", "amount": "500000"},
        {"apartment_id": apt1.id, "service_type": UTIL_ELECTRICITY, "period_month": "2026-13", "bill_ref": "EVN-01", "due_date": "2026-12-25", "amount": "500000"},
        {"apartment_id": apt1.id, "service_type": UTIL_ELECTRICITY, "period_month": "2026-12", "bill_ref": "EVN-01", "due_date": "2026-12-25", "amount": "0"},
        {"apartment_id": apt1.id, "service_type": UTIL_ELECTRICITY, "period_month": "2026-12", "bill_ref": "EVN-01", "due_date": "2026-12-25", "amount": "-10000"},
        {"apartment_id": apt1.id, "service_type": "GAS", "period_month": "2026-12", "bill_ref": "GAS-01", "due_date": "2026-12-25", "amount": "100000"},
    ]
    for payload in invalid_cases:
        res = util_client.post("/fees/utilities", data={"action": "create", **payload})
        assert res.status_code == 302
    assert UtilityBill.query.count() == 0

    # Nhập hóa đơn điện hợp lệ
    res_ok = util_client.post("/fees/utilities", data={
        "action": "create",
        "apartment_id": apt1.id,
        "service_type": UTIL_ELECTRICITY,
        "period_month": "2026-12",
        "provider_name": "EVN Hà Nội",
        "bill_ref": "EVN-202612-12A05",
        "due_date": "2026-12-25",
        "amount": "850000",
    })
    assert res_ok.status_code == 302
    assert UtilityBill.query.count() == 1

    # Chặn trùng (hộ, dịch vụ, kỳ) dù khác mã hóa đơn
    util_client.post("/fees/utilities", data={
        "action": "create",
        "apartment_id": apt1.id,
        "service_type": UTIL_ELECTRICITY,
        "period_month": "2026-12",
        "bill_ref": "EVN-202612-KHAC",
        "due_date": "2026-12-25",
        "amount": "900000",
    })
    assert UtilityBill.query.count() == 1

    # Chặn trùng (dịch vụ, mã hóa đơn) kể cả ở hộ khác
    util_client.post("/fees/utilities", data={
        "action": "create",
        "apartment_id": apt2.id,
        "service_type": UTIL_ELECTRICITY,
        "period_month": "2026-12",
        "bill_ref": "EVN-202612-12A05",
        "due_date": "2026-12-25",
        "amount": "600000",
    })
    assert UtilityBill.query.count() == 1
    assert AuditLog.query.filter_by(action="CREATE_UTILITY_BILL", target_table="utility_bills").count() == 1


def test_utility_bills_merged_into_statement_before_and_after_issuance(util_client):
    apt1 = Apartment.query.filter_by(code="12A05").one()

    # 1. Nhập hóa đơn Điện & Nước TRƯỚC khi phát hành kỳ 2026-12
    util_client.post("/fees/utilities", data={
        "action": "create", "apartment_id": apt1.id, "service_type": UTIL_ELECTRICITY,
        "period_month": "2026-12", "provider_name": "EVN Hà Nội",
        "bill_ref": "EVN-12A05", "due_date": "2026-12-25", "amount": "800000",
    })
    util_client.post("/fees/utilities", data={
        "action": "create", "apartment_id": apt1.id, "service_type": UTIL_WATER,
        "period_month": "2026-12", "provider_name": "Nước Hà Đông",
        "bill_ref": "NS-12A05", "due_date": "2026-12-25", "amount": "150000",
    })

    # 2. Phát hành kỳ 2026-12 -> tự động tính phí m² + phí gửi xe máy + gộp Điện & Nước
    util_client.post("/fees/periods", data={"period_month": "2026-12", "due_date": "2026-12-31"})
    bp = BillingPeriod.query.filter_by(period_month="2026-12").one()

    # 3. Nhập thêm hóa đơn Internet SAU khi kỳ 2026-12 đã phát hành -> tự động gộp ngay
    util_client.post("/fees/utilities", data={
        "action": "create", "apartment_id": apt1.id, "service_type": UTIL_INTERNET,
        "period_month": "2026-12", "provider_name": "FPT Telecom",
        "bill_ref": "FPT-12A05", "due_date": "2026-12-25", "amount": "220000",
    })

    # 4. Cập nhật số tiền hóa đơn Điện chưa thanh toán (800k -> 850k) -> Invoice cập nhật đồng bộ
    elec_bill = UtilityBill.query.filter_by(bill_ref="EVN-12A05").one()
    util_client.post("/fees/utilities", data={
        "action": "edit", "bill_id": elec_bill.id, "apartment_id": apt1.id,
        "service_type": UTIL_ELECTRICITY, "period_month": "2026-12",
        "provider_name": "EVN Hà Nội", "bill_ref": "EVN-12A05",
        "due_date": "2026-12-26", "amount": "850000", "note": "Cập nhật số thực tế",
    })
    db.session.refresh(elec_bill)
    assert elec_bill.amount == 850_000
    assert elec_bill.invoice.amount_due == 850_000
    assert AuditLog.query.filter_by(action="UPDATE_UTILITY_BILL", target_table="utility_bills").count() == 1

    # 5. Kiểm tra bảng kê / Thông báo phí Mẫu 01 hiển thị đủ 5 dòng riêng biệt & đúng tổng tiền
    # Phí dịch vụ (85 * 5000 = 425.000) + Xe máy (70.000) + Điện (850.000) + Nước (150.000) + Internet (220.000) = 1.715.000 đ
    invs = Invoice.query.filter_by(billing_period_id=bp.id, apartment_id=apt1.id).all()
    assert len(invs) == 5
    assert sum(i.amount_due for i in invs) == 1_715_000

    notice_resp = util_client.get(f"/fees/periods/{bp.id}/notices?apt_id={apt1.id}")
    assert notice_resp.status_code == 200
    html = notice_resp.get_data(as_text=True)
    for expected in [
        "Phí dịch vụ chung cư",
        "Phí gửi xe máy",
        "Tiền điện",
        "Tiền nước",
        "Tiền Internet",
        "EVN-12A05",
        "NS-12A05",
        "FPT-12A05",
        "1.715.000 đ",
    ]:
        assert expected in html


def test_paid_utility_bill_cannot_be_edited_or_deleted(util_client):
    apt1 = Apartment.query.filter_by(code="12A05").one()
    util_client.post("/fees/periods", data={"period_month": "2026-12", "due_date": "2026-12-31"})
    util_client.post("/fees/utilities", data={
        "action": "create", "apartment_id": apt1.id, "service_type": UTIL_WATER,
        "period_month": "2026-12", "bill_ref": "NS-LOCK-01", "due_date": "2026-12-25", "amount": "150000",
    })
    bill = UtilityBill.query.filter_by(bill_ref="NS-LOCK-01").one()
    bill.invoice.amount_paid = 150_000
    bill.invoice.refresh_status()
    db.session.commit()
    assert bill.status == INV_PAID

    # Chặn sửa hóa đơn đã thu tiền
    util_client.post("/fees/utilities", data={
        "action": "edit", "bill_id": bill.id, "apartment_id": apt1.id,
        "service_type": UTIL_WATER, "period_month": "2026-12",
        "bill_ref": "NS-LOCK-01", "due_date": "2026-12-25", "amount": "200000",
    })
    db.session.refresh(bill)
    assert bill.amount == 150_000

    # Chặn xóa hóa đơn đã thu tiền
    util_client.post("/fees/utilities", data={"action": "delete", "bill_id": bill.id})
    assert db.session.get(UtilityBill, bill.id) is not None
