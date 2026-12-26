"""Kiểm thử tách biệt danh tính căn hộ & mô hình lịch sử sở hữu (APT-SEP)."""

from datetime import date, timedelta
import re

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app import create_app
from app.models import (
    APT_VACANT,
    Apartment,
    AuditLog,
    BillingPeriod,
    CALC_FIXED,
    FeePrice,
    FeeType,
    INV_UNPAID,
    Invoice,
    OwnerHistory,
    Payment,
    RES_PERMANENT,
    ROLE_ACCOUNTANT,
    ROLE_STAFF,
    ROLE_TREASURER,
    ResidenceChange,
    Resident,
    SQLITE_TRIGGERS,
    UNIT_APARTMENT,
    User,
    db,
)


@pytest.fixture
def apt_sep_client():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    })
    with app.app_context():
        db.create_all()
        for ddl in SQLITE_TRIGGERS:
            db.session.execute(text(ddl))

        staff = User(username="staff", password_hash="unused", full_name="Quản lý cư dân", role=ROLE_STAFF)
        accountant = User(username="ketoan", password_hash="unused", full_name="Kế toán", role=ROLE_ACCOUNTANT)
        treasurer = User(username="thuquy", password_hash="unused", full_name="Thủ quỹ", role=ROLE_TREASURER)
        apt = Apartment(
            code="0901",
            floor=9,
            unit_type=UNIT_APARTMENT,
            area_m2=82.5,
            current_owner_name="Nguyễn Văn A",
            owner_name_unsigned="nguyen van a",
            phone="0912000001",
        )
        db.session.add_all([staff, accountant, treasurer, apt])
        db.session.flush()

        res_a = Resident(
            apartment_id=apt.id,
            full_name="Nguyễn Văn A",
            dob=date(1990, 5, 10),
            gender="Nam",
            cccd="001190000001",
            relationship="Chủ hộ",
            is_owner=True,
            status=RES_PERMANENT,
        )
        db.session.add(res_a)
        db.session.flush()

        hist_a = OwnerHistory(
            apartment_id=apt.id,
            owner_resident_id=res_a.id,
            owner_name="Nguyễn Văn A",
            owner_cccd="001190000001",
            phone="0912000001",
            start_date=date.today() - timedelta(days=60),
            end_date=None,
            note="Khởi tạo chủ hộ",
            recorded_by=staff.id,
        )
        fee = FeeType(name="Phí cố định test", is_mandatory=True, calc_method=CALC_FIXED)
        db.session.add_all([hist_a, fee])
        db.session.flush()
        db.session.add(
            FeePrice(fee_type_id=fee.id, unit_type=UNIT_APARTMENT, unit_price=100_000, effective_month="2020-01")
        )
        db.session.commit()

        client = app.test_client()
        yield client, {"staff": staff.id, "accountant": accountant.id, "treasurer": treasurer.id}


def _login(client, uid):
    with client.session_transaction() as sess:
        sess["user_id"] = uid
    resp = client.get("/")
    token = re.search(r'name="csrf_token" value="([^"]+)"', resp.get_data(as_text=True))
    if not token:
        resp = client.get("/residents/apartments")
        token = re.search(r'name="csrf_token" value="([^"]+)"', resp.get_data(as_text=True))
    assert token
    client.environ_base["HTTP_X_CSRFTOKEN"] = token.group(1)


