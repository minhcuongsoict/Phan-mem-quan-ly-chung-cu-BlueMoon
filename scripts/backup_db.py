r"""Script sao lưu CSDL tự động lúc 23:00 hằng ngày (NFR-010 / UC-19).

Giữ tối thiểu 30 bản sao lưu gần nhất trong thư mục instance/backups/ (hoặc thư mục chỉ định).
Cách gắn vào Windows Task Scheduler (23:00 mỗi ngày):
    schtasks /Create /SC DAILY /TN "BlueMoon_Daily_Backup" /TR "\"D:\Soict\CNPM\BlueMoon\.venv\Scripts\python.exe\" \"D:\Soict\CNPM\BlueMoon\scripts\backup_db.py\"" /ST 23:00
"""

import argparse
import os
import sqlite3
from datetime import datetime

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_DB = os.path.join(BASE_DIR, "instance", "bluemoon.db")
DEFAULT_BACKUP_DIR = os.path.join(BASE_DIR, "instance", "backups")


def create_sqlite_backup(db_path: str = DEFAULT_DB, backup_dir: str = DEFAULT_BACKUP_DIR, prefix: str = "bluemoon", keep_min: int = 30) -> str:
    os.makedirs(backup_dir, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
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

    # Dọn bản quá cũ nhưng luôn giữ lại tối thiểu keep_min (30) bản gần nhất
    files = sorted(
        [
            os.path.join(backup_dir, f)
            for f in os.listdir(backup_dir)
            if f.endswith(".db")
        ],
        key=os.path.getmtime,
        reverse=True,
    )
    if len(files) > max(keep_min, 30):
        for old_file in files[max(keep_min, 30):]:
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
