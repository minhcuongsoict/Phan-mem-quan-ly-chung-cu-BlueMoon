"""Phân hệ Báo cáo Thu phí, Hộ nợ >= N kỳ, Thống kê Đóng góp & Nhân khẩu Phường (SCR-11, UC-08, 17, 18)."""

from datetime import date, datetime
from flask import render_template, request, send_file
from app.decorators import get_current_user, role_required
from app.models import (
    APT_OCCUPIED,
    Apartment,
    BillingPeriod,
    Campaign,
    INV_PARTIAL,
    INV_UNPAID,
    Invoice,
    Payment,
    PaymentAllocation,
    RES_PERMANENT,
    RES_TEMP_ABSENCE,
    RES_TEMP_RESIDENCE,
    ROLE_ACCOUNTANT,
    ROLE_ADMIN,
    ROLE_STAFF,
    ResidenceChange,
    Resident,
    STATUS_ACTIVE,
    TempResidence,
    db,
)
from app.modules.reports import reports_bp
from app.utils import build_excel_bytes, log_audit


def _calc_age(dob: date, ref_date: date | None = None) -> int:
    today = ref_date or date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


@reports_bp.route("/")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_STAFF)
def index():
    user = get_current_user()
    can_view_finance = user.role in (ROLE_ADMIN, ROLE_ACCOUNTANT)
    can_view_campaigns = user.role in (ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_STAFF)
    # RBAC Matrix dòng 6: Báo cáo nhân khẩu Phường CHỈ cho Trưởng ban & Cán bộ BQT (Kế toán = ✘)
    can_view_residents = user.role in (ROLE_ADMIN, ROLE_STAFF)

    periods = BillingPeriod.query.order_by(BillingPeriod.period_month.desc()).all()
    selected_month = request.args.get("period") or (periods[0].period_month if periods else "")
    min_debt_periods = max(1, request.args.get("min_periods", 2, type=int))

    selected_campaign_id = request.args.get("campaign_id", type=int)
    camp_from = request.args.get("camp_from", "").strip()
    camp_to = request.args.get("camp_to", "").strip()

    res_from = request.args.get("res_from", "").strip()
    res_to = request.args.get("res_to", "").strip()

    monthly_summary = {"due": 0, "paid": 0, "remaining": 0, "voluntary_paid": 0, "paid_apts": 0, "unpaid_apts": 0}
    fee_breakdown = []
    unpaid_households = []
    long_debt_rows = []
    campaign_stats = []
    campaign_donations_detail = []

    if can_view_finance:
        if selected_month:
            bp = BillingPeriod.query.filter_by(period_month=selected_month).first()
            if bp:
                invs = bp.invoices.all()
                monthly_summary["due"] = sum(i.amount_due for i in invs)
                monthly_summary["paid"] = sum(i.amount_paid for i in invs)
                monthly_summary["remaining"] = max(0, monthly_summary["due"] - monthly_summary["paid"])

                # Chi tiết từng khoản thu bắt buộc (US-21 AC1)
                by_fee = {}
                by_apt = {}
                all_apts_in_bp = set()
                for i in invs:
                    all_apts_in_bp.add(i.apartment_id)
                    fb = by_fee.setdefault(i.fee_type.name, {"due": 0, "paid": 0, "remaining": 0, "unpaid_count": 0})
                    fb["due"] += i.amount_due
                    fb["paid"] += i.amount_paid
                    fb["remaining"] += i.remaining_amount
                    if i.remaining_amount > 0:
                        fb["unpaid_count"] += 1
                        by_apt.setdefault(i.apartment, 0)
                        by_apt[i.apartment] += i.remaining_amount

                fee_breakdown = [{"name": k, **v} for k, v in by_fee.items()]
                unpaid_households = sorted(by_apt.items(), key=lambda x: x[1], reverse=True)
                monthly_summary["unpaid_apts"] = len(unpaid_households)
                monthly_summary["paid_apts"] = max(0, len(all_apts_in_bp) - len(unpaid_households))

            # Tách riêng tiền đóng góp tự nguyện thu trong tháng đó (US-21 AC2)
            vol_allocs = (
                PaymentAllocation.query.join(Payment)
                .filter(PaymentAllocation.campaign_id.isnot(None))
                .all()
            )
            monthly_summary["voluntary_paid"] = sum(
                a.allocated_amount for a in vol_allocs if a.payment.paid_at.strftime("%Y-%m") == selected_month
            )

        # 2. Lọc hộ nợ kéo dài >= N kỳ quá hạn (US-22)
        today = date.today()
        overdue_invs = (
            Invoice.query.join(BillingPeriod)
            .filter(BillingPeriod.due_date < today, Invoice.status.in_([INV_UNPAID, INV_PARTIAL]))
            .all()
        )
        apt_overdue = {}
        for inv in overdue_invs:
            entry = apt_overdue.setdefault(inv.apartment, {"periods": set(), "total": 0})
            entry["periods"].add(inv.billing_period_id)
            entry["total"] += inv.remaining_amount
        long_debt_rows = [
            {"apt": apt, "period_count": len(data["periods"]), "total": data["total"]}
            for apt, data in apt_overdue.items()
            if len(data["periods"]) >= min_debt_periods
        ]
        long_debt_rows.sort(key=lambda x: x["total"], reverse=True)

    # 3. Thống kê đợt đóng góp tự nguyện (US-23 — Admin, Kế toán, Cán bộ BQT xem)
    all_campaigns = Campaign.query.order_by(Campaign.created_at.desc()).all()
    if can_view_campaigns:
        total_occupied = max(1, Apartment.query.filter_by(status=APT_OCCUPIED).count())
        dt_c_from = datetime.strptime(camp_from, "%Y-%m-%d") if camp_from else None
        dt_c_to = datetime.strptime(camp_to + " 23:59:59", "%Y-%m-%d %H:%M:%S") if camp_to else None

        for c in all_campaigns:
            if selected_campaign_id and c.id != selected_campaign_id:
                continue
            allocs = PaymentAllocation.query.join(Payment).filter(PaymentAllocation.campaign_id == c.id)
            if dt_c_from:
                allocs = allocs.filter(Payment.paid_at >= dt_c_from)
            if dt_c_to:
                allocs = allocs.filter(Payment.paid_at <= dt_c_to)
            alloc_list = allocs.order_by(Payment.paid_at.desc()).all()

            apts_joined = len({a.payment.apartment_id for a in alloc_list})
            campaign_stats.append(
                {
                    "campaign": c,
                    "apts_joined": apts_joined,
                    "total_occupied": total_occupied,
                    "total_amount": sum(a.allocated_amount for a in alloc_list),
                }
            )
            for a in alloc_list:
                campaign_donations_detail.append(
                    {
                        "campaign_name": c.name,
                        "apt_code": a.payment.apartment.code,
                        "owner_name": a.payment.payer_name or a.payment.apartment.current_owner_name,
                        "paid_at": a.payment.paid_at,
                        "amount": a.allocated_amount,
                        "collector_name": a.payment.collector.full_name,
                        "receipt_no": a.payment.receipt_no,
                    }
                )

    # 4. Báo cáo nhân khẩu cho Phường (US-11 — Chỉ Admin & Cán bộ BQT)
    age_groups = {"0-5": 0, "6-17": 0, "18-60": 0, ">60": 0}
    male_count = 0
    female_count = 0
    total_residents = 0
    temp_res_count = 0
    temp_abs_count = 0
    changes_in_range = 0

    if can_view_residents:
        ref_end = datetime.strptime(res_to, "%Y-%m-%d").date() if res_to else date.today()
        ref_start = datetime.strptime(res_from, "%Y-%m-%d").date() if res_from else None

        active_residents = Resident.query.filter(
            Resident.status.in_([RES_PERMANENT, RES_TEMP_RESIDENCE, RES_TEMP_ABSENCE])
        ).all()
        if ref_end:
            active_residents = [r for r in active_residents if r.dob <= ref_end]

        total_residents = len(active_residents)
        for r in active_residents:
            age = _calc_age(r.dob, ref_end)
            if age <= 5:
                age_groups["0-5"] += 1
            elif age <= 17:
                age_groups["6-17"] += 1
            elif age <= 60:
                age_groups["18-60"] += 1
            else:
                age_groups[">60"] += 1
            if r.gender == "Nam":
                male_count += 1
            else:
                female_count += 1

        tq = TempResidence.query.filter(TempResidence.start_date <= ref_end)
        if ref_start:
            tq = tq.filter(TempResidence.end_date >= ref_start)
        else:
            tq = tq.filter(TempResidence.end_date >= ref_end, TempResidence.status == STATUS_ACTIVE)
        t_records = tq.all()
        temp_res_count = sum(1 for t in t_records if t.type == RES_TEMP_RESIDENCE)
        temp_abs_count = sum(1 for t in t_records if t.type == RES_TEMP_ABSENCE)

        cq = ResidenceChange.query
        if ref_start:
            cq = cq.filter(ResidenceChange.effective_date >= ref_start)
        if res_to:
            cq = cq.filter(ResidenceChange.effective_date <= ref_end)
        changes_in_range = cq.count()

    return render_template(
        "reports/index.html",
        can_view_finance=can_view_finance,
        can_view_campaigns=can_view_campaigns,
        can_view_residents=can_view_residents,
        periods=periods,
        selected_month=selected_month,
        min_debt_periods=min_debt_periods,
        monthly_summary=monthly_summary,
        fee_breakdown=fee_breakdown,
        unpaid_households=unpaid_households,
        long_debt_rows=long_debt_rows,
        all_campaigns=all_campaigns,
        selected_campaign_id=selected_campaign_id,
        camp_from=camp_from,
        camp_to=camp_to,
        campaign_stats=campaign_stats,
        campaign_donations_detail=campaign_donations_detail,
        campaign_grand_total=sum(x["total_amount"] for x in campaign_stats),
        res_from=res_from,
        res_to=res_to,
        age_groups=age_groups,
        male_count=male_count,
        female_count=female_count,
        total_residents=total_residents,
        total_occupied=Apartment.query.filter_by(status=APT_OCCUPIED).count(),
        temp_res_count=temp_res_count,
        temp_abs_count=temp_abs_count,
        changes_in_range=changes_in_range,
    )


