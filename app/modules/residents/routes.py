"""Phân hệ Quản lý Căn hộ, Import Excel Xem trước, Chuyển nhượng, Nhân khẩu & Tạm trú (SCR-04, SCR-05).

Theo Ma trận Bất kiêm nhiệm thực tế:
- Quản lý Cư dân (ROLE_STAFF): Chịu trách nhiệm chính cập nhật căn hộ, chuyển nhượng, nhân khẩu, tạm trú.
- Trưởng BQT (ROLE_ADMIN): Chỉ xem tổng hợp/giám sát căn hộ & nhân khẩu (không tự sửa hằng ngày).
- Kế toán & Thủ quỹ: Chỉ xem danh mục căn hộ cơ bản (mã căn, m², chủ hộ, SĐT), bị chặn xem CCCD/nhân khẩu.
"""

from datetime import date
import io
import json
import os
from flask import abort, current_app, flash, redirect, render_template, request, send_file, url_for
from openpyxl import load_workbook
from app.decorators import get_current_user, role_required
from app.models import (
    APT_OCCUPIED,
    APT_VACANT,
    Apartment,
    DEFAULT_PARKING_PRICES,
    OwnerHistory,
    REGISTERED_RES_STATUSES,
    RES_DECEASED,
    RES_MOVED_OUT,
    RES_PERMANENT,
    RES_TEMP_ABSENCE,
    RES_TEMP_RESIDENCE,
    ROLE_ACCOUNTANT,
    ROLE_ADMIN,
    ROLE_STAFF,
    ROLE_TREASURER,
    ResidenceChange,
    Resident,
    STATUS_ACTIVE,
    STATUS_ENDED,
    STATUS_INACTIVE,
    TempResidence,
    UNIT_APARTMENT,
    UNIT_TYPE_LABELS,
    VEHICLE_CAR,
    VEHICLE_MOTORBIKE,
    VEHICLE_TYPE_LABELS,
    Vehicle,
    db,
)
from app.modules.residents import residents_bp
from app.utils import (
    build_excel_bytes,
    log_audit,
    normalize_plate,
    paginate_items,
    parse_date,
    parse_float,
    parse_int,
    sort_items,
    strip_accents,
)

ACTIVE_RES_STATUSES = (RES_PERMANENT, RES_TEMP_RESIDENCE, RES_TEMP_ABSENCE)


def _staging_file(user_id: int) -> str:
    os.makedirs(current_app.config["INSTANCE_DIR"], exist_ok=True)
    return os.path.join(current_app.config["INSTANCE_DIR"], f"import_staging_{user_id}.json")


@residents_bp.route("/apartments", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_STAFF, ROLE_ACCOUNTANT, ROLE_TREASURER)
def apartments():
    user = get_current_user()
    can_manage = user.role == ROLE_STAFF
    can_view_residents = user.role in (ROLE_ADMIN, ROLE_STAFF)

    if request.method == "POST":
        if not can_manage:
            log_audit(user.id, "ACCESS_DENIED", "apartments", reason="Chỉ Quản lý Cư dân được thêm/sửa/xóa căn hộ")
            db.session.commit()
            abort(403)

        action = request.form.get("action")
        if action == "create":
            code = request.form.get("code", "").strip().upper()
            floor = parse_int(request.form.get("floor"))
            unit_type = request.form.get("unit_type", UNIT_APARTMENT)
            raw_area = parse_float(request.form.get("area_m2"))
            area_m2 = round(raw_area, 2) if raw_area is not None else -1
            owner_name = request.form.get("owner_name", "").strip()
            phone = request.form.get("phone", "").strip()

            if not code:
                flash("Mã căn hộ không được để trống.", "danger")
            elif floor is None or floor < 1 or floor > 30:
                flash("Tầng không hợp lệ (phải là số nguyên từ 1 đến 30).", "danger")
            elif area_m2 <= 0:
                flash("Diện tích căn hộ không hợp lệ (phải là số lớn hơn 0 m²).", "danger")
            elif Apartment.query.filter_by(code=code).first():
                flash("Mã căn hộ đã tồn tại.", "danger")
            else:
                apt = Apartment(
                    code=code,
                    floor=floor,
                    unit_type=unit_type if unit_type in UNIT_TYPE_LABELS else UNIT_APARTMENT,
                    area_m2=area_m2,
                    current_owner_name=owner_name,
                    owner_name_unsigned=strip_accents(owner_name),
                    phone=phone,
                    status=APT_OCCUPIED if owner_name else APT_VACANT,
                )
                db.session.add(apt)
                db.session.flush()
                if owner_name:
                    db.session.add(
                        OwnerHistory(
                            apartment_id=apt.id,
                            owner_name=owner_name,
                            phone=phone,
                            start_date=date.today(),
                            note="Khởi tạo chủ hộ",
                            recorded_by=user.id,
                        )
                    )
                log_audit(user.id, "CREATE_APARTMENT", "apartments", apt.id, new_value=f"{code} ({area_m2}m²)")
                db.session.commit()
                flash(f"Đã thêm căn hộ {code}.", "success")

        elif action == "edit":
            apt_id = parse_int(request.form.get("apartment_id"), 0)
            apt = db.get_or_404(Apartment, apt_id)
            floor = parse_int(request.form.get("floor"))
            unit_type = request.form.get("unit_type", apt.unit_type)
            raw_area = parse_float(request.form.get("area_m2"))
            area_m2 = round(raw_area, 2) if raw_area is not None else -1
            phone = request.form.get("phone", "").strip()

            if floor is None or floor < 1 or floor > 30:
                flash("Tầng phải là số nguyên từ 1 đến 30.", "danger")
            elif area_m2 <= 0:
                flash("Diện tích phải là số lớn hơn 0 m².", "danger")
            else:
                old_val = f"Tầng {apt.floor}, {apt.unit_type}, {apt.area_m2}m², SĐT {apt.phone}"
                apt.floor = floor
                if unit_type in UNIT_TYPE_LABELS:
                    apt.unit_type = unit_type
                apt.area_m2 = area_m2
                apt.phone = phone
                log_audit(
                    user.id,
                    "UPDATE_APARTMENT",
                    "apartments",
                    apt.id,
                    old_value=old_val,
                    new_value=f"Tầng {floor}, {apt.unit_type}, {area_m2}m², SĐT {phone}",
                    reason="Cập nhật thông tin căn hộ (không đổi tiền các kỳ thu cũ)",
                )
                db.session.commit()
                flash(f"Đã cập nhật căn hộ {apt.code} (công nợ các kỳ đã phát hành giữ nguyên).", "success")

        elif action == "delete":
            apt_id = parse_int(request.form.get("apartment_id"), 0)
            apt = db.get_or_404(Apartment, apt_id)
            if apt.has_transactions:
                flash(
                    f"Không thể xóa căn hộ {apt.code} vì đã phát sinh kỳ thu hoặc giao dịch tài chính.",
                    "danger",
                )
            elif apt.residents.count() > 0:
                flash(f"Không thể xóa căn hộ {apt.code} vì đang có hồ sơ lịch sử nhân khẩu.", "danger")
            elif apt.vehicles.count() > 0:
                flash(f"Không thể xóa căn hộ {apt.code} vì đang có dữ liệu phương tiện đăng ký.", "danger")
            else:
                code = apt.code
                OwnerHistory.query.filter_by(apartment_id=apt.id).delete()
                db.session.delete(apt)
                log_audit(user.id, "DELETE_APARTMENT", "apartments", apt.id, old_value=code)
                db.session.commit()
                flash(f"Đã xóa căn hộ {code}.", "success")

        return redirect(url_for("residents.apartments"))

    q = request.args.get("q", "").strip()
    floor_filter = parse_int(request.args.get("floor"))
    unit_type = request.args.get("unit_type", "").strip()
    status = request.args.get("status", "").strip()
    sort_key = request.args.get("sort", "floor_code").strip()
    sort_dir = request.args.get("dir", "asc").strip()
    page = parse_int(request.args.get("page"), 1) or 1
    per_page = parse_int(request.args.get("per_page"), 12) or 12
    if per_page not in (12, 24, 48):
        per_page = 12

    query = Apartment.query
    if floor_filter:
        query = query.filter_by(floor=floor_filter)
    if unit_type:
        query = query.filter_by(unit_type=unit_type)
    if status:
        query = query.filter_by(status=status)

    apts = query.order_by(Apartment.floor.asc(), Apartment.code.asc()).all()
    if q:
        q_clean = strip_accents(q)
        apts = [
            a
            for a in apts
            if q_clean in a.code.lower() or q_clean in (a.owner_name_unsigned or "") or q_clean in (a.phone or "")
        ]

    sorted_apts, active_sort, active_dir = sort_items(
        apts,
        sort_key,
        sort_dir,
        {
            "floor_code": lambda a: (a.floor, a.code),
            "code": lambda a: a.code,
            "area": lambda a: (a.area_m2, a.code),
            "debt": lambda a: (a.total_debt, a.code),
        },
        default_sort="floor_code",
        default_dir="asc",
    )
    pagination = paginate_items(sorted_apts, page=page, per_page=per_page)

    return render_template(
        "residents/apartments.html",
        apartments=pagination["items"],
        pagination=pagination,
        q=q,
        floor_filter=floor_filter,
        unit_type=unit_type,
        status=status,
        sort_key=active_sort,
        sort_dir=active_dir,
        per_page=per_page,
        unit_types=UNIT_TYPE_LABELS,
        can_manage=can_manage,
        can_view_residents=can_view_residents,
    )


