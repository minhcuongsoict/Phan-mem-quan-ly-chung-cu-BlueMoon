"""Kiểm thử tự động cho các cải tiến UI/UX Phase 1–3 và cơ chế mật khẩu tạm an toàn (chạy trên CSDL cô lập)."""

from datetime import date, timedelta
import html
import json
import os
from pathlib import Path
import re

import pytest

from app import create_app
from app.models import (
    APT_OCCUPIED,
    Apartment,
    AuditLog,
    BillingPeriod,
    METHOD_CASH,
    Payment,
    RES_TEMP_RESIDENCE,
    ROLE_ACCOUNTANT,
    ROLE_ADMIN,
    ROLE_STAFF,
    ROLE_TREASURER,
    STATUS_ACTIVE,
    TempResidence,
    UNIT_APARTMENT,
    UTIL_ELECTRICITY,
    User,
    UtilityBill,
    VEHICLE_MOTORBIKE,
    Vehicle,
    db,
    ensure_v2_fee_types,
    utc_now,
)
from app.modules.auth import routes as auth_routes

INTERNAL_CODE_RE = re.compile(r"\b(SCR-\d+|US-\d+|UC-\d+|AC\d+|NFR-\d+)\b")
ONE_TIME_PW_RE = re.compile(r'id="oneTimeTempPwInput"[^>]*value="([^"]+)"')


def _extract_one_time_pw(page_html: str) -> str | None:
    m = ONE_TIME_PW_RE.search(page_html)
    return html.unescape(m.group(1)) if m else None


def _sign_in_user(client, user_id: int) -> None:
    with client.session_transaction() as sess:
        sess["user_id"] = user_id


def _make_memory_app(tmp_path: Path, extra_config: dict | None = None):
    cfg = {
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "WTF_CSRF_ENABLED": False,
        "SECRET_KEY": "test-only-secret-key-bluemoon",
        "TEMP_SECRET_DIR": str(tmp_path / "temp_secrets"),
    }
    if extra_config:
        cfg.update(extra_config)
    return create_app(cfg)


def test_no_demo_credentials_or_internal_codes_or_native_confirm(tmp_path):
    app = _make_memory_app(tmp_path)
    with app.app_context():
        db.create_all()
        admin = User(username="bqt_admin", full_name="Trưởng BQT", role=ROLE_ADMIN)
        admin.set_password("StrongPass99!")
        db.session.add(admin)
        apt = Apartment(
            code="0901", floor=9, unit_type=UNIT_APARTMENT, area_m2=82.0,
            current_owner_name="Nguyễn Văn An", owner_name_unsigned="nguyen van an",
            phone="0912345678", status=APT_OCCUPIED,
        )
        db.session.add(apt)
        bp = BillingPeriod(period_month="2026-12", due_date=date(2026, 12, 31))
        db.session.add(bp)
        ensure_v2_fee_types()
        db.session.commit()

        client = app.test_client()
        login_html = client.get("/auth/login").get_data(as_text=True)
        for forbidden in ("BlueMoon@2026", "ketoan", "thuquy", "canbo", "Tài khoản mẫu"):
            assert forbidden not in login_html

        _sign_in_user(client, admin.id)
        paths = [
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
            "/payments/adjustments?tab=audit",
            "/reports/",
        ]
        for path in paths:
            resp = client.get(path)
            assert resp.status_code == 200, f"{path} returned {resp.status_code}"
            html = resp.get_data(as_text=True)
            assert INTERNAL_CODE_RE.search(html) is None, f"Internal code leaked on {path}"
            assert "BlueMoon@2026" not in html, f"Demo password leaked on {path}"
            assert "return confirm(" not in html, f"Native confirm() found on {path}"

    # Quét tĩnh toàn bộ template HTML
    tpl_root = Path(app.root_path) / "templates"
    for tpl in tpl_root.rglob("*.html"):
        text = tpl.read_text(encoding="utf-8")
        assert "BlueMoon@2026" not in text, f"Demo password in template {tpl}"
        assert "return confirm(" not in text, f"Native confirm() in template {tpl}"


