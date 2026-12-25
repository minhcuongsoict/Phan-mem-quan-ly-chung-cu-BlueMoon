"""Kiểm thử v2: Thu chung, Phiếu thu Mẫu 02, Điều chỉnh, Báo cáo & Xuất Excel, Ma trận phân quyền 4 vai trò & Audit Log bất biến."""

from datetime import date
from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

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
    INV_PARTIAL,
    INV_UNPAID,
    Invoice,
    METHOD_CASH,
    METHOD_TRANSFER,
    Payment,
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
    VEHICLE_CAR,
    VEHICLE_MOTORBIKE,
    Vehicle,
    db,
)


@pytest.fixture
def full_v2_env():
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
            code="0601", floor=6, unit_type=UNIT_APARTMENT, area_m2=80.0,
            current_owner_name="Lê Văn Dũng", owner_name_unsigned="le van dung",
            phone="0912000601", status=APT_OCCUPIED,
        )
        apt2 = Apartment(
            code="0801", floor=8, unit_type=UNIT_APARTMENT, area_m2=100.0,
            current_owner_name="Hoàng Minh Tuấn", owner_name_unsigned="hoang minh tuan",
            phone="0912000801", status=APT_OCCUPIED,
        )
        db.session.add_all([apt1, apt2])
        ft_srv = FeeType(name="Phí dịch vụ chung cư", is_mandatory=True, calc_method=CALC_PER_M2)
        db.session.add(ft_srv)
        db.session.flush()
        db.session.add(
            FeePrice(fee_type_id=ft_srv.id, unit_type=UNIT_APARTMENT, unit_price=5000, effective_month="2026-01")
        )
        db.session.add_all([
            Vehicle(apartment_id=apt1.id, vehicle_type=VEHICLE_MOTORBIKE, license_plate="29B1-60101", status=STATUS_ACTIVE, registered_date=date(2026, 1, 1)),
            Vehicle(apartment_id=apt1.id, vehicle_type=VEHICLE_CAR, license_plate="30A-60101", status=STATUS_ACTIVE, registered_date=date(2026, 1, 1)),
            Vehicle(apartment_id=apt2.id, vehicle_type=VEHICLE_MOTORBIKE, license_plate="29C1-08011", status=STATUS_ACTIVE, registered_date=date(2026, 1, 1)),
        ])
        db.session.commit()

        client = app.test_client()
        login_as(client, ROLE_ACCOUNTANT)
        # Nhập hóa đơn Điện, Nước, Internet cho căn 0601 kỳ 2026-12 rồi phát hành kỳ thu
        for stype, ref, amt in [
            (UTIL_ELECTRICITY, "EVN-0601-12", "600000"),
            (UTIL_WATER, "NS-0601-12", "120000"),
            (UTIL_INTERNET, "FPT-0601-12", "210000"),
        ]:
            client.post("/fees/utilities", data={
                "action": "create", "apartment_id": apt1.id, "service_type": stype,
                "period_month": "2026-12", "bill_ref": ref, "due_date": "2026-12-25", "amount": amt,
            })
        client.post("/fees/periods", data={"period_month": "2026-12", "due_date": "2026-12-31"})
        yield client, apt1, apt2


def login_as(client, role):
    with client.session_transaction() as sess:
        sess["user_id"] = User.query.filter_by(role=role).one().id


