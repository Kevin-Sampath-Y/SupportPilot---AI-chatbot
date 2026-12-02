"""Application settings loaded from environment / .env (pydantic-settings)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration. Defaults work offline with no API key."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_ENV: str = "dev"
    SEED: int = 42
    DATABASE_URL: str = "sqlite:///data/supportpilot.db"
    CHECKPOINT_DB_PATH: str = "data/checkpoints.db"
    CHECKPOINT_BACKEND: str = "auto"  # auto = Postgres when DATABASE_URL is Postgres, else SQLite file
    CHROMA_PATH: str = "data/chroma"
    KB_DIR: str = "kb"
    SUPPORT_API_BASE_URL: str = "http://127.0.0.1:8000"
    SUPPORT_API_KEY: str = "dev-support-key"
    LLM_MODE: str = "auto"  # off = v1 rules | demo = offline brain | on = Gemini | auto = Gemini iff key else demo
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.8-flash"
    GEMINI_FALLBACK_MODELS: str = "gemini-3.5-flash-lite,gemini-3.1-flash-lite"  # tried in order on error/quota
    LLM_TIMEOUT_S: int = 30
    LLM_MAX_STEPS: int = 6  # max model<->tool loops per customer message
    LLM_HISTORY_MESSAGES: int = 16  # recent turns sent verbatim; older turns are summarised
    DB_POOL_SIZE: int = 5
    DB_POOL_RECYCLE_S: int = 300
    OTP_TTL_S: int = 600
    OTP_MAX_ATTEMPTS: int = 5
    TOKEN_TTL_S: int = 3600
    AGENT_TOKEN_TTL_S: int = 28800  # one shift
    AGENT_MAX_ATTEMPTS: int = 5  # failed staff logins before the account is locked
    AGENT_LOCK_S: int = 300
    DEMO_AGENT_PASSWORD: str = "QuickCart!2026"  # password of the seeded demo staff accounts (non-prod only)
    AUTH_SECRET: str = "dev-auth-secret-change-me"
    EMBEDDING_BACKEND: str = "hashing"  # hashing | chroma_default | gemini (v1 single-collection switch)
    SEMANTIC_RETRIEVAL: str = "auto"  # auto = add Gemini semantic search when a key is set | on | off
    GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"
    MIN_SEMANTIC_SCORE: float = 0.65  # default for Gemini cosine; re-calibrate with a real key (docs/LIMITATIONS)
    MIN_RETRIEVAL_SCORE: float = 0.20  # calibrated (spec default 0.12 let two negatives through)
    LOG_DIR: str = "data/logs"


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings object (clear the cache after changing env in tests)."""
    return Settings()
