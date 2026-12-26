"""Phân hệ Quầy Thu phí <= 2s, FIFO, Phiếu thu Mẫu 02, Điều chỉnh & Audit Log (SCR-08, SCR-10).

Theo Ma trận Bất kiêm nhiệm thực tế (Segregation of Duties):
- Thủ quỹ (ROLE_TREASURER): DUY NHẤT được phép trực tiếp thu tiền & lập phiếu thu tại quầy (SCR-08).
- Kế toán (ROLE_ACCOUNTANT): KHÔNG trực tiếp thu tiền (chỉ xem tra cứu công nợ/phiếu thu); DUY NHẤT lập bút toán điều chỉnh phiếu thu sai của Thủ quỹ; chỉ xem Audit Log tài chính.
- Trưởng BQT (ROLE_ADMIN): KHÔNG trực tiếp thu tiền & KHÔNG tự điều chỉnh phiếu thu; hậu kiểm độc lập toàn bộ Audit Log hệ thống.
"""

from datetime import datetime
from flask import abort, flash, redirect, render_template, request, send_file, url_for
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from app.decorators import get_current_user, role_required
from app.models import (
    Apartment,
    AuditLog,
    BillingPeriod,
    Campaign,
    INV_PARTIAL,
    INV_UNPAID,
    Invoice,
    METHOD_CASH,
    METHOD_TRANSFER,
    Payment,
    PaymentAdjustment,
    PaymentAllocation,
    ROLE_ACCOUNTANT,
    ROLE_ADMIN,
    ROLE_TREASURER,
    User,
    db,
)
from app.modules.payments import payments_bp
from app.utils import build_excel_bytes, log_audit, paginate_items, parse_date, parse_int, sort_items, strip_accents

FINANCIAL_AUDIT_TABLES = (
    "payments",
    "payment_adjustments",
    "fee_types",
    "fee_prices",
    "billing_periods",
    "campaigns",
    "vehicles",
    "utility_bills",
    "reports",
)


def _next_receipt_no() -> str:
    """Sinh mã phiếu thu tăng dần dựa trên MAX(receipt_no) thay vì COUNT() để tránh đụng số."""
    prefix = f"PT-{datetime.now().strftime('%Y%m')}-"
    max_no = (
        db.session.query(func.max(Payment.receipt_no))
        .filter(Payment.receipt_no.like(f"{prefix}%"))
        .scalar()
    )
    if max_no and "-" in max_no:
        try:
            seq = int(max_no.rsplit("-", 1)[-1]) + 1
        except ValueError:
            seq = 1
    else:
        seq = 1
    return f"{prefix}{seq:05d}"