def test_combined_collection_receipt_history_and_adjustment(full_v2_env):
    client, apt1, _apt2 = full_v2_env
    # Tổng công nợ căn 0601 kỳ 2026-12:
    # Phí DV (80*5000=400.000) + Xe máy (70.000) + Ô tô (1.200.000) + Điện (600.000) + Nước (120.000) + Internet (210.000) = 2.600.000 đ
    assert apt1.total_debt == 2_600_000

    login_as(client, ROLE_TREASURER)

    # Giữ quy tắc v1: Chặn nộp vượt tổng nợ
    client.post("/payments/collect", data={
        "apartment_id": apt1.id, "pay_mode": "mandatory",
        "amount": "3000000", "payer_name": "Lê Văn Dũng", "method": METHOD_CASH,
    })
    assert Payment.query.count() == 0

    # Giữ quy tắc v1: Chuyển khoản bắt buộc nhập bank_ref
    client.post("/payments/collect", data={
        "apartment_id": apt1.id, "pay_mode": "mandatory",
        "amount": "2600000", "payer_name": "Lê Văn Dũng", "method": METHOD_TRANSFER, "bank_ref": "",
    })
    assert Payment.query.count() == 0

    # Thu chung toàn bộ 6 khoản trên 1 phiếu thu
    res = client.post("/payments/collect", data={
        "apartment_id": apt1.id, "pay_mode": "mandatory",
        "amount": "2600000", "payer_name": "Lê Văn Dũng",
        "method": METHOD_TRANSFER, "bank_ref": "VCB-202612-0601",
    })
    assert res.status_code == 302
    assert "/payments/receipt/" in res.location

    pay = Payment.query.one()
    assert pay.total_amount == 2_600_000
    assert pay.allocations.count() == 6
    assert apt1.total_debt == 0

    # Mọi UtilityBill của căn 0601 phải tự động đồng bộ thành PAID
    for bill in UtilityBill.query.filter_by(apartment_id=apt1.id).all():
        assert bill.status == INV_PAID

    # Phiếu thu Mẫu 02 thể hiện rõ từng khoản, kỳ, số tiền và tổng tiền
    receipt_html = client.get(f"/payments/receipt/{pay.id}").get_data(as_text=True)
    for token in [
        "Tháng 12/2026", "Phí dịch vụ chung cư", "Phí gửi xe máy", "Phí gửi ô tô",
        "Tiền điện", "Tiền nước", "Tiền Internet", "EVN-0601-12", "2.600.000 đ",
    ]:
        assert token in receipt_html

    # Lịch sử giao dịch trên màn hình quầy thu cũng thể hiện rõ các khoản
    collect_html = client.get(f"/payments/collect?apt_id={apt1.id}").get_data(as_text=True)
    assert pay.receipt_no in collect_html
    assert "Tiền Internet" in collect_html
    assert "Phí gửi ô tô" in collect_html

    # Kế toán điều chỉnh giảm phiếu thu từ 2.600.000 -> 2.450.000 (thiếu 150.000 ở khoản cuối cùng: Tiền Internet)
    login_as(client, ROLE_ACCOUNTANT)
    adj_res = client.post("/payments/adjustments", data={
        "payment_id": pay.id,
        "new_amount": "2450000",
        "reason": "Đối soát sao kê ngân hàng thiếu 150.000đ tiền Internet",
    })
    assert adj_res.status_code == 302
    db.session.refresh(pay)
    assert pay.total_amount == 2_450_000
    assert pay.is_adjusted is True
    assert apt1.total_debt == 150_000

    # Hóa đơn Internet tự động đồng bộ về PARTIAL (đã thu 60k / 210k)
    inet_bill = UtilityBill.query.filter_by(bill_ref="FPT-0601-12").one()
    assert inet_bill.status == INV_PARTIAL
    assert inet_bill.invoice.amount_paid == 60_000
    assert AuditLog.query.filter_by(action="ADJUST_PAYMENT").count() == 1


def test_v2_reports_and_excel_exports(full_v2_env):
    client, apt1, _apt2 = full_v2_env
    login_as(client, ROLE_ACCOUNTANT)

    # Báo cáo tổng hợp + lọc theo hộ, loại xe, dịch vụ tiện ích
    resp = client.get("/reports/?period=2026-12&apt_q=0601&vehicle_type=CAR&service_type=ELECTRICITY")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "0601" in html
    assert "Ô tô" in html
    assert "EVN-0601-12" in html
    assert "1.200.000 đ" in html

    # Xuất Excel báo cáo tổng hợp kỳ
    m_xlsx = client.get("/reports/export/monthly.xlsx?period=2026-12")
    assert m_xlsx.status_code == 200
    wb_m = load_workbook(BytesIO(m_xlsx.data), read_only=True)
    rows_m = list(wb_m.active.iter_rows(min_row=4, values_only=True))
    wb_m.close()
    assert any(r[1] == "0601" and r[5] == 1_270_000 and r[6] == 930_000 and r[7] == 2_600_000 for r in rows_m)

    # Xuất Excel báo cáo gửi xe theo loại xe
    p_xlsx = client.get("/reports/export/parking.xlsx?period=2026-12&vehicle_type=MOTORBIKE")
    assert p_xlsx.status_code == 200
    wb_p = load_workbook(BytesIO(p_xlsx.data), read_only=True)
    rows_p = list(wb_p.active.iter_rows(min_row=4, values_only=True))
    wb_p.close()
    assert len(rows_p) == 2  # 0601 và 0801 đều có xe máy
    assert all(r[4] == "Xe máy" and r[6] == 70_000 for r in rows_p)

    # Xuất Excel báo cáo tiện ích
    u_xlsx = client.get("/reports/export/utilities.xlsx?period=2026-12")
    assert u_xlsx.status_code == 200
    wb_u = load_workbook(BytesIO(u_xlsx.data), read_only=True)
    rows_u = list(wb_u.active.iter_rows(min_row=4, values_only=True))
    wb_u.close()
    assert len(rows_u) == 3
    assert {r[5] for r in rows_u} == {"EVN-0601-12", "NS-0601-12", "FPT-0601-12"}


