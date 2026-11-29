"""Dependencies: DB session and S2-IAM site scope (interface stub).

Connection point (see README): replace `get_site_scope` with the real S2-IAM
identity/role/data-scope dependency once S2-IAM is integrated. The stub
resolves the caller's identity from trusted gateway headers, which is the
contract S2-IAM exposes. Scope narrowing is enforced at the query layer:
every query filters on `scope.site_id`, so a course of another club is not
found (404) and client-supplied site_id values can never widen the scope.
"""
from __future__ import annotations

import uuid

from fastapi import Depends, Header, HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from .config import DATABASE_URL

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class SiteScope:
    """Resolved identity + data scope for the current operator (S2-IAM stub)."""

    def __init__(self, org_id: uuid.UUID, site_id: uuid.UUID, user_id: uuid.UUID, role: str) -> None:
        self.org_id = org_id
        self.site_id = site_id
        self.user_id = user_id
        self.role = role


def get_site_scope(
    x_org_id: str = Header(...),
    x_site_id: str = Header(...),
    x_user_id: str = Header(...),
    x_role: str = Header(...),
) -> SiteScope:
    """S2-IAM interface stub: the gateway injects trusted identity headers.
    Replace with the real S2-IAM dependency (same contract)."""
    try:
        org_id = uuid.UUID(x_org_id)
        site_id = uuid.UUID(x_site_id)
        user_id = uuid.UUID(x_user_id)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="invalid identity headers") from exc
    if x_role not in ("operator", "manager"):
        raise HTTPException(status_code=403, detail="role not permitted for admin academy")
    return SiteScope(org_id=org_id, site_id=site_id, user_id=user_id, role=x_role)
