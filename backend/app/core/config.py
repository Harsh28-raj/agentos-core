"""Central configuration. Every environment variable the backend reads is defined here."""
import logging
import os
import sys
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import dotenv_values, load_dotenv

from app.core import brand

logger = logging.getLogger(__name__)

# --- Mode ---
# server (default): the multi-user web app (JWT auth), as deployed on Render. Reads backend/.env.
# desktop: a private local daemon - ~/.orbavel/config.toml, keychain secrets, one local user, localhost only.
#   backend/.env is NOT read in desktop mode: a server .env (e.g. a Postgres DATABASE_URL or server secrets)
#   must never steer a desktop daemon to a server database.
def _mode() -> str:
    # <ENV_PREFIX>_MODE (D-31); legacy prefixes after a rename still work. The mode alone may come from .env.
    names = brand.env_names("MODE")
    dotenv = dotenv_values()
    value = next((os.getenv(n) for n in names if os.getenv(n)), None) or next((dotenv[n] for n in names if dotenv.get(n)), None)
    return (value or "server").strip().lower()


MODE = _mode()
DESKTOP = MODE == "desktop"
if DESKTOP:
    from app.core import desktop as _desktop

    _desktop.adopt_legacy_home()  # ~/.<old name> -> ~/.<name>, once (SPEC-P7.4)
    _desktop.apply()  # config.toml defaults, SQLite default, keychain secrets -> environment, before anything is read
else:
    load_dotenv()


def _bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


def _timezone(name: str, default: str = "UTC") -> str:
    """Validated IANA zone name. The prompt clock and Google Calendar must use the same zone,
    so an invalid value falls back to UTC everywhere instead of only in the prompt."""
    value = (os.getenv(name) or default).strip()
    try:
        ZoneInfo(value)
        return value
    except (ZoneInfoNotFoundError, ValueError):
        logger.warning(f"{name}={value!r} is not a valid IANA timezone; using UTC.")
        return "UTC"


# --- LLM ---
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
# Groq retires models regularly: check https://console.groq.com/docs/models when a 404 model_not_found appears.
# The default must support tool calling and JSON mode (router + workers).
GROQ_MODEL = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")
# Text-only models cannot read images; this must be a Groq vision-capable model.
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")
# Tried in order when GROQ_MODEL fails (retired model, rate limit, outage). Comma separated; empty disables.
# Each must support tool calling + JSON mode. Vision has no fallback (needs an image-capable model).
GROQ_FALLBACK_MODELS = [m.strip() for m in os.getenv(
    "GROQ_FALLBACK_MODELS", "openai/gpt-oss-20b,openai/gpt-oss-120b").split(",") if m.strip()]
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY")

# --- Storage ---
DATABASE_URL = os.getenv("DATABASE_URL") or os.getenv("NEON_DATABASE_URL", "")
REDIS_URL = os.getenv("REDIS_URL")
# auto | postgres | redis | memory
CHECKPOINTER = os.getenv("CHECKPOINTER", "auto").lower()

# --- Auth ---
JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY")
ENCRYPTION_KEY = os.getenv("ENCRYPTION_KEY")
ACCESS_TOKEN_EXPIRE_DAYS = _int("ACCESS_TOKEN_EXPIRE_DAYS", 7)

# --- HTTP ---
# Comma separated list of allowed origins. Auth uses bearer tokens (no cookies),
# so credentials are never allowed cross-origin.
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173").rstrip("/")

# --- Agent behaviour ---
DEFAULT_TIMEZONE = _timezone("DEFAULT_TIMEZONE")
CONTEXT_WINDOW_MESSAGES = _int("CONTEXT_WINDOW_MESSAGES", 12)
MAX_AGENT_HOPS = _int("MAX_AGENT_HOPS", 3)
RECURSION_LIMIT = _int("RECURSION_LIMIT", 25)

# The code interpreter runs model-written Python on this server. It is OFF unless
# explicitly enabled, because it is not a real sandbox (see docs/SECURITY.md).
# Desktop on Windows: on by default, runs only in the code sandbox (SPEC-P3.4). Servers: off by default, not a sandbox.
ENABLE_CODE_INTERPRETER = _bool("ENABLE_CODE_INTERPRETER", DESKTOP and sys.platform == "win32")
CODE_TIMEOUT_SECONDS = _int("CODE_TIMEOUT_SECONDS", 15)