def test_rbac_matrix_and_immutable_audit_log(full_v2_env):
    client, apt1, _apt2 = full_v2_env
    bp = BillingPeriod.query.filter_by(period_month="2026-12").one()
    bill = UtilityBill.query.filter_by(bill_ref="EVN-0601-12").one()
    ft = FeeType.query.first()

    # 1. THỦ QUỸ (TREASURER): bị chặn đổi đơn giá, nhập/sửa hóa đơn tiện ích, quản lý xe, phát hành kỳ, điều chỉnh, báo cáo
    login_as(client, ROLE_TREASURER)
    assert client.get("/fees/types").status_code == 403
    assert client.post("/fees/types", data={"action": "update_price", "fee_type_id": ft.id}).status_code == 403
    assert client.get("/fees/utilities").status_code == 403
    assert client.post("/fees/utilities", data={"action": "create", "apartment_id": apt1.id}).status_code == 403
    assert client.post("/fees/utilities", data={"action": "edit", "bill_id": bill.id}).status_code == 403
    assert client.get("/fees/periods").status_code == 403
    assert client.post("/fees/periods", data={"period_month": "2027-01", "due_date": "2027-01-31"}).status_code == 403
    assert client.get("/residents/vehicles").status_code == 403
    assert client.post("/residents/vehicles", data={"action": "create"}).status_code == 403
    assert client.get("/payments/adjustments").status_code == 403
    assert client.get("/reports/").status_code == 403

    # 2. QUẢN LÝ CƯ DÂN (STAFF): được quản lý phương tiện; bị chặn hóa đơn, đơn giá, thu tiền, báo cáo tài chính/gửi xe/tiện ích
    login_as(client, ROLE_STAFF)
    assert client.get("/residents/vehicles").status_code == 200
    assert client.get("/fees/utilities").status_code == 403
    assert client.get("/fees/types").status_code == 403
    assert client.get("/payments/collect").status_code == 403
    assert client.get("/reports/export/parking.xlsx?period=2026-12").status_code == 403
    assert client.get("/reports/export/utilities.xlsx?period=2026-12").status_code == 403

    # 3. KẾ TOÁN (ACCOUNTANT): xem phương tiện (POST->403), lập kỳ/hóa đơn/đơn giá/đối soát OK, bị chặn thu tiền & nhân khẩu/CCCD
    login_as(client, ROLE_ACCOUNTANT)
    assert client.get("/residents/vehicles").status_code == 200
    assert client.post("/residents/vehicles", data={"action": "create"}).status_code == 403
    assert client.post("/payments/collect", data={"apartment_id": apt1.id, "pay_mode": "mandatory", "amount": "1000"}).status_code == 403
    assert client.get("/reports/export/residents.xlsx").status_code == 403
    # Kế toán xem được Audit Log của hóa đơn tiện ích & phương tiện
    audit_page = client.get("/payments/adjustments?tab=audit").get_data(as_text=True)
    assert "CREATE_UTILITY_BILL" in audit_page
    assert "CREATE_BILLING_PERIOD" in audit_page

    # 4. TRƯỞNG BQT (ADMIN): giám sát toàn bộ (GET 200), nhưng bị chặn trực tiếp sửa/thu tiền (POST 403)
    login_as(client, ROLE_ADMIN)
    assert client.get("/residents/vehicles").status_code == 200
    assert client.get("/fees/utilities").status_code == 200
    assert client.get(f"/fees/periods/{bp.id}/notices").status_code == 200
    assert client.get("/reports/").status_code == 200
    assert client.get("/payments/adjustments?tab=audit").status_code == 200
    assert client.post("/residents/vehicles", data={"action": "create"}).status_code == 403
    assert client.post("/fees/utilities", data={"action": "create"}).status_code == 403
    assert client.post("/fees/types", data={"action": "update_price", "fee_type_id": ft.id}).status_code == 403
    assert client.post("/fees/periods", data={"period_month": "2027-02", "due_date": "2027-02-28"}).status_code == 403
    assert client.post("/payments/collect", data={"apartment_id": apt1.id, "amount": "1000"}).status_code == 403

    # 5. Trigger SQLite bảo vệ Audit Log bất biến (không cho UPDATE / DELETE)
    log_row = AuditLog.query.first()
    with pytest.raises(IntegrityError):
        db.session.execute(text("UPDATE audit_logs SET reason = 'hacked' WHERE id = :id"), {"id": log_row.id})
    db.session.rollback()
    with pytest.raises(IntegrityError):
        db.session.execute(text("DELETE FROM audit_logs WHERE id = :id"), {"id": log_row.id})
    db.session.rollback()


