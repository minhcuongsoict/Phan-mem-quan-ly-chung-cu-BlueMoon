"""Kiểm thử v2: Quản lý phương tiện theo hộ & Tính phí gửi xe theo kỳ (70.000đ/xe máy, 1.200.000đ/ô tô + snapshot)."""

from datetime import date

import pytest

from app import create_app
from app.models import (
    APT_OCCUPIED,
    Apartment,
    AuditLog,
    BillingPeriod,
    CALC_PER_M2,
    FEE_CODE_PARKING_CAR,
    FEE_CODE_PARKING_MOTORBIKE,
    FeePrice,
    FeeType,
    Invoice,
    ROLE_ACCOUNTANT,
    ROLE_ADMIN,
    ROLE_STAFF,
    ROLE_TREASURER,
    STATUS_ACTIVE,
    STATUS_INACTIVE,
    UNIT_APARTMENT,
    User,
    VEHICLE_CAR,
    VEHICLE_MOTORBIKE,
    Vehicle,
    db,
)


@pytest.fixture
def v2_client():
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
            u = User(username=uname, password_hash="unused", full_name=uname, role=role)
            db.session.add(u)
        apt1 = Apartment(
            code="0601", floor=6, unit_type=UNIT_APARTMENT, area_m2=80.0,
            current_owner_name="Lê Văn Dũng", owner_name_unsigned="le van dung",
            phone="0912000601", status=APT_OCCUPIED,
        )
        apt2 = Apartment(
            code="0801", floor=8, unit_type=UNIT_APARTMENT, area_m2=90.0,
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
        db.session.commit()
        client = app.test_client()
        yield client


def login_as(client, role):
    with client.session_transaction() as sess:
        sess["user_id"] = User.query.filter_by(role=role).one().id


def test_staff_vehicle_crud_duplicate_plate_and_deactivate(v2_client):
    apt1 = Apartment.query.filter_by(code="0601").one()
    apt2 = Apartment.query.filter_by(code="0801").one()
    login_as(v2_client, ROLE_STAFF)

    # Thêm xe máy và ô tô
    r1 = v2_client.post("/residents/vehicles", data={
        "action": "create",
        "apartment_id": apt1.id,
        "vehicle_type": VEHICLE_MOTORBIKE,
        "license_plate": "29b1 - 60101",
        "brand_color": "Honda Vision",
        "registered_date": "2026-01-10",
    })
    assert r1.status_code == 302
    v1 = Vehicle.query.filter_by(license_plate="29B1-60101").one()
    assert v1.apartment_id == apt1.id
    assert v1.vehicle_type == VEHICLE_MOTORBIKE
    assert v1.status == STATUS_ACTIVE

    # Chặn biển số trùng đang hoạt động
    r_dup = v2_client.post("/residents/vehicles", data={
        "action": "create",
        "apartment_id": apt2.id,
        "vehicle_type": VEHICLE_MOTORBIKE,
        "license_plate": "29B1-60101",
        "registered_date": "2026-02-01",
    })
    assert r_dup.status_code == 302
    assert Vehicle.query.count() == 1

    # Cập nhật thông tin xe
    r_edit = v2_client.post("/residents/vehicles", data={
        "action": "edit",
        "vehicle_id": v1.id,
        "apartment_id": apt1.id,
        "vehicle_type": VEHICLE_CAR,
        "license_plate": "30A-60101",
        "brand_color": "Toyota Vios",
        "registered_date": "2026-01-10",
        "note": "Đổi sang ô tô",
    })
    assert r_edit.status_code == 302
    db.session.refresh(v1)
    assert v1.vehicle_type == VEHICLE_CAR
    assert v1.license_plate == "30A-60101"

    # Xem xe trên màn hình chi tiết căn hộ và trang phương tiện
    assert "30A-60101" in v2_client.get(f"/residents/apartments/{apt1.id}").get_data(as_text=True)
    assert "30A-60101" in v2_client.get("/residents/vehicles").get_data(as_text=True)

    # Ngừng sử dụng phương tiện
    r_deact = v2_client.post("/residents/vehicles", data={
        "action": "deactivate",
        "vehicle_id": v1.id,
        "deactivated_date": "2026-11-20",
        "reason": "Đã bán xe",
    })
    assert r_deact.status_code == 302
    db.session.refresh(v1)
    assert v1.status == STATUS_INACTIVE
    assert v1.deactivated_date == date(2026, 11, 20)

    # Kích hoạt lại phương tiện
    r_react = v2_client.post("/residents/vehicles", data={
        "action": "reactivate",
        "vehicle_id": v1.id,
    })
    assert r_react.status_code == 302
    db.session.refresh(v1)
    assert v1.status == STATUS_ACTIVE
    assert v1.deactivated_date is None

    # Kiểm tra Audit Log ghi đầy đủ
    actions = [a.action for a in AuditLog.query.filter_by(target_table="vehicles").all()]
    assert {"CREATE_VEHICLE", "UPDATE_VEHICLE", "DEACTIVATE_VEHICLE", "REACTIVATE_VEHICLE"}.issubset(set(actions))


def test_monthly_parking_fee_calculation_deactivation_and_price_snapshot(v2_client):
    apt1 = Apartment.query.filter_by(code="0601").one()
    login_as(v2_client, ROLE_STAFF)

    # Đăng ký 2 xe máy + 1 ô tô cho căn 0601
    for vtype, plate in [
        (VEHICLE_MOTORBIKE, "29B1-00001"),
        (VEHICLE_MOTORBIKE, "29B1-00002"),
        (VEHICLE_CAR, "30A-11111"),
    ]:
        res = v2_client.post("/residents/vehicles", data={
            "action": "create",
            "apartment_id": apt1.id,
            "vehicle_type": vtype,
            "license_plate": plate,
            "registered_date": "2026-01-01",
        })
        assert res.status_code == 302

    # Kế toán phát hành kỳ 2026-12
    login_as(v2_client, ROLE_ACCOUNTANT)
    res_bp1 = v2_client.post("/fees/periods", data={
        "period_month": "2026-12",
        "due_date": "2026-12-31",
    })
    assert res_bp1.status_code == 302

    bp1 = BillingPeriod.query.filter_by(period_month="2026-12").one()
    ft_moto = FeeType.query.filter_by(code=FEE_CODE_PARKING_MOTORBIKE).one()
    ft_car = FeeType.query.filter_by(code=FEE_CODE_PARKING_CAR).one()

    inv_moto_12 = Invoice.query.filter_by(billing_period_id=bp1.id, apartment_id=apt1.id, fee_type_id=ft_moto.id).one()
    inv_car_12 = Invoice.query.filter_by(billing_period_id=bp1.id, apartment_id=apt1.id, fee_type_id=ft_car.id).one()

    assert inv_moto_12.quantity_snapshot == 2
    assert inv_moto_12.unit_price_snapshot == 70_000
    assert inv_moto_12.amount_due == 140_000
    assert "29B1-00001" in inv_moto_12.description_snapshot

    assert inv_car_12.quantity_snapshot == 1
    assert inv_car_12.unit_price_snapshot == 1_200_000
    assert inv_car_12.amount_due == 1_200_000

    # Chặn sửa đơn giá gửi xe vào kỳ đã phát hành (2026-12)
    res_bad_price = v2_client.post("/fees/types", data={
        "action": "update_price",
        "fee_type_id": ft_moto.id,
        "unit_type": "ALL",
        "unit_price": "95000",
        "effective_month": "2026-12",
        "note": "Thử sửa kỳ cũ",
    })
    assert res_bad_price.status_code == 302
    assert FeePrice.query.filter_by(fee_type_id=ft_moto.id, effective_month="2026-12").first() is None

    # Cập nhật đơn giá gửi xe máy lên 90.000đ từ kỳ chưa phát hành 2027-01
    res_ok_price = v2_client.post("/fees/types", data={
        "action": "update_price",
        "fee_type_id": ft_moto.id,
        "unit_type": "ALL",
        "unit_price": "90000",
        "effective_month": "2027-01",
        "note": "Điều chỉnh giá gửi xe máy 2027",
    })
    assert res_ok_price.status_code == 302
    assert AuditLog.query.filter_by(action="UPDATE_FEE_PRICE", target_table="fee_prices").count() == 1

    # Quản lý cư dân ngừng sử dụng 1 xe máy trước khi phát hành kỳ 2027-01
    login_as(v2_client, ROLE_STAFF)
    moto_stop = Vehicle.query.filter_by(license_plate="29B1-00002").one()
    v2_client.post("/residents/vehicles", data={
        "action": "deactivate",
        "vehicle_id": moto_stop.id,
        "deactivated_date": "2026-12-28",
        "reason": "Ngừng gửi cuối tháng 12",
    })

    # Kế toán phát hành kỳ 2027-01
    login_as(v2_client, ROLE_ACCOUNTANT)
    v2_client.post("/fees/periods", data={
        "period_month": "2027-01",
        "due_date": "2027-01-31",
    })

    # Kỳ cũ 2026-12 giữ nguyên tuyệt đối (2 xe máy × 70.000 = 140.000)
    db.session.refresh(inv_moto_12)
    assert inv_moto_12.quantity_snapshot == 2
    assert inv_moto_12.unit_price_snapshot == 70_000
    assert inv_moto_12.amount_due == 140_000

    # Kỳ mới 2027-01 chỉ tính 1 xe máy còn hiệu lực với đơn giá mới 90.000đ
    bp2 = BillingPeriod.query.filter_by(period_month="2027-01").one()
    inv_moto_01 = Invoice.query.filter_by(billing_period_id=bp2.id, apartment_id=apt1.id, fee_type_id=ft_moto.id).one()
    assert inv_moto_01.quantity_snapshot == 1
    assert inv_moto_01.unit_price_snapshot == 90_000
    assert inv_moto_01.amount_due == 90_000
    assert "29B1-00001" in inv_moto_01.description_snapshot
    assert "29B1-00002" not in inv_moto_01.description_snapshot


def test_vehicles_auto_deactivated_when_owner_moves_out(v2_client):
    """#1: Chủ hộ chuyển đi, căn thành trống → xe của căn tự động ngừng, không còn bị tính phí gửi xe kỳ sau."""
    from datetime import date as _date
    from app.models import (
        Apartment, Resident, Vehicle, RES_PERMANENT,
        STATUS_ACTIVE as _ACTIVE, APT_VACANT,
    )

    apt = Apartment.query.filter_by(code="0601").one()
    owner = Resident(
        apartment_id=apt.id, full_name="Lê Văn Dũng", dob=_date(1980, 1, 1),
        gender="Nam", relationship="Chủ hộ", is_owner=True, status=RES_PERMANENT,
    )
    veh = Vehicle(
        apartment_id=apt.id, vehicle_type=VEHICLE_MOTORBIKE, license_plate="29X1-11111",
        status=_ACTIVE, registered_date=_date(2026, 1, 1),
    )
    db.session.add_all([owner, veh])
    db.session.commit()

    login_as(v2_client, ROLE_STAFF)
    res = v2_client.post(f"/residents/apartments/{apt.id}", data={
        "action": "residence_change",
        "resident_id": owner.id,
        "change_type": "Chuyển đi",
        "effective_date": "2026-06-15",
        "note": "Chủ hộ chuyển đi",
    })
    assert res.status_code in (200, 302)

    db.session.refresh(apt)
    db.session.refresh(veh)
    assert apt.status == APT_VACANT
    assert veh.status == STATUS_INACTIVE           # xe tự động ngừng
    assert veh.deactivated_date == _date(2026, 6, 15)
    # Không còn hiệu lực tính phí cho kỳ sau → sẽ không sinh hóa đơn phí gửi xe
    assert veh.is_effective_for_period("2026-07") is False