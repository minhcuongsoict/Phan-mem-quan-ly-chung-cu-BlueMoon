"""Phân hệ Quầy Thu phí <= 2s, FIFO, Phiếu thu Mẫu 02, Điều chỉnh & Audit Log (SCR-08, SCR-10)."""

from datetime import datetime
from flask import flash, redirect, render_template, request, send_file, url_for
from sqlalchemy import or_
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
    STATUS_ACTIVE,
    User,
    db,
)
from app.modules.payments import payments_bp
from app.utils import build_excel_bytes, log_audit, strip_accents


def _next_receipt_no() -> str:
    prefix = f"PT-{datetime.now().strftime('%Y%m')}-"
    count = Payment.query.filter(Payment.receipt_no.like(f"{prefix}%")).count() + 1
    return f"{prefix}{count:05d}"


@payments_bp.route("/collect", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_TREASURER)
def collect():
    user = get_current_user()
    q = request.args.get("q", "").strip()
    apt_id = request.args.get("apt_id", type=int)

    all_apts = Apartment.query.order_by(Apartment.floor.asc(), Apartment.code.asc()).all()
    short_query_warning = False
    if q:
        # US-27 AC3: Từ khóa ngắn (< 2 ký tự) -> không tìm, nhắc nhập thêm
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
        post_apt_id = int(request.form.get("apartment_id", 0))
        apt = db.get_or_404(Apartment, post_apt_id)
        pay_mode = request.form.get("pay_mode", "mandatory")
        payer_name = request.form.get("payer_name", "").strip() or apt.current_owner_name
        method = request.form.get("method", METHOD_CASH)
        bank_ref = request.form.get("bank_ref", "").strip()
        note = request.form.get("note", "").strip()

        if method == METHOD_TRANSFER and not bank_ref:
            flash("Thanh toán chuyển khoản bắt buộc phải nhập mã giao dịch ngân hàng (US-17 AC2).", "danger")
            return redirect(url_for("payments.collect", apt_id=apt.id, q=q))

        if pay_mode == "mandatory":
            amount = int(request.form.get("amount", 0) or 0)
            submitted_versions = request.form.get("invoice_versions", "")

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

            if amount <= 0:
                flash("Số tiền thu phải lớn hơn 0.", "danger")
                return redirect(url_for("payments.collect", apt_id=apt.id))

            if amount > total_debt:
                flash(
                    f"Từ chối nộp vượt: v1.0 không nhận nộp dư/trả trước. Tổng nợ hiện tại là {total_debt:,} đ.",
                    "danger",
                )
                return redirect(url_for("payments.collect", apt_id=apt.id))

            # Kiểm tra Optimistic Locking (NFR-007 / US-17 AC4)
            current_versions = ",".join(f"{i.id}:{i.version}" for i in unpaid_invs)
            if submitted_versions and submitted_versions != current_versions:
                flash("Dữ liệu đã thay đổi ở máy trạm khác, vui lòng tải lại!", "danger")
                return redirect(url_for("payments.collect", apt_id=apt.id))

            pay = Payment(
                receipt_no=_next_receipt_no(),
                apartment_id=apt.id,
                payer_name=payer_name,
                total_amount=amount,
                remaining_debt_snapshot=max(0, total_debt - amount),
                method=method,
                bank_ref=bank_ref,
                collector_id=user.id,
                note=note or "Thu phí bắt buộc (FIFO)",
            )
            db.session.add(pay)
            db.session.flush()

            remaining_to_allocate = amount
            for inv in unpaid_invs:
                if remaining_to_allocate <= 0:
                    break
                need = inv.remaining_amount
                alloc = min(need, remaining_to_allocate)
                updated_rows = (
                    db.session.query(Invoice)
                    .filter(Invoice.id == inv.id, Invoice.version == inv.version)
                    .update({"version": inv.version + 1}, synchronize_session=False)
                )
                if updated_rows == 0:
                    db.session.rollback()
                    flash("Dữ liệu đã thay đổi, vui lòng tải lại!", "danger")
                    return redirect(url_for("payments.collect", apt_id=apt.id))

                db.session.refresh(inv)
                inv.amount_paid += alloc
                inv.refresh_status()
                db.session.add(
                    PaymentAllocation(payment_id=pay.id, invoice_id=inv.id, allocated_amount=alloc)
                )
                remaining_to_allocate -= alloc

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

        elif pay_mode == "voluntary":
            camp_ids = request.form.getlist("campaign_id")
            alloc_pairs = []
            total_vol = 0
            for cid_str in camp_ids:
                amt = int(request.form.get(f"camp_amount_{cid_str}", 0) or 0)
                if amt > 0:
                    camp_obj = db.session.get(Campaign, int(cid_str))
                    if not camp_obj or not camp_obj.is_open_for_donation:
                        flash(
                            f"Đợt vận động '{camp_obj.name if camp_obj else cid_str}' đã kết thúc hoặc đã đóng (US-14 AC4).",
                            "danger",
                        )
                        return redirect(url_for("payments.collect", apt_id=apt.id))
                    alloc_pairs.append((camp_obj.id, amt))
                    total_vol += amt

            if total_vol <= 0:
                flash("Vui lòng chọn ít nhất 1 quỹ đang vận động và nhập số tiền > 0.", "danger")
                return redirect(url_for("payments.collect", apt_id=apt.id))

            pay = Payment(
                receipt_no=_next_receipt_no(),
                apartment_id=apt.id,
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

    unpaid_invoices = []
    version_token = ""
    if selected_apt:
        unpaid_invoices = (
            Invoice.query.join(BillingPeriod)
            .filter(Invoice.apartment_id == selected_apt.id, Invoice.status.in_([INV_UNPAID, INV_PARTIAL]))
            .order_by(BillingPeriod.period_month.asc(), Invoice.id.asc())
            .all()
        )
        version_token = ",".join(f"{i.id}:{i.version}" for i in unpaid_invoices)

    open_campaigns = [c for c in Campaign.query.filter_by(status=STATUS_ACTIVE).all() if c.is_open_for_donation]
    recent_payments = Payment.query.order_by(Payment.paid_at.desc()).limit(10).all()

    return render_template(
        "payments/collect.html",
        q=q,
        short_query_warning=short_query_warning,
        matched_apts=matched_apts,
        selected_apt=selected_apt,
        unpaid_invoices=unpaid_invoices,
        version_token=version_token,
        active_campaigns=open_campaigns,
        recent_payments=recent_payments,
    )


@payments_bp.route("/receipt/<int:payment_id>")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_TREASURER)
def receipt(payment_id: int):
    pay = db.get_or_404(Payment, payment_id)
    is_reprint = request.args.get("reprint") == "1"
    allocations = pay.allocations.all()
    return render_template("payments/receipt.html", payment=pay, allocations=allocations, is_reprint=is_reprint)