def test_temp_password_random_one_time_encrypted_multiprocess_and_restart(tmp_path):
    db_file = tmp_path / "shared_mp.db"
    secret_dir = tmp_path / "shared_secrets"
    shared_cfg = {
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file.as_posix()}",
        "WTF_CSRF_ENABLED": False,
        "SECRET_KEY": "shared-multiprocess-secret-key",
        "TEMP_SECRET_DIR": str(secret_dir),
    }

    # Worker 1 khởi tạo DB và thực hiện POST reset_password (auto)
    app_worker1 = create_app(shared_cfg)
    with app_worker1.app_context():
        db.create_all()
        admin1 = User(username="admin_one", full_name="Admin 1", role=ROLE_ADMIN)
        admin1.set_password("AdminPass123!")
        admin2 = User(username="admin_two", full_name="Admin 2", role=ROLE_ADMIN)
        admin2.set_password("AdminPass456!")
        staff = User(username="staff_target", full_name="Nhân viên A", role=ROLE_STAFF)
        staff.set_password("InitialPass99!")
        db.session.add_all([admin1, admin2, staff])
        db.session.commit()
        admin1_id, admin2_id, staff_id = admin1.id, admin2.id, staff.id

        c1 = app_worker1.test_client()
        _sign_in_user(c1, admin1_id)
        resp_reset = c1.post("/auth/users", data={
            "action": "reset_password",
            "user_id": staff_id,
            "reset_mode": "auto",
        })
        assert resp_reset.status_code == 302

        # Cookie session chỉ chứa token mờ, không chứa mật khẩu
        with c1.session_transaction() as sess:
            token = sess.get("_temp_pw_token")
            flashes = sess.get("_flashes", [])
        assert token and len(token) >= 20

        # Tệp token trên đĩa phải được mã hóa (không chứa tên đăng nhập hay mật khẩu rõ)
        secret_files = list(secret_dir.glob("*.json"))
        assert len(secret_files) == 1
        raw_disk = secret_files[0].read_text(encoding="utf-8")
        assert "staff_target" not in raw_disk
        assert "temp_password" not in raw_disk

    # Worker 2 (tiến trình độc lập / sau restart ngắn) đọc 1 lần đúng token bằng admin1
    app_worker2 = create_app(shared_cfg)
    with app_worker2.app_context():
        # Admin khác không thể dùng token của admin1
        assert auth_routes._pop_one_time_secret(None, admin2_id) is None

        c2 = app_worker2.test_client()
        with c2.session_transaction() as sess:
            sess["user_id"] = admin1_id
            sess["_temp_pw_token"] = token
        first_get = c2.get("/auth/users").get_data(as_text=True)
        temp_pw_1 = _extract_one_time_pw(first_get)
        assert temp_pw_1 is not None
        assert 'type="password"' in first_get

        # Kiểm tra độ mạnh CSPRNG (>=12 ký tự, đủ chữ hoa/thường/số/ký tự đặc biệt)
        assert len(temp_pw_1) >= 12
        assert any(c.isupper() for c in temp_pw_1)
        assert any(c.islower() for c in temp_pw_1)
        assert any(c.isdigit() for c in temp_pw_1)
        assert any(c in "!@#$%*?" for c in temp_pw_1)

        # Không ghi mật khẩu vào flash hay AuditLog
        assert all(temp_pw_1 not in msg for _, msg in flashes)
        for log in AuditLog.query.all():
            assert temp_pw_1 not in (log.old_value or "")
            assert temp_pw_1 not in (log.new_value or "")
            assert temp_pw_1 not in (log.reason or "")

        # Tệp token đã bị xóa nguyên tử ngay sau lần đọc đầu; reload không còn hiển thị
        assert list(secret_dir.glob("*.json")) == []
        second_get = c2.get("/auth/users").get_data(as_text=True)
        assert ONE_TIME_PW_RE.search(second_get) is None

        # Kiểm tra hết hạn token hiển thị (> 60s) bị từ chối và xóa
        exp_token = auth_routes._store_one_time_secret(admin1_id, "staff_target", "TempExp1234!")
        for fp in secret_dir.glob("*.json"):
            env = json.loads(fp.read_text(encoding="utf-8"))
            env["expires_at"] = 1  # Đã hết hạn từ lâu
            fp.write_text(json.dumps(env), encoding="utf-8")
        assert auth_routes._pop_one_time_secret(exp_token, admin1_id) is None
        assert list(secret_dir.glob("*.json")) == []

        # Đặt lại lần 2 sinh mật khẩu khác hoàn toàn lần 1
        c2.post("/auth/users", data={"action": "reset_password", "user_id": staff_id, "reset_mode": "auto"})
        html_2 = c2.get("/auth/users").get_data(as_text=True)
        temp_pw_2 = _extract_one_time_pw(html_2)
        assert temp_pw_2 is not None
        assert temp_pw_2 != temp_pw_1


