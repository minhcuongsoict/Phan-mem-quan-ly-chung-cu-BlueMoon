"""Phân hệ Khoản thu, Đơn giá hiệu lực, Kỳ thu tháng, Thông báo phí Mẫu 01 & Đợt đóng góp (SCR-06, 07, 09)."""

from datetime import date, datetime
from flask import abort, flash, redirect, render_template, request, url_for
from app.decorators import get_current_user, role_required
from app.models import (
    APT_OCCUPIED,
    Apartment,
    BillingPeriod,
    CALC_FIXED,
    CALC_PER_M2,
    CALC_VOLUNTARY,
    Campaign,
    FeePrice,
    FeeType,
    INV_PARTIAL,
    INV_UNPAID,
    Invoice,
    PaymentAllocation,
    ROLE_ACCOUNTANT,
    ROLE_ADMIN,
    ROLE_TREASURER,
    STATUS_ACTIVE,
    STATUS_CLOSED,
    UNIT_TYPE_LABELS,
    db,
)
from app.modules.fees import fees_bp
from app.utils import log_audit


@fees_bp.route("/types", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def fee_types():
    user = get_current_user()
    if request.method == "POST":
        action = request.form.get("action")
        if action == "create_type":
            name = request.form.get("name", "").strip()
            nature = request.form.get("nature", "MANDATORY")
            is_mandatory = nature == "MANDATORY"
            calc_method = CALC_VOLUNTARY if not is_mandatory else request.form.get("calc_method", CALC_PER_M2)
            default_price = int(request.form.get("default_price", 0) or 0)
            eff_month = request.form.get("effective_month", date.today().strftime("%Y-%m"))
            description = request.form.get("description", "").strip()

            if not name:
                flash("Tên khoản thu không được để trống.", "danger")
            elif FeeType.query.filter_by(name=name).first():
                flash("Khoản thu đã tồn tại.", "danger")
            elif is_mandatory and default_price <= 0:
                flash("Khoản thu bắt buộc phải có đơn giá lớn hơn 0 VNĐ.", "danger")
            else:
                ft = FeeType(
                    name=name,
                    is_mandatory=is_mandatory,
                    calc_method=calc_method,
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
            ft = db.get_or_404(FeeType, int(request.form.get("fee_type_id", 0)))
            unit_type = request.form.get("unit_type", "")
            unit_price = int(request.form.get("unit_price", 0) or 0)
            eff_month = request.form.get("effective_month", "").strip()
            note = request.form.get("note", "").strip()

            latest_bp = BillingPeriod.query.order_by(BillingPeriod.period_month.desc()).first()
            already_issued = BillingPeriod.query.filter_by(period_month=eff_month).first()

            if unit_price <= 0:
                flash("Đơn giá bắt buộc phải lớn hơn 0 VNĐ.", "danger")
            elif already_issued or (latest_bp and eff_month <= latest_bp.period_month):
                flash(
                    f"Từ chối: Kỳ {eff_month} đã được phát hành (kỳ mới nhất: {latest_bp.period_month}). Chỉ được đặt hiệu lực từ kỳ chưa tạo!",
                    "danger",
                )
            else:
                target_units = list(UNIT_TYPE_LABELS.keys()) if unit_type == "ALL" else [unit_type]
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
            ft = db.get_or_404(FeeType, int(request.form.get("fee_type_id", 0)))
            old_st = ft.status
            ft.status = STATUS_CLOSED if ft.status == STATUS_ACTIVE else STATUS_ACTIVE
            log_audit(user.id, "TOGGLE_FEE_TYPE", "fee_types", ft.id, old_value=old_st, new_value=ft.status)
            db.session.commit()
            flash(f"Đã chuyển trạng thái khoản thu '{ft.name}' sang {ft.status}.", "success")

        elif action == "delete_type":
            ft = db.get_or_404(FeeType, int(request.form.get("fee_type_id", 0)))
            if ft.has_transactions:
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

    types = FeeType.query.order_by(FeeType.id.asc()).all()
    latest_prices = {}
    price_histories = {}
    for ft in types:
        latest_prices[ft.id] = {}
        price_histories[ft.id] = ft.prices.limit(20).all()
        for ut in UNIT_TYPE_LABELS.keys():
            p = (
                FeePrice.query.filter_by(fee_type_id=ft.id, unit_type=ut)
                .order_by(FeePrice.effective_month.desc(), FeePrice.id.desc())
                .first()
            )
            latest_prices[ft.id][ut] = p.unit_price if p else 0

    latest_bp = BillingPeriod.query.order_by(BillingPeriod.period_month.desc()).first()
    next_month_hint = "2027-01"
    if latest_bp:
        y, m = [int(x) for x in latest_bp.period_month.split("-")]
        next_month_hint = f"{y + 1}-01" if m == 12 else f"{y}-{m + 1:02d}"

    return render_template(
        "fees/fee_types.html",
        fee_types=types,
        latest_prices=latest_prices,
        price_histories=price_histories,
        unit_types=UNIT_TYPE_LABELS,
        next_month_hint=next_month_hint,
    )


@fees_bp.route("/periods", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def billing_periods():
    user = get_current_user()
    if request.method == "POST":
        period_month = request.form.get("period_month", "").strip()
        due_str = request.form.get("due_date", "")

        if not period_month or not due_str:
            flash("Vui lòng chọn tháng thu và hạn nộp.", "danger")
        elif BillingPeriod.query.filter_by(period_month=period_month).first():
            flash(f"Kỳ thu {period_month} đã tồn tại.", "danger")
        else:
            due_date = datetime.strptime(due_str, "%Y-%m-%d").date()
            bp = BillingPeriod(period_month=period_month, due_date=due_date, created_by=user.id)
            db.session.add(bp)
            db.session.flush()

            active_fees = FeeType.query.filter_by(is_mandatory=True, status=STATUS_ACTIVE).all()
            occupied_apts = Apartment.query.filter_by(status=APT_OCCUPIED).all()

            count = 0
            skipped_apts = []
            for apt in occupied_apts:
                if not apt.area_m2 or apt.area_m2 <= 0:
                    skipped_apts.append(apt.code)
                    continue
                for ft in active_fees:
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
                            fee_type_id=ft.id,
                            area_snapshot=apt.area_m2,
                            unit_price_snapshot=price_obj.unit_price,
                            amount_due=amount_due,
                            amount_paid=0,
                            status=INV_UNPAID,
                        )
                    )
                    count += 1

            log_audit(
                user.id,
                "CREATE_BILLING_PERIOD",
                "billing_periods",
                bp.id,
                new_value=f"{period_month} ({count} khoản công nợ đóng băng)",
            )
            db.session.commit()
            if skipped_apts:
                flash(
                    f"Cảnh báo: Đã bỏ qua căn hộ thiếu diện tích hợp lệ: {', '.join(skipped_apts)}.",
                    "warning",
                )
            flash(f"Đã phát hành kỳ thu {period_month} và đóng băng công nợ thành công.", "success")
        return redirect(url_for("fees.billing_periods"))

    periods = BillingPeriod.query.order_by(BillingPeriod.period_month.desc()).all()
    period_stats = []
    for bp in periods:
        invs = bp.invoices.all()
        total_due = sum(i.amount_due for i in invs)
        total_paid = sum(i.amount_paid for i in invs)
        apt_count = len({i.apartment_id for i in invs})
        period_stats.append(
            {
                "period": bp,
                "apt_count": apt_count,
                "invoice_count": len(invs),
                "total_due": total_due,
                "total_paid": total_paid,
                "remaining": max(0, total_due - total_paid),
            }
        )
    return render_template("fees/billing_periods.html", period_stats=period_stats)


@fees_bp.route("/periods/<int:period_id>/notices")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def fee_notices(period_id: int):
    """Mẫu 01: Phiếu thông báo phí chung cư hằng tháng (SCR-07)."""
    bp = db.get_or_404(BillingPeriod, period_id)
    apt_id = request.args.get("apt_id", type=int)

    period_invs = bp.invoices.all()
    by_apt = {}
    for inv in period_invs:
        by_apt.setdefault(inv.apartment, []).append(inv)

    all_apts_in_period = sorted(by_apt.keys(), key=lambda a: (a.floor, a.code))
    target_apts = [a for a in all_apts_in_period if a.id == apt_id] if apt_id else all_apts_in_period

    open_campaigns = [c for c in Campaign.query.filter_by(status=STATUS_ACTIVE).all() if c.is_open_for_donation]

    notices = []
    for apt in target_apts:
        curr_invs = by_apt.get(apt, [])
        prior_unpaid = (
            Invoice.query.join(BillingPeriod)
            .filter(
                Invoice.apartment_id == apt.id,
                BillingPeriod.period_month < bp.period_month,
                Invoice.status.in_([INV_UNPAID, INV_PARTIAL]),
            )
            .order_by(BillingPeriod.period_month.asc())
            .all()
        )
        prior_debt = sum(i.remaining_amount for i in prior_unpaid)
        curr_due = sum(i.amount_due for i in curr_invs)
        notices.append(
            {
                "apt": apt,
                "current_invoices": curr_invs,
                "prior_unpaid": prior_unpaid,
                "prior_debt": prior_debt,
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
        # RBAC Matrix dòng 8: Chỉ Trưởng ban & Kế toán được Tạo / Đóng đợt đóng góp (Thủ quỹ = ✘)
        if user.role not in (ROLE_ADMIN, ROLE_ACCOUNTANT):
            log_audit(user.id, "ACCESS_DENIED", "campaigns", reason="Thủ quỹ không được tạo/sửa đợt đóng góp")
            db.session.commit()
            abort(403)

        action = request.form.get("action")
        if action == "create":
            name = request.form.get("name", "").strip()
            description = request.form.get("description", "").strip()
            start_d = datetime.strptime(request.form.get("start_date"), "%Y-%m-%d").date()
            end_str = request.form.get("end_date", "")
            end_d = datetime.strptime(end_str, "%Y-%m-%d").date() if end_str else None
            if not name:
                flash("Tên đợt đóng góp là bắt buộc.", "danger")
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
                flash(f"Đã mở đợt đóng góp '{name}'.", "success")

        elif action == "toggle":
            camp = db.get_or_404(Campaign, int(request.form.get("campaign_id", 0)))
            camp.status = STATUS_CLOSED if camp.status == STATUS_ACTIVE else STATUS_ACTIVE
            log_audit(user.id, "TOGGLE_CAMPAIGN", "campaigns", camp.id, new_value=camp.status)
            db.session.commit()
            flash(f"Đã cập nhật trạng thái quỹ '{camp.name}'.", "success")

        elif action == "extend":
            if user.role != ROLE_ADMIN:
                flash("Chỉ Trưởng ban mới có quyền gia hạn đợt vận động đã kết thúc (US-14 AC4).", "danger")
                return redirect(url_for("fees.campaigns"))
            camp = db.get_or_404(Campaign, int(request.form.get("campaign_id", 0)))
            new_end_str = request.form.get("new_end_date", "")
            if new_end_str:
                new_end = datetime.strptime(new_end_str, "%Y-%m-%d").date()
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
        total = sum(a.allocated_amount for a in allocs)
        apt_count = len({a.payment.apartment_id for a in allocs})
        camp_rows.append({"campaign": c, "total": total, "apt_count": apt_count})
    return render_template("fees/campaigns.html", camp_rows=camp_rows)
