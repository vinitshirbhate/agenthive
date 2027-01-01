import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("AGENTHIVE_DATA", str(ROOT / ".agenthive")))
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{(DATA / 'local.db').as_posix()}")
if DATABASE_URL.startswith(("postgres://", "postgresql://")):
    DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL.split("://", 1)[1]
LAB_MODE = os.getenv("LAB_MODE", "false").lower() == "true"
LOCAL_AUTH = os.getenv("LOCAL_TEST_AUTH", "false").lower() == "true"
LOCAL_WEB_BUILD = LOCAL_AUTH and os.getenv("ENABLE_LOCAL_WEB_BUILD", "false").lower() == "true"
LOCAL_BROWSER_CHECKS = LOCAL_WEB_BUILD and os.getenv("ENABLE_LOCAL_BROWSER_CHECKS", "false").lower() == "true"
SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
MODEL_PROVIDER = os.getenv("MODEL_PROVIDER", "replay")
MODEL_BASE_URL = os.getenv("MODEL_BASE_URL", "")
MODEL_API_KEY = os.getenv("MODEL_API_KEY", "")
MODEL_NAME = os.getenv("MODEL_NAME", "")
MODEL_TIMEOUT = float(os.getenv("MODEL_TIMEOUT_SECONDS", "120"))
FRONTEND_ORIGIN = os.getenv("FRONTEND_ORIGIN", "http://localhost:3000")
EXECUTION_PROVIDER = os.getenv(
    "SANDBOX_PROVIDER",
    os.getenv("EXECUTION_PROVIDER", "structured" if LAB_MODE and DATABASE_URL.startswith("sqlite") else "disabled"),
)
UPSTASH_BOX_API_KEY = os.getenv("UPSTASH_BOX_API_KEY", "")

if EXECUTION_PROVIDER not in {"disabled", "structured", "upstash", "docker-sbx"}:
    raise RuntimeError("Unknown execution provider")
if EXECUTION_PROVIDER == "disabled" and SUPABASE_URL and not os.getenv("DATABASE_URL"):
    raise RuntimeError("Configure DATABASE_URL before starting the Supabase workspace")
if EXECUTION_PROVIDER == "upstash" and not UPSTASH_BOX_API_KEY:
    raise RuntimeError("Configure UPSTASH_BOX_API_KEY for Upstash execution")
if EXECUTION_PROVIDER == "structured" and not (LAB_MODE and DATABASE_URL.startswith("sqlite")):
    raise RuntimeError("Structured execution is restricted to the local SQLite lab")
if MODEL_PROVIDER not in {"replay", "ollama", "openai-compatible", "local-codex"}:
    raise RuntimeError("Unknown model provider")
if MODEL_PROVIDER == "local-codex" and not LOCAL_WEB_BUILD:
    raise RuntimeError("Local Codex planning requires the opt-in single-user Docker build configuration")
if MODEL_PROVIDER in {"ollama", "openai-compatible"} and not (MODEL_BASE_URL and MODEL_NAME):
    raise RuntimeError("Configure MODEL_BASE_URL and MODEL_NAME for live execution")
if LOCAL_AUTH and (not LAB_MODE or not DATABASE_URL.startswith("sqlite")):
    raise RuntimeError("Local test authentication requires a local SQLite lab")