@payments_bp.route("/collect", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_TREASURER)
def collect():
    user = get_current_user()
    can_collect = user.role == ROLE_TREASURER

    q = request.args.get("q", "").strip()
    apt_id = parse_int(request.args.get("apt_id"))
    active_tab = "voluntary" if request.args.get("tab", "").strip().lower() == "voluntary" else "mandatory"

    all_apts = Apartment.query.order_by(Apartment.floor.asc(), Apartment.code.asc()).all()
    # Sắp xếp căn hộ còn nợ lên trước, đã nộp đủ xuống sau (giữ nguyên thứ tự tầng, mã căn trong từng nhóm)
    all_apts.sort(key=lambda a: (a.total_debt <= 0, a.floor, a.code))
    short_query_warning = False
    if q:
        if len(q) < 2:
            short_query_warning = True
            matched_apts = []
            flash("Vui lòng nhập từ 2 ký tự trở lên để tìm kiếm số căn hộ hoặc tên chủ hộ.", "warning")
        else:
            q_clean = strip_accents(q)
            matched_apts = [
                a for a in all_apts if q_clean in a.code.lower() or q_clean in (a.owner_name_unsigned or "")
            ]
    else:
        matched_apts = all_apts

    selected_apt = (
        db.session.get(Apartment, apt_id)
        if apt_id
        else (matched_apts[0] if (q and len(matched_apts) == 1) else None)
    )

    if request.method == "POST":
        # Nguyên tắc Bất kiêm nhiệm: Chỉ duy nhất Thủ quỹ được bấm thu tiền trực tiếp
        if not can_collect:
            log_audit(
                user.id,
                "ACCESS_DENIED",
                "payments",
                reason="Bất kiêm nhiệm: Chỉ Thủ quỹ được trực tiếp thu tiền & lập phiếu thu tại quầy",
            )
            db.session.commit()
            abort(403)

        post_apt_id = parse_int(request.form.get("apartment_id"), 0)
        apt = db.get_or_404(Apartment, post_apt_id)
        pay_mode = request.form.get("pay_mode", "mandatory")
        payer_name = request.form.get("payer_name", "").strip() or apt.current_owner_name
        method = request.form.get("method", METHOD_CASH)
        bank_ref = request.form.get("bank_ref", "").strip()
        note = request.form.get("note", "").strip()

        if method == METHOD_TRANSFER and not bank_ref:
            flash("Thanh toán chuyển khoản bắt buộc phải nhập mã giao dịch ngân hàng.", "danger")
            return redirect(url_for("payments.collect", apt_id=apt.id, q=q))

        if pay_mode == "mandatory":
            submitted_versions = request.form.get("invoice_versions", "")
            selected_ids = set()
            for _raw in request.form.getlist("pay_invoice_ids"):
                _iid = parse_int(_raw, 0)
                if _iid:
                    selected_ids.add(_iid)
            select_mode = bool(selected_ids)
            amount = parse_int(request.form.get("amount"))

            if not select_mode and (amount is None or amount <= 0):
                flash("Vui lòng chọn ít nhất một khoản cần thu (hoặc nhập số tiền hợp lệ).", "danger")
                return redirect(url_for("payments.collect", apt_id=apt.id))

            for _attempt in range(5):
                unpaid_invs = (
                    Invoice.query.join(BillingPeriod)
                    .filter(Invoice.apartment_id == apt.id, Invoice.status.in_([INV_UNPAID, INV_PARTIAL]))
                    .order_by(BillingPeriod.period_month.asc(), Invoice.id.asc())
                    .all()
                )
                total_debt = sum(i.remaining_amount for i in unpaid_invs)

                if not unpaid_invs:
                    flash("Không còn khoản phải nộp cho căn hộ này.", "info")
                    return redirect(url_for("payments.collect", apt_id=apt.id))

                if select_mode:
                    selected_invs = [inv for inv in unpaid_invs if inv.id in selected_ids]
                    if len(selected_invs) != len(selected_ids):
                        flash("Danh sách khoản phải nộp đã thay đổi, vui lòng tải lại!", "danger")
                        return redirect(url_for("payments.collect", apt_id=apt.id))
                    amount = sum(i.remaining_amount for i in selected_invs)
                else:
                    selected_invs = unpaid_invs

                if amount > total_debt:
                    flash(
                        f"Số tiền thu vượt quá tổng công nợ hiện tại ({total_debt:,} đ). Hệ thống không nhận nộp dư.",
                        "danger",
                    )
                    return redirect(url_for("payments.collect", apt_id=apt.id))

                current_versions = ",".join(f"{i.id}:{i.version}" for i in unpaid_invs)
                if submitted_versions and submitted_versions != current_versions:
                    flash("Dữ liệu đã thay đổi ở máy trạm khác, vui lòng tải lại!", "danger")
                    return redirect(url_for("payments.collect", apt_id=apt.id))

                try:
                    pay = Payment(
                        receipt_no=_next_receipt_no(),
                        apartment_id=apt.id,
                        owner_history_id=apt.active_owner_history_id,
                        payer_name=payer_name,
                        total_amount=amount,
                        remaining_debt_snapshot=max(0, total_debt - amount),
                        method=method,
                        bank_ref=bank_ref,
                        collector_id=user.id,
                        note=note or "Thu phí bắt buộc",
                    )
                    db.session.add(pay)
                    db.session.flush()

                    remaining_to_allocate = amount
                    version_conflict = False
                    for inv in selected_invs:
                        if remaining_to_allocate <= 0:
                            break
                        need = inv.remaining_amount
                        alloc = need if select_mode else min(need, remaining_to_allocate)
                        updated_rows = (
                            db.session.query(Invoice)
                            .filter(Invoice.id == inv.id, Invoice.version == inv.version)
                            .update({"version": inv.version + 1}, synchronize_session=False)
                        )
                        if updated_rows == 0:
                            version_conflict = True
                            break

                        db.session.refresh(inv)
                        inv.amount_paid += alloc
                        inv.refresh_status()
                        db.session.add(
                            PaymentAllocation(payment_id=pay.id, invoice_id=inv.id, allocated_amount=alloc)
                        )
                        remaining_to_allocate -= alloc

                    if version_conflict:
                        db.session.rollback()
                        flash("Dữ liệu đã thay đổi, vui lòng tải lại!", "danger")
                        return redirect(url_for("payments.collect", apt_id=apt.id))

                    log_audit(
                        user.id,
                        "COLLECT_MANDATORY_FEE",
                        "payments",
                        pay.id,
                        new_value=f"{pay.receipt_no}: {amount}đ ({apt.code})",
                    )
                    db.session.commit()
                    flash(f"Thu phí thành công! Đã lập phiếu thu {pay.receipt_no}.", "success")
                    return redirect(url_for("payments.receipt", payment_id=pay.id))
                except IntegrityError:
                    db.session.rollback()
                    continue

            flash("Hệ thống đang bận cấp số phiếu thu đồng thời, vui lòng nhấn xác nhận lại.", "warning")
            return redirect(url_for("payments.collect", apt_id=apt.id))

        elif pay_mode == "voluntary":
            camp_ids = request.form.getlist("campaign_id")
            alloc_pairs = []
            total_vol = 0
            for cid_str in camp_ids:
                cid = parse_int(cid_str)
                raw_val = request.form.get(f"camp_amount_{cid_str}", "").strip()
                if not raw_val:
                    continue
                amt = parse_int(raw_val)
                if cid is None or amt is None or amt < 0:
                    flash("Số tiền đóng góp không đúng định dạng số nguyên.", "danger")
                    return redirect(url_for("payments.collect", apt_id=apt.id))
                if amt > 0:
                    camp_obj = db.session.get(Campaign, cid)
                    if not camp_obj or not camp_obj.is_open_for_donation:
                        flash(
                            f"Đợt vận động '{camp_obj.name if camp_obj else cid_str}' không nhận đóng góp. Vui lòng chọn quỹ đang mở trong thời hạn vận động.",
                            "danger",
                        )
                        return redirect(url_for("payments.collect", apt_id=apt.id))
                    alloc_pairs.append((camp_obj.id, amt))
                    total_vol += amt

            if total_vol <= 0:
                flash("Vui lòng chọn ít nhất 1 quỹ đang vận động và nhập số tiền > 0.", "danger")
                return redirect(url_for("payments.collect", apt_id=apt.id))

            for _attempt in range(5):
                try:
                    pay = Payment(
                        receipt_no=_next_receipt_no(),
                        apartment_id=apt.id,
                        owner_history_id=apt.active_owner_history_id,
                        payer_name=payer_name,
                        total_amount=total_vol,
                        remaining_debt_snapshot=apt.total_debt,
                        method=method,
                        bank_ref=bank_ref,
                        collector_id=user.id,
                        note=note or "Đóng góp tự nguyện",
                    )
                    db.session.add(pay)
                    db.session.flush()
                    for cid, amt in alloc_pairs:
                        db.session.add(
                            PaymentAllocation(payment_id=pay.id, campaign_id=cid, allocated_amount=amt)
                        )
                    log_audit(
                        user.id,
                        "COLLECT_VOLUNTARY",
                        "payments",
                        pay.id,
                        new_value=f"{pay.receipt_no}: {total_vol}đ ({apt.code})",
                    )
                    db.session.commit()
                    flash(f"Ghi nhận đóng góp tự nguyện thành công! Phiếu thu: {pay.receipt_no}.", "success")
                    return redirect(url_for("payments.receipt", payment_id=pay.id))
                except IntegrityError:
                    db.session.rollback()
                    continue

            flash("Hệ thống đang bận cấp số phiếu thu đồng thời, vui lòng thử lại.", "warning")
            return redirect(url_for("payments.collect", apt_id=apt.id))

    unpaid_invoices = []
    version_token = ""
    debt_breakdown = {"standard": 0, "parking": 0, "utility": 0}
    oldest_period_debt = 0
    oldest_period_month = ""
    if selected_apt:
        unpaid_invoices = (
            Invoice.query.join(BillingPeriod)
            .filter(Invoice.apartment_id == selected_apt.id, Invoice.status.in_([INV_UNPAID, INV_PARTIAL]))
            .order_by(BillingPeriod.period_month.asc(), Invoice.id.asc())
            .all()
        )
        version_token = ",".join(f"{i.id}:{i.version}" for i in unpaid_invoices)
        if unpaid_invoices:
            oldest_period_month = unpaid_invoices[0].billing_period.period_month
            oldest_period_debt = sum(
                i.remaining_amount
                for i in unpaid_invoices
                if i.billing_period.period_month == oldest_period_month
            )
        for inv in unpaid_invoices:
            cat = inv.fee_type.fee_category
            if cat == "PARKING":
                debt_breakdown["parking"] += inv.remaining_amount
            elif cat == "UTILITY":
                debt_breakdown["utility"] += inv.remaining_amount
            else:
                debt_breakdown["standard"] += inv.remaining_amount

    open_campaigns = Campaign.currently_open()
    recent_payments = Payment.query.order_by(Payment.paid_at.desc()).limit(10).all()

    return render_template(
        "payments/collect.html",
        q=q,
        short_query_warning=short_query_warning,
        matched_apts=matched_apts,
        selected_apt=selected_apt,
        unpaid_invoices=unpaid_invoices,
        debt_breakdown=debt_breakdown,
        oldest_period_debt=oldest_period_debt,
        oldest_period_month=oldest_period_month,
        version_token=version_token,
        active_campaigns=open_campaigns,
        recent_payments=recent_payments,
        can_collect=can_collect,
        active_tab=active_tab,
    )


