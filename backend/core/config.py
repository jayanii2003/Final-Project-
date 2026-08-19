"""
Central configuration for the Adaptive Exam Generator backend.

Every tunable is environment-driven so the same image runs in dev (SQLite) and
production (PostgreSQL) without code changes. Values are read once at import
time and exposed through the module-level ``settings`` singleton.

The module deliberately avoids ``pydantic-settings`` for the DB/crypto section
so that it keeps working even before dependencies are installed — the seeding
and migration scripts import it very early.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List

# ── .env loading ─────────────────────────────────────────────────────────────
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent


def _load_dotenv() -> None:
    """Load ``backend/.env`` without requiring python-dotenv.

    Existing environment variables always win, so container/CI configuration
    overrides the checked-in developer defaults.
    """
    env_path = BACKEND_DIR / ".env"
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()


def _env(key: str, default: str = "") -> str:
    return os.getenv(key, default)


def _env_bool(key: str, default: bool = False) -> bool:
    raw = os.getenv(key)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, "").strip() or default)
    except (TypeError, ValueError):
        return default


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, "").strip() or default)
    except (TypeError, ValueError):
        return default


def _env_list(key: str, default: List[str]) -> List[str]:
    raw = os.getenv(key, "").strip()
    if not raw:
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]


class Settings:
    """Immutable-by-convention application settings."""

    # ── Application ──────────────────────────────────────────────────────────
    APP_NAME: str = "Adaptive Exam Generator API"
    APP_VERSION: str = "2.0.0"
    ENVIRONMENT: str = _env("ENVIRONMENT", "development")

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() in {"production", "prod"}

    # ── Database ─────────────────────────────────────────────────────────────
    # Dev default is SQLite so the project runs with zero infrastructure.
    # Point DATABASE_URL at PostgreSQL for the structured-analytics deployment:
    #   postgresql+psycopg://user:pass@host:5432/aeg_db
    SQLITE_PATH: Path = BACKEND_DIR / "database" / "aeg_database.db"
    DATABASE_URL: str = _env("DATABASE_URL", "")
    DB_ECHO: bool = _env_bool("DB_ECHO", False)
    DB_POOL_SIZE: int = _env_int("DB_POOL_SIZE", 10)
    DB_MAX_OVERFLOW: int = _env_int("DB_MAX_OVERFLOW", 20)

    def resolved_database_url(self) -> str:
        """Normalise the DB URL and fall back to local SQLite."""
        url = self.DATABASE_URL.strip()
        if not url:
            return f"sqlite:///{self.SQLITE_PATH.as_posix()}"
        # SQLAlchemy 2.x dropped the bare ``postgres://`` alias, and the repo's
        # original .env used psycopg2 syntax. Normalise both onto psycopg 3.
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://"):]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        elif url.startswith("postgresql+psycopg2://"):
            url = "postgresql+psycopg://" + url[len("postgresql+psycopg2://"):]
        return url

    @property
    def is_sqlite(self) -> bool:
        return self.resolved_database_url().startswith("sqlite")

    # ── JWT / session ────────────────────────────────────────────────────────
    JWT_SECRET_KEY: str = _env("JWT_SECRET_KEY") or _env("SECRET_KEY", "")
    JWT_ALGORITHM: str = _env("ALGORITHM", "HS256")
    ACCESS_TOKEN_EXPIRE_MINUTES: int = _env_int("ACCESS_TOKEN_EXPIRE_MINUTES", 720)
    # A short-lived token issued after password auth but *before* the TypingDNA
    # biometric factor succeeds. It cannot access protected resources.
    MFA_TOKEN_EXPIRE_MINUTES: int = _env_int("MFA_TOKEN_EXPIRE_MINUTES", 10)

    # ── Biometric encryption ─────────────────────────────────────────────────
    # 32-byte urlsafe-base64 key. Generate with:
    #   python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
    BIOMETRIC_ENCRYPTION_KEY: str = _env("BIOMETRIC_ENCRYPTION_KEY", "")
    # Retention window for raw keystroke vectors (derived metrics are kept).
    BIOMETRIC_RETENTION_DAYS: int = _env_int("BIOMETRIC_RETENTION_DAYS", 180)

    # ── CORS ─────────────────────────────────────────────────────────────────
    CORS_ORIGINS: List[str] = _env_list(
        "CORS_ORIGINS",
        [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://192.168.8.100:3000",
        ],
    )

    # ── TypingDNA ────────────────────────────────────────────────────────────
    TYPINGDNA_API_KEY: str = _env("TYPINGDNA_API_KEY", "")
    TYPINGDNA_API_SECRET: str = _env("TYPINGDNA_API_SECRET", "")
    TYPINGDNA_BASE_URL: str = _env("TYPINGDNA_BASE_URL", "https://api.typingdna.com")
    TYPINGDNA_TIMEOUT_SECONDS: float = _env_float("TYPINGDNA_TIMEOUT_SECONDS", 2.0)
    # Score (0-100) at or above which the biometric factor is considered passed.
    TYPINGDNA_MATCH_THRESHOLD: float = _env_float("TYPINGDNA_MATCH_THRESHOLD", 40.0)
    # Patterns needed before verification is meaningful; below this we enrol.
    TYPINGDNA_ENROLMENT_TARGET: int = _env_int("TYPINGDNA_ENROLMENT_TARGET", 3)

    @property
    def typingdna_enabled(self) -> bool:
        """True when live TypingDNA credentials are configured."""
        return bool(self.TYPINGDNA_API_KEY and self.TYPINGDNA_API_SECRET)

    # ── Firebase ─────────────────────────────────────────────────────────────
    FIREBASE_PROJECT_ID: str = _env("FIREBASE_PROJECT_ID", "")
    # Either an absolute path to a service-account JSON, or the JSON itself.
    FIREBASE_CREDENTIALS_PATH: str = _env("FIREBASE_CREDENTIALS_PATH", "")
    FIREBASE_CREDENTIALS_JSON: str = _env("FIREBASE_CREDENTIALS_JSON", "")

    @property
    def firebase_enabled(self) -> bool:
        return bool(
            self.FIREBASE_PROJECT_ID
            and (self.FIREBASE_CREDENTIALS_PATH or self.FIREBASE_CREDENTIALS_JSON)
        )

    # ── Adaptive engine / RL ─────────────────────────────────────────────────
    RL_ALGORITHM: str = _env("RL_ALGORITHM", "hybrid")  # qlearning | ppo | hybrid
    RL_LEARNING_RATE: float = _env_float("RL_LEARNING_RATE", 0.15)
    RL_DISCOUNT: float = _env_float("RL_DISCOUNT", 0.90)
    RL_EPSILON: float = _env_float("RL_EPSILON", 0.10)
    RL_EPSILON_MIN: float = _env_float("RL_EPSILON_MIN", 0.02)
    RL_EPSILON_DECAY: float = _env_float("RL_EPSILON_DECAY", 0.995)
    # PPO
    PPO_CLIP: float = _env_float("PPO_CLIP", 0.2)
    PPO_LR: float = _env_float("PPO_LR", 0.05)
    PPO_ENTROPY_COEF: float = _env_float("PPO_ENTROPY_COEF", 0.01)
    # Weight given to typing-derived confidence when estimating ability.
    ADAPTIVE_BIOMETRIC_WEIGHT: float = _env_float("ADAPTIVE_BIOMETRIC_WEIGHT", 0.30)
    # Non-functional requirement: adaptive decisions must return within 3s.
    ADAPTIVE_LATENCY_BUDGET_MS: int = _env_int("ADAPTIVE_LATENCY_BUDGET_MS", 3000)

    # ── RAG ──────────────────────────────────────────────────────────────────
    RAG_EMBEDDING_BACKEND: str = _env("RAG_EMBEDDING_BACKEND", "auto")  # auto|hashing|sentence-transformers
    RAG_EMBEDDING_MODEL: str = _env("RAG_EMBEDDING_MODEL", "all-MiniLM-L6-v2")
    RAG_EMBEDDING_DIM: int = _env_int("RAG_EMBEDDING_DIM", 384)
    RAG_CHUNK_TOKENS: int = _env_int("RAG_CHUNK_TOKENS", 180)
    RAG_CHUNK_OVERLAP: int = _env_int("RAG_CHUNK_OVERLAP", 40)
    RAG_TOP_K: int = _env_int("RAG_TOP_K", 5)
    RAG_CANDIDATE_K: int = _env_int("RAG_CANDIDATE_K", 20)
    # Reciprocal-rank-fusion constant.
    RAG_RRF_K: int = _env_int("RAG_RRF_K", 60)

    # ── LLM generation (optional) ────────────────────────────────────────────
    LLM_PROVIDER: str = _env("LLM_PROVIDER", "auto")  # auto|anthropic|openai|none
    ANTHROPIC_API_KEY: str = _env("ANTHROPIC_API_KEY", "")
    ANTHROPIC_MODEL: str = _env("ANTHROPIC_MODEL", "claude-opus-5")
    OPENAI_API_KEY: str = _env("OPENAI_API_KEY", "")
    OPENAI_MODEL: str = _env("OPENAI_MODEL", "gpt-4o-mini")
    LLM_TIMEOUT_SECONDS: float = _env_float("LLM_TIMEOUT_SECONDS", 20.0)
    LLM_MAX_TOKENS: int = _env_int("LLM_MAX_TOKENS", 1600)

    def resolved_llm_provider(self) -> str:
        """Pick a provider based on which key is present."""
        choice = self.LLM_PROVIDER.strip().lower()
        if choice == "anthropic":
            return "anthropic" if self.ANTHROPIC_API_KEY else "none"
        if choice == "openai":
            return "openai" if self.OPENAI_API_KEY else "none"
        if choice == "none":
            return "none"
        # auto
        if self.ANTHROPIC_API_KEY:
            return "anthropic"
        if self.OPENAI_API_KEY:
            return "openai"
        return "none"

    # ── Uploads ──────────────────────────────────────────────────────────────
    UPLOAD_DIR: Path = BACKEND_DIR / "uploads"
    MAX_UPLOAD_BYTES: int = _env_int("MAX_UPLOAD_BYTES", 50 * 1024 * 1024)

    # ── Seeding ──────────────────────────────────────────────────────────────
    SEED_ON_STARTUP: bool = _env_bool("SEED_ON_STARTUP", True)
    # Demo passwords are only ever seeded outside production.
    SEED_ADMIN_PASSWORD: str = _env("SEED_ADMIN_PASSWORD", "admin123")
    SEED_DEMO_PASSWORD: str = _env("SEED_DEMO_PASSWORD", "password123")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