# --- Observability ---
# LangSmith tracing of every run (router, agents, tools, tokens). LangChain reads these variables
# directly; they are listed here for documentation and the status page. Off by default: traces
# contain message, email and document text, which is then stored by LangSmith.
LANGSMITH_TRACING = _bool("LANGSMITH_TRACING", False)
LANGSMITH_PROJECT = os.getenv("LANGSMITH_PROJECT", brand.NAME)
LANGSMITH_API_KEY = os.getenv("LANGSMITH_API_KEY")

# --- Rate limits and quotas (0 disables a limit) ---
RATE_LIMIT_CHAT_PER_MINUTE = _int("RATE_LIMIT_CHAT_PER_MINUTE", 20)      # per user: chat, stream, approve
RATE_LIMIT_UPLOAD_PER_MINUTE = _int("RATE_LIMIT_UPLOAD_PER_MINUTE", 5)   # per user
RATE_LIMIT_AUTH_PER_MINUTE = _int("RATE_LIMIT_AUTH_PER_MINUTE", 10)      # per client IP: login, register
DAILY_MESSAGE_QUOTA = _int("DAILY_MESSAGE_QUOTA", 200)                   # per user per UTC day
# Only behind a reverse proxy you control: take the client IP from X-Forwarded-For
TRUST_PROXY_HEADERS = _bool("TRUST_PROXY_HEADERS", False)

# --- Uploads ---
MAX_UPLOAD_MB = _int("MAX_UPLOAD_MB", 10)
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", Path(__file__).resolve().parents[2] / "uploads")).resolve()
# Where the memory embedding model (FastEmbed, ~65 MB) is kept. Empty = FastEmbed's default in the system temp
# folder, which Windows cleans up (the model is then downloaded again). Desktop mode: <data dir>/models.
EMBEDDING_CACHE_DIR = os.getenv("EMBEDDING_CACHE_DIR") or None

# --- AI usage tracker ---
# Claude Code's session logs. Read only in desktop mode, and only usage fields (D-6). Empty = ~/.claude/projects
CLAUDE_CODE_DIR = Path(os.getenv("CLAUDE_CODE_DIR") or Path.home() / ".claude" / "projects")
# Per-user spending budgets (API-equivalent USD) for usage alerts: warning at 80%, over at 100%. 0 = off
USAGE_BUDGET_WEEKLY_USD = max(_float("USAGE_BUDGET_WEEKLY_USD", 0.0), 0.0)
USAGE_BUDGET_MONTHLY_USD = max(_float("USAGE_BUDGET_MONTHLY_USD", 0.0), 0.0)

# --- Background jobs ---
# The core scheduler and its collectors (host CPU/RAM/disk/process/battery samples in <data dir>/collectors.db).
# On by default only in desktop mode, so a server (e.g. the Render demo) never records its host.
SCHEDULER_ENABLED = _bool("SCHEDULER_ENABLED", DESKTOP)
# Extensions (MCP servers under the built-in folder and ~/.<name>/extensions/) run only in desktop mode: one user's
# local tools must never run for another user on a server, so server mode ignores this setting (SPEC-P2.3).
EXTENSIONS_ENABLED = DESKTOP and _bool("EXTENSIONS_ENABLED", True)
# Where the extension registry's index.json lives (SPEC-P3.3). https only; releases verify against shipped keys.
EXTENSIONS_REGISTRY_URL = os.getenv(
    "EXTENSIONS_REGISTRY_URL",
    f"https://raw.githubusercontent.com/Harsh28-raj/{brand.NAME}-extensions/main/index.json")
# The port this backend listens on; `orbavel serve` sets it from --port. Extensions call the host API there (SPEC-P5.4b).
PORT = int(os.getenv("PORT", "10000"))

# --- Content search (SPEC-P4.3) ---
# Local embeddings come from Ollama (not bundled); without it content search is keyword-only.
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "nomic-embed-text")

# --- Google OAuth (Gmail + Calendar) ---
GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")
GOOGLE_REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI")
# Least privilege: read mail, create/send drafts and messages, see free/busy, manage events.
# (The old full-access scope https://mail.google.com/ also allowed permanent deletion.)
GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.freebusy",
]
