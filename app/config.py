"""Cấu hình trung tâm của ứng dụng BlueMoon v2.0 (đường dẫn nội bộ độc lập thư mục làm việc)."""

import os
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = str(Path(__file__).resolve().parent.parent)
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _resolve_project_path(raw_path: str | None, default_rel: str) -> str:
    """Chuẩn hóa đường dẫn cấu hình theo thư mục gốc dự án BASE_DIR, không phụ thuộc CWD."""
    val = (raw_path or "").strip()
    if not val:
        return os.path.normpath(os.path.join(BASE_DIR, default_rel))
    p = Path(val)
    if p.is_absolute():
        return os.path.normpath(str(p))
    return os.path.normpath(os.path.join(BASE_DIR, val))


def _resolve_sqlite_uri(raw_url: str | None, default_db_path: str) -> str:
    """Chuẩn hóa URI SQLite theo BASE_DIR nếu là đường dẫn tương đối; giữ nguyên :memory: và URI ngoài."""
    val = (raw_url or "").strip()
    if not val:
        return f"sqlite:///{Path(default_db_path).as_posix()}"
    if val == "sqlite:///:memory:":
        return val
    if val.startswith("sqlite:///"):
        db_part = val[len("sqlite:///") :]
        if db_part == ":memory:":
            return val
        p = Path(db_part)
        if not p.is_absolute():
            p = Path(BASE_DIR) / p
        return f"sqlite:///{p.resolve().as_posix()}"
    return val


class Config:
    BASE_DIR = BASE_DIR
    INSTANCE_DIR = _resolve_project_path(os.getenv("INSTANCE_DIR"), "instance")
    DEFAULT_DB_PATH = os.path.normpath(os.path.join(INSTANCE_DIR, "bluemoon.db"))

    SECRET_KEY = os.getenv("SECRET_KEY", "bluemoon-local-secret-change-me")
    SQLALCHEMY_DATABASE_URI = _resolve_sqlite_uri(os.getenv("DATABASE_URL"), DEFAULT_DB_PATH)
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_TIMEOUT_MINUTES = max(1, int(os.getenv("SESSION_TIMEOUT_MINUTES", "30")))
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=SESSION_TIMEOUT_MINUTES)
    BCRYPT_LOG_ROUNDS = max(10, int(os.getenv("BCRYPT_LOG_ROUNDS", "12")))

    DEFAULT_INITIAL_PASSWORD = os.getenv("DEFAULT_INITIAL_PASSWORD", "BlueMoon2026")
    TEMP_PASSWORD_TTL_HOURS = max(1, int(os.getenv("TEMP_PASSWORD_TTL_HOURS", "24")))
    TEMP_PASSWORD_REVEAL_TTL_SECONDS = max(10, int(os.getenv("TEMP_PASSWORD_REVEAL_TTL_SECONDS", "60")))
    TEMP_SECRET_DIR = _resolve_project_path(
        os.getenv("TEMP_SECRET_DIR"),
        os.path.join("instance", ".temp_pw_tokens"),
    )