@reports_bp.route("/export/monthly.xlsx")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def export_monthly_excel():
    user = get_current_user()
    period_month = request.args.get("period", "")
    bp = BillingPeriod.query.filter_by(period_month=period_month).first()
    rows = []
    if bp:
        by_apt = {}
        for inv in bp.invoices.all():
            entry = by_apt.setdefault(inv.apartment, {"due": 0, "paid": 0})
            entry["due"] += inv.amount_due
            entry["paid"] += inv.amount_paid
        for idx, (apt, d) in enumerate(sorted(by_apt.items(), key=lambda x: x[0].code), start=1):
            rows.append([idx, apt.code, apt.current_owner_name, apt.phone, d["due"], d["paid"], max(0, d["due"] - d["paid"])])
    log_audit(user.id, "EXPORT_MONTHLY_REPORT", "reports", reason=f"Xuất Excel thu phí kỳ {period_month}")
    db.session.commit()
    stream = build_excel_bytes(
        f"BÁO CÁO TỔNG HỢP THU PHÍ KỲ {period_month}",
        ["STT", "Mã căn", "Chủ hộ", "SĐT", "Phải thu (đ)", "Đã thu (đ)", "Còn nợ (đ)"],
        rows,
    )
    return send_file(stream, as_attachment=True, download_name=f"bao_cao_thu_phi_{period_month}.xlsx")


