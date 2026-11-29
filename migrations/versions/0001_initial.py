"""Alembic migration: courses + instructors + agenda + links + periods + registrations.

Revision ID: 0001
Revises: -
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TS_COLUMNS = """
    org_id UUID NOT NULL,
    site_id UUID NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ
"""


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE instructors (
            id UUID PRIMARY KEY,
            name VARCHAR(100) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'active',
        """ + TS_COLUMNS + """
        );
        CREATE TABLE courses (
            id UUID PRIMARY KEY,
            course_no VARCHAR(32) NOT NULL UNIQUE,
            title VARCHAR(200) NOT NULL,
            description TEXT,
            category VARCHAR(30) NOT NULL,
            audience VARCHAR(30) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'draft',
            sort_weight INTEGER NOT NULL DEFAULT 0,
            created_by UUID,
        """ + TS_COLUMNS + """
        );
        CREATE TABLE course_agenda (
            id UUID PRIMARY KEY,
            course_id UUID NOT NULL REFERENCES courses(id),
            position INTEGER NOT NULL,
            title VARCHAR(200) NOT NULL,
            content TEXT,
        """ + TS_COLUMNS + """
        );
        CREATE TABLE course_instructors (
            id UUID PRIMARY KEY,
            course_id UUID NOT NULL REFERENCES courses(id),
            instructor_id UUID NOT NULL REFERENCES instructors(id),
            role VARCHAR(20) NOT NULL,
        """ + TS_COLUMNS + """
        );
        CREATE TABLE course_periods (
            id UUID PRIMARY KEY,
            course_id UUID NOT NULL REFERENCES courses(id),
            period_no VARCHAR(32) NOT NULL,
            starts_at TIMESTAMPTZ NOT NULL,
            ends_at TIMESTAMPTZ NOT NULL,
        """ + TS_COLUMNS + """
        );
        CREATE TABLE course_registrations (
            id UUID PRIMARY KEY,
            course_id UUID NOT NULL REFERENCES courses(id),
            period_id UUID NOT NULL REFERENCES course_periods(id),
            member_id UUID NOT NULL,
        """ + TS_COLUMNS + """
        );
        CREATE INDEX ix_courses_site ON courses(site_id);
        CREATE INDEX ix_courses_updated ON courses(updated_at);
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE IF EXISTS course_registrations;
        DROP TABLE IF EXISTS course_periods;
        DROP TABLE IF EXISTS course_instructors;
        DROP TABLE IF EXISTS course_agenda;
        DROP TABLE IF EXISTS courses;
        DROP TABLE IF EXISTS instructors;
        """
    )
