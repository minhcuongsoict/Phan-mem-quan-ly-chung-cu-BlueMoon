"""Kiểm định bản sao SQLite tạm, không khôi phục vào CSDL đang dùng."""

import sqlite3
from contextlib import closing

import pytest

from app.models import ROLE_ADMIN, User, db
from scripts.backup_db import REQUIRED_TABLES, validate_sqlite_backup_file


@pytest.mark.parametrize("missing", ["vehicles", "utility_bills"])
def test_backup_requires_v2_tables(campaign_client, tmp_path, missing):
    db.session.add(User(username="admin", password_hash="unused", full_name="Admin", role=ROLE_ADMIN))
    db.session.commit()
    path = tmp_path / "backup.db"
    with closing(sqlite3.connect(path)) as dest:
        db.session.connection().connection.driver_connection.backup(dest)
    assert validate_sqlite_backup_file(str(path)) == (True, "OK")

    with closing(sqlite3.connect(path)) as dest:
        dest.execute(f"DROP TABLE {missing}")
    valid, message = validate_sqlite_backup_file(str(path))
    assert not valid and missing in message
    assert REQUIRED_TABLES == set(db.metadata.tables)
