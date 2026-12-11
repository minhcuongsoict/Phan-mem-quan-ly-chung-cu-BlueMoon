"""Smoke test ứng dụng BlueMoon v2.0: đăng nhập thực tế, /health, dashboard và toàn bộ màn hình v1 + v2."""

from datetime import date

import pytest

from app import create_app
from app.models import (
    APT_OCCUPIED,
    Apartment,
    BillingPeriod,
    ROLE_ACCOUNTANT,
    ROLE_ADMIN,
    ROLE_STAFF,
    ROLE_TREASURER,
    UNIT_APARTMENT,
    User,
    db,
    ensure_v2_fee_types,
)


@pytest.fixture
def smoke_client():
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
            u = User(username=uname, full_name=f"User {uname}", role=role)
            u.set_password("BlueMoon@2026")
            db.session.add(u)
        apt = Apartment(
            code="0601", floor=6, unit_type=UNIT_APARTMENT, area_m2=80.0,
            current_owner_name="Lê Văn Dũng", owner_name_unsigned="le van dung",
            phone="0912000601", status=APT_OCCUPIED,
        )
        db.session.add(apt)
        bp = BillingPeriod(period_month="2026-12", due_date=date(2026, 12, 31))
        db.session.add(bp)
        ensure_v2_fee_types()
        db.session.commit()
        yield app.test_client()


def test_health_and_login_smoke(smoke_client):
    health = smoke_client.get("/health")
    assert health.status_code == 200
    assert health.get_json() == {"status": "ok", "foreign_keys": 1}

    login_page = smoke_client.get("/auth/login")
    assert login_page.status_code == 200
    assert "BlueMoon" in login_page.get_data(as_text=True)

    # Đăng nhập bằng tài khoản admin và kiểm tra các màn hình v1 + v2
    resp = smoke_client.post("/auth/login", data={"username": "admin", "password": "BlueMoon@2026"})
    assert resp.status_code == 302

    bp = BillingPeriod.query.one()
    apt = Apartment.query.one()
    for path in [
        "/",
        "/auth/profile",
        "/auth/users",
        "/auth/backups",
        "/residents/apartments",
        f"/residents/apartments/{apt.id}",
        "/residents/vehicles",
        "/residents/temp-residences",
        "/fees/types",
        "/fees/utilities",
        "/fees/periods",
        f"/fees/periods/{bp.id}/notices",
        "/fees/campaigns",
        "/payments/collect",
        "/payments/adjustments",
        "/reports/",
    ]:
        page = smoke_client.get(path)
        assert page.status_code == 200, f"Expected 200 for {path}, got {page.status_code}"
