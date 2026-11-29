"""Shared fixtures: real PG16 database (per the acceptance requirement),
Alembic-migrated schema, per-test transaction rollback isolation."""
from __future__ import annotations

import subprocess
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from src.app import create_app
from src.deps import engine


def _psql_available() -> bool:
    try:
        out = subprocess.run(
            ["D:/tmp/pg16/extracted/pgsql/bin/pg_isready.exe", "-h", "127.0.0.1", "-p", "5433"],
            capture_output=True, text=True, timeout=10,
        )
        return "accepting connections" in out.stdout
    except Exception:
        return False


@pytest.fixture(scope="session")
def pg_available() -> bool:
    return _psql_available()


@pytest.fixture()
def client():
    """TestClient with a per-test table truncation for full isolation.

    Every test starts from the Alembic-migrated schema and cleans all rows on
    exit; the schema itself is never bypassed with create_all.
    """
    app = create_app()
    with TestClient(app) as c:
        yield c
    with engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE course_registrations, course_periods, course_instructors,"
            " course_agenda, courses, instructors CASCADE"
        ))


ORG_A = uuid.UUID("11111111-1111-1111-1111-111111111111")
SITE_A = uuid.UUID("22222222-2222-2222-2222-222222222222")  # club A
SITE_B = uuid.UUID("33333333-3333-3333-3333-333333333333")  # club B

HEADERS_A = {"X-Org-Id": str(ORG_A), "X-Site-Id": str(SITE_A), "X-Role": "operator"}
HEADERS_B = {"X-Org-Id": str(ORG_A), "X-Site-Id": str(SITE_B), "X-Role": "operator"}


def seed_instructor(site_id: uuid.UUID, name: str, status: str = "active") -> uuid.UUID:
    from src.deps import engine as eng

    iid = uuid.uuid4()
    with eng.begin() as conn:
        conn.execute(text(
            "INSERT INTO instructors (id, org_id, site_id, name, status)"
            " VALUES (:id, :org, :site, :name, :status)"
        ), {"id": iid, "org": ORG_A, "site": site_id, "name": name, "status": status})
    return iid


def make_course(client, headers=HEADERS_A, title="新课", **overrides) -> dict:
    body = {"title": title, "category": "general", "audience": "all", **overrides}
    r = client.post("/api/admin/academy/courses", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()
