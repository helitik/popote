"""Fixtures : base PostgreSQL de test dédiée, migrée par Alembic, remise à zéro par module."""

import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://cookbook:cookbook@localhost:5433/cookbook_test"
)
os.environ.setdefault("LITELLM_BASE_URL", "http://litellm.test")
os.environ.setdefault("LITELLM_API_KEY", "test-key")
os.environ.setdefault("LITELLM_MODEL_TEXT", "test/text")
os.environ.setdefault("LITELLM_MODEL_IMAGE", "test/image")
os.environ.setdefault("LITELLM_MODEL_EMBEDDING", "test/embedding")
os.environ.setdefault("POPOTE_SCHEDULER_ENABLED", "0")

import pytest
import sqlalchemy as sa
from alembic.config import Config
from fastapi.testclient import TestClient

from alembic import command


def _admin_engine():
    url = os.environ["DATABASE_URL"].rsplit("/", 1)[0] + "/postgres"
    return sa.create_engine(url, isolation_level="AUTOCOMMIT")


@pytest.fixture(scope="session", autouse=True)
def database():
    dbname = os.environ["DATABASE_URL"].rsplit("/", 1)[1]
    engine = _admin_engine()
    with engine.connect() as conn:
        conn.execute(sa.text(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'))
        conn.execute(sa.text(f'CREATE DATABASE "{dbname}"'))
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def stub_background_jobs(monkeypatch):
    """Aucun job LLM d'arrière-plan ne doit partir pendant les tests : un thread
    de job consommerait les réponses httpx_mock d'un autre test. Les endpoints
    restent observables via les listes d'appels enregistrées."""

    class _FakeJob:
        id = 0

    calls: dict[str, list] = {"pipeline": [], "regen": []}

    def fake_pipeline(recipe_id: int, title: str) -> _FakeJob:
        calls["pipeline"].append(recipe_id)
        return _FakeJob()

    def fake_regen(reason: str) -> _FakeJob:
        calls["regen"].append(reason)
        return _FakeJob()

    calls["proposals"] = []

    def fake_proposals(**kwargs) -> _FakeJob:
        calls["proposals"].append(kwargs)
        return _FakeJob()

    monkeypatch.setattr("app.api.library.enqueue_recipe_pipeline", fake_pipeline)
    monkeypatch.setattr("app.api.members.enqueue_library_regen", fake_regen)
    monkeypatch.setattr("app.api.library.enqueue_proposals", fake_proposals)
    return calls


@pytest.fixture()
def client(database):
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def db(database):
    from app.db.base import SessionLocal

    session = SessionLocal()
    try:
        yield session
        session.commit()
    finally:
        session.close()
