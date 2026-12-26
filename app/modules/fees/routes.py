"""Phân hệ Khoản thu, Đơn giá hiệu lực, Kỳ thu tháng, Thông báo phí Mẫu 01 & Đợt đóng góp (SCR-06, 07, 09).

Theo Ma trận Bất kiêm nhiệm thực tế:
- Kế toán (ROLE_ACCOUNTANT): Chịu trách nhiệm chính thiết lập khoản thu, đơn giá và phát hành kỳ thu tháng.
- Trưởng BQT (ROLE_ADMIN): Xem giám sát khoản thu/kỳ thu/thông báo phí; Mở/Đóng và Gia hạn đợt đóng góp tự nguyện.
- Thủ quỹ (ROLE_TREASURER): Chỉ xem danh sách đợt đóng góp đang mở để thu tiền tại quầy.
"""

from datetime import date
import re
from flask import abort, flash, redirect, render_template, request, url_for
from app.decorators import get_current_user, role_required
from app.models import (
    APT_OCCUPIED,
    Apartment,
    BillingPeriod,
    CALC_FIXED,
    CALC_PER_M2,
    CALC_PER_VEHICLE,
    CALC_UTILITY_BILL,
    CALC_VOLUNTARY,
    Campaign,
    DEFAULT_PARKING_PRICES,
    FeePrice,
    FeeType,
    INV_PARTIAL,
    INV_UNPAID,
    Invoice,
    PARKING_FEE_CODES,
    PARKING_UNIT_ALL,
    PaymentAllocation,
    ROLE_ACCOUNTANT,
    ROLE_ADMIN,
    ROLE_TREASURER,
    STATUS_ACTIVE,
    STATUS_CLOSED,
    UNIT_TYPE_LABELS,
    UTILITY_FEE_CODES,
    UTILITY_SERVICE_LABELS,
    UtilityBill,
    VEHICLE_CAR,
    VEHICLE_MOTORBIKE,
    VEHICLE_TYPE_LABELS,
    Vehicle,
    db,
    ensure_v2_fee_types,
)
from app.modules.fees import fees_bp
from app.utils import (
    format_date_vn,
    format_vnd,
    log_audit,
    paginate_items,
    parse_date,
    parse_int,
    sort_items,
    strip_accents,
    summarize_campaign_allocations,
)

PERIOD_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _resolve_parking_price(fee_type_id: int, period_month: str, vehicle_type: str) -> int:
    """Tra cứu đơn giá gửi xe hiệu lực cho kỳ period_month (fallback về đơn giá mặc định v2)."""
    price_obj = (
        FeePrice.query.filter(
            FeePrice.fee_type_id == fee_type_id,
            FeePrice.effective_month <= period_month,
        )
        .order_by(FeePrice.effective_month.desc(), FeePrice.id.desc())
        .first()
    )
    if price_obj:
        return price_obj.unit_price
    return DEFAULT_PARKING_PRICES[vehicle_type]


def _build_utility_description(bill: UtilityBill) -> str:
    parts = [f"Mã HĐ: {bill.bill_ref}"]
    if bill.provider_name:
        parts.append(bill.provider_name)
    parts.append(f"Hạn: {format_date_vn(bill.due_date)}")
    return " · ".join(parts)[:255]


def _sync_utility_bill_invoice(bill: UtilityBill, bp: BillingPeriod, v2_fees: dict[str, FeeType]) -> Invoice:
    """Liên kết và đồng bộ hóa đơn tiện ích với dòng Invoice tương ứng trong kỳ thu."""
    ft = v2_fees[UTILITY_FEE_CODES[bill.service_type]]
    desc = _build_utility_description(bill)
    bill.billing_period_id = bp.id

    inv = bill.invoice
    if inv is not None:
        inv.billing_period_id = bp.id
        inv.apartment_id = bill.apartment_id
        inv.fee_type_id = ft.id
        inv.quantity_snapshot = 1
        inv.unit_price_snapshot = bill.amount
        inv.description_snapshot = desc
        inv.amount_due = bill.amount
        inv.version += 1
        inv.refresh_status()
        return inv

    inv = Invoice(
        billing_period_id=bp.id,
        apartment_id=bill.apartment_id,
        owner_history_id=bill.owner_history_id or (bill.apartment.active_owner_history_id if bill.apartment else None),
        fee_type_id=ft.id,
        utility_bill_id=bill.id,
        area_snapshot=0.0,
        quantity_snapshot=1,
        unit_price_snapshot=bill.amount,
        description_snapshot=desc,
        amount_due=bill.amount,
        amount_paid=0,
        status=INV_UNPAID,
    )
    db.session.add(inv)
    return inv