@payments_bp.route("/receipt/<int:payment_id>")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_TREASURER)
def receipt(payment_id: int):
    pay = db.get_or_404(Payment, payment_id)
    is_reprint = request.args.get("reprint") == "1"
    allocations = pay.allocations.all()
    return render_template("payments/receipt.html", payment=pay, allocations=allocations, is_reprint=is_reprint)


def _query_filtered_audit_logs(user: User):
    d_from = parse_date(request.args.get("from_date"))
    d_to = parse_date(request.args.get("to_date"))
    actor_id = parse_int(request.args.get("actor_id"))
    action_filter = request.args.get("action_filter", "").strip()
    kw = request.args.get("kw", "").strip()

    q = AuditLog.query
    # Kế toán chỉ được xem Audit Log tài chính (ẩn log tài khoản, nhân khẩu, xuất CCCD)
    if user.role == ROLE_ACCOUNTANT:
        q = q.filter(
            AuditLog.target_table.in_(FINANCIAL_AUDIT_TABLES),
            AuditLog.action != "EXPORT_WARD_RESIDENTS",
        )

    if d_from:
        q = q.filter(AuditLog.created_at >= datetime.combine(d_from, datetime.min.time()))
    if d_to:
        q = q.filter(AuditLog.created_at <= datetime.combine(d_to, datetime.max.time()))
    if actor_id:
        q = q.filter_by(actor_id=actor_id)
    if action_filter:
        q = q.filter_by(action=action_filter)
    if kw:
        like_kw = f"%{kw}%"
        q = q.filter(
            or_(
                AuditLog.new_value.ilike(like_kw),
                AuditLog.old_value.ilike(like_kw),
                AuditLog.reason.ilike(like_kw),
                AuditLog.target_table.ilike(like_kw),
            )
        )
    return q.order_by(AuditLog.created_at.desc())


