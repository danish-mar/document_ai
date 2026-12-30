"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env", override=True)


class Config:
    """Central configuration for Document AI."""

    SECRET_KEY: str = os.environ.get("FLASK_SECRET_KEY", "dev-insecure-secret-key")
    XKIRO_API_KEY: str = os.environ.get("XKIRO_API_KEY", "").strip()
    XKIRO_BASE_URL: str = os.environ.get(
        "XKIRO_BASE_URL", "https://api.xkiro.com/v1"
    ).rstrip("/")
    XKIRO_DEFAULT_MODEL: str = os.environ.get(
        "XKIRO_DEFAULT_MODEL", "deepseek/deepseek-v4.1-flash-free"
    )

    MAX_UPLOAD_MB: int = int(os.environ.get("MAX_UPLOAD_MB", "25"))
    MAX_CONTENT_LENGTH: int = MAX_UPLOAD_MB * 1024 * 1024

    DATABASE_PATH: str = str(
        Path(os.environ.get("DATABASE_PATH", BASE_DIR / "instance" / "document_ai.db"))
    )
    UPLOAD_FOLDER: str = str(
        Path(os.environ.get("UPLOAD_FOLDER", BASE_DIR / "uploads"))
    )

    ALLOWED_EXTENSIONS: frozenset[str] = frozenset(
        {"pdf", "docx", "txt", "md", "markdown", "csv"}
    )
