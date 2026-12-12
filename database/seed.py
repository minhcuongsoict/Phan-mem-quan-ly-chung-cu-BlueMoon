"""Nạp dữ liệu mẫu [DEMO] đầy đủ 17 bảng cho hệ thống BlueMoon v2.0.

Chỉ chạy trên CSDL mới/tạm. KHÔNG chạy --reset trên CSDL đang có dữ liệu thật cần giữ.
"""

import argparse
import os
import secrets
import string
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app import create_app
from app.models import (
    APT_OCCUPIED,
    APT_VACANT,
    Apartment,
    BillingPeriod,
    CALC_FIXED,
    CALC_PER_M2,
    Campaign,
    DEFAULT_PARKING_PRICES,
    FeePrice,
    FeeType,
    INV_PAID,
    INV_PARTIAL,
    INV_UNPAID,
    Invoice,
    METHOD_CASH,
    METHOD_TRANSFER,
    OwnerHistory,
    PARKING_FEE_CODES,
    Payment,
    PaymentAllocation,
    RES_PERMANENT,
    RES_TEMP_RESIDENCE,
    ROLE_ACCOUNTANT,
    ROLE_ADMIN,
    ROLE_STAFF,
    ROLE_TREASURER,
    ResidenceChange,
    Resident,
    STATUS_ACTIVE,
    STATUS_INACTIVE,
    TempResidence,
    UNIT_APARTMENT,
    UNIT_KIOT,
    UNIT_PENTHOUSE,
    UNIT_PODIUM,
    UTILITY_FEE_CODES,
    UTIL_ELECTRICITY,
    UTIL_INTERNET,
    UTIL_WATER,
    User,
    UtilityBill,
    VEHICLE_CAR,
    VEHICLE_MOTORBIKE,
    VEHICLE_TYPE_LABELS,
    Vehicle,
    db,
    ensure_v2_fee_types,
)
from app.utils import format_date_vn, format_vnd, log_audit, strip_accents


def _resolve_seed_password(cli_password: str | None) -> tuple[str, bool]:
    raw = (cli_password or os.getenv("SEED_DEFAULT_PASSWORD") or "").strip()
    if raw:
        return raw, False
    alphabet = string.ascii_uppercase + string.ascii_lowercase + string.digits + "!@#$%*?"
    chars = [
        secrets.choice(string.ascii_uppercase),
        secrets.choice(string.ascii_lowercase),
        secrets.choice(string.digits),
        secrets.choice("!@#$%*?"),
    ] + [secrets.choice(alphabet) for _ in range(8)]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars), True