def _query_filtered_audit_logs():
    from_str = request.args.get("from_date", "").strip()
    to_str = request.args.get("to_date", "").strip()
    actor_id = request.args.get("actor_id", type=int)
    action_filter = request.args.get("action_filter", "").strip()
    kw = request.args.get("kw", "").strip()

    q = AuditLog.query
    if from_str:
        dt_from = datetime.strptime(from_str, "%Y-%m-%d")
        q = q.filter(AuditLog.created_at >= dt_from)
    if to_str:
        dt_to = datetime.strptime(to_str + " 23:59:59", "%Y-%m-%d %H:%M:%S")
        q = q.filter(AuditLog.created_at <= dt_to)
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
    if request.method == "POST":
        pay_id = int(request.form.get("payment_id", 0))
        new_amount = int(request.form.get("new_amount", -1))
        reason = request.form.get("reason", "").strip()
        pay = db.get_or_404(Payment, pay_id)

        if len(reason) < 10:
            flash("Lý do điều chỉnh bắt buộc dài tối thiểu 10 ký tự (US-20 AC1, AC2).", "danger")
            return redirect(url_for("payments.adjustments"))
        if new_amount < 0:
            flash("Số tiền điều chỉnh không hợp lệ.", "danger")
            return redirect(url_for("payments.adjustments"))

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
        elif len(camp_allocs) == 1:
            camp_allocs[0].allocated_amount = new_amount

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
        flash(f"Đã tạo bút toán điều chỉnh cho phiếu {pay.receipt_no} và tính lại công nợ.", "success")
        return redirect(url_for("payments.adjustments"))

    payments = Payment.query.order_by(Payment.paid_at.desc()).all()
    logs = _query_filtered_audit_logs().limit(200).all()
    users = User.query.order_by(User.full_name.asc()).all()
    distinct_actions = [r[0] for r in db.session.query(AuditLog.action).distinct().order_by(AuditLog.action).all()]

    active_tab = "audit" if any(request.args.get(k) for k in ("from_date", "to_date", "actor_id", "action_filter", "kw", "tab")) else "adjust"

    return render_template(
        "payments/adjustments.html",
        payments=payments,
        logs=logs,
        users=users,
        distinct_actions=distinct_actions,
        active_tab=active_tab,
    )


@payments_bp.route("/audit-logs.xlsx")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def export_audit_logs_excel():
    logs = _query_filtered_audit_logs().all()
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
