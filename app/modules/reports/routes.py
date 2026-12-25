"""Phân hệ Báo cáo Thu phí, Hộ nợ >= N kỳ, Thống kê Đóng góp & Nhân khẩu Phường (SCR-11, UC-08, 17, 18)."""

from datetime import date, datetime
from flask import render_template, request, send_file
from app.decorators import get_current_user, role_required
from app.models import (
    APT_OCCUPIED,
    Apartment,
    BillingPeriod,
    CALC_PER_VEHICLE,
    Campaign,
    FEE_CODE_PARKING_CAR,
    FEE_CODE_PARKING_MOTORBIKE,
    INV_PARTIAL,
    INV_UNPAID,
    Invoice,
    PARKING_FEE_CODES,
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
    STATUS_LABELS,
    TempResidence,
    UTILITY_SERVICE_LABELS,
    UtilityBill,
    VEHICLE_CAR,
    VEHICLE_MOTORBIKE,
    VEHICLE_TYPE_LABELS,
    Vehicle,
    db,
    utc_now,
)
from app.modules.reports import reports_bp
from app.utils import (
    VN_UTC_OFFSET,
    build_excel_bytes,
    format_date_vn,
    format_datetime_vn,
    log_audit,
    parse_date,
    parse_int,
    period_date_bounds,
    strip_accents,
    summarize_campaign_allocations,
)


def _calc_age(dob: date, ref_date: date | None = None) -> int:
    today = ref_date or date.today()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def _apt_matches_query(apt: Apartment, apt_q: str) -> bool:
    if not apt_q:
        return True
    q_clean = strip_accents(apt_q)
    return q_clean in apt.code.lower() or q_clean in (apt.owner_name_unsigned or "")


def _vehicle_type_from_invoice(inv: Invoice) -> str:
    if inv.fee_type.code == FEE_CODE_PARKING_CAR:
        return VEHICLE_CAR
    return VEHICLE_MOTORBIKE


def _overdue_households(min_periods: int, apt_q: str) -> list[dict]:
    """Dùng cùng phạm vi, ngưỡng và thứ tự cho bảng nợ kéo dài và Excel."""
    today = (utc_now() + VN_UTC_OFFSET).date()
    overdue_invs = (
        Invoice.query.join(BillingPeriod)
        .filter(BillingPeriod.due_date < today, Invoice.status.in_([INV_UNPAID, INV_PARTIAL]))
        .all()
    )
    by_apt = {}
    for inv in overdue_invs:
        if not _apt_matches_query(inv.apartment, apt_q):
            continue
        entry = by_apt.setdefault(inv.apartment, {"periods": set(), "total": 0})
        entry["periods"].add(inv.billing_period_id)
        entry["total"] += inv.remaining_amount
    rows = [
        {"apt": apt, "period_count": len(data["periods"]), "total": data["total"]}
        for apt, data in by_apt.items()
        if len(data["periods"]) >= min_periods
    ]
    rows.sort(key=lambda row: row["total"], reverse=True)
    return rows


def _campaign_allocations(start: date | None, end: date | None):
    """Đổi hai mốc ngày Việt Nam sang UTC để so sánh với Payment.paid_at."""
    query = PaymentAllocation.query.join(Payment).filter(PaymentAllocation.campaign_id.isnot(None))
    if start and start > date.min:
        query = query.filter(Payment.paid_at >= datetime.combine(start, datetime.min.time()) - VN_UTC_OFFSET)
    if end:
        query = query.filter(Payment.paid_at <= datetime.combine(end, datetime.max.time()) - VN_UTC_OFFSET)
    return query


def _monthly_voluntary_total(month: str, apt_q: str) -> int:
    try:
        start, end = period_date_bounds(month)
    except (ValueError, OverflowError):
        return 0
    allocations = _campaign_allocations(start, end)
    total = db.func.sum(PaymentAllocation.allocated_amount)
    if not apt_q:
        return allocations.with_entities(total).scalar() or 0

    # Cộng trước theo căn để các lượt góp cùng số tiền vẫn được tính riêng.
    by_apt = allocations.join(Payment.apartment).with_entities(Apartment, total).group_by(Apartment.id)
    return sum(amount for apt, amount in by_apt if _apt_matches_query(apt, apt_q))