def test_temp_password_persistent_must_change_and_24h_expiry_across_restart(tmp_path, monkeypatch):
    db_file = tmp_path / "persist.db"
    secret_dir = tmp_path / "persist_secrets"
    cfg = {
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file.as_posix()}",
        "WTF_CSRF_ENABLED": False,
        "SECRET_KEY": "persist-secret-key",
        "TEMP_SECRET_DIR": str(secret_dir),
        "TEMP_PASSWORD_TTL_HOURS": 24,
    }

    # Instance 1: Trưởng BQT tạo tài khoản mới kèm mật khẩu tạm tự sinh
    app1 = create_app(cfg)
    with app1.app_context():
        db.create_all()
        admin = User(username="chief_admin", full_name="Trưởng BQT", role=ROLE_ADMIN)
        admin.set_password("ChiefPass123!")
        db.session.add(admin)
        db.session.commit()
        admin_id = admin.id

        c_admin = app1.test_client()
        _sign_in_user(c_admin, admin_id)
        res = c_admin.post("/auth/users", data={
            "action": "create",
            "username": "new_staff",
            "full_name": "Nhân viên Mới",
            "role": ROLE_STAFF,
            "password_mode": "auto",
        })
        assert res.status_code == 302
        users_html = c_admin.get("/auth/users").get_data(as_text=True)
        temp_pw = _extract_one_time_pw(users_html)
        assert temp_pw is not None

    # Instance 2 (mô phỏng khởi động lại hoàn toàn): kiểm tra lưu bền vững must_change_password
    app2 = create_app(cfg)
    with app2.app_context():
        u = User.query.filter_by(username="new_staff").one()
        assert u.must_change_password is True

        c_user = app2.test_client()
        login_res = c_user.post("/auth/login", data={"username": "new_staff", "password": temp_pw})
        assert login_res.status_code == 302
        assert "/auth/profile" in login_res.location

        # Bị chặn truy cập trang khác trước khi đổi mật khẩu
        blocked_dash = c_user.get("/")
        assert blocked_dash.status_code == 302
        assert "/auth/profile" in blocked_dash.location

        # Không được đặt mật khẩu mới trùng mật khẩu tạm
        c_user.post("/auth/profile", data={
            "action": "change_password",
            "old_password": temp_pw,
            "new_password": temp_pw,
            "confirm_password": temp_pw,
        })
        db.session.refresh(u)
        assert u.must_change_password is True

        # Đổi sang mật khẩu mới hợp lệ -> gỡ cờ bền vững & vô hiệu mật khẩu tạm
        c_user.post("/auth/profile", data={
            "action": "change_password",
            "old_password": temp_pw,
            "new_password": "MyNewPassword9!",
            "confirm_password": "MyNewPassword9!",
        })
        db.session.refresh(u)
        assert u.must_change_password is False
        assert c_user.get("/").status_code == 200

        # Đăng xuất và kiểm tra mật khẩu tạm cũ không thể đăng nhập lại
        c_user.post("/auth/logout")
        fail_old = c_user.post("/auth/login", data={"username": "new_staff", "password": temp_pw})
        assert fail_old.status_code == 200  # Trả về trang login với lỗi

        # Trưởng BQT đặt lại mật khẩu tạm và kiểm tra hết hạn sau 24 giờ
        c_admin2 = app2.test_client()
        _sign_in_user(c_admin2, admin_id)
        c_admin2.post("/auth/users", data={"action": "reset_password", "user_id": u.id, "reset_mode": "auto"})
        reset_html = c_admin2.get("/auth/users").get_data(as_text=True)
        temp_pw_exp = _extract_one_time_pw(reset_html)
        assert temp_pw_exp is not None

        # Giả lập thời gian trôi qua 25 giờ (> 24h TTL)
        future_time = utc_now() + timedelta(hours=25)
        monkeypatch.setattr(auth_routes, "utc_now", lambda: future_time)

        c_exp = app2.test_client()
        exp_login = c_exp.post("/auth/login", data={"username": "new_staff", "password": temp_pw_exp})
        assert exp_login.status_code == 200
        assert "hết hạn" in exp_login.get_data(as_text=True)
        assert AuditLog.query.filter_by(action="TEMP_PASSWORD_EXPIRED", target_id=u.id).count() == 1
        assert "MK tạm hết hạn" in c_admin2.get("/auth/users").get_data(as_text=True)


