"""Kiểm tra trạng thái nhân khẩu qua màn hình khai báo và báo cáo của cán bộ."""

from datetime import date, timedelta
from io import BytesIO
import re

import pytest
from openpyxl import load_workbook

from app import create_app
from app.models import (
    Apartment, AuditLog, Resident, TempResidence, User, db,
    RES_MOVED_OUT, RES_PERMANENT, RES_TEMP_ABSENCE, RES_TEMP_RESIDENCE,
    ROLE_STAFF, STATUS_ACTIVE, STATUS_ENDED, STATUS_LABELS,
)

DECLARATIONS = "/residents/temp-residences"


@pytest.fixture
def client():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    })
    with app.app_context():
        db.create_all()
        staff = User(username="staff", password_hash="unused", full_name="Cán bộ", role=ROLE_STAFF)
        db.session.add_all([staff, Apartment(code="A101", floor=1, area_m2=70)])
        db.session.commit()
        client = app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = staff.id
        form = client.get(DECLARATIONS)
        token = re.search(r'name="csrf_token" value="([^"]+)"', form.get_data(as_text=True))
        assert token
        client.environ_base["HTTP_X_CSRFTOKEN"] = token.group(1)
        yield client


def add_resident(status):
    resident = Resident(
        apartment_id=Apartment.query.one().id, full_name="Cư dân A101",
        dob=date(2000, 1, 1), gender="Nam", relationship="Thành viên", status=status,
    )
    db.session.add(resident)
    db.session.commit()
    return resident


def declare(client, resident, kind=RES_TEMP_ABSENCE, start=0, end=2):
    today = date.today()
    response = client.post(DECLARATIONS, data={
        "action": "create", "resident_id": resident.id, "type": kind,
        "start_date": (today + timedelta(days=start)).isoformat(),
        "end_date": (today + timedelta(days=end)).isoformat(),
    })
    assert response.status_code == 302
    return TempResidence.query.order_by(TempResidence.id.desc()).first()


def close(client, record, **fields):
    response = client.post(DECLARATIONS, data={"action": "end", "temp_id": record.id, **fields})
    assert response.status_code == 302


def assert_reported_status(client, resident, expected):
    page = client.get(f"/residents/apartments/{resident.apartment_id}")
    assert page.status_code == 200
    first_row = page.get_data(as_text=True).split("<tbody>", 1)[1].split("</tr>", 1)[0]
    assert resident.full_name in first_row
    assert re.search(r'<span class="bm-badge [^"]+">\s*' + STATUS_LABELS[expected] + r'\s*</span>', first_row)
    export = client.get("/reports/export/residents.xlsx")
    assert export.status_code == 200
    workbook = load_workbook(BytesIO(export.data), read_only=True)
    try:
        assert workbook.active["I4"].value == expected
    finally:
        workbook.close()


@pytest.mark.parametrize("original", [RES_PERMANENT, RES_TEMP_RESIDENCE])
def test_end_restores_registered_status(client, original):
    resident = add_resident(original)
    absence = declare(client, resident)
    assert_reported_status(client, resident, RES_TEMP_ABSENCE)
    close(client, absence)
    assert absence.status == STATUS_ENDED
    assert_reported_status(client, resident, original)


@pytest.mark.parametrize(("start", "end", "expected"), [
    (-2, -1, RES_TEMP_RESIDENCE), (1, 3, RES_TEMP_RESIDENCE), (0, 0, RES_TEMP_ABSENCE),
])
def test_only_absent_during_declared_dates(client, start, end, expected):
    resident = add_resident(RES_TEMP_RESIDENCE)
    declare(client, resident, start=start, end=end)
    assert_reported_status(client, resident, expected)


def test_closing_another_record_keeps_current_absence(client):
    resident = add_resident(RES_TEMP_RESIDENCE)
    visit = declare(client, resident, kind=RES_TEMP_RESIDENCE)
    first = declare(client, resident)
    second = declare(client, resident)
    close(client, visit)
    assert_reported_status(client, resident, RES_TEMP_ABSENCE)
    close(client, first)
    assert_reported_status(client, resident, RES_TEMP_ABSENCE)
    close(client, second)
    close(client, second)
    assert_reported_status(client, resident, RES_TEMP_RESIDENCE)
    assert AuditLog.query.filter_by(action="END_TEMP_RESIDENCE", target_id=second.id).count() == 1


def test_move_out_takes_precedence_over_absence(client):
    resident = add_resident(RES_PERMANENT)
    absence = declare(client, resident)
    response = client.post(f"/residents/apartments/{resident.apartment_id}", data={
        "action": "residence_change", "resident_id": resident.id,
        "change_type": "Chuyển đi", "effective_date": date.today().isoformat(),
    })
    assert response.status_code == 302
    close(client, absence)
    assert resident.status == RES_MOVED_OUT


def test_legacy_absence_requires_staff_confirmation(client):
    # Bản V1 cũ đã ghi đè loại cư trú và chỉ còn giá trị "tạm vắng".
    resident = add_resident(RES_TEMP_ABSENCE)
    yesterday = date.today() - timedelta(days=1)
    absence = TempResidence(resident_id=resident.id, apartment_id=resident.apartment_id,
                            full_name=resident.full_name, type=RES_TEMP_ABSENCE,
                            start_date=yesterday, end_date=yesterday)
    db.session.add(absence)
    db.session.commit()
    assert 'name="registered_status"' in client.get(DECLARATIONS).get_data(as_text=True)
    for fields in [{}, {"registered_status": RES_MOVED_OUT}]:
        close(client, absence, **fields)
        assert absence.status == STATUS_ACTIVE
        assert resident.status == RES_TEMP_ABSENCE
    close(client, absence, registered_status=RES_TEMP_RESIDENCE)
    assert absence.status == STATUS_ENDED
    assert_reported_status(client, resident, RES_TEMP_RESIDENCE)
