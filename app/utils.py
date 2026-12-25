"""Hàm tiện ích nghiệp vụ: parse an toàn, chuẩn hóa tiếng Việt, định dạng tiền/ngày, Audit Log, Excel."""

import calendar
import io
import math
import re
from collections import Counter
from collections.abc import Iterable
from datetime import datetime, date, timedelta
from unidecode import unidecode
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from app.models import AuditLog, PaymentAllocation, STATUS_LABELS, UNIT_TYPE_LABELS, db

VN_UTC_OFFSET = timedelta(hours=7)

_THOUSAND_GROUP_RE = re.compile(r"^[+-]?\d{1,3}([.,]\d{3})+$")
_PLAIN_INT_RE = re.compile(r"^[+-]?\d+$")


def summarize_campaign_allocations(allocations: Iterable[PaymentAllocation]) -> tuple[int, int]:
    """Trả về số hộ có tổng góp dương và tổng tiền của một đợt trong phạm vi đang xét."""
    by_apartment = Counter()
    for allocation in allocations:
        by_apartment[allocation.payment.apartment_id] += allocation.allocated_amount
    return sum(amount > 0 for amount in by_apartment.values()), sum(by_apartment.values())


def parse_int(value, default: int | None = None) -> int | None:
    """Chuyển chuỗi nhập liệu sang số nguyên an toàn (hỗ trợ cả kiểu gõ '1.000.000' hoặc '500,000')."""
    if value is None:
        return default
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    s = str(value).strip().replace(" ", "")
    if not s:
        return default
    if _THOUSAND_GROUP_RE.match(s):
        s = s.replace(".", "").replace(",", "")
        return int(s)
    if _PLAIN_INT_RE.match(s):
        return int(s)
    return default


def parse_float(value, default: float | None = None) -> float | None:
    """Chuyển chuỗi nhập liệu sang số thực an toàn (hỗ trợ cả dấu phẩy thập phân '85,5')."""
    if value is None:
        return default
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) if math.isfinite(float(value)) else default
    s = str(value).strip().replace(" ", "")
    if not s:
        return default
    if s.count(",") == 1 and s.count(".") == 0:
        s = s.replace(",", ".")
    try:
        num = float(s)
        return num if math.isfinite(num) else default
    except (TypeError, ValueError):
        return default


def parse_date(value, default: date | None = None) -> date | None:
    """Chuyển chuỗi YYYY-MM-DD sang datetime.date an toàn không gây lỗi 500."""
    if value is None:
        return default
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    if not s:
        return default
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return default


def normalize_plate(raw: str | None) -> str:
    """Chuẩn hóa biển số xe: bỏ khoảng trắng thừa, viết hoa toàn bộ."""
    if not raw:
        return ""
    return re.sub(r"\s+", "", str(raw).strip()).upper()


def period_date_bounds(period_month: str) -> tuple[date, date]:
    """Trả về (ngày đầu tháng, ngày cuối tháng) của kỳ YYYY-MM."""
    y_str, m_str = period_month.split("-", 1)
    y, m = int(y_str), int(m_str)
    last_day = calendar.monthrange(y, m)[1]
    return date(y, m, 1), date(y, m, last_day)


def strip_accents(text: str) -> str:
    if not text:
        return ""
    return unidecode(text).lower().strip()


def format_vnd(value) -> str:
    try:
        amount = int(round(float(value or 0)))
    except (TypeError, ValueError):
        amount = 0
    return f"{amount:,}".replace(",", ".") + " đ"


def format_date_vn(value) -> str:
    if not value:
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%d/%m/%Y")
    if isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    return str(value)


def format_datetime_vn(value) -> str:
    if not value:
        return "—"
    if isinstance(value, datetime):
        return (value + VN_UTC_OFFSET).strftime("%d/%m/%Y %H:%M")
    return str(value)


def format_period_vn(period_month: str) -> str:
    if not period_month or "-" not in period_month:
        return period_month or "—"
    y, m = period_month.split("-", 1)
    return f"Tháng {m}/{y}"


def status_label(code: str) -> str:
    if code in STATUS_LABELS:
        return STATUS_LABELS[code]
    if code in UNIT_TYPE_LABELS:
        return UNIT_TYPE_LABELS[code]
    return code or "—"