@payments_bp.route("/adjustments", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def adjustments():
    user = get_current_user()
    can_adjust = user.role == ROLE_ACCOUNTANT

    if request.method == "POST":
        if not can_adjust:
            log_audit(
                user.id,
                "ACCESS_DENIED",
                "payment_adjustments",
                reason="Bất kiêm nhiệm: Chỉ Kế toán BQT lập bút toán điều chỉnh; Trưởng BQT giám sát độc lập",
            )
            db.session.commit()
            abort(403)

        pay_id = parse_int(request.form.get("payment_id"), 0)
        new_amount = parse_int(request.form.get("new_amount"))
        reason = request.form.get("reason", "").strip()

        if new_amount is None or new_amount < 0:
            flash("Số tiền điều chỉnh không hợp lệ (phải là số nguyên không âm).", "danger")
            return redirect(url_for("payments.adjustments"))
        if len(reason) < 10:
            flash("Lý do điều chỉnh bắt buộc dài tối thiểu 10 ký tự.", "danger")
            return redirect(url_for("payments.adjustments"))

        pay = db.get_or_404(Payment, pay_id)

        old_amount = pay.total_amount
        if new_amount == old_amount:
            flash("Số tiền mới trùng với số tiền hiện tại.", "info")
            return redirect(url_for("payments.adjustments"))

        inv_allocs = [a for a in pay.allocations.all() if a.invoice_id is not None]
        camp_allocs = [a for a in pay.allocations.all() if a.campaign_id is not None]

        if inv_allocs:
            diff = new_amount - old_amount
            if diff < 0:
                to_reduce = abs(diff)
                for alloc in reversed(inv_allocs):
                    if to_reduce <= 0:
                        break
                    cut = min(alloc.allocated_amount, to_reduce)
                    alloc.allocated_amount -= cut
                    inv = alloc.invoice
                    inv.amount_paid = max(0, inv.amount_paid - cut)
                    inv.version += 1
                    inv.refresh_status()
                    to_reduce -= cut
            else:
                max_extra = sum(a.invoice.remaining_amount for a in inv_allocs)
                if diff > max_extra:
                    flash(f"Số tiền tăng thêm vượt quá công nợ còn lại ({max_extra:,} đ).", "danger")
                    return redirect(url_for("payments.adjustments"))
                to_add = diff
                for alloc in inv_allocs:
                    if to_add <= 0:
                        break
                    inv = alloc.invoice
                    add_amt = min(inv.remaining_amount, to_add)
                    if add_amt > 0:
                        alloc.allocated_amount += add_amt
                        inv.amount_paid += add_amt
                        inv.version += 1
                        inv.refresh_status()
                        to_add -= add_amt
        elif camp_allocs:
            # Sửa lỗi lệch phân bổ khi phiếu thu đóng góp cho >= 2 quỹ cùng lúc:
            # Phân bổ theo tỷ lệ gốc và dồn phần dư làm tròn vào dòng cuối để tổng khớp tuyệt đối 100% với new_amount
            current_alloc_sum = sum(a.allocated_amount for a in camp_allocs)
            if new_amount == 0:
                for alloc in camp_allocs:
                    alloc.allocated_amount = 0
            elif current_alloc_sum > 0:
                running = 0
                for idx, alloc in enumerate(camp_allocs):
                    if idx == len(camp_allocs) - 1:
                        alloc.allocated_amount = max(0, new_amount - running)
                    else:
                        share = int(round(alloc.allocated_amount * new_amount / current_alloc_sum))
                        share = min(share, max(0, new_amount - running))
                        alloc.allocated_amount = share
                        running += share
            else:
                camp_allocs[0].allocated_amount = new_amount
                for alloc in camp_allocs[1:]:
                    alloc.allocated_amount = 0

        db.session.add(
            PaymentAdjustment(
                payment_id=pay.id,
                old_amount=old_amount,
                new_amount=new_amount,
                reason=reason,
                adjusted_by=user.id,
            )
        )
        pay.total_amount = new_amount
        pay.is_adjusted = True
        pay.remaining_debt_snapshot = pay.apartment.total_debt

        log_audit(
            user.id,
            "ADJUST_PAYMENT",
            "payments",
            pay.id,
            old_value=f"{pay.receipt_no}: {old_amount}đ",
            new_value=f"{pay.receipt_no}: {new_amount}đ",
            reason=reason,
        )
        db.session.commit()
        flash(f"Đã tạo bút toán điều chỉnh cho phiếu {pay.receipt_no} và tính lại phân bổ chính xác.", "success")
        return redirect(url_for("payments.adjustments"))

    pay_q = request.args.get("pay_q", "").strip()
    pay_sort = request.args.get("sort", "paid_at").strip()
    pay_dir = request.args.get("dir", "desc").strip()
    pay_page = parse_int(request.args.get("pay_page"), 1) or 1
    log_page = parse_int(request.args.get("log_page"), 1) or 1

    all_payments = Payment.query.order_by(Payment.paid_at.desc()).all()
    if pay_q:
        pq_clean = strip_accents(pay_q)
        all_payments = [
            p
            for p in all_payments
            if pq_clean in p.receipt_no.lower()
            or pq_clean in p.apartment.code.lower()
            or pq_clean in strip_accents(p.payer_name or p.apartment.current_owner_name or "")
        ]
    sorted_payments, active_pay_sort, active_pay_dir = sort_items(
        all_payments,
        pay_sort,
        pay_dir,
        {
            "paid_at": lambda p: (p.paid_at, p.id),
            "receipt_no": lambda p: p.receipt_no,
            "apt": lambda p: (p.apartment.code, p.paid_at),
            "amount": lambda p: (p.total_amount, p.id),
        },
        default_sort="paid_at",
        default_dir="desc",
    )
    pay_pagination = paginate_items(sorted_payments, page=pay_page, per_page=15)

    all_logs = _query_filtered_audit_logs(user).all()
    log_pagination = paginate_items(all_logs, page=log_page, per_page=25)
    users = User.query.order_by(User.full_name.asc()).all()

    act_query = db.session.query(AuditLog.action)
    if user.role == ROLE_ACCOUNTANT:
        act_query = act_query.filter(
            AuditLog.target_table.in_(FINANCIAL_AUDIT_TABLES),
            AuditLog.action != "EXPORT_WARD_RESIDENTS",
        )
    distinct_actions = [r[0] for r in act_query.distinct().order_by(AuditLog.action).all()]

    req_tab = request.args.get("tab", "").strip().lower()
    default_tab = "audit" if user.role == ROLE_ADMIN else "adjust"
    if req_tab in ("adjust", "audit"):
        active_tab = req_tab
    elif any(request.args.get(k) for k in ("from_date", "to_date", "actor_id", "action_filter", "kw", "log_page")):
        active_tab = "audit"
    elif any(request.args.get(k) for k in ("pay_q", "pay_page", "sort")):
        active_tab = "adjust"
    else:
        active_tab = default_tab

    return render_template(
        "payments/adjustments.html",
        payments=pay_pagination["items"],
        pay_pagination=pay_pagination,
        pay_q=pay_q,
        pay_sort=active_pay_sort,
        pay_dir=active_pay_dir,
        logs=log_pagination["items"],
        log_pagination=log_pagination,
        users=users,
        distinct_actions=distinct_actions,
        active_tab=active_tab,
        can_adjust=can_adjust,
    )


@payments_bp.route("/audit-logs.xlsx")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def export_audit_logs_excel():
    user = get_current_user()
    logs = _query_filtered_audit_logs(user).all()
    rows = []
    for idx, log in enumerate(logs, start=1):
        rows.append([
            idx,
            log.created_at.strftime("%d/%m/%Y %H:%M:%S"),
            log.actor.full_name if log.actor else "Hệ thống",
            log.action,
            f"{log.target_table} #{log.target_id}" if log.target_id else log.target_table,
            log.old_value or "",
            log.new_value or "",
            log.reason or "",
        ])
    stream = build_excel_bytes(
        "NHẬT KÝ KIỂM VẾT HỆ THỐNG (AUDIT LOG) — BLUEMOON",
        ["STT", "Thời gian", "Người thực hiện", "Loại thao tác", "Đối tượng", "Giá trị cũ", "Giá trị mới", "Lý do"],
        rows,
    )
    return send_file(stream, as_attachment=True, download_name="audit_log_bluemoon.xlsx")