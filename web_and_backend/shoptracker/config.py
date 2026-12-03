"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent

load_dotenv(BASE_DIR / ".env")


class Config:
    """Default configuration for Shop Visit Tracker."""

    BASE_DIR = BASE_DIR
    PROJECT_ROOT = PROJECT_ROOT
    STORAGE_DIR = Path(os.environ.get("STORAGE_DIR", str(PROJECT_ROOT / "storage")))

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-insecure-change-me")
    TIMEZONE = os.environ.get("TIMEZONE", "Asia/Dhaka")
    MAX_AUDIO_MB = float(os.environ.get("MAX_AUDIO_MB", "2"))
    GPS_RADIUS_DEFAULT_M = int(os.environ.get("GPS_RADIUS_DEFAULT_M", "150"))
    TOKEN_EXPIRY_DAYS = int(os.environ.get("TOKEN_EXPIRY_DAYS", "30"))
    RESET_WINDOW_HOURS = int(os.environ.get("RESET_WINDOW_HOURS", "24"))
    DUPLICATE_WINDOW_MINUTES = int(os.environ.get("DUPLICATE_WINDOW_MINUTES", "5"))
    RETENTION_DAYS = int(os.environ.get("RETENTION_DAYS", "30"))
    AUTO_CLEANUP_RECORDINGS = os.environ.get("AUTO_CLEANUP_RECORDINGS", "1") == "1"

    SQLALCHEMY_DATABASE_URI = (
        os.environ.get("DATABASE_URL")
        or f"sqlite:///{STORAGE_DIR / 'db' / 'shop_tracker.db'}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    WTF_CSRF_TIME_LIMIT = 3600

    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_HEADERS_ENABLED = True
    RATELIMIT_ENABLED = True