@fees_bp.route("/types", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def fee_types():
    user = get_current_user()
    can_edit_fees = user.role == ROLE_ACCOUNTANT

    if request.method == "POST":
        if not can_edit_fees:
            log_audit(user.id, "ACCESS_DENIED", "fee_types", reason="Chỉ Kế toán BQT được thiết lập/sửa khoản thu & đơn giá")
            db.session.commit()
            abort(403)

        action = request.form.get("action")
        if action == "create_type":
            name = request.form.get("name", "").strip()
            nature = request.form.get("nature", "MANDATORY")
            is_mandatory = nature == "MANDATORY"
            calc_method = CALC_VOLUNTARY if not is_mandatory else request.form.get("calc_method", CALC_PER_M2)
            default_price = parse_int(request.form.get("default_price"), 0) if not is_mandatory else parse_int(request.form.get("default_price"))
            eff_month = request.form.get("effective_month", date.today().strftime("%Y-%m")).strip()
            description = request.form.get("description", "").strip()

            if not is_mandatory:
                flash("Khoản đóng góp tự nguyện được quản lý tại mục Đóng góp tự nguyện.", "warning")
            elif not name:
                flash("Tên khoản thu không được để trống.", "danger")
            elif FeeType.query.filter_by(name=name).first():
                flash("Khoản thu đã tồn tại.", "danger")
            elif is_mandatory and (default_price is None or default_price <= 0):
                flash("Khoản thu bắt buộc phải có đơn giá nguyên dương (> 0 VNĐ).", "danger")
            elif is_mandatory and not PERIOD_MONTH_RE.match(eff_month):
                flash("Kỳ hiệu lực phải có định dạng YYYY-MM.", "danger")
            else:
                ft = FeeType(
                    name=name,
                    is_mandatory=is_mandatory,
                    calc_method=calc_method if calc_method in (CALC_PER_M2, CALC_FIXED, CALC_VOLUNTARY) else CALC_PER_M2,
                    description=description,
                    status=STATUS_ACTIVE,
                )
                db.session.add(ft)
                db.session.flush()
                if is_mandatory:
                    for utype in UNIT_TYPE_LABELS.keys():
                        db.session.add(
                            FeePrice(
                                fee_type_id=ft.id,
                                unit_type=utype,
                                unit_price=default_price,
                                effective_month=eff_month,
                                note="Đơn giá khởi tạo",
                                updated_by=user.id,
                            )
                        )
                log_audit(
                    user.id,
                    "CREATE_FEE_TYPE",
                    "fee_types",
                    ft.id,
                    new_value=f"{name} ({'Bắt buộc' if is_mandatory else 'Tự nguyện'})",
                )
                db.session.commit()
                flash(f"Đã tạo khoản thu '{name}'.", "success")

        elif action == "update_price":
            ft_id = parse_int(request.form.get("fee_type_id"), 0)
            ft = db.get_or_404(FeeType, ft_id)
            unit_type = request.form.get("unit_type", "")
            unit_price = parse_int(request.form.get("unit_price"))
            eff_month = request.form.get("effective_month", "").strip()
            note = request.form.get("note", "").strip()

            latest_bp = BillingPeriod.query.order_by(BillingPeriod.period_month.desc()).first()
            already_issued = BillingPeriod.query.filter_by(period_month=eff_month).first()

            if ft.calc_method == CALC_UTILITY_BILL:
                flash("Khoản thu tiện ích tính theo số tiền trên hóa đơn nhà cung cấp, không áp đơn giá cố định.", "warning")
            elif unit_price is None or unit_price <= 0:
                flash("Đơn giá bắt buộc phải là số nguyên lớn hơn 0 VNĐ.", "danger")
            elif not PERIOD_MONTH_RE.match(eff_month):
                flash("Kỳ bắt đầu hiệu lực phải có định dạng YYYY-MM.", "danger")
            elif already_issued or (latest_bp and eff_month <= latest_bp.period_month):
                flash(
                    f"Từ chối: Kỳ {eff_month} đã được phát hành (kỳ mới nhất: {latest_bp.period_month}). Chỉ được đặt hiệu lực từ kỳ chưa tạo!",
                    "danger",
                )
            elif ft.calc_method == CALC_PER_VEHICLE:
                prev_price = ft.prices.first()
                old_val = f"{prev_price.unit_price}đ (từ {prev_price.effective_month})" if prev_price else ""
                db.session.add(
                    FeePrice(
                        fee_type_id=ft.id,
                        unit_type=PARKING_UNIT_ALL,
                        unit_price=unit_price,
                        effective_month=eff_month,
                        note=note,
                        updated_by=user.id,
                    )
                )
                log_audit(
                    user.id,
                    "UPDATE_FEE_PRICE",
                    "fee_prices",
                    ft.id,
                    old_value=old_val,
                    new_value=f"{ft.name}: {unit_price}đ/xe/tháng (hiệu lực từ {eff_month})",
                    reason=note,
                )
                db.session.commit()
                flash(f"Đã cập nhật đơn giá '{ft.name}' thành {format_vnd(unit_price)}/xe/tháng từ kỳ {eff_month} (kỳ cũ không đổi).", "success")
            else:
                target_units = list(UNIT_TYPE_LABELS.keys()) if unit_type == "ALL" else [unit_type]
                target_units = [ut for ut in target_units if ut in UNIT_TYPE_LABELS]
                if not target_units:
                    flash("Loại căn hộ áp dụng không hợp lệ.", "danger")
                else:
                    for ut in target_units:
                        db.session.add(
                            FeePrice(
                                fee_type_id=ft.id,
                                unit_type=ut,
                                unit_price=unit_price,
                                effective_month=eff_month,
                                note=note,
                                updated_by=user.id,
                            )
                        )
                    log_audit(
                        user.id,
                        "UPDATE_FEE_PRICE",
                        "fee_prices",
                        ft.id,
                        new_value=f"{unit_type}: {unit_price}đ (hiệu lực từ {eff_month})",
                        reason=note,
                    )
                    db.session.commit()
                    flash(f"Đã cập nhật đơn giá mới có hiệu lực từ kỳ {eff_month}.", "success")

        elif action == "close_type":
            ft_id = parse_int(request.form.get("fee_type_id"), 0)
            ft = db.get_or_404(FeeType, ft_id)
            old_st = ft.status
            ft.status = STATUS_CLOSED if ft.status == STATUS_ACTIVE else STATUS_ACTIVE
            log_audit(user.id, "TOGGLE_FEE_TYPE", "fee_types", ft.id, old_value=old_st, new_value=ft.status)
            db.session.commit()
            flash(f"Đã chuyển trạng thái khoản thu '{ft.name}' sang {ft.status}.", "success")

        elif action == "delete_type":
            ft_id = parse_int(request.form.get("fee_type_id"), 0)
            ft = db.get_or_404(FeeType, ft_id)
            if ft.is_system_v2:
                flash(
                    f"Không thể xóa khoản thu hệ thống '{ft.name}'. Vui lòng dùng 'Đóng khoản thu' nếu ngừng áp dụng.",
                    "danger",
                )
            elif ft.has_transactions:
                flash(
                    f"Không thể xóa cứng khoản thu '{ft.name}' vì đã phát sinh kỳ thu / giao dịch. Vui lòng chọn 'Đóng khoản thu' để ngừng thu!",
                    "danger",
                )
            else:
                fname = ft.name
                fid = ft.id
                db.session.delete(ft)
                log_audit(user.id, "DELETE_FEE_TYPE", "fee_types", fid, old_value=fname, reason="Xóa khoản thu chưa dùng")
                db.session.commit()
                flash(f"Đã xóa khoản thu '{fname}'.", "success")

        return redirect(url_for("fees.fee_types"))

    ensure_v2_fee_types(user.id)
    db.session.commit()

    types = FeeType.query.order_by(FeeType.id.asc()).all()
    latest_prices = {}
    price_histories = {}
    for ft in types:
        latest_prices[ft.id] = {}
        price_histories[ft.id] = ft.prices.limit(20).all()
        if ft.calc_method == CALC_PER_VEHICLE:
            p = ft.prices.first()
            latest_prices[ft.id][PARKING_UNIT_ALL] = p.unit_price if p else 0
        else:
            for ut in UNIT_TYPE_LABELS.keys():
                p = (
                    FeePrice.query.filter_by(fee_type_id=ft.id, unit_type=ut)
                    .order_by(FeePrice.effective_month.desc(), FeePrice.id.desc())
                    .first()
                )
                latest_prices[ft.id][ut] = p.unit_price if p else 0

    latest_bp = BillingPeriod.query.order_by(BillingPeriod.period_month.desc()).first()
    next_month_hint = "2027-01"
    if latest_bp and PERIOD_MONTH_RE.match(latest_bp.period_month):
        y, m = [int(x) for x in latest_bp.period_month.split("-")]
        next_month_hint = f"{y + 1}-01" if m == 12 else f"{y}-{m + 1:02d}"

    return render_template(
        "fees/fee_types.html",
        fee_types=types,
        latest_prices=latest_prices,
        price_histories=price_histories,
        unit_types=UNIT_TYPE_LABELS,
        next_month_hint=next_month_hint,
        can_edit_fees=can_edit_fees,
    )


@fees_bp.route("/periods", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def billing_periods():
    user = get_current_user()
    can_edit_fees = user.role == ROLE_ACCOUNTANT

    if request.method == "POST":
        if not can_edit_fees:
            log_audit(user.id, "ACCESS_DENIED", "billing_periods", reason="Chỉ Kế toán BQT được phát hành kỳ thu tháng")
            db.session.commit()
            abort(403)

        if request.form.get("action") == "delete_period":
            period_id = parse_int(request.form.get("period_id"), 0)
            bp = db.get_or_404(BillingPeriod, period_id)
            period_invoices = bp.invoices.all()
            invoice_ids = [inv.id for inv in period_invoices]
            has_payment = bool(invoice_ids) and (
                db.session.query(PaymentAllocation.id)
                .filter(PaymentAllocation.invoice_id.in_(invoice_ids))
                .first()
                is not None
            )
            if has_payment:
                flash(
                    "Không thể xóa kỳ thu đã phát sinh thu tiền. Hãy dùng Điều chỉnh phiếu thu nếu cần.",
                    "danger",
                )
                return redirect(url_for("fees.billing_periods"))
            # Gỡ liên kết hóa đơn tiện ích về kỳ này để có thể gộp lại khi phát hành kỳ sau
            for bill in UtilityBill.query.filter_by(billing_period_id=bp.id).all():
                bill.billing_period_id = None
            removed = len(period_invoices)
            pm = bp.period_month
            for inv in period_invoices:
                db.session.delete(inv)
            db.session.delete(bp)
            log_audit(
                user.id,
                "DELETE_BILLING_PERIOD",
                "billing_periods",
                period_id,
                old_value=f"{pm} ({removed} hóa đơn)",
                reason="Xóa kỳ thu chưa phát sinh thu tiền",
            )
            db.session.commit()
            flash(f"Đã xóa kỳ thu {pm} cùng {removed} hóa đơn (kỳ chưa phát sinh thu tiền).", "success")
            return redirect(url_for("fees.billing_periods"))

        period_month = request.form.get("period_month", "").strip()
        due_date = parse_date(request.form.get("due_date"))

        if not PERIOD_MONTH_RE.match(period_month) or due_date is None:
            flash("Vui lòng chọn tháng thu (YYYY-MM) và hạn nộp hợp lệ.", "danger")
        elif BillingPeriod.query.filter_by(period_month=period_month).first():
            flash(f"Kỳ thu {period_month} đã tồn tại.", "danger")
        else:
            bp = BillingPeriod(period_month=period_month, due_date=due_date, created_by=user.id)
            db.session.add(bp)
            db.session.flush()

            v2_fees = ensure_v2_fee_types(user.id)

            active_standard_fees = FeeType.query.filter(
                FeeType.is_mandatory.is_(True),
                FeeType.status == STATUS_ACTIVE,
                FeeType.calc_method.in_([CALC_PER_M2, CALC_FIXED]),
            ).all()
            occupied_apts = Apartment.query.filter_by(status=APT_OCCUPIED).all()

            std_count = 0
            parking_count = 0
            util_count = 0
            skipped_m2_apts = set()
            for apt in occupied_apts:
                has_valid_area = bool(apt.area_m2 and apt.area_m2 > 0)
                for ft in active_standard_fees:
                    if ft.calc_method == CALC_PER_M2 and not has_valid_area:
                        skipped_m2_apts.add(apt.code)
                        continue

                    price_obj = (
                        FeePrice.query.filter(
                            FeePrice.fee_type_id == ft.id,
                            FeePrice.unit_type == apt.unit_type,
                            FeePrice.effective_month <= period_month,
                        )
                        .order_by(FeePrice.effective_month.desc(), FeePrice.id.desc())
                        .first()
                    )
                    if not price_obj:
                        continue
                    amount_due = (
                        int(round(apt.area_m2 * price_obj.unit_price))
                        if ft.calc_method == CALC_PER_M2
                        else price_obj.unit_price
                    )
                    if amount_due <= 0:
                        continue
                    db.session.add(
                        Invoice(
                            billing_period_id=bp.id,
                            apartment_id=apt.id,
                            owner_history_id=apt.active_owner_history_id,
                            fee_type_id=ft.id,
                            area_snapshot=apt.area_m2 if has_valid_area else 0.0,
                            quantity_snapshot=1 if ft.calc_method == CALC_FIXED else 0,
                            unit_price_snapshot=price_obj.unit_price,
                            amount_due=amount_due,
                            amount_paid=0,
                            status=INV_UNPAID,
                        )
                    )
                    std_count += 1

            # Tính phí gửi xe hằng tháng theo phương tiện còn hiệu lực trong kỳ (snapshot số lượng, đơn giá, thành tiền)
            apts_with_vehicles = {v.apartment_id for v in Vehicle.query.all()}
            parking_candidate_ids = {a.id for a in occupied_apts} | apts_with_vehicles
            if parking_candidate_ids:
                parking_apts = Apartment.query.filter(Apartment.id.in_(parking_candidate_ids)).all()
                for apt in parking_apts:
                    eff_vehicles = [
                        v for v in apt.vehicles.all() if v.is_effective_for_period(period_month)
                    ]
                    if not eff_vehicles:
                        continue
                    for vtype in (VEHICLE_MOTORBIKE, VEHICLE_CAR):
                        ft_park = v2_fees[PARKING_FEE_CODES[vtype]]
                        if ft_park.status != STATUS_ACTIVE:
                            continue
                        matched_v = [v for v in eff_vehicles if v.vehicle_type == vtype]
                        if not matched_v:
                            continue
                        qty = len(matched_v)
                        unit_p = _resolve_parking_price(ft_park.id, period_month, vtype)
                        amount_due = qty * unit_p
                        if amount_due <= 0:
                            continue
                        plates = ", ".join(v.license_plate for v in matched_v)
                        desc = f"{qty} {VEHICLE_TYPE_LABELS[vtype].lower()} × {format_vnd(unit_p)} (BS: {plates})"
                        db.session.add(
                            Invoice(
                                billing_period_id=bp.id,
                                apartment_id=apt.id,
                                owner_history_id=apt.active_owner_history_id,
                                fee_type_id=ft_park.id,
                                area_snapshot=0.0,
                                quantity_snapshot=qty,
                                unit_price_snapshot=unit_p,
                                description_snapshot=desc[:255],
                                amount_due=amount_due,
                                amount_paid=0,
                                status=INV_UNPAID,
                            )
                        )
                        parking_count += 1

            # Gộp các hóa đơn điện, nước, Internet đã nhập trước cho kỳ này vào bảng kê
            pending_bills = UtilityBill.query.filter_by(period_month=period_month).all()
            for bill in pending_bills:
                if bill.invoice is None:
                    _sync_utility_bill_invoice(bill, bp, v2_fees)
                    util_count += 1

            total_count = std_count + parking_count + util_count
            log_audit(
                user.id,
                "CREATE_BILLING_PERIOD",
                "billing_periods",
                bp.id,
                new_value=f"{period_month} ({total_count} khoản: {std_count} căn hộ, {parking_count} gửi xe, {util_count} tiện ích)",
            )
            db.session.commit()
            if skipped_m2_apts:
                flash(
                    f"Cảnh báo: Căn hộ thiếu diện tích ({', '.join(sorted(skipped_m2_apts))}) đã được bỏ qua các khoản tính theo m² (vẫn tính khoản cố định theo hộ).",
                    "warning",
                )
            flash(
                f"Đã phát hành kỳ thu {period_month} ({std_count} phí căn hộ, {parking_count} phí gửi xe, {util_count} hóa đơn tiện ích).",
                "success",
            )
        return redirect(url_for("fees.billing_periods"))

    sort_key = request.args.get("sort", "period").strip()
    sort_dir = request.args.get("dir", "desc").strip()
    page = parse_int(request.args.get("page"), 1) or 1

    periods = BillingPeriod.query.order_by(BillingPeriod.period_month.desc()).all()
    period_stats = []
    for bp in periods:
        invs = bp.invoices.all()
        std_due = sum(i.amount_due for i in invs if i.fee_type.fee_category == "STANDARD")
        parking_due = sum(i.amount_due for i in invs if i.fee_type.fee_category == "PARKING")
        utility_due = sum(i.amount_due for i in invs if i.fee_type.fee_category == "UTILITY")
        total_due = sum(i.amount_due for i in invs)
        total_paid = sum(i.amount_paid for i in invs)
        apt_count = len({i.apartment_id for i in invs})
        period_stats.append(
            {
                "period": bp,
                "apt_count": apt_count,
                "invoice_count": len(invs),
                "standard_due": std_due,
                "parking_due": parking_due,
                "utility_due": utility_due,
                "total_due": total_due,
                "total_paid": total_paid,
                "remaining": max(0, total_due - total_paid),
            }
        )
    sorted_stats, active_sort, active_dir = sort_items(
        period_stats,
        sort_key,
        sort_dir,
        {
            "period": lambda r: r["period"].period_month,
            "due_date": lambda r: r["period"].due_date,
            "total_due": lambda r: r["total_due"],
            "remaining": lambda r: r["remaining"],
        },
        default_sort="period",
        default_dir="desc",
    )
    pagination = paginate_items(sorted_stats, page=page, per_page=12)
    return render_template(
        "fees/billing_periods.html",
        period_stats=pagination["items"],
        pagination=pagination,
        sort_key=active_sort,
        sort_dir=active_dir,
        can_edit_fees=can_edit_fees,
    )


@fees_bp.route("/utilities", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def utilities():
    """Quản lý hóa đơn Điện, Nước và Internet thu hộ hằng tháng (v2.0).

    - Kế toán (ROLE_ACCOUNTANT): Nhập, cập nhật, xóa (nếu chưa thu) hóa đơn theo hộ và kỳ.
    - Trưởng BQT (ROLE_ADMIN): Chỉ xem giám sát.
    - Thủ quỹ & Quản lý Cư dân: Bị chặn (403).
    """
    user = get_current_user()
    can_edit_fees = user.role == ROLE_ACCOUNTANT

    if request.method == "POST":
        if not can_edit_fees:
            log_audit(
                user.id,
                "ACCESS_DENIED",
                "utility_bills",
                reason="Chỉ Kế toán BQT được nhập hoặc cập nhật hóa đơn điện, nước, Internet",
            )
            db.session.commit()
            abort(403)

        action = request.form.get("action", "")
        if action == "create":
            apt_id = parse_int(request.form.get("apartment_id"), 0)
            service_type = request.form.get("service_type", "").strip().upper()
            period_month = request.form.get("period_month", "").strip()
            provider_name = request.form.get("provider_name", "").strip()
            bill_ref = request.form.get("bill_ref", "").strip().upper()
            due_date = parse_date(request.form.get("due_date"))
            amount = parse_int(request.form.get("amount"))
            note = request.form.get("note", "").strip()

            apt = db.session.get(Apartment, apt_id) if apt_id else None
            if not apt:
                flash("Thiếu dữ liệu: Vui lòng chọn căn hộ hợp lệ.", "danger")
            elif service_type not in UTILITY_SERVICE_LABELS:
                flash("Thiếu/sai dữ liệu: Loại dịch vụ phải là Điện, Nước hoặc Internet.", "danger")
            elif not PERIOD_MONTH_RE.match(period_month):
                flash("Thiếu/sai dữ liệu: Kỳ hóa đơn phải có định dạng YYYY-MM.", "danger")
            elif not bill_ref:
                flash("Thiếu dữ liệu: Mã hóa đơn / mã tham chiếu nhà cung cấp là bắt buộc.", "danger")
            elif due_date is None:
                flash("Thiếu/sai dữ liệu: Ngày đến hạn không hợp lệ.", "danger")
            elif amount is None or amount <= 0:
                flash("Số tiền hóa đơn không hợp lệ (phải là số nguyên dương > 0 VNĐ).", "danger")
            elif UtilityBill.query.filter_by(
                apartment_id=apt.id, service_type=service_type, period_month=period_month
            ).first():
                flash(
                    f"Trùng hóa đơn: Căn {apt.code} đã có hóa đơn {UTILITY_SERVICE_LABELS[service_type]} cho kỳ {period_month}.",
                    "danger",
                )
            elif UtilityBill.query.filter_by(service_type=service_type, bill_ref=bill_ref).first():
                flash(
                    f"Trùng mã hóa đơn: Mã tham chiếu '{bill_ref}' đã tồn tại cho dịch vụ {UTILITY_SERVICE_LABELS[service_type]}.",
                    "danger",
                )
            else:
                bill = UtilityBill(
                    apartment_id=apt.id,
                    owner_history_id=apt.active_owner_history_id,
                    service_type=service_type,
                    provider_name=provider_name,
                    bill_ref=bill_ref,
                    period_month=period_month,
                    due_date=due_date,
                    amount=amount,
                    status=INV_UNPAID,
                    note=note,
                    created_by=user.id,
                    updated_by=user.id,
                )
                db.session.add(bill)
                db.session.flush()

                bp = BillingPeriod.query.filter_by(period_month=period_month).first()
                if bp:
                    v2_fees = ensure_v2_fee_types(user.id)
                    _sync_utility_bill_invoice(bill, bp, v2_fees)

                log_audit(
                    user.id,
                    "CREATE_UTILITY_BILL",
                    "utility_bills",
                    bill.id,
                    new_value=f"{apt.code} · {bill.service_label} · {period_month} · HĐ {bill_ref} · {amount}đ (hạn {due_date})",
                    reason=note,
                )
                db.session.commit()
                sync_msg = " và đã tự động gộp vào bảng kê kỳ thu." if bp else " (sẽ tự động gộp khi phát hành kỳ thu)."
                flash(f"Đã lưu hóa đơn {bill.service_label} ({bill_ref}) cho căn {apt.code}{sync_msg}", "success")

        elif action == "edit":
            bill_id = parse_int(request.form.get("bill_id"), 0)
            bill = db.get_or_404(UtilityBill, bill_id)

            if bill.status != INV_UNPAID or (bill.invoice and bill.invoice.amount_paid > 0):
                flash(
                    f"Không thể cập nhật hóa đơn {bill.bill_ref} vì đã phát sinh thanh toán ({bill.status}). Hãy dùng Điều chỉnh phiếu thu nếu cần.",
                    "danger",
                )
                return redirect(url_for("fees.utilities"))

            apt_id = parse_int(request.form.get("apartment_id"), bill.apartment_id)
            service_type = request.form.get("service_type", bill.service_type).strip().upper()
            period_month = request.form.get("period_month", bill.period_month).strip()
            provider_name = request.form.get("provider_name", "").strip()
            bill_ref = request.form.get("bill_ref", "").strip().upper()
            due_date = parse_date(request.form.get("due_date"))
            amount = parse_int(request.form.get("amount"))
            note = request.form.get("note", "").strip()

            apt = db.session.get(Apartment, apt_id) if apt_id else None
            dup_period = (
                UtilityBill.query.filter(
                    UtilityBill.apartment_id == apt.id,
                    UtilityBill.service_type == service_type,
                    UtilityBill.period_month == period_month,
                    UtilityBill.id != bill.id,
                ).first()
                if apt
                else None
            )
            dup_ref = UtilityBill.query.filter(
                UtilityBill.service_type == service_type,
                UtilityBill.bill_ref == bill_ref,
                UtilityBill.id != bill.id,
            ).first()

            if not apt:
                flash("Căn hộ không hợp lệ.", "danger")
            elif service_type not in UTILITY_SERVICE_LABELS:
                flash("Loại dịch vụ không hợp lệ.", "danger")
            elif not PERIOD_MONTH_RE.match(period_month):
                flash("Kỳ hóa đơn phải có định dạng YYYY-MM.", "danger")
            elif not bill_ref:
                flash("Mã hóa đơn / tham chiếu là bắt buộc.", "danger")
            elif due_date is None:
                flash("Ngày đến hạn không hợp lệ.", "danger")
            elif amount is None or amount <= 0:
                flash("Số tiền hóa đơn phải là số nguyên dương (> 0 VNĐ).", "danger")
            elif dup_period:
                flash(
                    f"Trùng hóa đơn: Căn {apt.code} đã có hóa đơn {UTILITY_SERVICE_LABELS[service_type]} kỳ {period_month}.",
                    "danger",
                )
            elif dup_ref:
                flash(
                    f"Trùng mã hóa đơn: Mã '{bill_ref}' đã tồn tại cho dịch vụ {UTILITY_SERVICE_LABELS[service_type]}.",
                    "danger",
                )
            else:
                old_val = f"{bill.apartment.code} · {bill.service_label} · {bill.period_month} · HĐ {bill.bill_ref} · {bill.amount}đ"
                bill.apartment_id = apt.id
                bill.service_type = service_type
                bill.provider_name = provider_name
                bill.bill_ref = bill_ref
                bill.period_month = period_month
                bill.due_date = due_date
                bill.amount = amount
                bill.note = note
                bill.updated_by = user.id

                bp = BillingPeriod.query.filter_by(period_month=period_month).first()
                if bp:
                    v2_fees = ensure_v2_fee_types(user.id)
                    _sync_utility_bill_invoice(bill, bp, v2_fees)
                else:
                    if bill.invoice is not None:
                        db.session.delete(bill.invoice)
                    bill.billing_period_id = None

                new_val = f"{apt.code} · {bill.service_label} · {period_month} · HĐ {bill_ref} · {amount}đ"
                log_audit(
                    user.id,
                    "UPDATE_UTILITY_BILL",
                    "utility_bills",
                    bill.id,
                    old_value=old_val,
                    new_value=new_val,
                    reason=note or "Cập nhật hóa đơn tiện ích",
                )
                db.session.commit()
                flash(f"Đã cập nhật hóa đơn {bill.bill_ref}.", "success")

        elif action == "delete":
            bill_id = parse_int(request.form.get("bill_id"), 0)
            bill = db.get_or_404(UtilityBill, bill_id)
            if bill.status != INV_UNPAID or (bill.invoice and bill.invoice.amount_paid > 0):
                flash("Không thể xóa hóa đơn tiện ích đã phát sinh thanh toán.", "danger")
            else:
                old_val = f"{bill.apartment.code} · {bill.service_label} · {bill.period_month} · HĐ {bill.bill_ref} · {bill.amount}đ"
                bid = bill.id
                if bill.invoice is not None:
                    db.session.delete(bill.invoice)
                db.session.delete(bill)
                log_audit(
                    user.id,
                    "DELETE_UTILITY_BILL",
                    "utility_bills",
                    bid,
                    old_value=old_val,
                    reason="Xóa hóa đơn tiện ích chưa thanh toán",
                )
                db.session.commit()
                flash("Đã xóa hóa đơn tiện ích chưa thu.", "success")

        return redirect(url_for("fees.utilities"))

    period_filter = request.args.get("period", "").strip()
    service_filter = request.args.get("service_type", "").strip().upper()
    status_filter = request.args.get("status", "").strip().upper()
    q = request.args.get("q", "").strip()
    sort_key = request.args.get("sort", "period").strip()
    sort_dir = request.args.get("dir", "desc").strip()
    page = parse_int(request.args.get("page"), 1) or 1

    query = UtilityBill.query.join(Apartment)
    if period_filter:
        query = query.filter(UtilityBill.period_month == period_filter)
    if service_filter in UTILITY_SERVICE_LABELS:
        query = query.filter(UtilityBill.service_type == service_filter)
    if status_filter in (INV_UNPAID, INV_PARTIAL, "PAID"):
        query = query.filter(UtilityBill.status == status_filter)

    bills = query.order_by(
        UtilityBill.period_month.desc(), Apartment.code.asc(), UtilityBill.service_type.asc()
    ).all()
    if q:
        q_clean = strip_accents(q)
        bills = [
            b for b in bills
            if q_clean in b.bill_ref.lower()
            or q_clean in b.apartment.code.lower()
            or q_clean in (b.apartment.owner_name_unsigned or "")
            or q_clean in strip_accents(b.provider_name or "")
        ]

    service_totals = {code: 0 for code in UTILITY_SERVICE_LABELS}
    total_due = 0
    total_paid = 0
    for b in bills:
        service_totals[b.service_type] = service_totals.get(b.service_type, 0) + b.amount
        total_due += b.amount
        if b.invoice:
            total_paid += b.invoice.amount_paid

    sorted_bills, active_sort, active_dir = sort_items(
        bills,
        sort_key,
        sort_dir,
        {
            "period": lambda b: (b.period_month, b.apartment.code, b.service_type),
            "apt": lambda b: (b.apartment.floor, b.apartment.code, b.period_month),
            "service": lambda b: (b.service_type, b.period_month, b.apartment.code),
            "due_date": lambda b: (b.due_date, b.id),
            "amount": lambda b: (b.amount, b.id),
            "status": lambda b: (0 if b.status == INV_UNPAID else (1 if b.status == INV_PARTIAL else 2), b.period_month),
        },
        default_sort="period",
        default_dir="desc",
    )
    pagination = paginate_items(sorted_bills, page=page, per_page=15)

    periods = BillingPeriod.query.order_by(BillingPeriod.period_month.desc()).all()
    distinct_bill_months = sorted(
        {r[0] for r in db.session.query(UtilityBill.period_month).distinct().all()}
        | {p.period_month for p in periods},
        reverse=True,
    )
    default_period = distinct_bill_months[0] if distinct_bill_months else date.today().strftime("%Y-%m")
    apartments_list = Apartment.query.order_by(Apartment.floor.asc(), Apartment.code.asc()).all()

    return render_template(
        "fees/utilities.html",
        bills=pagination["items"],
        pagination=pagination,
        apartments=apartments_list,
        service_types=UTILITY_SERVICE_LABELS,
        months=distinct_bill_months,
        default_period=default_period,
        period_filter=period_filter,
        service_filter=service_filter,
        status_filter=status_filter,
        q=q,
        sort_key=active_sort,
        sort_dir=active_dir,
        service_totals=service_totals,
        total_due=total_due,
        total_paid=total_paid,
        today_iso=date.today().isoformat(),
        can_edit_fees=can_edit_fees,
    )


@fees_bp.route("/periods/<int:period_id>/notices")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def fee_notices(period_id: int):
    """Mẫu 01: Phiếu thông báo phí chung cư hằng tháng (SCR-07) — gộp phí căn hộ, phí gửi xe & tiện ích thành từng dòng riêng."""
    bp = db.get_or_404(BillingPeriod, period_id)
    apt_id = parse_int(request.args.get("apt_id"))

    cat_order = {"STANDARD": 0, "PARKING": 1, "UTILITY": 2}
    period_invs = bp.invoices.all()
    by_apt = {}
    for inv in period_invs:
        by_apt.setdefault(inv.apartment, []).append(inv)

    all_apts_in_period = sorted(by_apt.keys(), key=lambda a: (a.floor, a.code))
    target_apts = [a for a in all_apts_in_period if a.id == apt_id] if apt_id else all_apts_in_period

    open_campaigns = Campaign.currently_open()

    notices = []
    for apt in target_apts:
        curr_invs = sorted(
            by_apt.get(apt, []),
            key=lambda i: (cat_order.get(i.fee_type.fee_category, 9), i.fee_type_id, i.id),
        )
        prior_unpaid = (
            Invoice.query.join(BillingPeriod)
            .filter(
                Invoice.apartment_id == apt.id,
                BillingPeriod.period_month < bp.period_month,
                Invoice.status.in_([INV_UNPAID, INV_PARTIAL]),
            )
            .order_by(BillingPeriod.period_month.asc(), Invoice.id.asc())
            .all()
        )
        prior_debt = sum(i.remaining_amount for i in prior_unpaid)
        curr_due = sum(i.remaining_amount for i in curr_invs)
        standard_due = sum(i.remaining_amount for i in curr_invs if i.fee_type.fee_category == "STANDARD")
        parking_due = sum(i.remaining_amount for i in curr_invs if i.fee_type.fee_category == "PARKING")
        utility_due = sum(i.remaining_amount for i in curr_invs if i.fee_type.fee_category == "UTILITY")
        notices.append(
            {
                "apt": apt,
                "current_invoices": curr_invs,
                "prior_unpaid": prior_unpaid,
                "prior_debt": prior_debt,
                "standard_due": standard_due,
                "parking_due": parking_due,
                "utility_due": utility_due,
                "current_due": curr_due,
                "grand_total": prior_debt + curr_due,
            }
        )

    return render_template(
        "fees/fee_notices.html",
        period=bp,
        all_apts=all_apts_in_period,
        selected_apt_id=apt_id,
        notices=notices,
        open_campaigns=open_campaigns,
    )


@fees_bp.route("/campaigns", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_TREASURER)
def campaigns():
    user = get_current_user()
    if request.method == "POST":
        if user.role not in (ROLE_ADMIN, ROLE_ACCOUNTANT):
            log_audit(user.id, "ACCESS_DENIED", "campaigns", reason="Thủ quỹ không được tạo/sửa đợt đóng góp")
            db.session.commit()
            abort(403)

        action = request.form.get("action")
        if action == "create":
            name = request.form.get("name", "").strip()
            description = request.form.get("description", "").strip()
            start_d = parse_date(request.form.get("start_date"))
            end_str = request.form.get("end_date", "").strip()
            end_d = parse_date(end_str) if end_str else None
            if not name:
                flash("Tên đợt đóng góp là bắt buộc.", "danger")
            elif start_d is None or (end_str and end_d is None):
                flash("Ngày bắt đầu / kết thúc không đúng định dạng.", "danger")
            elif end_d and end_d < start_d:
                flash("Ngày kết thúc đợt phải lớn hơn hoặc bằng ngày bắt đầu.", "danger")
            elif Campaign.query.filter_by(name=name).first():
                flash("Đợt đóng góp này đã tồn tại.", "danger")
            else:
                camp = Campaign(name=name, description=description, start_date=start_d, end_date=end_d)
                db.session.add(camp)
                db.session.flush()
                log_audit(user.id, "CREATE_CAMPAIGN", "campaigns", camp.id, new_value=name)
                db.session.commit()
                flash(f"Đã tạo đợt đóng góp '{name}'.", "success")

        elif action == "toggle":
            camp_id = parse_int(request.form.get("campaign_id"), 0)
            camp = db.get_or_404(Campaign, camp_id)
            camp.status = STATUS_CLOSED if camp.status == STATUS_ACTIVE else STATUS_ACTIVE
            log_audit(user.id, "TOGGLE_CAMPAIGN", "campaigns", camp.id, new_value=camp.status)
            db.session.commit()
            flash(f"Đã cập nhật trạng thái quỹ '{camp.name}'.", "success")

        elif action == "extend":
            if user.role != ROLE_ADMIN:
                flash("Chỉ Trưởng BQT mới có quyền gia hạn đợt vận động đã kết thúc.", "danger")
                return redirect(url_for("fees.campaigns"))
            camp_id = parse_int(request.form.get("campaign_id"), 0)
            camp = db.get_or_404(Campaign, camp_id)
            new_end = parse_date(request.form.get("new_end_date"))
            if new_end is None or new_end < camp.start_date:
                flash("Ngày gia hạn không hợp lệ.", "danger")
            else:
                old_end = str(camp.end_date)
                camp.end_date = new_end
                camp.status = STATUS_ACTIVE
                log_audit(user.id, "EXTEND_CAMPAIGN", "campaigns", camp.id, old_value=old_end, new_value=str(new_end))
                db.session.commit()
                flash(f"Đã gia hạn đợt '{camp.name}' đến ngày {new_end.strftime('%d/%m/%Y')}.", "success")

        return redirect(url_for("fees.campaigns"))

    all_camps = Campaign.query.order_by(Campaign.created_at.desc()).all()
    camp_rows = []
    for c in all_camps:
        allocs = PaymentAllocation.query.filter_by(campaign_id=c.id).all()
        apt_count, total = summarize_campaign_allocations(allocs)
        camp_rows.append({"campaign": c, "total": total, "apt_count": apt_count})
    return render_template("fees/campaigns.html", camp_rows=camp_rows)