@residents_bp.route("/apartments/template.xlsx")
@role_required(ROLE_STAFF)
def download_import_template():
    stream = build_excel_bytes(
        "MẪU IMPORT DANH SÁCH CĂN HỘ BLUEMOON",
        ["Mã căn", "Tầng", "Loại căn (APARTMENT/KIOT/PODIUM/PENTHOUSE)", "Diện tích (m2)", "Chủ hộ", "SĐT"],
        [
            ["0901", 9, "APARTMENT", 82.5, "Nguyễn Văn An", "0912345678"],
            ["D0301", 3, "PODIUM", 115.0, "Trần Minh Đức", "0987654321"],
        ],
    )
    return send_file(stream, as_attachment=True, download_name="mau_import_can_ho.xlsx")


@residents_bp.route("/apartments/import-preview", methods=["POST"])
@role_required(ROLE_STAFF)
def import_preview():
    user = get_current_user()
    file = request.files.get("excel_file")
    if not file or not file.filename or not file.filename.lower().endswith(".xlsx"):
        flash("Vui lòng chọn tệp Excel (.xlsx) hợp lệ.", "danger")
        return redirect(url_for("residents.apartments"))

    try:
        wb = load_workbook(io.BytesIO(file.read()), data_only=True)
    except Exception:
        flash("Không thể đọc tệp Excel. Vui lòng kiểm tra lại định dạng .xlsx.", "danger")
        return redirect(url_for("residents.apartments"))

    ws = wb.active
    header_row_idx = 1
    headers_raw = []
    for r_idx in range(1, min(5, ws.max_row + 1)):
        vals = [strip_accents(str(c or "")) for c in next(ws.iter_rows(min_row=r_idx, max_row=r_idx, values_only=True))]
        if any("ma can" in v for v in vals):
            header_row_idx = r_idx
            headers_raw = vals
            break

    required_checks = [
        ("Mã căn", "ma can"),
        ("Tầng", "tang"),
        ("Loại căn", "loai"),
        ("Diện tích", "dien tich"),
        ("Chủ hộ", "chu ho"),
        ("SĐT", "sdt"),
    ]
    if not headers_raw:
        flash("Tệp Excel sai mẫu: Không tìm thấy dòng tiêu đề chứa cột 'Mã căn'.", "danger")
        return redirect(url_for("residents.apartments"))

    missing_cols = [label for label, key in required_checks if not any(key in h for h in headers_raw)]
    if missing_cols:
        flash(f"Tệp Excel thiếu cột bắt buộc: {', '.join(missing_cols)}.", "danger")
        return redirect(url_for("residents.apartments"))

    existing_by_code = {a.code.upper(): a for a in Apartment.query.all()}
    existing_owners_unsigned = {
        a.owner_name_unsigned: a for a in existing_by_code.values() if a.owner_name_unsigned
    }

    valid_rows = []
    suspected_rows = []
    error_rows = []
    seen_codes_in_file = {}

    for idx, row in enumerate(ws.iter_rows(min_row=header_row_idx + 1, values_only=True), start=header_row_idx + 1):
        if not row or all(c is None or str(c).strip() == "" for c in row):
            continue
        code = str(row[0] or "").strip().upper()
        floor = parse_int(row[1], 0) or 0
        utype = str(row[2] if len(row) > 2 and row[2] else UNIT_APARTMENT).strip().upper()
        if utype not in UNIT_TYPE_LABELS:
            utype = UNIT_APARTMENT
        raw_area = parse_float(row[3] if len(row) > 3 else 0, 0.0)
        area = round(raw_area, 2) if raw_area is not None else 0.0
        owner = str(row[4] if len(row) > 4 and row[4] else "").strip()
        phone = str(row[5] if len(row) > 5 and row[5] else "").strip()
        owner_unsigned = strip_accents(owner)

        item = {
            "row_no": idx,
            "code": code,
            "floor": floor,
            "unit_type": utype,
            "area_m2": area,
            "owner_name": owner,
            "phone": phone,
        }

        if not code:
            item["reason"] = "Thiếu mã căn hộ"
            error_rows.append(item)
        elif floor < 1 or floor > 30:
            item["reason"] = f"Tầng không hợp lệ ({floor}), yêu cầu 1..30"
            error_rows.append(item)
        elif area <= 0:
            item["reason"] = f"Diện tích phải > 0 ({area})"
            error_rows.append(item)
        elif code in seen_codes_in_file:
            prev = seen_codes_in_file[code]
            if owner_unsigned and owner_unsigned == strip_accents(prev["owner_name"]) and owner != prev["owner_name"]:
                item["reason"] = f"Nghi trùng tên khác dấu trong file với dòng {prev['row_no']} ('{prev['owner_name']}')"
                suspected_rows.append(item)
            else:
                item["reason"] = f"Trùng mã căn '{code}' ngay trong file (dòng {prev['row_no']})"
                error_rows.append(item)
        elif code in existing_by_code:
            ex = existing_by_code[code]
            if owner_unsigned and owner_unsigned == ex.owner_name_unsigned and owner != ex.current_owner_name:
                item["reason"] = f"Nghi trùng căn '{code}' khác dấu chủ hộ (CSDL: '{ex.current_owner_name}')"
                item["is_update_owner"] = True
                suspected_rows.append(item)
            else:
                item["reason"] = f"Mã căn '{code}' đã tồn tại trong CSDL"
                error_rows.append(item)
        else:
            seen_codes_in_file[code] = item
            if owner_unsigned and owner_unsigned in existing_owners_unsigned:
                ex_owner_apt = existing_owners_unsigned[owner_unsigned]
                if owner != ex_owner_apt.current_owner_name:
                    item["reason"] = (
                        f"Nghi trùng tên chủ hộ khác dấu với căn {ex_owner_apt.code} ('{ex_owner_apt.current_owner_name}')"
                    )
                    suspected_rows.append(item)
                    continue
            valid_rows.append(item)

    payload = {"valid": valid_rows, "suspected": suspected_rows, "errors": error_rows}
    with open(_staging_file(user.id), "w", encoding="utf-8") as fp:
        json.dump(payload, fp, ensure_ascii=False)

    return render_template(
        "residents/import_preview.html",
        valid_rows=valid_rows,
        suspected_rows=suspected_rows,
        error_rows=error_rows,
    )


