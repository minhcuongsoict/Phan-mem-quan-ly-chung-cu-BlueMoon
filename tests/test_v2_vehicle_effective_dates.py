from datetime import date, timedelta
import re

import pytest

from app.models import (
    Apartment, BillingPeriod, Invoice, ROLE_ACCOUNTANT, ROLE_STAFF,
    STATUS_ACTIVE, STATUS_INACTIVE, Vehicle, db,
)
from tests.test_v2_vehicles_parking import v2_client, login_as


@pytest.mark.parametrize("start, stop, stored, expected", [
    (1, None, STATUS_ACTIVE, "UPCOMING"),
    (0, None, STATUS_ACTIVE, STATUS_ACTIVE),
    (-1, None, STATUS_ACTIVE, STATUS_ACTIVE),
    (-2, 1, STATUS_INACTIVE, STATUS_ACTIVE),
    (-2, 0, STATUS_INACTIVE, STATUS_INACTIVE),
    (-2, -1, STATUS_INACTIVE, STATUS_INACTIVE),
])
def test_vehicle_date_boundaries(v2_client, start, stop, stored, expected):
    today = date.today()
    apt = Apartment.query.filter_by(code="0801").one()
    v = Vehicle(apartment_id=apt.id, license_plate="29B199999",
                registered_date=today + timedelta(days=start), status=stored,
                deactivated_date=None if stop is None else today + timedelta(days=stop))
    db.session.add(v)
    db.session.commit()
    assert v.effective_status == expected
    assert Vehicle.query.filter(Vehicle.effective_status == expected).one().id == v.id
    assert apt.active_vehicle_count == int(expected == STATUS_ACTIVE)


def test_vehicle_scheduling_and_reports(v2_client):
    today = date.today()
    apt = Apartment.query.filter_by(code="0801").one()
    login_as(v2_client, ROLE_STAFF)
    def register(plate, start):
        return v2_client.post("/residents/vehicles", data={
            "action": "create", "apartment_id": apt.id, "vehicle_type": "MOTORBIKE",
            "license_plate": plate, "registered_date": start.isoformat(),
        })
    assert register("29B199999", today + timedelta(days=4)).status_code == 302
    assert register("29C108011", today - timedelta(days=40)).status_code == 302
    upcoming = Vehicle.query.filter_by(license_plate="29B199999").one()
    current = Vehicle.query.filter_by(license_plate="29C108011").one()
    assert upcoming.status_display == "Chưa bắt đầu sử dụng"
    assert current.status_display == "Đang sử dụng"
    # Publish a period, then preserve all invoice snapshots after scheduling a stop.
    login_as(v2_client, ROLE_ACCOUNTANT)
    month = today.strftime("%Y-%m")
    assert v2_client.post("/fees/periods", data={
        "period_month": month, "due_date": today.isoformat(),
    }).status_code == 302
    period = BillingPeriod.query.filter_by(period_month=month).one()
    def snapshot():
        return [(i.id, i.quantity_snapshot, i.unit_price_snapshot, i.amount_due)
                for i in Invoice.query.filter_by(billing_period_id=period.id).order_by(Invoice.id).all()]
    before = snapshot()
    assert before
    login_as(v2_client, ROLE_STAFF)
    assert v2_client.post("/residents/vehicles", data={
        "action": "deactivate", "vehicle_id": current.id,
        "deactivated_date": (today + timedelta(days=9)).isoformat(), "reason": "Test",
    }).status_code == 302
    assert current.effective_status == STATUS_ACTIVE
    assert snapshot() == before
    # A scheduled stop must not release the plate prematurely.
    assert register("29C108011", today).status_code == 302
    assert Vehicle.query.filter_by(license_plate="29C108011").count() == 1
    page = v2_client.get("/residents/vehicles?status=UPCOMING").get_data(as_text=True)
    table_body = page.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    assert upcoming.license_plate in table_body
    assert current.license_plate not in table_body
    page = v2_client.get("/residents/vehicles?status=ACTIVE").get_data(as_text=True)
    table_body = page.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    assert current.license_plate in table_body
    assert upcoming.license_plate not in table_body
    assert "Hủy lịch ngừng" in page
    login_as(v2_client, ROLE_ACCOUNTANT)
    page = v2_client.get("/").get_data(as_text=True)
    assert "Xe máy đang gửi" in page
    assert ">1 xe</div>" in page
    page = v2_client.get("/reports/", query_string={"period": month, "apt_q": apt.code}).get_data(as_text=True)
    assert re.search(r'>Xe máy</td>\s*<td class="text-end">1</td>', page)
