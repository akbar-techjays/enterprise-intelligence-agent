from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://eia:eia_dev_password@localhost:5434/enterprise_intel"

    llm_provider: str = "subapi"  # subapi | openai | anthropic
    llm_model: str = "claude/sonnet"
    llm_fast_model: str = "claude/haiku"
    llm_fallback_model: str | None = None  # tried once when a call fails or returns unusable output
    llm_retry_backoff_s: float = 2.0  # wait before retrying a transient failure (network, timeout, 5xx)
    openai_api_key: str | None = None
    openai_base_url: str | None = None  # SubAPI: http://127.0.0.1:8787/v1
    subapi_api_key: str | None = None  # only if SUBAPI_API_KEY is set on the gateway
    anthropic_api_key: str | None = None

    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384

    github_token: str | None = None
    github_source: str = "local"  # local | github
    # Comma-separated GitHub owners whose repos `ingestion.github_sync` never pulls. Set it in backend/.env
    # (git-ignored), so the names stay out of this public repository.
    github_excluded_owners: str = ""

    data_dir: Path = REPO_ROOT / "data"
    dev_default_user: str = "engineer@northwind.example"
    cors_origins: str = "http://localhost:3010,http://localhost:3000"


@lru_cache
def get_settings() -> Settings:
    return Settings()
