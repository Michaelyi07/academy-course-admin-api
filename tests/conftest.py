"""Shared fixtures: real PG16 database (per the acceptance requirement),
Alembic-migrated schema, per-test table truncation isolation."""
from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from src.app import create_app
from src.deps import engine

ORG_A = uuid.UUID("11111111-1111-1111-1111-111111111111")
SITE_A = uuid.UUID("22222222-2222-2222-2222-222222222222")  # club A
SITE_B = uuid.UUID("33333333-3333-3333-3333-333333333333")  # club B

USER_1 = uuid.UUID("44444444-4444-4444-4444-444444444444")
USER_2 = uuid.UUID("55555555-5555-5555-5555-555555555555")

HEADERS_A = {
    "X-Org-Id": str(ORG_A),
    "X-Site-Id": str(SITE_A),
    "X-User-Id": str(USER_1),
    "X-Role": "operator",
}
HEADERS_B = {
    "X-Org-Id": str(ORG_A),
    "X-Site-Id": str(SITE_B),
    "X-User-Id": str(USER_2),
    "X-Role": "operator",
}


@pytest.fixture()
def client():
    """TestClient with per-test table truncation for full isolation.

    Every test runs against the Alembic-migrated schema on the real PG16
    instance; the schema itself is never bypassed with create_all.
    """
    app = create_app()
    with TestClient(app) as c:
        yield c
    with engine.begin() as conn:
        conn.execute(text(
            "TRUNCATE course_registrations, course_periods, course_instructors,"
            " course_agenda, courses, instructors CASCADE"
        ))


def seed_instructor(site_id: uuid.UUID, name: str, status: str = "active") -> uuid.UUID:
    iid = uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO instructors (id, org_id, site_id, created_by, name, status)"
            " VALUES (:id, :org, :site, :user, :name, :status)"
        ), {"id": iid, "org": ORG_A, "site": site_id, "user": USER_1, "name": name, "status": status})
    return iid


def make_course(client, headers=HEADERS_A, title="新课", **overrides) -> dict:
    body = {"title": title, "category": "general", "audience": "all", **overrides}
    r = client.post("/api/admin/academy/courses", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()
