from datetime import date, datetime, time, timedelta

import pytest

from app.models import Apartment, Payment, ROLE_ACCOUNTANT, db
from tests.conftest import add_campaign, collect, sign_in


@pytest.fixture
def adjusted_funds(campaign_client):
    fund = add_campaign("Quỹ chính", -10)
    other = add_campaign("Quỹ khác", -10)
    empty = add_campaign("Quỹ trống", -10)
    first = Apartment.query.one()
    second = Apartment(code="A102", floor=1, area_m2=80)
    db.session.add(second)
    db.session.commit()

    # A101 có hai phiếu dương trong cùng quỹ. A102 chỉ còn góp cho quỹ khác.
    yesterday = date.today() - timedelta(days=1)
    for amount in (20000, 30000):
        collect(campaign_client, first, [(fund, amount)])
        payment = Payment.query.order_by(Payment.id.desc()).first()
        payment.paid_at = datetime.combine(yesterday, time(12))
        db.session.commit()
    collect(campaign_client, second, [(other, 10000)])
    for apartment in (first, second):
        collect(campaign_client, apartment, [(fund, 12000), (other, 8000)])
    to_adjust = Payment.query.order_by(Payment.id.desc()).limit(2).all()
    sign_in(campaign_client, ROLE_ACCOUNTANT)
    for payment in to_adjust:
        payment.paid_at = datetime.combine(date.today(), time(12))
        db.session.commit()
        response = campaign_client.post("/payments/adjustments", data={
            "payment_id": payment.id, "new_amount": 0, "reason": "Hủy phiếu ghi nhầm",
        })
        assert response.status_code == 302
        assert payment.is_adjusted and payment.total_amount == 0
        assert [a.allocated_amount for a in payment.allocations] == [0, 0]
    return fund, other, empty


def test_campaign_management_counts_positive_household_totals(campaign_client, adjusted_funds):
    response = campaign_client.get("/fees/campaigns")
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    for campaign, count, total in zip(adjusted_funds, (1, 1, 0), ("50.000", "10.000", "0")):
        card = page.split(f'card-title">{campaign.name}</div>', 1)[1].split('bm-card-title', 1)[0]
        assert f"<strong>{count}</strong> hộ đã tham gia" in card
        assert f"<strong>{total} đ</strong>" in card


@pytest.mark.parametrize(("fund_index", "today_only", "count", "total"), [
    (0, False, 1, "50.000"), (0, True, 0, "0"), (1, False, 1, "10.000"), (2, False, 0, "0"),
], ids=["repeated-payments", "only-zero-in-range", "separate-fund", "empty-fund"])
def test_filtered_participation_report(campaign_client, adjusted_funds, fund_index, today_only, count, total):
    fund = adjusted_funds[fund_index]
    query = {"campaign_id": fund.id}
    if today_only:
        query.update(camp_from=date.today().isoformat(), camp_to=date.today().isoformat())
    response = campaign_client.get("/reports/", query_string=query)
    assert response.status_code == 200
    row = response.get_data(as_text=True).split(f'>{fund.name}</td>', 1)[1].split("</tr>", 1)[0]
    assert f">{count} / 2 hộ</td>" in row
    assert f">{total} đ</td>" in row
