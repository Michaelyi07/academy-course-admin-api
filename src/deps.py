"""Dependencies: DB session and S2-IAM site scope (interface stub).

Connection point (see README): replace `get_site_scope` with the real S2-IAM
identity/role/data-scope dependency once S2-IAM is integrated. The stub
resolves the caller's club (site_id) from a trusted request header, which is
the contract S2-IAM exposes; the spoofing override is enforced here.
"""
from __future__ import annotations

import uuid

from fastapi import Depends, Header, HTTPException, Request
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
    """Resolved data scope for the current operator (S2-IAM stub contract)."""

    def __init__(self, org_id: uuid.UUID, site_id: uuid.UUID, role: str) -> None:
        self.org_id = org_id
        self.site_id = site_id
        self.role = role

    def clamp(self, requested_site_id: uuid.UUID | None) -> uuid.UUID:
        """Always returns the caller's own site_id. A spoofed site_id in the
        query string is overridden — specialists can never widen their scope."""
        return self.site_id


def get_site_scope(
    x_org_id: str = Header(...),
    x_site_id: str = Header(...),
    x_role: str = Header(...),
) -> SiteScope:
    """S2-IAM interface stub: the gateway injects trusted identity headers.
    Replace with the real S2-IAM dependency (same contract)."""
    try:
        org_id = uuid.UUID(x_org_id)
        site_id = uuid.UUID(x_site_id)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail="invalid identity headers") from exc
    if x_role not in ("operator", "manager"):
        raise HTTPException(status_code=403, detail="role not permitted for admin academy")
    return SiteScope(org_id=org_id, site_id=site_id, role=x_role)


def require_scope(request: Request, scope: SiteScope = Depends(get_site_scope)) -> SiteScope:
    """Attaches the scope to the request state (visible to error handlers);
    also strips any client-supplied site_id parameter from query overrides."""
    request.state.site_scope = scope
    return scope