def test_temp_password_manual_mode_and_self_reset_blocked(tmp_path):
    app = _make_memory_app(tmp_path)
    with app.app_context():
        db.create_all()
        admin = User(username="admin_main", full_name="Trưởng BQT", role=ROLE_ADMIN)
        admin.set_password("AdminSecret1!")
        staff = User(username="staff_man", full_name="Cán bộ", role=ROLE_STAFF)
        staff.set_password("OldSecret1!")
        db.session.add_all([admin, staff])
        db.session.commit()

        client = app.test_client()
        _sign_in_user(client, admin.id)

        # Chặn tự đặt lại mật khẩu của chính mình
        client.post("/auth/users", data={
            "action": "reset_password",
            "user_id": admin.id,
            "reset_mode": "auto",
        })
        db.session.refresh(admin)
        assert admin.check_password("AdminSecret1!")
        assert admin.must_change_password is False

        # Chế độ manual từ chối khi xác nhận không khớp
        client.post("/auth/users", data={
            "action": "reset_password",
            "user_id": staff.id,
            "reset_mode": "manual",
            "temp_password": "ManualPass123",
            "confirm_temp_password": "MismatchPass123",
        })
        db.session.refresh(staff)
        assert staff.check_password("OldSecret1!")

        # Chế độ manual hợp lệ
        client.post("/auth/users", data={
            "action": "reset_password",
            "user_id": staff.id,
            "reset_mode": "manual",
            "temp_password": "ManualPass123",
            "confirm_temp_password": "ManualPass123",
        })
        db.session.refresh(staff)
        assert staff.check_password("ManualPass123")
        assert staff.must_change_password is True