@reports_bp.route("/export/overdue.xlsx")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def export_overdue_excel():
    user = get_current_user()
    min_periods = max(1, request.args.get("min_periods", 2, type=int))
    today = date.today()
    overdue_invs = (
        Invoice.query.join(BillingPeriod)
        .filter(BillingPeriod.due_date < today, Invoice.status.in_([INV_UNPAID, INV_PARTIAL]))
        .all()
    )
    apt_overdue = {}
    for inv in overdue_invs:
        entry = apt_overdue.setdefault(inv.apartment, {"periods": set(), "total": 0})
        entry["periods"].add(inv.billing_period_id)
        entry["total"] += inv.remaining_amount
    filtered = [
        (apt, len(d["periods"]), d["total"])
        for apt, d in apt_overdue.items()
        if len(d["periods"]) >= min_periods
    ]
    filtered.sort(key=lambda x: x[2], reverse=True)
    rows = [
        [idx, apt.code, apt.current_owner_name, apt.phone, pcount, total]
        for idx, (apt, pcount, total) in enumerate(filtered, start=1)
    ]
    log_audit(user.id, "EXPORT_OVERDUE_REPORT", "reports", reason=f"Xuất danh sách hộ nợ >= {min_periods} kỳ")
    db.session.commit()
    stream = build_excel_bytes(
        f"DANH SÁCH HỘ NỢ PHÍ BẮT BUỘC >= {min_periods} KỲ QUÁ HẠN",
        ["STT", "Mã căn", "Chủ hộ", "SĐT đôn đốc", "Số kỳ nợ quá hạn", "Tổng nợ quá hạn (đ)"],
        rows,
    )
    return send_file(stream, as_attachment=True, download_name=f"ho_no_tu_{min_periods}_ky.xlsx")


