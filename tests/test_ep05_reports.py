"""Đối chiếu bộ lọc, số tiền và ngày giờ giữa trang báo cáo và Excel."""

import re
from datetime import date, datetime, timedelta
from html import unescape
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest
from flask import template_rendered
from openpyxl import load_workbook

from app.models import (
    APT_VACANT, ROLE_ACCOUNTANT, ROLE_TREASURER, Apartment, BillingPeriod,
    Campaign, FeeType, Invoice, Payment, PaymentAllocation, User, db,
)
from tests.conftest import sign_in


@pytest.fixture
def client(campaign_client):
    sign_in(campaign_client, ROLE_ACCOUNTANT)
    return campaign_client


def report(client, **params):
    captured = {}

    def capture(sender, template, context, **kwargs):
        captured.update(context)

    with template_rendered.connected_to(capture, client.application):
        response = client.get("/reports/", query_string=params)
    assert response.status_code == 200
    return response.get_data(as_text=True), captured


def excel_rows(response):
    assert response.status_code == 200
    book = load_workbook(BytesIO(response.data), read_only=True)
    try:
        return list(book.active.iter_rows(min_row=4, values_only=True))
    finally:
        book.close()


def test_overdue_link_and_excel_follow_apartment_filter(client):
    a = Apartment.query.one()
    a.current_owner_name = "Đỗ An"
    a.owner_name_unsigned = "do an"
    b = Apartment(code="B202", floor=2, area_m2=80)
    fee = FeeType(name="Dịch vụ")
    for month in ("2025-01", "2025-03"):
        period = BillingPeriod(period_month=month, due_date=date(2025, 4, 1))
        for apt, amount in [(a, 100_000), (b, 200_000)]:
            db.session.add(Invoice(apartment=apt, fee_type=fee, billing_period=period, amount_due=amount))
    db.session.commit()

    for term, expected in [
        ("", [("B202", 2, 400_000), ("A101", 2, 200_000)]),
        ("a101", [("A101", 2, 200_000)]),
        ("Đỗ An", [("A101", 2, 200_000)]),
        ("do an", [("A101", 2, 200_000)]),
        ("khong-ton-tai", []),
    ]:
        html, ctx = report(client, tab="overdue", apt_q=term, min_periods=2)
        assert [(r["apt"].code, r["period_count"], r["total"]) for r in ctx["long_debt_rows"]] == expected
        url = unescape(re.search(r'href="(/reports/export/overdue\.xlsx[^"]*)"', html).group(1))
        assert parse_qs(urlsplit(url).query).get("apt_q", [""]) == [term]
        rows = excel_rows(client.get(url))
        assert [(r[1], r[4], r[5]) for r in rows] == expected
    assert excel_rows(client.get("/reports/export/overdue.xlsx?min_periods=3")) == []


def test_overdue_empty_states(client):
    html, _ = report(client, tab="overdue")
    assert "Chưa có kỳ thu" in html
    period = BillingPeriod(period_month="2026-01", due_date=date(2026, 1, 31))
    inv = Invoice(apartment=Apartment.query.one(), fee_type=FeeType(name="Dịch vụ"),
                  billing_period=period, amount_due=100_000, amount_paid=100_000)
    inv.refresh_status()
    db.session.add(inv)
    db.session.commit()

    html, _ = report(client, tab="overdue", apt_q="XYZ")
    assert "Không tìm thấy hóa đơn phù hợp" in html
    assert "đã nộp đủ" not in html
    html, _ = report(client, tab="overdue", apt_q="A101")
    assert "đã nộp đủ" in html
    html, _ = report(client, tab="overdue")
    assert "Tất cả hộ đã nộp đủ kỳ này" in html