def amount_to_words_vn(n: int) -> str:
    """Đọc số tiền VNĐ thành chữ tiếng Việt cơ bản."""
    if n <= 0:
        return "Không đồng"
    units = ["", "nghìn", "triệu", "tỷ"]
    digits = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]

    def read_three(num: int, full: bool) -> str:
        hundreds = num // 100
        tens = (num % 100) // 10
        ones = num % 10
        parts = []
        if hundreds > 0 or full:
            parts.append(digits[hundreds] + " trăm")
        if tens > 1:
            parts.append(digits[tens] + " mươi")
            if ones == 1:
                parts.append("mốt")
            elif ones == 5:
                parts.append("lăm")
            elif ones > 0:
                parts.append(digits[ones])
        elif tens == 1:
            parts.append("mười")
            if ones == 5:
                parts.append("lăm")
            elif ones > 0:
                parts.append(digits[ones])
        elif ones > 0:
            if hundreds > 0 or full:
                parts.append("lẻ")
            parts.append(digits[ones])
        return " ".join(parts)

    groups = []
    temp = int(n)
    while temp > 0:
        groups.append(temp % 1000)
        temp //= 1000

    words = []
    for idx in range(len(groups) - 1, -1, -1):
        val = groups[idx]
        if val > 0:
            full = idx < len(groups) - 1
            words.append(read_three(val, full) + (f" {units[idx]}" if units[idx] else ""))
    text = " ".join(words).strip()
    return text[0].upper() + text[1:] + " đồng"


def log_audit(
    actor_id: int | None,
    action: str,
    target_table: str,
    target_id: int | None = None,
    old_value: str = "",
    new_value: str = "",
    reason: str = "",
) -> None:
    entry = AuditLog(
        actor_id=actor_id,
        action=action,
        target_table=target_table,
        target_id=target_id,
        old_value=old_value,
        new_value=new_value,
        reason=reason,
    )
    db.session.add(entry)


def build_excel_bytes(title: str, headers: list[str], rows: list[list]) -> io.BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = "BaoCao"

    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(1, len(headers)))
    title_cell = ws.cell(row=1, column=1, value=title)
    title_cell.font = Font(name="Arial", size=14, bold=True)
    title_cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 28

    header_fill = PatternFill(start_color="F1F5F9", end_color="F1F5F9", fill_type="solid")
    thin_border = Border(
        left=Side(style="thin", color="CBD5E1"),
        right=Side(style="thin", color="CBD5E1"),
        top=Side(style="thin", color="CBD5E1"),
        bottom=Side(style="thin", color="CBD5E1"),
    )

    for col_idx, h in enumerate(headers, start=1):
        cell = ws.cell(row=3, column=col_idx, value=h)
        cell.font = Font(name="Arial", size=11, bold=True)
        cell.fill = header_fill
        cell.border = thin_border
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for row_idx, r in enumerate(rows, start=4):
        for col_idx, val in enumerate(r, start=1):
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.font = Font(name="Arial", size=11)
            cell.border = thin_border

    for col_idx, h in enumerate(headers, start=1):
        max_len = len(str(h))
        for r in rows:
            if col_idx - 1 < len(r):
                max_len = max(max_len, len(str(r[col_idx - 1] or "")))
        col_letter = ws.cell(row=3, column=col_idx).column_letter
        ws.column_dimensions[col_letter].width = min(max_len + 5, 42)

    stream = io.BytesIO()
    wb.save(stream)
    stream.seek(0)
    return stream


def sort_items(
    items: list,
    sort_key: str,
    direction: str,
    key_map: dict,
    default_sort: str = "",
    default_dir: str = "asc",
) -> tuple[list, str, str]:
    """Sắp xếp danh sách an toàn theo cột cho phép; trả về (items_sorted, active_sort, active_dir)."""
    active_sort = sort_key if sort_key in key_map else default_sort
    active_dir = "desc" if str(direction or default_dir).lower() == "desc" else "asc"
    if not active_sort or active_sort not in key_map:
        return list(items), "", active_dir
    sorted_list = sorted(items, key=key_map[active_sort], reverse=(active_dir == "desc"))
    return sorted_list, active_sort, active_dir


def paginate_items(items: list, page: int | None = 1, per_page: int = 15) -> dict:
    """Phân trang danh sách trong bộ nhớ với chuẩn hóa trang an toàn."""
    per_page = max(1, min(int(per_page or 15), 100))
    total = len(items)
    total_pages = max(1, math.ceil(total / per_page))
    current_page = max(1, min(int(page or 1), total_pages))
    start = (current_page - 1) * per_page
    end = start + per_page
    page_items = items[start:end]

    # Tạo danh sách số trang hiển thị gọn (tối đa 7 nút kèm dấu None cho '...')
    if total_pages <= 7:
        pages = list(range(1, total_pages + 1))
    else:
        pages = [1]
        left = max(2, current_page - 1)
        right = min(total_pages - 1, current_page + 1)
        if left > 2:
            pages.append(None)
        pages.extend(range(left, right + 1))
        if right < total_pages - 1:
            pages.append(None)
        pages.append(total_pages)

    return {
        "items": page_items,
        "page": current_page,
        "per_page": per_page,
        "total": total,
        "total_pages": total_pages,
        "has_prev": current_page > 1,
        "has_next": current_page < total_pages,
        "start_idx": start + 1 if total > 0 else 0,
        "end_idx": min(end, total),
        "pages": pages,
    }
