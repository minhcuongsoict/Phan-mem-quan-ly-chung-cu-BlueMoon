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
    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "1") == "1"
    app.run(host=host, port=port, debug=debug)
