"""Every setting in one place. Each can be changed in the .env file."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    return int(value) if value else default


def _bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name, "").strip().lower()
    return value in {"1", "true", "yes", "on"} if value else default


# Files
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR") or PROJECT_ROOT / "data" / "uploads")
SAMPLE_DIR = PROJECT_ROOT / "sample_data"
FRONTEND_DIR = PROJECT_ROOT / "frontend" / "dist"
MAX_FILE_MB = _int("MAX_FILE_MB", 20)
MAX_FILE_SIZE = MAX_FILE_MB * 1024 * 1024
MAX_COLUMNS = 200
MAX_STORAGE_MB = _int("MAX_STORAGE_MB", 2000)
KEEP_FILES_HOURS = _int("KEEP_FILES_HOURS", 24)

# Queries
TABLE_NAME = "uploaded_data"
MAX_ROWS = 500  # rows a user can see in one answer
MAX_LLM_ROWS = 40  # rows of a result that are sent to the AI
QUERY_TIMEOUT = 10  # seconds

# Limits, counted per visitor
QUESTIONS_PER_HOUR = _int("QUESTIONS_PER_HOUR", 60)
IDEAS_PER_HOUR = _int("IDEAS_PER_HOUR", 10)
UPLOADS_PER_HOUR = _int("UPLOADS_PER_HOUR", 30)
CHANGES_PER_HOUR = _int("CHANGES_PER_HOUR", 300)
QUERIES_PER_HOUR = _int("QUERIES_PER_HOUR", 300)
# Limit for all visitors together, which protects your Groq account
AI_REQUESTS_PER_DAY = _int("AI_REQUESTS_PER_DAY", 1000)

# Set COOKIE_SECURE=true when the site runs on https
COOKIE_SECURE = _bool("COOKIE_SECURE")

# The first version of this project, which asks a PostgreSQL database
POSTGRES_DEMO = _bool("POSTGRES_DEMO", bool(os.getenv("DB_HOST")))


def ai_is_ready() -> bool:
    return bool(os.getenv("GROQ_API_KEY", "").strip())
