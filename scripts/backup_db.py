r"""Script sao lưu & kiểm định tệp CSDL SQLite tự động lúc 23:00 hằng ngày (NFR-010 / UC-19).

Giữ tối thiểu 30 bản sao lưu gần nhất trong thư mục instance/backups/ (hoặc thư mục chỉ định).
"""

import argparse
import os
import sqlite3
from datetime import datetime

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_DB = os.path.join(BASE_DIR, "instance", "bluemoon.db")
DEFAULT_BACKUP_DIR = os.path.join(BASE_DIR, "instance", "backups")

REQUIRED_TABLES = {
    "users",
    "apartments",
    "owner_history",
    "residents",
    "residence_changes",
    "temp_residences",
    "fee_types",
    "fee_prices",
    "billing_periods",
    "campaigns",
    "invoices",
    "payments",
    "payment_allocations",
    "payment_adjustments",
    "audit_logs",
    "vehicles",
    "utility_bills",
}


def validate_sqlite_backup_file(file_path: str) -> tuple[bool, str]:
    """Kiểm định định dạng, tính toàn vẹn và các bảng bắt buộc của BlueMoon v2 trước khi khôi phục."""
    if not file_path or not os.path.isfile(file_path):
        return False, "Tệp sao lưu không tồn tại."
    try:
        if os.path.getsize(file_path) < 4096:
            return False, "Tệp không hợp lệ hoặc bị rỗng (dung lượng quá nhỏ)."
        with open(file_path, "rb") as fp:
            header = fp.read(16)
        if header != b"SQLite format 3\x00":
            return False, "Tệp tải lên không phải là cơ sở dữ liệu SQLite 3 hợp lệ."

        conn = sqlite3.connect(f"file:{file_path}?mode=ro", uri=True)
        try:
            cur = conn.cursor()
            integrity = cur.execute("PRAGMA integrity_check").fetchone()
            if not integrity or str(integrity[0]).lower() != "ok":
                return False, "Tệp cơ sở dữ liệu bị hỏng cấu trúc (integrity_check thất bại)."

            existing_tables = {
                row[0]
                for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            missing = sorted(REQUIRED_TABLES - existing_tables)
            if missing:
                return False, f"Tệp sao lưu không đúng lược đồ BlueMoon (thiếu bảng: {', '.join(missing[:4])})."

            admin_cnt = cur.execute(
                "SELECT COUNT(*) FROM users WHERE role='ADMIN' AND is_active=1"
            ).fetchone()[0]
            if admin_cnt < 1:
                return False, "Tệp sao lưu không chứa tài khoản Trưởng BQT (ADMIN) đang hoạt động."
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, f"Không thể đọc tệp SQLite: {exc}"
    except OSError as exc:
        return False, f"Lỗi truy cập tệp: {exc}"

    return True, "OK"


def create_sqlite_backup(
    db_path: str = DEFAULT_DB,
    backup_dir: str = DEFAULT_BACKUP_DIR,
    prefix: str = "bluemoon",
    keep_min: int = 30,
) -> str:
    os.makedirs(backup_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    dest_name = f"{prefix}_{ts}.db"
    dest_path = os.path.join(backup_dir, dest_name)

    src_conn = sqlite3.connect(db_path)
    dst_conn = sqlite3.connect(dest_path)
    try:
        with dst_conn:
            src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    files = sorted(
        [
            os.path.join(backup_dir, f)
            for f in os.listdir(backup_dir)
            if f.endswith(".db") and not f.startswith("tmp_validate_")
        ],
        key=os.path.getmtime,
        reverse=True,
    )
    if len(files) > max(keep_min, 30):
        for old_file in files[max(keep_min, 30) :]:
            try:
                os.remove(old_file)
            except OSError:
                pass

    return dest_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sao lưu CSDL BlueMoon hằng ngày (RPO <= 24h)")
    parser.add_argument("--keep", type=int, default=30, help="Số bản sao lưu tối thiểu giữ lại (>= 30)")
    args = parser.parse_args()
    out = create_sqlite_backup(keep_min=max(30, args.keep))
    print(f"Đã tạo bản sao lưu thành công: {out}")
