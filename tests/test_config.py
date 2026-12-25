"""
Railway's Postgres service hands out a sync-style URL
(postgresql://... or postgres://...). The app needs the asyncpg driver.
This is the one piece of logic standing between "tests pass locally" and
"the real deploy can actually reach its database" — worth its own test.
"""
import os
import importlib


def _settings_for(url: str):
    os.environ["DATABASE_URL"] = url
    from app import config
    importlib.reload(config)
    return config.Settings()


def test_postgres_scheme_is_upgraded_to_asyncpg():
    s = _settings_for("postgres://user:pw@host:5432/railway")
    assert s.database_url == "postgresql+asyncpg://user:pw@host:5432/railway"


def test_postgresql_scheme_is_upgraded_to_asyncpg():
    s = _settings_for("postgresql://user:pw@host:5432/railway")
    assert s.database_url == "postgresql+asyncpg://user:pw@host:5432/railway"


def test_already_asyncpg_url_is_left_alone():
    s = _settings_for("postgresql+asyncpg://user:pw@host:5432/railway")
    assert s.database_url == "postgresql+asyncpg://user:pw@host:5432/railway"