@reports_bp.route("/export/campaigns.xlsx")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_STAFF)
def export_campaigns_excel():
    user = get_current_user()
    campaign_id = request.args.get("campaign_id", type=int)
    camp_from = request.args.get("camp_from", "").strip()
    camp_to = request.args.get("camp_to", "").strip()

    q = PaymentAllocation.query.join(Payment).join(Campaign).filter(PaymentAllocation.campaign_id.isnot(None))
    if campaign_id:
        q = q.filter(PaymentAllocation.campaign_id == campaign_id)
    if camp_from:
        q = q.filter(Payment.paid_at >= datetime.strptime(camp_from, "%Y-%m-%d"))
    if camp_to:
        q = q.filter(Payment.paid_at <= datetime.strptime(camp_to + " 23:59:59", "%Y-%m-%d %H:%M:%S"))

    allocs = q.order_by(Payment.paid_at.desc()).all()
    rows = []
    for idx, a in enumerate(allocs, start=1):
        rows.append([
            idx,
            a.campaign.name,
            a.payment.receipt_no,
            a.payment.apartment.code,
            a.payment.payer_name or a.payment.apartment.current_owner_name,
            a.payment.paid_at.strftime("%d/%m/%Y %H:%M"),
            a.allocated_amount,
            a.payment.collector.full_name,
        ])
    log_audit(user.id, "EXPORT_CAMPAIGNS_REPORT", "reports", reason="Xuất thống kê đóng góp tự nguyện")
    db.session.commit()
    stream = build_excel_bytes(
        "THỐNG KÊ ĐÓNG GÓP TỰ NGUYỆN — CHUNG CƯ BLUEMOON",
        ["STT", "Tên đợt đóng góp", "Số phiếu", "Mã căn", "Người đóng góp", "Ngày góp", "Số tiền (đ)", "Người thu"],
        rows,
    )
    return send_file(stream, as_attachment=True, download_name="thong_ke_dong_gop_bluemoon.xlsx")


@reports_bp.route("/export/residents.xlsx")
@role_required(ROLE_ADMIN, ROLE_STAFF)
def export_residents_excel():
    user = get_current_user()
    active_residents = Resident.query.filter(
        Resident.status.in_([RES_PERMANENT, RES_TEMP_RESIDENCE, RES_TEMP_ABSENCE])
    ).order_by(Resident.apartment_id.asc()).all()
    rows = []
    for idx, r in enumerate(active_residents, start=1):
        rows.append([
            idx,
            r.apartment.code,
            r.full_name,
            r.dob.strftime("%d/%m/%Y"),
            r.gender,
            r.cccd or "Trẻ < 14 tuổi",
            r.relationship,
            r.occupation or "",
            r.status,
        ])
    log_audit(
        user.id,
        "EXPORT_WARD_RESIDENTS",
        "reports",
        new_value=f"{len(rows)} nhân khẩu",
        reason="Xuất danh sách nhân khẩu nộp Phường (NĐ 13/2023/NĐ-CP)",
    )
    db.session.commit()
    stream = build_excel_bytes(
        "BÁO CÁO NHÂN KHẨU CHUNG CƯ BLUEMOON NỘP PHƯỜNG",
        ["STT", "Mã căn", "Họ và tên", "Ngày sinh", "Giới tính", "CCCD", "Quan hệ", "Nghề nghiệp", "Trạng thái"],
        rows,
    )
    return send_file(stream, as_attachment=True, download_name="bao_cao_nhan_khau_bluemoon.xlsx")