def test_select_specific_invoices_pays_only_those_in_full(full_v2_env):
    """Thủ quỹ tích chọn khoản nào thì chỉ thu đúng các khoản đó (mỗi khoản thu đủ phần còn thiếu), không gạch nợ FIFO."""
    client, apt1, _apt2 = full_v2_env
    login_as(client, ROLE_TREASURER)

    unpaid = (
        Invoice.query.join(BillingPeriod)
        .filter(Invoice.apartment_id == apt1.id, Invoice.status.in_([INV_UNPAID, INV_PARTIAL]))
        .order_by(BillingPeriod.period_month.asc(), Invoice.id.asc())
        .all()
    )
    assert len(unpaid) >= 3  # căn 0601 có nhiều khoản (phí dịch vụ, gửi xe, điện, nước, internet)

    # Chọn khoản thứ 1 và thứ 3, CỐ TÌNH bỏ qua khoản thứ 2 — chứng minh không phải FIFO
    chosen = [unpaid[0], unpaid[2]]
    skipped = unpaid[1]
    expected_total = sum(inv.remaining_amount for inv in chosen)

    res = client.post("/payments/collect", data={
        "apartment_id": apt1.id,
        "pay_mode": "mandatory",
        "pay_invoice_ids": [str(inv.id) for inv in chosen],
        "payer_name": "Lê Văn Dũng",
        "method": METHOD_CASH,
    })
    assert res.status_code == 302

    # Hai khoản được chọn đã thu đủ
    for inv in chosen:
        db.session.refresh(inv)
        assert inv.status == INV_PAID
        assert inv.remaining_amount == 0

    # Khoản bị bỏ qua vẫn còn nguyên công nợ, không bị trừ tiền
    db.session.refresh(skipped)
    assert skipped.status == INV_UNPAID
    assert skipped.amount_paid == 0

    # Phiếu thu đúng tổng và phân bổ đúng vào các khoản đã chọn
    pay = Payment.query.order_by(Payment.id.desc()).first()
    assert pay.total_amount == expected_total
    assert {a.invoice_id for a in pay.allocations.all()} == {inv.id for inv in chosen}


def test_delete_billing_period_without_payment(full_v2_env):
    """#3: Kế toán xóa được kỳ thu CHƯA phát sinh thu tiền; hóa đơn của kỳ bị xóa theo."""
    client, _apt1, _apt2 = full_v2_env
    bp = BillingPeriod.query.filter_by(period_month="2026-12").one()
    bp_id = bp.id
    assert bp.invoices.count() > 0  # kỳ đã sinh hóa đơn

    login_as(client, ROLE_ACCOUNTANT)
    res = client.post("/fees/periods", data={"action": "delete_period", "period_id": bp_id})
    assert res.status_code == 302

    assert BillingPeriod.query.filter_by(period_month="2026-12").first() is None
    assert Invoice.query.filter_by(billing_period_id=bp_id).count() == 0


def test_cannot_delete_billing_period_with_payment(full_v2_env):
    """#3: KHÔNG cho xóa kỳ thu đã phát sinh thu tiền (bảo toàn sổ sách)."""
    client, apt1, _apt2 = full_v2_env
    bp = BillingPeriod.query.filter_by(period_month="2026-12").one()
    inv = Invoice.query.filter_by(billing_period_id=bp.id, apartment_id=apt1.id).first()

    login_as(client, ROLE_TREASURER)
    client.post("/payments/collect", data={
        "apartment_id": apt1.id, "pay_mode": "mandatory",
        "pay_invoice_ids": [str(inv.id)], "payer_name": "Lê Văn Dũng", "method": METHOD_CASH,
    })

    login_as(client, ROLE_ACCOUNTANT)
    res = client.post("/fees/periods", data={"action": "delete_period", "period_id": bp.id})
    assert res.status_code == 302
    # Kỳ thu vẫn còn nguyên vì đã có phiếu thu
    assert BillingPeriod.query.filter_by(period_month="2026-12").first() is not None


def test_collect_lists_unpaid_apartments_before_paid(full_v2_env):
    """Danh sách căn hộ ở quầy thu phí xếp căn còn nợ lên trước, căn đã nộp đủ xuống sau."""
    client, apt1, apt2 = full_v2_env
    # apt1 ở tầng thấp hơn (hoặc code nhỏ hơn) nhưng đã nộp đủ toàn bộ công nợ
    login_as(client, ROLE_TREASURER)
    res = client.post("/payments/collect", data={
        "apartment_id": apt1.id, "pay_mode": "mandatory",
        "amount": str(apt1.total_debt), "payer_name": "Chủ hộ 1", "method": METHOD_CASH,
    })
    assert res.status_code == 302
    assert apt1.total_debt == 0
    assert apt2.total_debt > 0

    page = client.get("/payments/collect")
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    pos_unpaid = html.find(f"apt_id={apt2.id}")
    pos_paid = html.find(f"apt_id={apt1.id}")
    assert pos_unpaid != -1 and pos_paid != -1
    assert pos_unpaid < pos_paid