def test_pagination_sorting_reports_tabs_and_empty_states(tmp_path):
    # 1. Kiểm tra Empty States trên CSDL rỗng
    empty_app = _make_memory_app(tmp_path / "empty")
    with empty_app.app_context():
        db.create_all()
        admin = User(username="empty_admin", full_name="Trưởng BQT", role=ROLE_ADMIN)
        admin.set_password("EmptyTest1!")
        db.session.add(admin)
        db.session.commit()
        ec = empty_app.test_client()
        _sign_in_user(ec, admin.id)
        for path in [
            "/",
            "/residents/apartments",
            "/residents/vehicles",
            "/residents/temp-residences",
            "/fees/utilities",
            "/fees/periods",
            "/fees/campaigns",
            "/payments/collect",
            "/payments/adjustments",
            "/payments/adjustments?tab=audit",
            "/reports/",
            "/auth/backups",
        ]:
            resp = ec.get(path)
            assert resp.status_code == 200, f"Empty state failed on {path}"
            assert "bm-empty-state" in resp.get_data(as_text=True), f"Missing empty state UI on {path}"

    # 2. Kiểm tra phân trang, sắp xếp và tab báo cáo theo phân quyền
    app = _make_memory_app(tmp_path / "paged")
    with app.app_context():
        db.create_all()
        users = []
        for idx in range(1, 18):
            role = ROLE_ADMIN if idx == 1 else (ROLE_ACCOUNTANT if idx == 2 else (ROLE_TREASURER if idx == 3 else ROLE_STAFF))
            u = User(username=f"user_{idx:02d}", full_name=f"Người dùng {idx:02d}", role=role)
            u.set_password("PagedPass1!")
            users.append(u)
        db.session.add_all(users)
        db.session.flush()

        apts = []
        for idx in range(1, 17):
            apt = Apartment(
                code=f"A{idx:03d}", floor=(idx % 10) + 1, unit_type=UNIT_APARTMENT, area_m2=60.0 + idx,
                current_owner_name=f"Chủ hộ {idx:02d}", owner_name_unsigned=f"chu ho {idx:02d}",
                phone=f"0912000{idx:03d}", status=APT_OCCUPIED,
            )
            apts.append(apt)
        db.session.add_all(apts)
        db.session.flush()

        for idx, apt in enumerate(apts, start=1):
            db.session.add(Vehicle(
                apartment_id=apt.id, vehicle_type=VEHICLE_MOTORBIKE,
                license_plate=f"29B1-{idx:05d}", status=STATUS_ACTIVE, registered_date=date(2026, 1, idx),
            ))
            db.session.add(TempResidence(
                apartment_id=apt.id, type=RES_TEMP_RESIDENCE, full_name=f"Khách {idx:02d}",
                start_date=date(2026, 1, 1), end_date=date(2026, 12, idx), status=STATUS_ACTIVE,
            ))
            db.session.add(UtilityBill(
                apartment_id=apt.id, service_type=UTIL_ELECTRICITY, bill_ref=f"EVN-202612-{idx:03d}",
                period_month="2026-12", due_date=date(2026, 12, 25), amount=100_000 * idx,
            ))
            db.session.add(Payment(
                receipt_no=f"PT-202612-{idx:05d}", apartment_id=apt.id,
                payer_name=apt.current_owner_name, total_amount=50_000 * idx,
                method=METHOD_CASH, collector_id=users[2].id,
            ))
        for m in range(1, 14):
            y = 2025 if m <= 12 else 2026
            mm = m if m <= 12 else 1
            db.session.add(BillingPeriod(period_month=f"{y}-{mm:02d}", due_date=date(y, mm, 28)))
        db.session.commit()

        c = app.test_client()
        _sign_in_user(c, users[0].id)  # ADMIN

        # Phân trang căn hộ (12/trang -> 16 căn = 2 trang) & sắp xếp diện tích giảm dần
        p1 = c.get("/residents/apartments?sort=area&dir=desc&page=1").get_data(as_text=True)
        p2 = c.get("/residents/apartments?sort=area&dir=desc&page=2").get_data(as_text=True)
        assert "A016" in p1 and "A001" not in p1
        assert "A001" in p2

        # Phân trang phương tiện, tạm trú, tiện ích, kỳ thu, phiếu thu, tài khoản
        assert "29B1-00016" in c.get("/residents/vehicles?sort=plate&dir=desc&page=1").get_data(as_text=True)
        assert "29B1-00001" in c.get("/residents/vehicles?sort=plate&dir=desc&page=2").get_data(as_text=True)
        assert "Khách 16" in c.get("/residents/temp-residences?sort=full_name&dir=desc&page=1").get_data(as_text=True)
        assert "EVN-202612-016" in c.get("/fees/utilities?sort=amount&dir=desc&page=1").get_data(as_text=True)
        assert "EVN-202612-001" in c.get("/fees/utilities?sort=amount&dir=desc&page=2").get_data(as_text=True)
        assert "Tháng 01/2026" in c.get("/fees/periods?sort=period&dir=desc&page=1").get_data(as_text=True)
        assert "Tháng 01/2025" in c.get("/fees/periods?sort=period&dir=desc&page=2").get_data(as_text=True)
        assert "PT-202612-00016" in c.get("/payments/adjustments?tab=adjust&sort=amount&dir=desc&pay_page=1").get_data(as_text=True)
        assert "PT-202612-00001" in c.get("/payments/adjustments?tab=adjust&sort=amount&dir=desc&pay_page=2").get_data(as_text=True)
        assert "user_17" in c.get("/auth/users?sort=username&dir=desc&page=1").get_data(as_text=True)
        assert "user_01" in c.get("/auth/users?sort=username&dir=desc&page=2").get_data(as_text=True)

        # Kiểm tra Tab báo cáo theo phân quyền
        admin_rpt = c.get("/reports/?tab=parking").get_data(as_text=True)
        assert 'id="rptParking"' in admin_rpt
        assert 'class="tab-pane fade show active" id="rptParking"' in admin_rpt
        assert 'id="rptResidents"' in admin_rpt

        # Kế toán không có tab Nhân khẩu
        _sign_in_user(c, users[1].id)
        acc_rpt = c.get("/reports/?tab=residents").get_data(as_text=True)
        assert 'id="rptResidents"' not in acc_rpt
        assert 'class="tab-pane fade show active" id="rptOverview"' in acc_rpt

        # Quản lý cư dân chỉ có tab Đóng góp & Nhân khẩu
        _sign_in_user(c, users[3].id)
        staff_rpt = c.get("/reports/?tab=overview").get_data(as_text=True)
        assert 'id="rptOverview"' not in staff_rpt
        assert 'id="rptCampaigns"' in staff_rpt
        assert 'id="rptResidents"' in staff_rpt

        # Thủ quỹ vẫn bị chặn 403
        _sign_in_user(c, users[2].id)
        assert c.get("/reports/").status_code == 403