@residents_bp.route("/apartments/import-errors.xlsx")
@role_required(ROLE_STAFF)
def export_import_errors():
    user = get_current_user()
    sfile = _staging_file(user.id)
    if not os.path.isfile(sfile):
        flash("Không có dữ liệu dòng lỗi gần đây.", "warning")
        return redirect(url_for("residents.apartments"))
    with open(sfile, "r", encoding="utf-8") as fp:
        payload = json.load(fp)
    rows = []
    for r in payload.get("errors", []) + payload.get("suspected", []):
        rows.append([r["row_no"], r["code"], r["floor"], r["unit_type"], r["area_m2"], r["owner_name"], r["phone"], r.get("reason", "")])
    stream = build_excel_bytes(
        "DANH SÁCH DÒNG LỖI / NGHI TRÙNG KHI IMPORT CĂN HỘ",
        ["Dòng Excel", "Mã căn", "Tầng", "Loại căn", "Diện tích", "Chủ hộ", "SĐT", "Lý do lỗi / Cảnh báo"],
        rows,
    )
    return send_file(stream, as_attachment=True, download_name="dong_loi_import_can_ho.xlsx")


@residents_bp.route("/apartments/import-confirm", methods=["POST"])
@role_required(ROLE_STAFF)
def import_confirm():
    user = get_current_user()
    sfile = _staging_file(user.id)
    if not os.path.isfile(sfile):
        flash("Phiên xem trước đã hết hạn, vui lòng tải lại tệp Excel.", "warning")
        return redirect(url_for("residents.apartments"))

    with open(sfile, "r", encoding="utf-8") as fp:
        payload = json.load(fp)

    approved_suspect_rows = {
        parsed for x in request.form.getlist("approve_suspect") if (parsed := parse_int(x)) is not None
    }
    added = 0
    updated = 0

    for item in payload.get("valid", []):
        if Apartment.query.filter_by(code=item["code"]).first():
            continue
        apt = Apartment(
            code=item["code"],
            floor=item["floor"],
            unit_type=item["unit_type"],
            area_m2=item["area_m2"],
            current_owner_name=item["owner_name"],
            owner_name_unsigned=strip_accents(item["owner_name"]),
            phone=item["phone"],
            status=APT_OCCUPIED if item["owner_name"] else APT_VACANT,
        )
        db.session.add(apt)
        db.session.flush()
        if item["owner_name"]:
            db.session.add(
                OwnerHistory(
                    apartment_id=apt.id,
                    owner_name=item["owner_name"],
                    phone=item["phone"],
                    start_date=date.today(),
                    note="Import từ Excel",
                    recorded_by=user.id,
                )
            )
        added += 1

    for item in payload.get("suspected", []):
        if item["row_no"] not in approved_suspect_rows:
            continue
        existing = Apartment.query.filter_by(code=item["code"]).first()
        if existing and item.get("is_update_owner"):
            existing.current_owner_name = item["owner_name"]
            existing.owner_name_unsigned = strip_accents(item["owner_name"])
            if item["phone"]:
                existing.phone = item["phone"]
            updated += 1
        elif not existing:
            apt = Apartment(
                code=item["code"],
                floor=item["floor"],
                unit_type=item["unit_type"],
                area_m2=item["area_m2"],
                current_owner_name=item["owner_name"],
                owner_name_unsigned=strip_accents(item["owner_name"]),
                phone=item["phone"],
                status=APT_OCCUPIED if item["owner_name"] else APT_VACANT,
            )
            db.session.add(apt)
            added += 1

    log_audit(
        user.id,
        "IMPORT_APARTMENTS_EXCEL",
        "apartments",
        new_value=f"Thêm mới {added}, chuẩn hóa dấu {updated}, lỗi bỏ qua {len(payload.get('errors', []))}",
    )
    db.session.commit()
    try:
        os.remove(sfile)
    except OSError:
        pass
    flash(f"Đã nhập thành công {added} căn hộ mới (và cập nhật {updated} dòng nghi trùng dấu).", "success")
    return redirect(url_for("residents.apartments"))


