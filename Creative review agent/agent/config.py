"""Settings come from environment variables (.env). No credentials live in code."""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _env(name, default=""):
    return os.environ.get(name, "").strip() or default


KNOWLEDGE_DIR = Path(_env("KNOWLEDGE_DIR", str(ROOT / "knowledge" / "clients")))
DATA_DIR = Path(_env("DATA_DIR", str(ROOT / "data")))
OPENROUTER_API_KEY = _env("OPENROUTER_API_KEY")
OPENROUTER_MODEL = _env("OPENROUTER_MODEL", "anthropic/claude-sonnet-5.5")
SUPABASE_URL = _env("SUPABASE_URL").rstrip("/")
SUPABASE_SERVICE_ROLE_KEY = _env("SUPABASE_SERVICE_ROLE_KEY")
APP_ACCESS_CODE = _env("APP_ACCESS_CODE")
MAX_UPLOAD_MB = int(_env("MAX_UPLOAD_MB", "25"))

# Self-hosted PostgreSQL (optional locally; required in Docker / td-server)
DATABASE_URL = _env("DATABASE_URL")

# Celery + Redis background workers (optional locally; used in Docker / td-server)
CELERY_BROKER_URL = _env("CELERY_BROKER_URL")
CELERY_RESULT_BACKEND = _env("CELERY_RESULT_BACKEND") or CELERY_BROKER_URL

# Google Sign-In (OAuth 2.0)
GOOGLE_CLIENT_ID = _env("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = _env("GOOGLE_CLIENT_SECRET")
GOOGLE_REDIRECT_URI = _env("GOOGLE_REDIRECT_URI")
ALLOWED_EMAIL_DOMAINS = [d.strip().lower() for d in _env("ALLOWED_EMAIL_DOMAINS").split(",") if d.strip()]
SESSION_SECRET = _env("SESSION_SECRET") or APP_ACCESS_CODE or secrets.token_hex(32)