def test_portable_paths_and_readme_links():
    from app.config import BASE_DIR, Config, _resolve_project_path, _resolve_sqlite_uri

    repo_root = Path(BASE_DIR)
    assert (repo_root / "run.py").is_file()
    assert Path(Config.INSTANCE_DIR) == repo_root / "instance"
    assert Path(Config.DEFAULT_DB_PATH) == repo_root / "instance" / "bluemoon.db"

    # Đường dẫn tương đối trong DATABASE_URL được giải theo BASE_DIR, không phụ thuộc CWD
    rel_uri = _resolve_sqlite_uri("sqlite:///instance/custom_test.db", Config.DEFAULT_DB_PATH)
    assert rel_uri == f"sqlite:///{(repo_root / 'instance' / 'custom_test.db').resolve().as_posix()}"
    assert _resolve_sqlite_uri("sqlite:///:memory:", Config.DEFAULT_DB_PATH) == "sqlite:///:memory:"
    assert Path(_resolve_project_path("instance/sub", "instance")) == repo_root / "instance" / "sub"

    # Không chứa đường dẫn máy cá nhân hoặc mật khẩu văn bản thuần trong README
    readme_text = (repo_root / "README.md").read_text(encoding="utf-8")
    for forbidden in ("C:\\Users\\", "CNPM-Hải-v2", "CNPM-Lợi", "CNPM-web", "BlueMoon2026", "BlueMoon@2026"):
        assert forbidden not in readme_text, f"Unexpected token {forbidden!r} in README.md"

    # Mọi liên kết tương đối trong README.md phải trỏ tới tệp/thư mục tồn tại trong repo
    rel_links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", readme_text)
    assert len(rel_links) >= 5
    for target in rel_links:
        if target.startswith(("http://", "https://", "#")):
            continue
        clean_target = target.split("#", 1)[0]
        assert (repo_root / clean_target).exists(), f"Broken relative link in README.md: {target}"


