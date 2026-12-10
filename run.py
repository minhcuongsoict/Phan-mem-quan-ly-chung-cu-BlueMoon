"""Điểm khởi chạy duy nhất cho hệ thống BlueMoon v1.0."""

import os
from app import create_app
from app.models import db

app = create_app()


def ensure_database_initialized() -> None:
    os.makedirs(app.config["INSTANCE_DIR"], exist_ok=True)
    with app.app_context():
        db.create_all()


if __name__ == "__main__":
    ensure_database_initialized()
    host = os.getenv("HOST", "127.0.0.1").strip()
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "0") == "1"

    # Chặn lộ Werkzeug Debugger ra mạng LAN nếu mở HOST != localhost
    if host not in ("127.0.0.1", "localhost") and debug:
        print("[CẢNH BÁO BẢO MẬT] Đang mở HOST ra mạng LAN -> Tự động tắt FLASK_DEBUG để bảo vệ máy chủ.")
        debug = False

    app.run(host=host, port=port, debug=debug)