def test_overdue_starts_after_due_date_in_vietnam(client, monkeypatch):
    period = BillingPeriod(period_month="2026-12", due_date=date(2026, 12, 31))
    inv = Invoice(apartment=Apartment.query.one(), fee_type=FeeType(name="Dịch vụ"),
                  billing_period=period, amount_due=100_000, amount_paid=40_000)
    inv.refresh_status()
    db.session.add(inv)
    db.session.commit()
    for hour, expected in [(16, []), (17, [60_000])]:
        monkeypatch.setattr("app.modules.reports.routes.utc_now", lambda: datetime(2026, 12, 31, hour))
        _, ctx = report(client, tab="overdue", min_periods=1)
        assert [r["total"] for r in ctx["long_debt_rows"]] == expected
        rows = excel_rows(client.get("/reports/export/overdue.xlsx?min_periods=1"))
        assert [r[5] for r in rows] == expected


def test_zero_occupied_households(client):
    Apartment.query.one().status = APT_VACANT
    db.session.add(Campaign(name="Quỹ trống", start_date=date(2026, 1, 1)))
    db.session.commit()
    html, ctx = report(client, tab="campaigns")
    assert ctx["campaign_stats"][0]["total_occupied"] == 0
    assert "0 / 0 hộ" in html


@pytest.fixture
def donations(client):
    a = Apartment.query.one()
    b = Apartment(code="B202", floor=2, area_m2=80, current_owner_name="Lê Hà", owner_name_unsigned="le ha")
    fund = Campaign(name="Quỹ A", start_date=date(2026, 1, 1))
    collector = User.query.filter_by(role=ROLE_TREASURER).one()
    # 17 giờ UTC ngày 31/12 là đúng 0 giờ Việt Nam ngày 01/01.
    midnight = datetime(2026, 12, 31, 17)
    for receipt, apt, paid_at, amount in [
        ("P1", a, midnight - timedelta(microseconds=1), 10_000),
        ("P2", a, midnight, 20_000),
        ("P3", b, midnight + timedelta(hours=1), 30_000),
        ("P4", a, midnight + timedelta(days=1), 40_000),
    ]:
        pay = Payment(receipt_no=receipt, apartment=apt, paid_at=paid_at,
                      total_amount=amount, collector=collector)
        db.session.add(PaymentAllocation(payment=pay, campaign=fund, allocated_amount=amount))
    db.session.commit()
    return fund


def test_voluntary_month_and_apartment(client, donations):
    for month, term, total in [
        ("2026-12", "", 10_000), ("2027-01", "", 90_000),
        ("2027-01", "a101", 60_000), ("2027-01", "le ha", 30_000),
        ("2027-01", "XYZ", 0), ("invalid", "", 0),
    ]:
        _, ctx = report(client, period=month, apt_q=term)
        assert ctx["monthly_summary"]["voluntary_paid"] == total
        assert ctx["campaign_grand_total"] == 100_000


def test_same_amount_twice_is_counted_twice(client, donations):
    first = Payment.query.filter_by(receipt_no="P2").one()
    pay = Payment(receipt_no="P5", apartment=first.apartment, paid_at=first.paid_at,
                  total_amount=first.total_amount, collector=first.collector)
    db.session.add(PaymentAllocation(payment=pay, campaign=donations, allocated_amount=pay.total_amount))
    db.session.commit()
    _, ctx = report(client, period="2027-01", apt_q="A101")
    assert ctx["monthly_summary"]["voluntary_paid"] == 80_000


def test_campaign_dates_and_excel_use_vietnam_time(client, donations):
    params = dict(campaign_id=donations.id, camp_from="2027-01-01", camp_to="2027-01-01")
    html, ctx = report(client, tab="campaigns", **params)
    assert ctx["campaign_grand_total"] == 50_000
    assert ctx["campaign_stats"][0]["apts_joined"] == 2
    assert "01/01/2027 00:00" in html and "01/01/2027 01:00" in html
    rows = excel_rows(client.get("/reports/export/campaigns.xlsx", query_string=params))
    assert [(r[2], r[5], r[6]) for r in rows] == [
        ("P3", "01/01/2027 01:00", 30_000), ("P2", "01/01/2027 00:00", 20_000),
    ]
