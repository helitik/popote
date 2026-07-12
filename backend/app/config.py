"""Configuration de l'application — tout secret vient de l'environnement (.env non versionné)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+psycopg://cookbook:cookbook@localhost:5433/cookbook"

    litellm_base_url: str = ""
    litellm_api_key: str = ""
    litellm_model_text: str = ""
    litellm_model_image: str = ""

    # Répertoire des médias (photos de plats) — volume Docker en production.
    media_dir: Path = Path("./media")

    # Bornes du client LLM.
    llm_timeout_s: float = 300.0
    llm_max_retries: int = 2
    llm_max_tokens: int = 16000


@lru_cache
def get_settings() -> Settings:
    return Settings()