@residents_bp.route("/apartments/<int:apt_id>", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_STAFF)
def apartment_detail(apt_id: int):
    user = get_current_user()
    can_manage = user.role == ROLE_STAFF
    apt = db.get_or_404(Apartment, apt_id)

    if request.method == "POST":
        if not can_manage:
            log_audit(user.id, "ACCESS_DENIED", "residents", apt.id, reason="Chỉ Quản lý Cư dân được cập nhật nhân khẩu/chuyển nhượng")
            db.session.commit()
            abort(403)

        action = request.form.get("action")
        if action == "transfer":
            new_owner = request.form.get("new_owner_name", "").strip()
            new_cccd = request.form.get("new_owner_cccd", "").strip()
            new_phone = request.form.get("new_phone", "").strip()
            tdate = parse_date(request.form.get("transfer_date"), date.today())
            note = request.form.get("note", "").strip() or "Chuyển nhượng căn hộ"

            current_hists = (
                OwnerHistory.query.filter_by(apartment_id=apt.id, end_date=None)
                .order_by(OwnerHistory.start_date.desc(), OwnerHistory.id.desc())
                .all()
            )
            latest_start = current_hists[0].start_date if current_hists else None

            if not new_owner:
                flash("Vui lòng nhập tên chủ hộ mới.", "danger")
            elif tdate is None:
                flash("Ngày chuyển nhượng không đúng định dạng.", "danger")
            elif tdate > date.today():
                flash("Ngày chuyển nhượng không được vượt quá hôm nay.", "danger")
            elif latest_start and tdate < latest_start:
                flash(
                    f"Ngày chuyển nhượng không được trước ngày bắt đầu sở hữu hiện tại ({latest_start:%d/%m/%Y}).",
                    "danger",
                )
            elif new_cccd and (len(new_cccd) != 12 or not new_cccd.isdigit()):
                flash("CCCD chủ hộ mới phải gồm đúng 12 chữ số.", "danger")
            else:
                for hist in current_hists:
                    hist.end_date = tdate
                db.session.flush()

                # Hạ cờ chủ hộ trên nhân khẩu cũ để đồng bộ với OwnerHistory mới
                prev_owners = apt.residents.filter(
                    Resident.is_owner.is_(True), Resident.status.in_(ACTIVE_RES_STATUSES)
                ).all()
                for prev in prev_owners:
                    if new_cccd and prev.cccd == new_cccd:
                        continue
                    prev.is_owner = False
                    if prev.relationship.lower() == "chủ hộ":
                        prev.relationship = "Thành viên"
                    db.session.add(
                        ResidenceChange(
                            resident_id=prev.id,
                            apartment_id=apt.id,
                            change_type="Đổi chủ hộ",
                            effective_date=tdate,
                            note=f"Chuyển nhượng căn hộ {apt.code} sang {new_owner}",
                            recorded_by=user.id,
                        )
                    )

                matched_new_owner = None
                if new_cccd:
                    matched_new_owner = apt.residents.filter(
                        Resident.cccd == new_cccd, Resident.status.in_(ACTIVE_RES_STATUSES)
                    ).first()
                    if matched_new_owner:
                        matched_new_owner.is_owner = True
                        matched_new_owner.relationship = "Chủ hộ"

                db.session.add(
                    OwnerHistory(
                        apartment_id=apt.id,
                        owner_resident_id=matched_new_owner.id if matched_new_owner else None,
                        owner_name=new_owner,
                        owner_cccd=new_cccd,
                        phone=new_phone,
                        start_date=tdate,
                        end_date=None,
                        note=note,
                        recorded_by=user.id,
                    )
                )
                old_owner = apt.current_owner_name
                debt_snapshot = apt.total_debt
                apt.current_owner_name = new_owner
                apt.owner_name_unsigned = strip_accents(new_owner)
                apt.phone = new_phone
                apt.status = APT_OCCUPIED
                audit_reason = f"{note} | Nợ tại thời điểm bàn giao: {debt_snapshot}đ" if debt_snapshot > 0 else note
                log_audit(
                    user.id,
                    "TRANSFER_APARTMENT",
                    "apartments",
                    apt.id,
                    old_value=old_owner,
                    new_value=f"{new_owner} (từ {tdate})",
                    reason=audit_reason,
                )
                db.session.commit()
                flash(f"Đã chuyển nhượng căn hộ {apt.code} sang chủ mới: {new_owner}.", "success")

        elif action == "add_resident":
            full_name = request.form.get("full_name", "").strip()
            dob = parse_date(request.form.get("dob"))
            gender = request.form.get("gender", "Nam")
            cccd = request.form.get("cccd", "").strip() or None
            relationship = request.form.get("relationship", "Thành viên").strip()
            is_owner = relationship.lower() == "chủ hộ" or request.form.get("is_owner") == "1"
            replace_owner = request.form.get("replace_owner") == "1"
            occupation = request.form.get("occupation", "").strip()
            status = request.form.get("status", RES_PERMANENT)
            change_type = request.form.get("change_type", "Chuyển đến")
            eff_date = parse_date(request.form.get("effective_date"), date.today())

            existing_owner = apt.residents.filter(
                Resident.is_owner.is_(True), Resident.status.in_(ACTIVE_RES_STATUSES)
            ).first()

            if not full_name or dob is None:
                flash("Họ tên và ngày sinh hợp lệ là bắt buộc.", "danger")
            elif eff_date is None or eff_date > date.today():
                flash("Ngày hiệu lực biến động không hợp lệ hoặc vượt quá hôm nay.", "danger")
            elif cccd and (len(cccd) != 12 or not cccd.isdigit()):
                flash("CCCD phải gồm đúng 12 chữ số (hoặc để trống với trẻ < 14 tuổi).", "danger")
            elif cccd and Resident.query.filter_by(cccd=cccd).first():
                flash(f"Số CCCD {cccd} đã tồn tại trong hệ thống.", "danger")
            elif is_owner and existing_owner and not replace_owner:
                flash(
                    f"Hộ đã có chủ hộ ({existing_owner.full_name}). Vui lòng tích chọn 'Thay thế chủ hộ hiện tại' hoặc chọn quan hệ khác.",
                    "danger",
                )
            else:
                if is_owner and existing_owner and replace_owner:
                    existing_owner.is_owner = False
                    if existing_owner.relationship.lower() == "chủ hộ":
                        existing_owner.relationship = "Thành viên"
                if is_owner:
                    relationship = "Chủ hộ"
                    apt.current_owner_name = full_name
                    apt.owner_name_unsigned = strip_accents(full_name)
                    apt.status = APT_OCCUPIED

                res = Resident(
                    apartment_id=apt.id,
                    full_name=full_name,
                    dob=dob,
                    gender=gender,
                    cccd=cccd,
                    relationship=relationship,
                    is_owner=is_owner,
                    occupation=occupation,
                    status=status,
                )
                db.session.add(res)
                db.session.flush()
                if is_owner:
                    open_hist = OwnerHistory.query.filter_by(apartment_id=apt.id, end_date=None).first()
                    if existing_owner and replace_owner and open_hist:
                        close_date = max(eff_date, open_hist.start_date)
                        open_hist.end_date = close_date
                        db.session.flush()
                        db.session.add(
                            OwnerHistory(
                                apartment_id=apt.id,
                                owner_resident_id=res.id,
                                owner_name=full_name,
                                owner_cccd=cccd or "",
                                phone=apt.phone,
                                start_date=close_date,
                                end_date=None,
                                note=f"Thay thế chủ hộ {existing_owner.full_name}",
                                recorded_by=user.id,
                            )
                        )
                    elif open_hist:
                        open_hist.owner_resident_id = res.id
                        open_hist.owner_name = full_name
                        if cccd:
                            open_hist.owner_cccd = cccd
                    else:
                        db.session.add(
                            OwnerHistory(
                                apartment_id=apt.id,
                                owner_resident_id=res.id,
                                owner_name=full_name,
                                owner_cccd=cccd or "",
                                phone=apt.phone,
                                start_date=eff_date,
                                end_date=None,
                                note="Đăng ký chủ hộ",
                                recorded_by=user.id,
                            )
                        )
                db.session.add(
                    ResidenceChange(
                        resident_id=res.id,
                        apartment_id=apt.id,
                        change_type=change_type,
                        effective_date=eff_date,
                        note=f"{change_type} vào căn {apt.code}",
                        recorded_by=user.id,
                    )
                )
                log_audit(user.id, "ADD_RESIDENT", "residents", res.id, new_value=f"{full_name} ({apt.code} - {change_type})")
                db.session.commit()
                flash(f"Đã thêm nhân khẩu {full_name} ({change_type}).", "success")

        elif action == "edit_resident":
            res_id = parse_int(request.form.get("resident_id"), 0)
            res = db.get_or_404(Resident, res_id)
            if res.apartment_id != apt.id:
                abort(404)
            full_name = request.form.get("full_name", "").strip()
            dob = parse_date(request.form.get("dob"))
            gender = request.form.get("gender", res.gender)
            cccd = request.form.get("cccd", "").strip() or None
            relationship = request.form.get("relationship", res.relationship).strip()
            occupation = request.form.get("occupation", "").strip()

            dup_cccd = Resident.query.filter(Resident.cccd == cccd, Resident.id != res.id).first() if cccd else None
            if not full_name or dob is None:
                flash("Họ tên và ngày sinh hợp lệ không được để trống.", "danger")
            elif cccd and (len(cccd) != 12 or not cccd.isdigit()):
                flash("CCCD phải đúng 12 chữ số.", "danger")
            elif dup_cccd:
                flash(f"Số CCCD {cccd} đã thuộc về nhân khẩu khác.", "danger")
            else:
                res.full_name = full_name
                res.dob = dob
                res.gender = gender
                res.cccd = cccd
                res.relationship = "Chủ hộ" if res.is_owner else relationship
                res.occupation = occupation
                if res.is_owner:
                    apt.current_owner_name = full_name
                    apt.owner_name_unsigned = strip_accents(full_name)
                    open_hist = OwnerHistory.query.filter_by(apartment_id=apt.id, end_date=None).first()
                    if open_hist and (open_hist.owner_resident_id in (None, res.id)):
                        open_hist.owner_resident_id = res.id
                        open_hist.owner_name = full_name
                        open_hist.owner_cccd = cccd or ""
                log_audit(user.id, "UPDATE_RESIDENT", "residents", res.id, new_value=full_name)
                db.session.commit()
                flash(f"Đã cập nhật thông tin nhân khẩu {full_name}.", "success")

        elif action == "residence_change":
            res_id = parse_int(request.form.get("resident_id"), 0)
            change_type = request.form.get("change_type", "Chuyển đi")
            eff_date = parse_date(request.form.get("effective_date"))
            note = request.form.get("note", "").strip()
            new_owner_id = parse_int(request.form.get("new_owner_resident_id"))

            res = db.get_or_404(Resident, res_id)
            if res.apartment_id != apt.id:
                abort(404)
            if eff_date is None or eff_date > date.today():
                flash("Ngày hiệu lực biến động không hợp lệ hoặc ở tương lai.", "danger")
                return redirect(url_for("residents.apartment_detail", apt_id=apt.id))

            other_active = apt.residents.filter(
                Resident.id != res.id, Resident.status.in_(ACTIVE_RES_STATUSES)
            ).all()
            if res.is_owner and change_type in ("Chuyển đi", "Qua đời"):
                if other_active and not new_owner_id:
                    flash(
                        "Nhân khẩu này đang là Chủ hộ! Bắt buộc chọn một thành viên khác làm Chủ hộ mới trước khi lưu.",
                        "danger",
                    )
                    return redirect(url_for("residents.apartment_detail", apt_id=apt.id))
                res.is_owner = False
                open_hist = OwnerHistory.query.filter_by(apartment_id=apt.id, end_date=None).first()
                if open_hist:
                    open_hist.end_date = max(eff_date, open_hist.start_date)
                    db.session.flush()
                if new_owner_id:
                    new_owner_res = db.get_or_404(Resident, new_owner_id)
                    if new_owner_res.apartment_id != apt.id:
                        abort(404)
                    new_owner_res.is_owner = True
                    new_owner_res.relationship = "Chủ hộ"
                    apt.current_owner_name = new_owner_res.full_name
                    apt.owner_name_unsigned = strip_accents(new_owner_res.full_name)
                    db.session.add(
                        OwnerHistory(
                            apartment_id=apt.id,
                            owner_resident_id=new_owner_res.id,
                            owner_name=new_owner_res.full_name,
                            owner_cccd=new_owner_res.cccd or "",
                            phone=apt.phone,
                            start_date=max(eff_date, open_hist.start_date) if open_hist else eff_date,
                            end_date=None,
                            note=f"Tiếp nhận vai trò Chủ hộ thay cho {res.full_name}",
                            recorded_by=user.id,
                        )
                    )
                    db.session.add(
                        ResidenceChange(
                            resident_id=new_owner_res.id,
                            apartment_id=apt.id,
                            change_type="Đổi chủ hộ",
                            effective_date=eff_date,
                            note=f"Tiếp nhận vai trò Chủ hộ thay cho {res.full_name}",
                            recorded_by=user.id,
                        )
                    )
                else:
                    apt.current_owner_name = ""
                    apt.owner_name_unsigned = ""
                    apt.status = APT_VACANT
                    # Ngừng sử dụng các phương tiện của căn khi căn trở thành trống,
                    # tránh tiếp tục tính phí gửi xe cho căn đã chuyển đi (nợ ảo).
                    for veh in apt.vehicles.all():
                        if veh.status == STATUS_ACTIVE:
                            veh.status = STATUS_INACTIVE
                            veh.deactivated_date = eff_date if eff_date >= veh.registered_date else veh.registered_date
                            stop_note = f"Tự động ngừng do chủ hộ {change_type} ({eff_date:%d/%m/%Y})"
                            veh.note = stop_note if not veh.note else f"{veh.note} | {stop_note}"

            old_st = res.effective_status
            new_st = old_st
            if change_type == "Chuyển đi":
                res.status = new_st = RES_MOVED_OUT
            elif change_type == "Qua đời":
                res.status = new_st = RES_DECEASED

            db.session.add(
                ResidenceChange(
                    resident_id=res.id,
                    apartment_id=apt.id,
                    change_type=change_type,
                    effective_date=eff_date,
                    note=note,
                    recorded_by=user.id,
                )
            )
            log_audit(
                user.id,
                "RESIDENCE_CHANGE",
                "residents",
                res.id,
                old_value=old_st,
                new_value=new_st,
                reason=f"{change_type}: {note}",
            )
            db.session.commit()
            flash(f"Đã ghi nhận biến động '{change_type}' cho {res.full_name}.", "success")

        return redirect(url_for("residents.apartment_detail", apt_id=apt.id))

    residents = apt.residents.order_by(
        Resident.is_owner.desc(), Resident.effective_status.asc(), Resident.full_name.asc()
    ).all()
    active_members = [r for r in residents if r.status in ACTIVE_RES_STATUSES]
    histories = apt.owner_histories.all()
    change_logs = (
        ResidenceChange.query.join(Resident)
        .filter(Resident.apartment_id == apt.id)
        .order_by(ResidenceChange.effective_date.desc(), ResidenceChange.id.desc())
        .all()
    )
    vehicles = apt.vehicles.order_by(Vehicle.effective_status.asc(), Vehicle.vehicle_type.asc(), Vehicle.license_plate.asc()).all()
    active_hist = apt.active_owner_history
    return render_template(
        "residents/apartment_detail.html",
        apt=apt,
        residents=residents,
        active_members=active_members,
        histories=histories,
        change_logs=change_logs,
        vehicles=vehicles,
        today_iso=date.today().isoformat(),
        active_owner_start_iso=active_hist.start_date.isoformat() if active_hist else "",
        can_manage=can_manage,
    )