def seed(reset: bool = False, default_password: str | None = None) -> None:
    app = create_app()
    os.makedirs(app.config["INSTANCE_DIR"], exist_ok=True)
    with app.app_context():
        if reset:
            # Xóa file sqlite trực tiếp hoặc drop bảng (vì trigger chặn delete trên audit_logs, drop_all vẫn hoạt động an toàn)
            db.drop_all()
        db.create_all()

        if User.query.first():
            print("CSDL đã có dữ liệu. Dùng --reset để tạo lại từ đầu.")
            return

        initial_password, was_generated = _resolve_seed_password(default_password)
        # 1. Tài khoản 4 vai trò RBAC khởi tạo ban đầu
        users_data = [
            ("admin", "Nguyễn Minh Quân", "0901234001", "admin@bluemoon.vn", ROLE_ADMIN),
            ("ketoan", "Trần Thị Thu Hà", "0901234002", "ketoan@bluemoon.vn", ROLE_ACCOUNTANT),
            ("thuquy", "Lê Hoàng Nam", "0901234003", "thuquy@bluemoon.vn", ROLE_TREASURER),
            ("canbo", "Phạm Lan Anh", "0901234004", "canbo@bluemoon.vn", ROLE_STAFF),
        ]
        users = {}
        for uname, fname, phone, email, role in users_data:
            u = User(username=uname, full_name=fname, phone=phone, email=email, role=role)
            u.set_password(initial_password)
            db.session.add(u)
            users[uname] = u
        db.session.flush()

        # 2. Căn hộ mẫu 30 tầng (Tầng 1 Kiot, 2-5 Đế, 6-29 Nhà ở, 30 Penthouse)
        apts_data = [
            ("K01", 1, UNIT_KIOT, 52.0, "Nguyễn Văn Hùng", "0912000101", APT_OCCUPIED),
            ("K02", 1, UNIT_KIOT, 48.5, "Trần Thị Mai", "0912000102", APT_OCCUPIED),
            ("D0201", 2, UNIT_PODIUM, 120.0, "Công ty TNHH Minh Phát", "0912000201", APT_OCCUPIED),
            ("0601", 6, UNIT_APARTMENT, 78.0, "Lê Văn Dũng", "0912000601", APT_OCCUPIED),
            ("0602", 6, UNIT_APARTMENT, 85.5, "Phạm Thị Hương", "0912000602", APT_OCCUPIED),
            ("0801", 8, UNIT_APARTMENT, 92.0, "Hoàng Minh Tuấn", "0912000801", APT_OCCUPIED),
            ("12A01", 13, UNIT_APARTMENT, 105.0, "Vũ Thị Thanh Hoa", "0912001201", APT_OCCUPIED),
            ("12A05", 13, UNIT_APARTMENT, 85.5, "Đỗ Quang Khải", "0912001205", APT_OCCUPIED),
            ("1501", 15, UNIT_APARTMENT, 78.0, "Bùi Anh Đức", "0912001501", APT_OCCUPIED),
            ("1804", 18, UNIT_APARTMENT, 110.0, "Ngô Thị Ngọc Ánh", "0912001804", APT_OCCUPIED),
            ("2202", 22, UNIT_APARTMENT, 92.0, "Đặng Văn Long", "0912002202", APT_OCCUPIED),
            ("2601", 26, UNIT_APARTMENT, 85.5, "", "", APT_VACANT),
            ("PH01", 30, UNIT_PENTHOUSE, 185.0, "Trịnh Quốc Bảo", "0912003001", APT_OCCUPIED),
        ]
        apartments = {}
        for code, floor, utype, area, owner, phone, status in apts_data:
            apt = Apartment(
                code=code,
                floor=floor,
                unit_type=utype,
                area_m2=area,
                current_owner_name=owner,
                owner_name_unsigned=strip_accents(owner),
                phone=phone,
                status=status,
            )
            db.session.add(apt)
            apartments[code] = apt
        db.session.flush()

        for code, apt in apartments.items():
            if apt.current_owner_name:
                db.session.add(
                    OwnerHistory(
                        apartment_id=apt.id,
                        owner_name=apt.current_owner_name,
                        phone=apt.phone,
                        start_date=date(2024, 1, 15),
                        note="Nhận bàn giao căn hộ",
                        recorded_by=users["canbo"].id,
                    )
                )

        # 3. Nhân khẩu & Biến động & Tạm trú/Tạm vắng mẫu
        sample_residents = [
            ("0601", "Lê Văn Dũng", date(1985, 4, 12), "Nam", "001085001122", "Chủ hộ", True, "Kỹ sư", RES_PERMANENT),
            ("0601", "Nguyễn Thị Lan", date(1988, 9, 20), "Nữ", "001188002233", "Vợ", False, "Kế toán", RES_PERMANENT),
            ("0601", "Lê Minh An", date(2022, 6, 5), "Nam", None, "Con", False, "Trẻ mầm non", RES_PERMANENT),
            ("12A05", "Đỗ Quang Khải", date(1982, 11, 2), "Nam", "001082003344", "Chủ hộ", True, "Giảng viên", RES_PERMANENT),
            ("12A05", "Trần Thu Trang", date(1986, 3, 18), "Nữ", "001186004455", "Vợ", False, "Bác sĩ", RES_PERMANENT),
            ("12A05", "Đỗ Văn Phúc", date(1955, 8, 10), "Nam", "001055009911", "Bố", False, "Hưu trí", RES_PERMANENT),
            ("1501", "Bùi Anh Đức", date(1990, 7, 14), "Nam", "001090005566", "Chủ hộ", True, "Kinh doanh", RES_PERMANENT),
            ("PH01", "Trịnh Quốc Bảo", date(1978, 1, 25), "Nam", "001078006677", "Chủ hộ", True, "Giám đốc", RES_PERMANENT),
            ("0801", "Hoàng Minh Tuấn", date(1991, 5, 9), "Nam", "001091007788", "Chủ hộ", True, "Lập trình viên", RES_PERMANENT),
            ("0801", "Nguyễn Hải Yến", date(1995, 12, 1), "Nữ", "001195008899", "Ở ghép", False, "Nhân viên VP", RES_TEMP_RESIDENCE),
        ]
        for code, fname, dob, gender, cccd, rel, is_own, occ, st in sample_residents:
            r = Resident(
                apartment_id=apartments[code].id,
                full_name=fname,
                dob=dob,
                gender=gender,
                cccd=cccd,
                relationship=rel,
                is_owner=is_own,
                occupation=occ,
                status=st,
            )
            db.session.add(r)
            db.session.flush()
            db.session.add(
                ResidenceChange(
                    resident_id=r.id,
                    apartment_id=apartments[code].id,
                    change_type="Chuyển đến",
                    effective_date=date(2024, 2, 1),
                    note="Đăng ký nhân khẩu ban đầu",
                    recorded_by=users["canbo"].id,
                )
            )

        db.session.add(
            TempResidence(
                apartment_id=apartments["0801"].id,
                type=RES_TEMP_RESIDENCE,
                full_name="Nguyễn Hải Yến",
                cccd="001195008899",
                address="TP. Nam Định, Tỉnh Nam Định",
                destination="Căn hộ 0801 - Chung cư BlueMoon",
                reason="Làm việc tại Hà Nội",
                start_date=date.today() - timedelta(days=175),
                end_date=date.today() + timedelta(days=5),
                status=STATUS_ACTIVE,
                recorded_by=users["canbo"].id,
            )
        )

        # 4. Khoản thu & Đơn giá theo 4 loại căn + 5 khoản thu hệ thống v2
        fee_service = FeeType(name="Phí dịch vụ chung cư", is_mandatory=True, calc_method=CALC_PER_M2)
        fee_mgmt = FeeType(name="Phí quản lý vận hành", is_mandatory=True, calc_method=CALC_PER_M2)
        fee_trash = FeeType(name="Phí vệ sinh môi trường", is_mandatory=True, calc_method=CALC_FIXED)
        db.session.add_all([fee_service, fee_mgmt, fee_trash])
        db.session.flush()
        v2_fees = ensure_v2_fee_types(users["ketoan"].id)

        # 4B. Phương tiện gửi xe mẫu [DEMO]
        sample_vehicles = [
            ("0601", VEHICLE_MOTORBIKE, "29B1-60101", "Honda Vision - Trắng", STATUS_ACTIVE, date(2026, 1, 10), None, "[DEMO] Xe máy chủ hộ"),
            ("0601", VEHICLE_MOTORBIKE, "29B1-60102", "Honda Lead - Đỏ", STATUS_ACTIVE, date(2026, 2, 15), None, "[DEMO] Xe máy thành viên"),
            ("0601", VEHICLE_CAR, "30A-601.01", "Toyota Vios - Bạc", STATUS_ACTIVE, date(2026, 3, 1), None, "[DEMO] Ô tô hầm B1"),
            ("12A05", VEHICLE_MOTORBIKE, "29H1-12501", "Yamaha Grande - Xanh", STATUS_ACTIVE, date(2026, 1, 5), None, "[DEMO] Xe máy"),
            ("12A05", VEHICLE_CAR, "30K-125.05", "Mazda CX-5 - Đen", STATUS_ACTIVE, date(2026, 1, 5), None, "[DEMO] Ô tô"),
            ("1501", VEHICLE_MOTORBIKE, "29D1-15011", "Honda SH - Đen", STATUS_ACTIVE, date(2026, 1, 1), None, "[DEMO] Xe máy"),
            ("1501", VEHICLE_MOTORBIKE, "29D1-15012", "Honda Wave - Xanh", STATUS_INACTIVE, date(2026, 1, 1), date(2026, 11, 15), "[DEMO] Đã bán xe"),
            ("PH01", VEHICLE_CAR, "30E-999.01", "Mercedes GLC - Trắng", STATUS_ACTIVE, date(2026, 1, 1), None, "[DEMO] Ô tô Penthouse"),
            ("0801", VEHICLE_MOTORBIKE, "29C1-08011", "Honda AirBlade - Xám", STATUS_ACTIVE, date(2026, 4, 1), None, "[DEMO] Xe máy"),
        ]
        for code, vtype, plate, brand, st, reg_d, deact_d, note in sample_vehicles:
            db.session.add(
                Vehicle(
                    apartment_id=apartments[code].id,
                    vehicle_type=vtype,
                    license_plate=plate,
                    brand_color=brand,
                    status=st,
                    registered_date=reg_d,
                    deactivated_date=deact_d,
                    note=note,
                    recorded_by=users["canbo"].id,
                )
            )
        db.session.flush()

        prices = [
            (fee_service.id, UNIT_APARTMENT, 5000),
            (fee_service.id, UNIT_KIOT, 8000),
            (fee_service.id, UNIT_PODIUM, 7500),
            (fee_service.id, UNIT_PENTHOUSE, 7000),
            (fee_mgmt.id, UNIT_APARTMENT, 7000),
            (fee_mgmt.id, UNIT_KIOT, 9000),
            (fee_mgmt.id, UNIT_PODIUM, 8500),
            (fee_mgmt.id, UNIT_PENTHOUSE, 8500),
            (fee_trash.id, UNIT_APARTMENT, 30000),
            (fee_trash.id, UNIT_KIOT, 50000),
            (fee_trash.id, UNIT_PODIUM, 60000),
            (fee_trash.id, UNIT_PENTHOUSE, 50000),
        ]
        for fid, utype, price in prices:
            db.session.add(
                FeePrice(
                    fee_type_id=fid,
                    unit_type=utype,
                    unit_price=price,
                    effective_month="2026-01",
                    note="Đơn giá áp dụng đầu năm 2026",
                    updated_by=users["admin"].id,
                )
            )

        # 5. Đợt đóng góp tự nguyện
        camp1 = Campaign(
            name="Quỹ Vì người nghèo 2026",
            description="Ủng hộ các hộ gia đình có hoàn cảnh khó khăn trên địa bàn phường.",
            start_date=date(2026, 11, 1),
            end_date=date(2026, 12, 31),
            status=STATUS_ACTIVE,
        )
        camp2 = Campaign(
            name="Quỹ Biển đảo quê hương",
            description="Đóng góp tự nguyện hướng về Trường Sa.",
            start_date=date(2026, 11, 15),
            end_date=date(2026, 12, 31),
            status=STATUS_ACTIVE,
        )
        db.session.add_all([camp1, camp2])
        db.session.flush()

        # 6. Kỳ thu mẫu: 2026-10 (quá hạn), 2026-11 (quá hạn) và 2026-12 (hiện tại) để có hộ nợ >= 2 kỳ quá hạn!
        bp_10 = BillingPeriod(period_month="2026-10", due_date=date(2026, 10, 31), created_by=users["ketoan"].id)
        bp_11 = BillingPeriod(period_month="2026-11", due_date=date(2026, 11, 30), created_by=users["ketoan"].id)
        bp_12 = BillingPeriod(period_month="2026-12", due_date=date(2026, 12, 31), created_by=users["ketoan"].id)
        db.session.add_all([bp_10, bp_11, bp_12])
        db.session.flush()

        price_map = {(fid, ut): p for fid, ut, p in prices}

        for bp in (bp_10, bp_11, bp_12):
            for apt in apartments.values():
                if apt.status == APT_VACANT:
                    continue
                for ft in (fee_service, fee_mgmt, fee_trash):
                    unit_p = price_map[(ft.id, apt.unit_type)]
                    due = int(round(apt.area_m2 * unit_p)) if ft.calc_method == CALC_PER_M2 else unit_p
                    paid = 0
                    st = INV_UNPAID
                    if bp.period_month in ("2026-10", "2026-11") and apt.code in ("1501", "PH01", "K01", "0601", "D0201"):
                        paid = due
                        st = INV_PAID
                    elif bp.period_month == "2026-10" and apt.code == "12A05":
                        paid = due
                        st = INV_PAID
                    elif bp.period_month == "2026-11" and apt.code == "12A05" and ft.id == fee_service.id:
                        paid = due // 2
                        st = INV_PARTIAL
                    db.session.add(
                        Invoice(
                            billing_period_id=bp.id,
                            apartment_id=apt.id,
                            fee_type_id=ft.id,
                            area_snapshot=apt.area_m2,
                            unit_price_snapshot=unit_p,
                            amount_due=due,
                            amount_paid=paid,
                            status=st,
                        )
                    )
        db.session.flush()

        # 6B. Phí gửi xe theo kỳ & Hóa đơn Điện / Nước / Internet mẫu [DEMO]
        for bp in (bp_11, bp_12):
            for code in ("0601", "12A05", "1501", "PH01", "0801"):
                apt = apartments[code]
                eff_v = [v for v in apt.vehicles.all() if v.is_effective_for_period(bp.period_month)]
                for vtype in (VEHICLE_MOTORBIKE, VEHICLE_CAR):
                    matched_v = [v for v in eff_v if v.vehicle_type == vtype]
                    if not matched_v:
                        continue
                    qty = len(matched_v)
                    unit_p = DEFAULT_PARKING_PRICES[vtype]
                    due = qty * unit_p
                    paid = due if (bp.period_month == "2026-11" and code in ("1501", "PH01", "0601")) else 0
                    st = INV_PAID if paid == due else INV_UNPAID
                    plates = ", ".join(v.license_plate for v in matched_v)
                    db.session.add(
                        Invoice(
                            billing_period_id=bp.id,
                            apartment_id=apt.id,
                            fee_type_id=v2_fees[PARKING_FEE_CODES[vtype]].id,
                            area_snapshot=0.0,
                            quantity_snapshot=qty,
                            unit_price_snapshot=unit_p,
                            description_snapshot=f"{qty} {VEHICLE_TYPE_LABELS[vtype].lower()} × {format_vnd(unit_p)} (BS: {plates})",
                            amount_due=due,
                            amount_paid=paid,
                            status=st,
                        )
                    )

        sample_utilities = [
            (bp_11, "1501", UTIL_ELECTRICITY, "EVN Hà Nội", "EVN-202611-1501", date(2026, 11, 25), 780_000, True),
            (bp_11, "1501", UTIL_WATER, "Nước sạch Hà Đông", "NS-202611-1501", date(2026, 11, 25), 145_000, True),
            (bp_11, "1501", UTIL_INTERNET, "FPT Telecom", "FPT-202611-1501", date(2026, 11, 25), 220_000, True),
            (bp_12, "0601", UTIL_ELECTRICITY, "EVN Hà Nội", "EVN-202612-0601", date(2026, 12, 25), 920_000, False),
            (bp_12, "0601", UTIL_WATER, "Nước sạch Hà Đông", "NS-202612-0601", date(2026, 12, 25), 160_000, False),
            (bp_12, "0601", UTIL_INTERNET, "VNPT Hà Nội", "VNPT-202612-0601", date(2026, 12, 25), 250_000, False),
            (bp_12, "12A05", UTIL_ELECTRICITY, "EVN Hà Nội", "EVN-202612-12A05", date(2026, 12, 25), 1_150_000, False),
            (bp_12, "12A05", UTIL_WATER, "Nước sạch Hà Đông", "NS-202612-12A05", date(2026, 12, 25), 190_000, False),
            (bp_12, "12A05", UTIL_INTERNET, "Viettel Telecom", "VT-202612-12A05", date(2026, 12, 25), 240_000, False),
        ]
        for bp, code, stype, provider, ref, due_d, amt, is_paid in sample_utilities:
            apt = apartments[code]
            bill = UtilityBill(
                apartment_id=apt.id,
                billing_period_id=bp.id,
                service_type=stype,
                provider_name=provider,
                bill_ref=ref,
                period_month=bp.period_month,
                due_date=due_d,
                amount=amt,
                status=INV_PAID if is_paid else INV_UNPAID,
                note="[DEMO] Hóa đơn thu hộ nhà cung cấp",
                created_by=users["ketoan"].id,
                updated_by=users["ketoan"].id,
            )
            db.session.add(bill)
            db.session.flush()
            db.session.add(
                Invoice(
                    billing_period_id=bp.id,
                    apartment_id=apt.id,
                    fee_type_id=v2_fees[UTILITY_FEE_CODES[stype]].id,
                    utility_bill_id=bill.id,
                    area_snapshot=0.0,
                    quantity_snapshot=1,
                    unit_price_snapshot=amt,
                    description_snapshot=f"Mã HĐ: {ref} · {provider} · Hạn: {format_date_vn(due_d)}",
                    amount_due=amt,
                    amount_paid=amt if is_paid else 0,
                    status=INV_PAID if is_paid else INV_UNPAID,
                )
            )
        db.session.flush()

        # Tạo phiếu thu mẫu cho 1501 (đã đóng đủ 2026-11 gồm phí căn hộ + gửi xe + điện/nước/Internet)
        invs_1501 = Invoice.query.filter_by(apartment_id=apartments["1501"].id, billing_period_id=bp_11.id).all()
        total_1501 = sum(i.amount_due for i in invs_1501)
        pay1 = Payment(
            receipt_no="PT-202611-00001",
            apartment_id=apartments["1501"].id,
            payer_name=apartments["1501"].current_owner_name,
            total_amount=total_1501,
            remaining_debt_snapshot=apartments["1501"].total_debt,
            method=METHOD_TRANSFER,
            bank_ref="VCB-88991122",
            collector_id=users["thuquy"].id,
            note="Thu đủ kỳ tháng 11/2026",
        )
        db.session.add(pay1)
        db.session.flush()
        for inv in invs_1501:
            db.session.add(
                PaymentAllocation(payment_id=pay1.id, invoice_id=inv.id, allocated_amount=inv.amount_due)
            )

        # Tạo khoản đóng góp tự nguyện mẫu
        pay_camp = Payment(
            receipt_no="PT-202612-00001",
            apartment_id=apartments["0601"].id,
            payer_name=apartments["0601"].current_owner_name,
            total_amount=500000,
            remaining_debt_snapshot=apartments["0601"].total_debt,
            method=METHOD_CASH,
            collector_id=users["thuquy"].id,
            note="Đóng góp Quỹ Vì người nghèo",
        )
        db.session.add(pay_camp)
        db.session.flush()
        db.session.add(PaymentAllocation(payment_id=pay_camp.id, campaign_id=camp1.id, allocated_amount=500000))

        log_audit(
            users["admin"].id,
            "SEED_DATABASE",
            "system",
            reason="Khởi tạo dữ liệu mẫu [DEMO] hệ thống BlueMoon v2.0",
        )
        db.session.commit()
        print("Đã nạp dữ liệu mẫu [DEMO] BlueMoon v2.0 thành công!")
        if was_generated:
            print("Đã tự sinh mật khẩu khởi tạo cục bộ cho 4 tài khoản vai trò (vui lòng đổi ngay sau khi đăng nhập).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="Xóa toàn bộ bảng cũ và tạo lại")
    parser.add_argument("--password", default=None, help="Mật khẩu khởi tạo (hoặc dùng biến môi trường SEED_DEFAULT_PASSWORD)")
    args = parser.parse_args()
    seed(reset=args.reset, default_password=args.password)
