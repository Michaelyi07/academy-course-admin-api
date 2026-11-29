"""Configuration: keys and connection strings come from environment only."""
from __future__ import annotations

import os


def _env(key: str, default: str) -> str:
    return os.environ.get(key, default)


def _default_database_url() -> str:
    host = _env("PGHOST", "127.0.0.1")
    port = _env("PGPORT", "5433")
    user = _env("PGUSER", "postgres")
    password = _env("PGPASSWORD", "")
    dbname = _env("PGDATABASE", "academy1893")
    return f"postgresql+psycopg://{user}:{password}@{host}:{port}/{dbname}"


DATABASE_URL = _env("ACADEMY_DATABASE_URL", _default_database_url())
COURSE_NO_PREFIX = _env("ACADEMY_COURSE_NO_PREFIX", "C")