def test_partial_unique_index_blocks_two_open_owner_histories(apt_sep_client):
    apt = Apartment.query.filter_by(code="0901").one()
    dup = OwnerHistory(
        apartment_id=apt.id,
        owner_name="Chủ trùng",
        start_date=date.today(),
        end_date=None,
    )
    db.session.add(dup)
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_transfer_preserves_identity_syncs_owner_and_separates_ledger(apt_sep_client):
    client, users = apt_sep_client
    apt = Apartment.query.filter_by(code="0901").one()
    orig_id, orig_code, orig_area = apt.id, apt.code, apt.area_m2
    hist_a = apt.active_owner_history
    assert hist_a is not None
    res_a = Resident.query.filter_by(cccd="001190000001").one()

    # Kế toán phát hành kỳ thu cũ dưới tên chủ A
    _login(client, users["accountant"])
    old_month = (date.today() - timedelta(days=30)).strftime("%Y-%m")
    assert client.post("/fees/periods", data={
        "period_month": old_month,
        "due_date": (date.today() - timedelta(days=10)).isoformat(),
    }).status_code == 302
    old_inv = Invoice.query.filter_by(apartment_id=apt.id).one()
    assert old_inv.owner_history_id == hist_a.id

    # Chuyển nhượng bị chặn khi ngày trước start_date hoặc ở tương lai
    _login(client, users["staff"])
    detail_html = client.get(f"/residents/apartments/{apt.id}").get_data(as_text=True)
    assert f'name="transfer_date" value="{date.today().isoformat()}" max="{date.today().isoformat()}" min="{hist_a.start_date.isoformat()}"' in detail_html
    invalid_past = (hist_a.start_date - timedelta(days=1)).isoformat()
    invalid_future = (date.today() + timedelta(days=1)).isoformat()
    for bad_date in (invalid_past, invalid_future):
        client.post(f"/residents/apartments/{apt.id}", data={
            "action": "transfer",
            "new_owner_name": "Trần Thị B",
            "new_owner_cccd": "001195000002",
            "new_phone": "0988000002",
            "transfer_date": bad_date,
        })
        assert OwnerHistory.query.filter_by(apartment_id=apt.id).count() == 1

    # Chuyển nhượng hợp lệ sang chủ B (chưa có bản ghi Resident)
    transfer_date = date.today() - timedelta(days=2)
    assert client.post(f"/residents/apartments/{apt.id}", data={
        "action": "transfer",
        "new_owner_name": "Trần Thị B",
        "new_owner_cccd": "001195000002",
        "new_phone": "0988000002",
        "transfer_date": transfer_date.isoformat(),
        "note": "Bán căn hộ 0901",
    }).status_code == 302

    db.session.expire_all()
    apt = db.session.get(Apartment, orig_id)
    assert (apt.id, apt.code, apt.area_m2) == (orig_id, orig_code, orig_area)
    assert apt.current_owner_name == "Trần Thị B"

    hist_a = db.session.get(OwnerHistory, hist_a.id)
    hist_b = apt.active_owner_history
    assert hist_a.end_date == transfer_date
    assert hist_b is not None and hist_b.id != hist_a.id
    assert hist_b.owner_name == "Trần Thị B"
    assert hist_b.start_date == transfer_date

    # Nhân khẩu chủ cũ đã hạ cờ is_owner và ghi biến động Đổi chủ hộ
    res_a = db.session.get(Resident, res_a.id)
    assert res_a.is_owner is False
    assert ResidenceChange.query.filter_by(resident_id=res_a.id, change_type="Đổi chủ hộ").count() == 1
    transfer_log = AuditLog.query.filter_by(action="TRANSFER_APARTMENT", target_id=apt.id).one()
    assert "Nợ tại thời điểm bàn giao: 100000đ" in transfer_log.reason

    # Hóa đơn cũ vẫn giữ owner_history_id = hist_a.id
    old_inv = db.session.get(Invoice, old_inv.id)
    assert old_inv.owner_history_id == hist_a.id

    # Thủ quỹ thu tiền sau khi bán -> phiếu thu gắn với hist_b.id
    _login(client, users["treasurer"])
    assert client.post(f"/payments/collect?apt_id={apt.id}", data={
        "apartment_id": apt.id,
        "pay_mode": "mandatory",
        "amount": "100000",
        "method": "CASH",
        "payer_name": "Trần Thị B",
        "invoice_versions": f"{old_inv.id}:{old_inv.version}",
    }).status_code == 302
    pay = Payment.query.filter_by(apartment_id=apt.id).one()
    assert pay.owner_history_id == hist_b.id

    # Sửa chủ hộ sau khi thêm Resident mới trùng CCCD chủ B sẽ đồng bộ OwnerHistory
    _login(client, users["staff"])
    assert client.post(f"/residents/apartments/{apt.id}", data={
        "action": "add_resident",
        "full_name": "Trần Thị B",
        "dob": "1995-03-01",
        "gender": "Nữ",
        "cccd": "001195000002",
        "relationship": "Chủ hộ",
        "change_type": "Chuyển đến",
        "effective_date": date.today().isoformat(),
    }).status_code == 302
    res_b = Resident.query.filter_by(cccd="001195000002").one()
    assert hist_b.owner_resident_id == res_b.id

    assert client.post(f"/residents/apartments/{apt.id}", data={
        "action": "edit_resident",
        "resident_id": res_b.id,
        "full_name": "Trần Thị Bích",
        "dob": "1995-03-01",
        "gender": "Nữ",
        "cccd": "001195000002",
        "relationship": "Chủ hộ",
    }).status_code == 302
    db.session.refresh(hist_b)
    assert hist_b.owner_name == "Trần Thị Bích"


def test_vacating_last_owner_closes_active_owner_history(apt_sep_client):
    client, users = apt_sep_client
    apt = Apartment.query.filter_by(code="0901").one()
    res_a = Resident.query.filter_by(cccd="001190000001").one()
    hist_a = apt.active_owner_history
    _login(client, users["staff"])
    eff = date.today()
    assert client.post(f"/residents/apartments/{apt.id}", data={
        "action": "residence_change",
        "resident_id": res_a.id,
        "change_type": "Chuyển đi",
        "effective_date": eff.isoformat(),
        "note": "Chuyển ra ngoài",
    }).status_code == 302
    db.session.refresh(apt)
    db.session.refresh(hist_a)
    assert apt.status == APT_VACANT
    assert hist_a.end_date == eff
    assert apt.active_owner_history is None