@residents_bp.route("/temp-residences", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_STAFF)
def temp_residences():
    user = get_current_user()
    can_manage = user.role == ROLE_STAFF

    if request.method == "POST":
        if not can_manage:
            log_audit(user.id, "ACCESS_DENIED", "temp_residences", reason="Chỉ Quản lý Cư dân được cập nhật tạm trú/tạm vắng")
            db.session.commit()
            abort(403)

        action = request.form.get("action")
        if action == "create":
            apt_id = parse_int(request.form.get("apartment_id"), 0)
            resident_id = parse_int(request.form.get("resident_id"))
            rtype = request.form.get("type", RES_TEMP_RESIDENCE)
            full_name = request.form.get("full_name", "").strip()
            cccd = request.form.get("cccd", "").strip()
            address = request.form.get("address", "").strip()
            destination = request.form.get("destination", "").strip()
            reason = request.form.get("reason", "").strip()
            start_d = parse_date(request.form.get("start_date"))
            end_d = parse_date(request.form.get("end_date"))

            linked_res = db.session.get(Resident, resident_id) if resident_id else None
            if linked_res:
                full_name = full_name or linked_res.full_name
                cccd = cccd or (linked_res.cccd or "")
                apt_id = linked_res.apartment_id

            if not apt_id or not db.session.get(Apartment, apt_id):
                flash("Căn hộ khai báo không hợp lệ.", "danger")
            elif not full_name:
                flash("Họ và tên người khai báo là bắt buộc.", "danger")
            elif start_d is None or end_d is None:
                flash("Ngày bắt đầu và ngày kết thúc không đúng định dạng.", "danger")
            elif cccd and (len(cccd) != 12 or not cccd.isdigit()):
                flash("Số CCCD phải gồm đúng 12 chữ số.", "danger")
            elif end_d < start_d:
                flash("Thời hạn không hợp lệ: 'Đến ngày' phải lớn hơn hoặc bằng 'Từ ngày'.", "danger")
            else:
                tr = TempResidence(
                    apartment_id=apt_id,
                    resident_id=linked_res.id if linked_res else None,
                    type=rtype,
                    full_name=full_name,
                    cccd=cccd,
                    address=address,
                    destination=destination,
                    reason=reason,
                    start_date=start_d,
                    end_date=end_d,
                    status=STATUS_ACTIVE,
                    recorded_by=user.id,
                )
                db.session.add(tr)
                db.session.flush()
                log_audit(user.id, "CREATE_TEMP_RESIDENCE", "temp_residences", tr.id, new_value=f"{full_name} ({rtype})")
                db.session.commit()
                flash(f"Đã ghi nhận khai báo {rtype} cho {full_name}.", "success")

        elif action == "end":
            temp_id = parse_int(request.form.get("temp_id"), 0)
            tr = db.get_or_404(TempResidence, temp_id)
            needs_confirmation = tr.needs_residency_confirmation
            registered_status = request.form.get("registered_status")
            if needs_confirmation and registered_status not in REGISTERED_RES_STATUSES:
                flash("Vui lòng xác nhận loại cư trú trước khi tạm vắng của nhân khẩu.", "danger")
                return redirect(url_for("residents.temp_residences"))

            closed = TempResidence.query.filter_by(id=tr.id, status=STATUS_ACTIVE).update(
                {TempResidence.status: STATUS_ENDED}
            )
            if closed:
                if needs_confirmation:
                    restored = Resident.query.filter_by(id=tr.resident_id, status=RES_TEMP_ABSENCE).update(
                        {Resident.status: registered_status}
                    )
                    if restored:
                        log_audit(
                            user.id, "RESTORE_RESIDENT_STATUS", "residents", tr.resident_id,
                            old_value=RES_TEMP_ABSENCE, new_value=registered_status,
                        )
                log_audit(user.id, "END_TEMP_RESIDENCE", "temp_residences", tr.id, new_value=STATUS_ENDED)
                db.session.commit()
                flash("Đã kết thúc hiệu lực hồ sơ tạm trú/tạm vắng.", "success")

        return redirect(url_for("residents.temp_residences"))

    q = request.args.get("q", "").strip()
    status_filter = request.args.get("status", "").strip().upper()
    sort_key = request.args.get("sort", "end_date").strip()
    sort_dir = request.args.get("dir", "asc").strip()
    page = parse_int(request.args.get("page"), 1) or 1

    records = TempResidence.query.options(db.joinedload(TempResidence.resident)).order_by(
        TempResidence.end_date.asc()
    ).all()
    if status_filter == "EXPIRING":
        records = [r for r in records if r.is_expiring_soon]
    elif status_filter == "ACTIVE":
        records = [r for r in records if r.effective_status == STATUS_ACTIVE]
    elif status_filter == "ENDED":
        records = [r for r in records if r.effective_status != STATUS_ACTIVE]
    if q:
        q_clean = strip_accents(q)
        records = [
            r
            for r in records
            if q_clean in r.apartment.code.lower()
            or q_clean in strip_accents(r.full_name)
            or q_clean in (r.cccd or "")
        ]

    sorted_records, active_sort, active_dir = sort_items(
        records,
        sort_key,
        sort_dir,
        {
            "end_date": lambda r: (r.end_date, r.id),
            "apt": lambda r: (r.apartment.code, r.end_date),
            "full_name": lambda r: (strip_accents(r.full_name), r.end_date),
            "status": lambda r: (0 if r.is_expiring_soon else (1 if r.effective_status == STATUS_ACTIVE else 2), r.end_date),
        },
        default_sort="end_date",
        default_dir="asc",
    )
    pagination = paginate_items(sorted_records, page=page, per_page=15)

    apts = Apartment.query.order_by(Apartment.code.asc()).all()
    all_residents = Resident.query.filter(Resident.effective_status.in_(REGISTERED_RES_STATUSES)).order_by(
        Resident.full_name.asc()
    ).all()
    return render_template(
        "residents/temp_residences.html",
        records=pagination["items"],
        pagination=pagination,
        q=q,
        status_filter=status_filter,
        sort_key=active_sort,
        sort_dir=active_dir,
        apartments=apts,
        all_residents=all_residents,
        can_manage=can_manage,
    )