@reports_bp.route("/")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_STAFF)
def index():
    user = get_current_user()
    can_view_finance = user.role in (ROLE_ADMIN, ROLE_ACCOUNTANT)
    can_view_campaigns = user.role in (ROLE_ADMIN, ROLE_ACCOUNTANT, ROLE_STAFF)
    can_view_residents = user.role in (ROLE_ADMIN, ROLE_STAFF)

    periods = BillingPeriod.query.order_by(BillingPeriod.period_month.desc()).all()
    selected_month = request.args.get("period") or (periods[0].period_month if periods else "")
    min_debt_periods = max(1, parse_int(request.args.get("min_periods"), 2) or 2)
    apt_q = request.args.get("apt_q", "").strip()
    vehicle_type_filter = request.args.get("vehicle_type", "").strip().upper()
    if vehicle_type_filter not in VEHICLE_TYPE_LABELS:
        vehicle_type_filter = ""
    service_type_filter = request.args.get("service_type", "").strip().upper()
    if service_type_filter not in UTILITY_SERVICE_LABELS:
        service_type_filter = ""

    selected_campaign_id = parse_int(request.args.get("campaign_id"))
    camp_from = request.args.get("camp_from", "").strip()
    camp_to = request.args.get("camp_to", "").strip()

    res_from = request.args.get("res_from", "").strip()
    res_to = request.args.get("res_to", "").strip()

    monthly_summary = {"due": 0, "paid": 0, "remaining": 0, "voluntary_paid": 0, "paid_apts": 0, "unpaid_apts": 0}
    fee_breakdown = []
    unpaid_households = []
    long_debt_rows = []
    household_reconciliation = []
    parking_summary = []
    parking_details = []
    utility_summary = []
    utility_details = []
    campaign_stats = []
    campaign_donations_detail = []

    if can_view_finance:
        bp = BillingPeriod.query.filter_by(period_month=selected_month).first() if selected_month else None
        if selected_month:
            if bp:
                invs = [i for i in bp.invoices.all() if _apt_matches_query(i.apartment, apt_q)]
                monthly_summary["due"] = sum(i.amount_due for i in invs)
                monthly_summary["paid"] = sum(i.amount_paid for i in invs)
                monthly_summary["remaining"] = max(0, monthly_summary["due"] - monthly_summary["paid"])

                by_fee = {}
                by_apt = {}
                recon_by_apt = {}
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

                    rec = recon_by_apt.setdefault(
                        i.apartment,
                        {"standard": 0, "parking": 0, "utility": 0, "due": 0, "paid": 0, "remaining": 0},
                    )
                    cat = i.fee_type.fee_category
                    if cat == "PARKING":
                        rec["parking"] += i.amount_due
                    elif cat == "UTILITY":
                        rec["utility"] += i.amount_due
                    else:
                        rec["standard"] += i.amount_due
                    rec["due"] += i.amount_due
                    rec["paid"] += i.amount_paid
                    rec["remaining"] += i.remaining_amount

                fee_breakdown = [{"name": k, **v} for k, v in by_fee.items()]
                unpaid_households = sorted(by_apt.items(), key=lambda x: x[1], reverse=True)
                monthly_summary["unpaid_apts"] = len(unpaid_households)
                monthly_summary["paid_apts"] = max(0, len(all_apts_in_bp) - len(unpaid_households))
                household_reconciliation = [
                    {"apt": apt, **data}
                    for apt, data in sorted(recon_by_apt.items(), key=lambda x: (x[0].floor, x[0].code))
                ]

                # Báo cáo phí gửi xe theo loại xe (v2)
                active_vehicles_all = Vehicle.query.filter(Vehicle.effective_status == STATUS_ACTIVE).all()
                parking_invs = [
                    i for i in invs if i.fee_type.calc_method == CALC_PER_VEHICLE or i.fee_type.code in PARKING_FEE_CODES.values()
                ]
                for vtype in (VEHICLE_MOTORBIKE, VEHICLE_CAR):
                    if vehicle_type_filter and vehicle_type_filter != vtype:
                        continue
                    v_invs = [i for i in parking_invs if _vehicle_type_from_invoice(i) == vtype]
                    active_cnt = sum(
                        1 for v in active_vehicles_all if v.vehicle_type == vtype and _apt_matches_query(v.apartment, apt_q)
                    )
                    parking_summary.append(
                        {
                            "vehicle_type": vtype,
                            "label": VEHICLE_TYPE_LABELS[vtype],
                            "active_count": active_cnt,
                            "billed_qty": sum(i.quantity_snapshot for i in v_invs),
                            "apt_count": len({i.apartment_id for i in v_invs}),
                            "due": sum(i.amount_due for i in v_invs),
                            "paid": sum(i.amount_paid for i in v_invs),
                            "remaining": sum(i.remaining_amount for i in v_invs),
                        }
                    )
                    for i in sorted(v_invs, key=lambda x: (x.apartment.floor, x.apartment.code)):
                        parking_details.append(
                            {
                                "apt": i.apartment,
                                "vehicle_type": vtype,
                                "vehicle_label": VEHICLE_TYPE_LABELS[vtype],
                                "qty": i.quantity_snapshot,
                                "unit_price": i.unit_price_snapshot,
                                "description": i.description_snapshot,
                                "due": i.amount_due,
                                "paid": i.amount_paid,
                                "remaining": i.remaining_amount,
                                "status": i.status,
                            }
                        )

            # Báo cáo hóa đơn tiện ích theo dịch vụ (v2) - lấy theo period_month kể cả hóa đơn chưa gắn kỳ
            bill_query = UtilityBill.query.filter_by(period_month=selected_month)
            if service_type_filter:
                bill_query = bill_query.filter_by(service_type=service_type_filter)
            period_bills = [
                b
                for b in bill_query.join(Apartment).order_by(Apartment.floor.asc(), Apartment.code.asc(), UtilityBill.service_type.asc()).all()
                if _apt_matches_query(b.apartment, apt_q)
            ]
            for stype, slabel in UTILITY_SERVICE_LABELS.items():
                if service_type_filter and service_type_filter != stype:
                    continue
                s_bills = [b for b in period_bills if b.service_type == stype]
                s_due = sum(b.amount for b in s_bills)
                s_paid = sum(b.invoice.amount_paid if b.invoice else 0 for b in s_bills)
                s_rem = max(0, s_due - s_paid)
                utility_summary.append(
                    {
                        "service_type": stype,
                        "label": slabel,
                        "bill_count": len(s_bills),
                        "due": s_due,
                        "paid": s_paid,
                        "remaining": s_rem,
                        "unpaid_count": sum(1 for b in s_bills if b.status != "PAID"),
                    }
                )
            for b in period_bills:
                paid_val = b.invoice.amount_paid if b.invoice else 0
                utility_details.append(
                    {
                        "bill": b,
                        "paid": paid_val,
                        "remaining": max(0, b.amount - paid_val),
                    }
                )

            monthly_summary["voluntary_paid"] = _monthly_voluntary_total(selected_month, apt_q)

        long_debt_rows = _overdue_households(min_debt_periods, apt_q)

    all_campaigns = Campaign.query.order_by(Campaign.created_at.desc()).all()
    total_occupied = Apartment.query.filter_by(status=APT_OCCUPIED).count()
    if can_view_campaigns:
        campaign_allocations = _campaign_allocations(parse_date(camp_from), parse_date(camp_to))

        for c in all_campaigns:
            if selected_campaign_id and c.id != selected_campaign_id:
                continue
            allocs = campaign_allocations.filter(PaymentAllocation.campaign_id == c.id)
            alloc_list = allocs.order_by(Payment.paid_at.desc()).all()

            apts_joined, total_amount = summarize_campaign_allocations(alloc_list)
            campaign_stats.append(
                {
                    "campaign": c,
                    "apts_joined": apts_joined,
                    "total_occupied": total_occupied,
                    "total_amount": total_amount,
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

    age_groups = {"0-5": 0, "6-17": 0, "18-60": 0, ">60": 0}
    male_count = 0
    female_count = 0
    total_residents = 0
    temp_res_count = 0
    temp_abs_count = 0
    changes_in_range = 0

    if can_view_residents:
        parsed_res_to = parse_date(res_to)
        ref_end = parsed_res_to or date.today()
        ref_start = parse_date(res_from)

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
        if parsed_res_to:
            cq = cq.filter(ResidenceChange.effective_date <= ref_end)
        changes_in_range = cq.count()

    allowed_tabs = []
    if can_view_finance:
        allowed_tabs.extend(["overview", "parking", "utilities", "overdue"])
    if can_view_campaigns:
        allowed_tabs.append("campaigns")
    if can_view_residents:
        allowed_tabs.append("residents")

    req_tab = request.args.get("tab", "").strip().lower()
    if req_tab in allowed_tabs:
        active_tab = req_tab
    elif can_view_campaigns and any(request.args.get(k) for k in ("campaign_id", "camp_from", "camp_to")):
        active_tab = "campaigns"
    elif can_view_residents and any(request.args.get(k) for k in ("res_from", "res_to")):
        active_tab = "residents"
    elif can_view_finance and vehicle_type_filter and not service_type_filter:
        active_tab = "parking"
    elif can_view_finance and service_type_filter and not vehicle_type_filter:
        active_tab = "utilities"
    elif can_view_finance and request.args.get("min_periods") and not request.args.get("period"):
        active_tab = "overdue"
    else:
        active_tab = allowed_tabs[0] if allowed_tabs else "campaigns"

    return render_template(
        "reports/index.html",
        active_tab=active_tab,
        can_view_finance=can_view_finance,
        can_view_campaigns=can_view_campaigns,
        can_view_residents=can_view_residents,
        periods=periods,
        selected_month=selected_month,
        min_debt_periods=min_debt_periods,
        apt_q=apt_q,
        vehicle_type_filter=vehicle_type_filter,
        service_type_filter=service_type_filter,
        vehicle_types=VEHICLE_TYPE_LABELS,
        service_types=UTILITY_SERVICE_LABELS,
        monthly_summary=monthly_summary,
        fee_breakdown=fee_breakdown,
        unpaid_households=unpaid_households,
        long_debt_rows=long_debt_rows,
        household_reconciliation=household_reconciliation,
        parking_summary=parking_summary,
        parking_details=parking_details,
        utility_summary=utility_summary,
        utility_details=utility_details,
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
        total_occupied=total_occupied,
        temp_res_count=temp_res_count,
        temp_abs_count=temp_abs_count,
        changes_in_range=changes_in_range,
    )


@reports_bp.route("/export/monthly.xlsx")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def export_monthly_excel():
    user = get_current_user()
    period_month = request.args.get("period", "")
    apt_q = request.args.get("apt_q", "").strip()
    bp = BillingPeriod.query.filter_by(period_month=period_month).first()
    rows = []
    if bp:
        by_apt = {}
        for inv in bp.invoices.all():
            if not _apt_matches_query(inv.apartment, apt_q):
                continue
            entry = by_apt.setdefault(
                inv.apartment, {"standard": 0, "parking": 0, "utility": 0, "due": 0, "paid": 0}
            )
            cat = inv.fee_type.fee_category
            if cat == "PARKING":
                entry["parking"] += inv.amount_due
            elif cat == "UTILITY":
                entry["utility"] += inv.amount_due
            else:
                entry["standard"] += inv.amount_due
            entry["due"] += inv.amount_due
            entry["paid"] += inv.amount_paid
        for idx, (apt, d) in enumerate(sorted(by_apt.items(), key=lambda x: x[0].code), start=1):
            rows.append([
                idx,
                apt.code,
                apt.current_owner_name,
                apt.phone,
                d["standard"],
                d["parking"],
                d["utility"],
                d["due"],
                d["paid"],
                max(0, d["due"] - d["paid"]),
            ])
    log_audit(user.id, "EXPORT_MONTHLY_REPORT", "reports", reason=f"Xuất Excel thu phí kỳ {period_month}")
    db.session.commit()
    stream = build_excel_bytes(
        f"BÁO CÁO TỔNG HỢP & ĐỐI SOÁT THU PHÍ KỲ {period_month}",
        [
            "STT", "Mã căn", "Chủ hộ", "SĐT",
            "Phí căn hộ (đ)", "Phí gửi xe (đ)", "Điện/Nước/Internet (đ)",
            "Tổng phải thu (đ)", "Đã thu (đ)", "Còn nợ (đ)",
        ],
        rows,
    )
    return send_file(stream, as_attachment=True, download_name=f"bao_cao_thu_phi_{period_month}.xlsx")


@reports_bp.route("/export/parking.xlsx")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def export_parking_excel():
    user = get_current_user()
    period_month = request.args.get("period", "").strip()
    vehicle_type = request.args.get("vehicle_type", "").strip().upper()
    apt_q = request.args.get("apt_q", "").strip()
    bp = BillingPeriod.query.filter_by(period_month=period_month).first() if period_month else None
    rows = []
    if bp:
        invs = [
            i for i in bp.invoices.all()
            if (i.fee_type.calc_method == CALC_PER_VEHICLE or i.fee_type.code in PARKING_FEE_CODES.values())
            and _apt_matches_query(i.apartment, apt_q)
        ]
        invs.sort(key=lambda x: (x.apartment.floor, x.apartment.code, x.fee_type_id))
        idx = 1
        for i in invs:
            vtype = _vehicle_type_from_invoice(i)
            if vehicle_type in VEHICLE_TYPE_LABELS and vtype != vehicle_type:
                continue
            rows.append([
                idx,
                period_month,
                i.apartment.code,
                i.apartment.current_owner_name,
                VEHICLE_TYPE_LABELS[vtype],
                i.quantity_snapshot,
                i.unit_price_snapshot,
                i.description_snapshot,
                i.amount_due,
                i.amount_paid,
                i.remaining_amount,
                STATUS_LABELS.get(i.status, i.status),
            ])
            idx += 1
    log_audit(
        user.id,
        "EXPORT_PARKING_REPORT",
        "reports",
        reason=f"Xuất Excel báo cáo gửi xe kỳ {period_month} ({vehicle_type or 'Tất cả'})",
    )
    db.session.commit()
    stream = build_excel_bytes(
        f"BÁO CÁO PHÍ GỬI XE KỲ {period_month or 'CHƯA CHỌN'} — BLUEMOON",
        [
            "STT", "Kỳ", "Mã căn", "Chủ hộ", "Loại xe",
            "Số xe", "Đơn giá snapshot (đ)", "Diễn giải / Biển số",
            "Phải thu (đ)", "Đã thu (đ)", "Còn nợ (đ)", "Trạng thái",
        ],
        rows,
    )
    return send_file(stream, as_attachment=True, download_name=f"bao_cao_gui_xe_{period_month or 'all'}.xlsx")


@reports_bp.route("/export/utilities.xlsx")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def export_utilities_excel():
    user = get_current_user()
    period_month = request.args.get("period", "").strip()
    service_type = request.args.get("service_type", "").strip().upper()
    apt_q = request.args.get("apt_q", "").strip()

    q = UtilityBill.query.join(Apartment)
    if period_month:
        q = q.filter(UtilityBill.period_month == period_month)
    if service_type in UTILITY_SERVICE_LABELS:
        q = q.filter(UtilityBill.service_type == service_type)
    bills = [
        b
        for b in q.order_by(UtilityBill.period_month.desc(), Apartment.floor.asc(), Apartment.code.asc()).all()
        if _apt_matches_query(b.apartment, apt_q)
    ]

    rows = []
    for idx, b in enumerate(bills, start=1):
        paid_val = b.invoice.amount_paid if b.invoice else 0
        rows.append([
            idx,
            b.period_month,
            b.apartment.code,
            b.apartment.current_owner_name,
            b.service_label,
            b.bill_ref,
            b.provider_name or "",
            format_date_vn(b.due_date),
            b.amount,
            paid_val,
            max(0, b.amount - paid_val),
            STATUS_LABELS.get(b.status, b.status),
        ])
    log_audit(
        user.id,
        "EXPORT_UTILITIES_REPORT",
        "reports",
        reason=f"Xuất Excel đối soát hóa đơn tiện ích kỳ {period_month or 'Tất cả'} ({service_type or 'Tất cả'})",
    )
    db.session.commit()
    stream = build_excel_bytes(
        f"BÁO CÁO ĐỐI SOÁT HÓA ĐƠN ĐIỆN · NƯỚC · INTERNET KỲ {period_month or 'TẤT CẢ'} — BLUEMOON",
        [
            "STT", "Kỳ", "Mã căn", "Chủ hộ", "Dịch vụ",
            "Mã hóa đơn / Tham chiếu", "Nhà cung cấp", "Hạn thanh toán",
            "Số tiền (đ)", "Đã thu (đ)", "Còn nợ (đ)", "Trạng thái",
        ],
        rows,
    )
    return send_file(stream, as_attachment=True, download_name=f"bao_cao_tien_ich_{period_month or 'all'}.xlsx")


@reports_bp.route("/export/overdue.xlsx")
@role_required(ROLE_ADMIN, ROLE_ACCOUNTANT)
def export_overdue_excel():
    user = get_current_user()
    min_periods = max(1, parse_int(request.args.get("min_periods"), 2) or 2)
    apt_q = request.args.get("apt_q", "").strip()
    rows = []
    for idx, row in enumerate(_overdue_households(min_periods, apt_q), start=1):
        apt = row["apt"]
        rows.append([idx, apt.code, apt.current_owner_name, apt.phone, row["period_count"], row["total"]])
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
    campaign_id = parse_int(request.args.get("campaign_id"))
    d_from = parse_date(request.args.get("camp_from"))
    d_to = parse_date(request.args.get("camp_to"))

    q = _campaign_allocations(d_from, d_to).join(Campaign)
    if campaign_id:
        q = q.filter(PaymentAllocation.campaign_id == campaign_id)

    allocs = q.order_by(Payment.paid_at.desc()).all()
    rows = []
    for idx, a in enumerate(allocs, start=1):
        rows.append([
            idx,
            a.campaign.name,
            a.payment.receipt_no,
            a.payment.apartment.code,
            a.payment.payer_name or a.payment.apartment.current_owner_name,
            format_datetime_vn(a.payment.paid_at),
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
            r.effective_status,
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
