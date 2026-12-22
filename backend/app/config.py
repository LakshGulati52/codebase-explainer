"""Application settings, read from environment variables or backend/.env."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    # SecretStr prints as '**********', so the password can't leak through a log line.
    database_url: SecretStr
    # Optional. Only raises GitHub's hourly request limit; needs no permissions.
    github_token: SecretStr | None = None
    # Optional so that migrations and tests run without it. Indexing and answers need it.
    gemini_api_key: SecretStr | None = None
    # Set only online: proves a request came through the website. See gate.py.
    site_key: SecretStr | None = None
    # New pieces of code embedded each day. Google's free tier allows 1,000 texts a day,
    # and every question needs one too, so some are left over for questions.
    daily_chunks: int = 700
    embedding_model: str = "gemini-embedding-2"
    answer_model: str = "gemini-3.5-flash-lite"

    @property
    def sqlalchemy_url(self) -> str:
        """Neon gives 'postgresql://...'; SQLAlchemy needs the driver named as well."""
        url = self.database_url.get_secret_value()
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()
