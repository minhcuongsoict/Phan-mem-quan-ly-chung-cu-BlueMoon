from datetime import date, timedelta

import pytest

from app import create_app
from app.models import (
    Apartment, Campaign, User, db, ROLE_ACCOUNTANT, ROLE_TREASURER, STATUS_ACTIVE,
)


@pytest.fixture
def campaign_client():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "WTF_CSRF_ENABLED": False,
    })
    with app.app_context():
        db.create_all()
        for role in (ROLE_TREASURER, ROLE_ACCOUNTANT):
            db.session.add(User(username=role, password_hash="unused", full_name=role, role=role))
        db.session.add(Apartment(code="A101", floor=1, area_m2=70))
        db.session.commit()
        client = app.test_client()
        sign_in(client, ROLE_TREASURER)
        yield client


def sign_in(client, role):
    with client.session_transaction() as session:
        session["user_id"] = User.query.filter_by(role=role).one().id


def add_campaign(name, start, end=None, status=STATUS_ACTIVE):
    today = date.today()
    campaign = Campaign(name=name, start_date=today + timedelta(days=start),
                        end_date=None if end is None else today + timedelta(days=end),
                        status=status)
    db.session.add(campaign)
    db.session.commit()
    return campaign


def collect(client, apartment, amounts):
    form = {"pay_mode": "voluntary", "apartment_id": apartment.id,
            "campaign_id": [str(c.id) for c, amount in amounts]}
    form.update({f"camp_amount_{c.id}": amount for c, amount in amounts})
    response = client.post("/payments/collect", data=form)
    assert response.status_code == 302
    return response