def test_initial_default_password_first_login_force_change_and_persistence(tmp_path):
    from database.seed import seed

    db_file = tmp_path / "initial_pw.db"
    secret_dir = tmp_path / "initial_secrets"
    cfg = {
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_file.as_posix()}",
        "WTF_CSRF_ENABLED": False,
        "SECRET_KEY": "initial-pw-test-secret",
        "TEMP_SECRET_DIR": str(secret_dir),
    }

    # 1. Khởi tạo dữ liệu mới bằng seed() -> gắn mật khẩu ban đầu BlueMoon2026 + must_change_password=True
    seed(reset=False, app_config=cfg)

    app1 = create_app(cfg)
    with app1.app_context():
        admin = User.query.filter_by(username="admin").one()
        ketoan = User.query.filter_by(username="ketoan").one()
        assert admin.must_change_password is True
        assert ketoan.must_change_password is True
        # Lưu bằng bcrypt với salt rounds >= 10 (hiện dùng 12), không lưu plaintext
        assert admin.password_hash.startswith("$2b$12$")
        assert "BlueMoon2026" not in admin.password_hash
        for log in AuditLog.query.all():
            assert "BlueMoon2026" not in (log.old_value or "")
            assert "BlueMoon2026" not in (log.new_value or "")
            assert "BlueMoon2026" not in (log.reason or "")

        client = app1.test_client()

        # Mật khẩu sai không cho đăng nhập
        bad_login = client.post("/auth/login", data={"username": "admin", "password": "WrongPassword9!"})
        assert bad_login.status_code == 200
        assert "không đúng" in bad_login.get_data(as_text=True)
        with client.session_transaction() as sess:
            assert "user_id" not in sess

        # Lần đầu đăng nhập bằng mật khẩu ban đầu -> bắt buộc chuyển tới màn hình đổi mật khẩu
        ok_first = client.post("/auth/login", data={"username": "admin", "password": "BlueMoon2026"})
        assert ok_first.status_code == 302
        assert "/auth/profile" in ok_first.location
        with client.session_transaction() as sess:
            assert "BlueMoon2026" not in str(sess)

        # Trong trạng thái bắt buộc đổi MK: không vào được các chức năng khác
        for blocked_path in ("/", "/residents/apartments", "/fees/periods", "/reports/", "/auth/users"):
            r = client.get(blocked_path)
            assert r.status_code == 302, f"{blocked_path} should redirect when must_change_password=True"
            assert "/auth/profile" in r.location

        # Không được sửa thông tin cá nhân khi chưa đổi mật khẩu, giao diện ẩn sidebar & chỉ cho đổi MK / đăng xuất
        prof_html = client.get("/auth/profile").get_data(as_text=True)
        assert "Đổi mật khẩu bắt buộc" in prof_html
        assert 'class="bm-sidebar' not in prof_html
        assert "/auth/logout" in prof_html
        assert "BlueMoon2026" not in prof_html

        orig_name = admin.full_name
        client.post("/auth/profile", data={"action": "update_info", "full_name": "Tên Đã Sửa Sớm"})
        db.session.refresh(admin)
        assert admin.full_name == orig_name

        # Kiểm tra chính sách mật khẩu & xác nhận mật khẩu mới bằng tiếng Việt
        for bad_pw_payload, expected_err in [
            ({"old_password": "Wrong123", "new_password": "NewValidPass9!", "confirm_password": "NewValidPass9!"}, "Mật khẩu hiện tại không đúng"),
            ({"old_password": "BlueMoon2026", "new_password": "abc12", "confirm_password": "abc12"}, "từ 8 ký tự trở lên"),
            ({"old_password": "BlueMoon2026", "new_password": "NewValidPass9!", "confirm_password": "KhacPass9!"}, "không khớp"),
            ({"old_password": "BlueMoon2026", "new_password": "BlueMoon2026", "confirm_password": "BlueMoon2026"}, "không được trùng"),
        ]:
            resp = client.post("/auth/profile", data={"action": "change_password", **bad_pw_payload}, follow_redirects=True)
            body = resp.get_data(as_text=True)
            assert expected_err in body
            assert "BlueMoon2026" not in body
        db.session.refresh(admin)
        assert admin.must_change_password is True

        # Có thể đăng xuất trong trạng thái bắt buộc đổi mật khẩu
        out_res = client.post("/auth/logout")
        assert out_res.status_code == 302
        assert "/auth/login" in out_res.location

        # Đăng nhập lại bằng mật khẩu ban đầu và đổi mật khẩu thành công
        client.post("/auth/login", data={"username": "admin", "password": "BlueMoon2026"})
        change_res = client.post("/auth/profile", data={
            "action": "change_password",
            "old_password": "BlueMoon2026",
            "new_password": "AdminNewPass2026!",
            "confirm_password": "AdminNewPass2026!",
        })
        assert change_res.status_code == 302
        assert change_res.location.endswith("/")
        db.session.refresh(admin)
        assert admin.must_change_password is False
        assert admin.password_hash.startswith("$2b$12$")
        assert admin.check_password("AdminNewPass2026!")

        # Cấp tài khoản mới theo luồng mật khẩu ban đầu mặc định -> chỉ tài khoản mới dùng BlueMoon2026, admin không bị đổi
        create_res = client.post("/auth/users", data={
            "action": "create",
            "username": "staff_init",
            "full_name": "Cán bộ Mới",
            "role": ROLE_STAFF,
            "password_mode": "default",
        }, follow_redirects=True)
        create_html = create_res.get_data(as_text=True)
        assert create_res.status_code == 200
        assert "BlueMoon2026" not in create_html
        staff_init = User.query.filter_by(username="staff_init").one()
        assert staff_init.must_change_password is True
        assert staff_init.check_password("BlueMoon2026")
        db.session.refresh(admin)
        assert admin.check_password("AdminNewPass2026!")

    # 2. Chạy lại seed() không Reset & khởi động lại app (create_app mới) -> KHÔNG tự đặt lại mật khẩu và cờ bền vững
    seed(reset=False, app_config=cfg)
    app2 = create_app(cfg)
    with app2.app_context():
        admin_after = User.query.filter_by(username="admin").one()
        assert admin_after.must_change_password is False

        c2 = app2.test_client()
        # Mật khẩu cũ không còn đăng nhập được sau khi đã đổi
        old_fail = c2.post("/auth/login", data={"username": "admin", "password": "BlueMoon2026"})
        assert old_fail.status_code == 200
        with c2.session_transaction() as sess:
            assert "user_id" not in sess

        # Mật khẩu mới đăng nhập bình thường và vào thẳng Dashboard
        new_ok = c2.post("/auth/login", data={"username": "admin", "password": "AdminNewPass2026!"})
        assert new_ok.status_code == 302
        assert new_ok.location.endswith("/")
        assert c2.get("/").status_code == 200

        # Kiểm tra AuditLog tuyệt đối không ghi mật khẩu văn bản thuần
        for log in AuditLog.query.all():
            for raw_pw in ("BlueMoon2026", "AdminNewPass2026!"):
                assert raw_pw not in (log.old_value or "")
                assert raw_pw not in (log.new_value or "")
                assert raw_pw not in (log.reason or "")

