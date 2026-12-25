from datetime import date
import re

import pytest

from app.models import (
    Apartment, AuditLog, BillingPeriod, FeeType, Invoice, Payment, PaymentAllocation,
    ROLE_ACCOUNTANT, STATUS_ACTIVE, STATUS_CLOSED, db,
)
from tests.conftest import add_campaign, collect, sign_in


@pytest.mark.parametrize(("start", "end", "status", "accepted"), [
    (1, 3, STATUS_ACTIVE, False),
    (1, None, STATUS_ACTIVE, False),
    (0, 3, STATUS_ACTIVE, True),
    (-2, 0, STATUS_ACTIVE, True),
    (0, 0, STATUS_ACTIVE, True),
    (-2, None, STATUS_ACTIVE, True),
    (-2, -1, STATUS_ACTIVE, False),
    (-2, 2, STATUS_CLOSED, False),
], ids=["before-start", "before-start-no-end", "first-day", "last-day",
        "one-day", "no-end", "expired", "closed"])
def test_collection_window(campaign_client, start, end, status, accepted):
    campaign = add_campaign("Quỹ A", start, end, status)
    response = collect(campaign_client, Apartment.query.one(), [(campaign, 15000)])
    assert Payment.query.count() == int(accepted)
    assert PaymentAllocation.query.count() == int(accepted)
    assert AuditLog.query.filter_by(action="COLLECT_VOLUNTARY").count() == int(accepted)
    if accepted:
        assert PaymentAllocation.query.one().allocated_amount == 15000
        assert "/receipt/" in response.location


def test_mixed_request_rejects_whole_payment(campaign_client):
    current = add_campaign("Quỹ hiện tại", 0)
    future = add_campaign("Quỹ kỳ sau", 1)
    collect(campaign_client, Apartment.query.one(), [(current, 10000), (future, 20000)])
    assert Payment.query.count() == PaymentAllocation.query.count() == 0
    assert AuditLog.query.filter_by(action="COLLECT_VOLUNTARY").count() == 0


@pytest.mark.parametrize(("start", "end", "status", "label", "can_collect"), [
    (1, None, STATUS_ACTIVE, "Chưa bắt đầu", False),
    (0, 0, STATUS_ACTIVE, "Đang vận động", True),
    (-2, -1, STATUS_ACTIVE, "Đã hết hạn", False),
    (1, None, STATUS_CLOSED, "Đã đóng", False),
], ids=["upcoming", "open", "expired", "closed"])
def test_campaign_card(campaign_client, start, end, status, label, can_collect):
    add_campaign("Quỹ A", start, end, status)
    response = campaign_client.get("/fees/campaigns")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert f">{label}</span>" in page
    assert ('href="/payments/collect?tab=voluntary"' in page) == can_collect


@pytest.mark.parametrize("screen", ["counter", "dashboard", "notice"])
def test_only_current_campaigns_advertised(campaign_client, screen):
    current = add_campaign("Quỹ hiện tại", 0, 0)
    future = add_campaign("Quỹ kỳ sau", 1)
    expired = add_campaign("Quỹ hết hạn", -2, -1)
    apt = Apartment.query.one()
    if screen == "counter":
        path = f"/payments/collect?apt_id={apt.id}"
    elif screen == "dashboard":
        path = "/"
    else:
        sign_in(campaign_client, ROLE_ACCOUNTANT)
        period = BillingPeriod(period_month=date.today().strftime("%Y-%m"), due_date=date.today())
        fee = FeeType(name="Phí dịch vụ")
        db.session.add(Invoice(billing_period=period, apartment_id=apt.id, fee_type=fee, amount_due=10000))
        db.session.commit()
        path = f"/fees/periods/{period.id}/notices"
    response = campaign_client.get(path)
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    if screen == "dashboard":
        assert re.search(r"Đợt đóng góp đang mở</div>\s*<div[^>]*>1</div>", page)
    else:
        assert current.name in page
        assert future.name not in page
        assert expired.name not in page