@residents_bp.route("/vehicles", methods=["GET", "POST"])
@role_required(ROLE_ADMIN, ROLE_STAFF, ROLE_ACCOUNTANT)
def vehicles():
    """Quản lý phương tiện gửi xe theo hộ (v2.0).

    - Quản lý Cư dân (ROLE_STAFF): Thêm, cập nhật, ngừng sử dụng / kích hoạt lại phương tiện.
    - Trưởng BQT (ROLE_ADMIN) & Kế toán (ROLE_ACCOUNTANT): Chỉ xem đối soát.
    - Thủ quỹ (ROLE_TREASURER): Bị chặn (403).
    """
    user = get_current_user()
    can_manage = user.role == ROLE_STAFF

    if request.method == "POST":
        if not can_manage:
            log_audit(
                user.id,
                "ACCESS_DENIED",
                "vehicles",
                reason="Chỉ Quản lý Cư dân được thêm/sửa/ngừng phương tiện gửi xe",
            )
            db.session.commit()
            abort(403)

        action = request.form.get("action", "")
        next_apt_id = parse_int(request.form.get("return_apt_id"))
        redirect_target = (
            url_for("residents.apartment_detail", apt_id=next_apt_id)
            if next_apt_id
            else url_for("residents.vehicles")
        )

        if action == "create":
            apt_id = parse_int(request.form.get("apartment_id"), 0)
            vtype = request.form.get("vehicle_type", "").strip().upper()
            plate = normalize_plate(request.form.get("license_plate"))
            brand_color = request.form.get("brand_color", "").strip()
            reg_date = parse_date(request.form.get("registered_date"), date.today())
            note = request.form.get("note", "").strip()

            apt = db.session.get(Apartment, apt_id) if apt_id else None
            if not apt:
                flash("Vui lòng chọn căn hộ hợp lệ.", "danger")
            elif vtype not in VEHICLE_TYPE_LABELS:
                flash("Loại phương tiện không hợp lệ (chỉ chấp nhận Xe máy hoặc Ô tô).", "danger")
            elif not plate or len(plate) < 4:
                flash("Biển số xe là bắt buộc và tối thiểu 4 ký tự.", "danger")
            elif reg_date is None:
                flash("Ngày đăng ký không đúng định dạng.", "danger")
            elif Vehicle.reserved_plate_query(plate).first():
                flash(f"Biển số '{plate}' đang được đăng ký hoạt động cho một phương tiện khác.", "danger")
            else:
                veh = Vehicle(
                    apartment_id=apt.id,
                    vehicle_type=vtype,
                    license_plate=plate,
                    brand_color=brand_color,
                    status=STATUS_ACTIVE,
                    registered_date=reg_date,
                    note=note,
                    recorded_by=user.id,
                )
                db.session.add(veh)
                db.session.flush()
                log_audit(
                    user.id,
                    "CREATE_VEHICLE",
                    "vehicles",
                    veh.id,
                    new_value=f"{apt.code} · {VEHICLE_TYPE_LABELS[vtype]} · {plate} (từ {reg_date})",
                    reason=note,
                )
                db.session.commit()
                flash(f"Đã đăng ký {VEHICLE_TYPE_LABELS[vtype]} biển số {plate} cho căn {apt.code}.", "success")

        elif action == "edit":
            veh_id = parse_int(request.form.get("vehicle_id"), 0)
            veh = db.get_or_404(Vehicle, veh_id)
            apt_id = parse_int(request.form.get("apartment_id"), veh.apartment_id)
            vtype = request.form.get("vehicle_type", veh.vehicle_type).strip().upper()
            plate = normalize_plate(request.form.get("license_plate"))
            brand_color = request.form.get("brand_color", "").strip()
            reg_date = parse_date(request.form.get("registered_date"), veh.registered_date)
            note = request.form.get("note", "").strip()

            apt = db.session.get(Apartment, apt_id) if apt_id else None
            dup_active = (
                Vehicle.reserved_plate_query(plate).filter(Vehicle.id != veh.id).first()
                if plate and (veh.status == STATUS_ACTIVE or veh.effective_status != STATUS_INACTIVE)
                else None
            )
            if not apt:
                flash("Căn hộ sở hữu không hợp lệ.", "danger")
            elif vtype not in VEHICLE_TYPE_LABELS:
                flash("Loại phương tiện không hợp lệ.", "danger")
            elif not plate or len(plate) < 4:
                flash("Biển số xe không hợp lệ.", "danger")
            elif reg_date is None:
                flash("Ngày đăng ký không đúng định dạng.", "danger")
            elif veh.deactivated_date and reg_date > veh.deactivated_date:
                flash("Ngày đăng ký không được lớn hơn ngày ngừng sử dụng.", "danger")
            elif dup_active:
                flash(f"Biển số '{plate}' đã tồn tại trên phương tiện đang hoạt động khác.", "danger")
            else:
                old_val = f"{veh.apartment.code} · {veh.vehicle_type_label} · {veh.license_plate}"
                veh.apartment_id = apt.id
                veh.vehicle_type = vtype
                veh.license_plate = plate
                veh.brand_color = brand_color
                veh.registered_date = reg_date
                veh.note = note
                new_val = f"{apt.code} · {VEHICLE_TYPE_LABELS[vtype]} · {plate}"
                log_audit(
                    user.id,
                    "UPDATE_VEHICLE",
                    "vehicles",
                    veh.id,
                    old_value=old_val,
                    new_value=new_val,
                    reason=note or "Cập nhật thông tin phương tiện",
                )
                db.session.commit()
                flash(f"Đã cập nhật phương tiện {plate}.", "success")

        elif action == "deactivate":
            veh_id = parse_int(request.form.get("vehicle_id"), 0)
            veh = db.get_or_404(Vehicle, veh_id)
            deact_date = parse_date(request.form.get("deactivated_date"), date.today())
            reason = request.form.get("reason", "").strip() or "Ngừng gửi xe"

            if veh.status != STATUS_ACTIVE:
                flash("Phương tiện này đã ở trạng thái ngừng sử dụng.", "info")
            elif deact_date is None:
                flash("Ngày ngừng sử dụng không hợp lệ.", "danger")
            elif deact_date < veh.registered_date:
                flash("Ngày ngừng sử dụng không được nhỏ hơn ngày đăng ký.", "danger")
            else:
                veh.status = STATUS_INACTIVE
                veh.deactivated_date = deact_date
                veh.note = reason if not veh.note else f"{veh.note} | {reason}"
                log_audit(
                    user.id,
                    "DEACTIVATE_VEHICLE",
                    "vehicles",
                    veh.id,
                    old_value=f"{veh.apartment.code} · {veh.license_plate} (ACTIVE)",
                    new_value=f"{veh.apartment.code} · {veh.license_plate} (INACTIVE từ {deact_date})",
                    reason=reason,
                )
                db.session.commit()
                if deact_date > date.today():
                    flash(f"Đã lên lịch ngừng sử dụng phương tiện {veh.license_plate} từ {deact_date:%d/%m/%Y} (kỳ đã phát hành giữ nguyên).", "success")
                else:
                    flash(f"Đã ngừng sử dụng phương tiện {veh.license_plate} (kỳ đã phát hành giữ nguyên).", "success")

        elif action == "reactivate":
            veh_id = parse_int(request.form.get("vehicle_id"), 0)
            veh = db.get_or_404(Vehicle, veh_id)
            dup_active = Vehicle.reserved_plate_query(veh.license_plate).filter(Vehicle.id != veh.id).first()
            if veh.status == STATUS_ACTIVE:
                flash("Phương tiện đang ở trạng thái sử dụng.", "info")
            elif dup_active:
                flash(f"Không thể kích hoạt lại: biển số '{veh.license_plate}' đang thuộc phương tiện hoạt động khác.", "danger")
            else:
                veh.status = STATUS_ACTIVE
                veh.deactivated_date = None
                log_audit(
                    user.id,
                    "REACTIVATE_VEHICLE",
                    "vehicles",
                    veh.id,
                    old_value=STATUS_INACTIVE,
                    new_value=f"{veh.apartment.code} · {veh.license_plate} (ACTIVE)",
                    reason="Kích hoạt lại phương tiện",
                )
                db.session.commit()
                flash(f"Đã kích hoạt lại phương tiện {veh.license_plate}.", "success")

        return redirect(redirect_target)

    q = request.args.get("q", "").strip()
    vtype_filter = request.args.get("vehicle_type", "").strip().upper()
    status_filter = request.args.get("status", "").strip().upper()
    apt_filter = parse_int(request.args.get("apt_id"))
    sort_key = request.args.get("sort", "status").strip()
    sort_dir = request.args.get("dir", "asc").strip()
    page = parse_int(request.args.get("page"), 1) or 1

    query = Vehicle.query.join(Apartment)
    if vtype_filter in VEHICLE_TYPE_LABELS:
        query = query.filter(Vehicle.vehicle_type == vtype_filter)
    if status_filter in (STATUS_ACTIVE, STATUS_INACTIVE, "UPCOMING"):
        query = query.filter(Vehicle.effective_status == status_filter)
    if apt_filter:
        query = query.filter(Vehicle.apartment_id == apt_filter)

    all_vehicles = query.order_by(Vehicle.effective_status.asc(), Apartment.code.asc(), Vehicle.license_plate.asc()).all()
    if q:
        q_clean = strip_accents(q)
        all_vehicles = [
            v for v in all_vehicles
            if q_clean in v.license_plate.lower()
            or q_clean in v.apartment.code.lower()
            or q_clean in (v.apartment.owner_name_unsigned or "")
            or q_clean in strip_accents(v.brand_color or "")
        ]


    active_all = Vehicle.query.filter(Vehicle.effective_status == STATUS_ACTIVE).all()

    sorted_vehicles, active_sort, active_dir = sort_items(
        all_vehicles,
        sort_key,
        sort_dir,
        {
           "status": lambda v: (v.effective_status, v.apartment.code, v.license_plate),
            "apt": lambda v: (v.apartment.floor, v.apartment.code, v.license_plate),
            "type": lambda v: (v.vehicle_type, v.apartment.code, v.license_plate),
            "plate": lambda v: v.license_plate,
            "registered": lambda v: (v.registered_date, v.id),
        },
        default_sort="status",
        default_dir="asc",
    )
    pagination = paginate_items(sorted_vehicles, page=page, per_page=15)

    

    active_motorbikes = sum(1 for v in active_all if v.vehicle_type == VEHICLE_MOTORBIKE)
    active_cars = sum(1 for v in active_all if v.vehicle_type == VEHICLE_CAR)
    est_monthly = (
        active_motorbikes * DEFAULT_PARKING_PRICES[VEHICLE_MOTORBIKE]
        + active_cars * DEFAULT_PARKING_PRICES[VEHICLE_CAR]
    )

    apartments_list = Apartment.query.order_by(Apartment.floor.asc(), Apartment.code.asc()).all()
    return render_template(
        "residents/vehicles.html",
        vehicles=pagination["items"],
        pagination=pagination,
        apartments=apartments_list,
        vehicle_types=VEHICLE_TYPE_LABELS,
        q=q,
        vtype_filter=vtype_filter,
        status_filter=status_filter,
        apt_filter=apt_filter,
        sort_key=active_sort,
        sort_dir=active_dir,
        active_motorbikes=active_motorbikes,
        active_cars=active_cars,
        est_monthly=est_monthly,
        today_iso=date.today().isoformat(),
        can_manage=can_manage,
    )