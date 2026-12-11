"""Settings come from environment variables (.env). No credentials live in code."""
import os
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
