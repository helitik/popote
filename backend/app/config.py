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
    litellm_model_embedding: str = ""

    # Répertoire des médias (photos de plats) — volume Docker en production.
    media_dir: Path = Path("./media")

    # Bornes du client LLM.
    llm_timeout_s: float = 300.0
    llm_max_retries: int = 2
    llm_max_tokens: int = 16000

    # ── Rythme de semaine (session 3) — valeurs des points ouverts de docs/16,
    # toutes surchargeables par l'environnement (POPOTE_*).
    popote_proposals_count: int = 4  # N candidates par fournée du cron propositions
    # Seuil calibré le 2026-07-12 sur le patrimoine réel : quasi-doublons observés
    # à 0.90+, plats de même famille à 0.79 — 0.88 coupe dans la zone vide.
    popote_duplicate_threshold: float = 0.88  # similarité cosinus ⇒ doublon écarté
    popote_weeknight_max_min: int = 45  # prep+cuisson max un soir de semaine (lun–jeu)
    popote_week_budget_eur: float | None = None  # budget hebdo cible (aucun par défaut)
    # Crons hebdo (heure locale du serveur) : propositions le vendredi, planning
    # de la semaine suivante le samedi. Idempotents — rejouables à la main.
    popote_scheduler_enabled: bool = True
    popote_proposals_cron_day: str = "friday"
    popote_proposals_cron_hour: int = 9
    popote_week_plan_cron_day: str = "saturday"
    popote_week_plan_cron_hour: int = 9


@lru_cache
def get_settings() -> Settings:
    return Settings()
