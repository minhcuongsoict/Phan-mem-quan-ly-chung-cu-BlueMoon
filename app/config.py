"""Cấu hình trung tâm của ứng dụng BlueMoon v1.0."""

import os
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    BASE_DIR = BASE_DIR
    INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
    DEFAULT_DB_PATH = os.path.join(INSTANCE_DIR, "bluemoon.db")

    SECRET_KEY = os.getenv("SECRET_KEY", "bluemoon-local-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL") or f"sqlite:///{DEFAULT_DB_PATH}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_TIMEOUT_MINUTES = max(1, int(os.getenv("SESSION_TIMEOUT_MINUTES", "30")))
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=SESSION_TIMEOUT_MINUTES)
    BCRYPT_LOG_ROUNDS = 12

    TEMP_PASSWORD_TTL_HOURS = max(1, int(os.getenv("TEMP_PASSWORD_TTL_HOURS", "24")))
    TEMP_PASSWORD_REVEAL_TTL_SECONDS = max(10, int(os.getenv("TEMP_PASSWORD_REVEAL_TTL_SECONDS", "60")))
    TEMP_SECRET_DIR = os.path.join(INSTANCE_DIR, ".temp_pw_tokens")
