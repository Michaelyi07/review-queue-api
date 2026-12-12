"""FastAPI application: Taxonomy Review Queue API.

Endpoints (paths verbatim from the ticket):
  GET    /api/taxonomy/proposals                  list with filters + pagination
  POST   /api/taxonomy/proposals/{id}/approve     single approval
  POST   /api/taxonomy/proposals/{id}/reject      single rejection, {reason} required
  POST   /api/taxonomy/proposals/batch-approve    batch approval (<= 50 per request,
                                                  validated item by item, per-item result;
                                                  a single item's failure does not affect
                                                  the others)

Review rights go through the IAM stub (``require_reviewer``): requests carry
``X-User-Id`` / ``X-User-Role``; only the reviewer role may act. The core team
replaces the stub with the real IAM dependency; the signature is the contract.
"""
from __future__ import annotations

import os
import uuid
from contextlib import contextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from review_queue import service
from review_queue.db import make_engine
from review_queue.models import TaxonomyProposal

REVIEWER_ROLE = os.environ.get("REVIEWER_ROLE", "knowledge_admin")  # IAM stub
BATCH_MAX_ITEMS = 50  # ticket: up to 50 items per request


def require_reviewer(
    x_user_id: str | None = Header(default=None),
    x_user_role: str | None = Header(default=None),
) -> uuid.UUID:
    """IAM stub: reviewer role gate. Replaced by the real IAM dependency later."""
    if not x_user_id or not x_user_role:
        raise HTTPException(status_code=403, detail="reviewer identity required (IAM stub)")
    try:
        uid = uuid.UUID(x_user_id)
    except ValueError:
        raise HTTPException(status_code=403, detail="invalid X-User-Id")
    if x_user_role != REVIEWER_ROLE:
        raise HTTPException(status_code=403, detail="reviewer role required")
    return uid


class RejectBody(BaseModel):
    reason: str = Field(min_length=1)

    @field_validator("reason")
    @classmethod
    def reason_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("reason must not be blank")
        return v


class BatchApproveBody(BaseModel):
    ids: list[uuid.UUID]


def create_app(database_url: str | None = None) -> FastAPI:
    """App factory. DB URL from the argument or DATABASE_URL env var only."""
    engine = make_engine(database_url)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)

    @contextmanager
    def db_session() -> Session:
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    app = FastAPI(
        title="Taxonomy Review Queue API",
        description="Review queue for dictionary/tag proposals: list, approve, "
        "reject, batch-approve.",
        version="1.0.0",
    )

    def serialize(p: TaxonomyProposal) -> dict:
        return {
            "id": str(p.id),
            "org_id": str(p.org_id),
            "site_id": str(p.site_id),
            "dict_id": str(p.dict_id) if p.dict_id else None,
            "dict_code": p.dict_code,
            "target_tag_id": str(p.target_tag_id) if p.target_tag_id else None,
            "proposal_type": p.proposal_type,
            "source": p.source,
            "status": p.status,
            "proposed_content": p.proposed_content,
            "evidence": p.evidence,
            "proposer_name": p.proposer_name,
            "proposed_at": p.proposed_at.isoformat() if p.proposed_at else None,
            "reject_reason": p.reject_reason,
            "reviewed_by": str(p.reviewed_by) if p.reviewed_by else None,
            "reviewed_at": p.reviewed_at.isoformat() if p.reviewed_at else None,
            "applied_at": p.applied_at.isoformat() if p.applied_at else None,
            "created_at": p.created_at.isoformat() if p.created_at else None,
            "created_by": str(p.created_by) if p.created_by else None,
            "updated_at": p.updated_at.isoformat() if p.updated_at else None,
            "deleted_at": p.deleted_at.isoformat() if p.deleted_at else None,
        }

    def _get_live(session: Session, pid: uuid.UUID) -> TaxonomyProposal | None:
        stmt = select(TaxonomyProposal).where(
            TaxonomyProposal.id == pid,
            TaxonomyProposal.deleted_at.is_(None),
        )
        return session.execute(stmt).scalar_one_or_none()

    @app.get("/api/taxonomy/proposals")
    def list_proposals(
        dict_code: str | None = Query(default=None),
        type: str | None = Query(default=None, alias="type"),
        source: str | None = Query(default=None),
        status: str | None = Query(default=None),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
    ) -> dict:
        """List proposals. Filters are equality matches; unknown filter values
        yield empty result sets (not errors). Stable ordering: created_at DESC,
        id ASC tiebreak, so pagination is deterministic under inserts.

        Read-only listing is intentionally unauthenticated in this ticket (the
        order scopes review *actions* — approve/reject — behind the reviewer
        gate); the core team may wrap this route with the real IAM dependency.
        """
        with db_session() as session:
            stmt = select(TaxonomyProposal).where(TaxonomyProposal.deleted_at.is_(None))
            if dict_code is not None:
                stmt = stmt.where(TaxonomyProposal.dict_code == dict_code)
            if type is not None:
                stmt = stmt.where(TaxonomyProposal.proposal_type == type)
            if source is not None:
                stmt = stmt.where(TaxonomyProposal.source == source)
            if status is not None:
                stmt = stmt.where(TaxonomyProposal.status == status)
            total = session.execute(
                select(func.count()).select_from(stmt.subquery())
            ).scalar_one()
            rows = session.execute(
                stmt.order_by(TaxonomyProposal.created_at.desc(), TaxonomyProposal.id.asc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).scalars().all()
            return {
                "items": [serialize(p) for p in rows],
                "total": total,
                "page": page,
                "page_size": page_size,
            }

    @app.post("/api/taxonomy/proposals/{pid}/approve")
    def approve_proposal(
        pid: uuid.UUID,
        reviewer_id: uuid.UUID = Depends(require_reviewer),
    ) -> dict:
        with db_session() as session:
            proposal = _get_live(session, pid)
            if proposal is None:
                raise HTTPException(status_code=404, detail="proposal not found")
            ok, error = service.approve_one(session, proposal, reviewer_id)
            if not ok:
                session.rollback()
                return JSONResponse(status_code=409, content={"detail": error})
            session.commit()
            return {"ok": True, "id": str(pid), "status": proposal.status}

    @app.post("/api/taxonomy/proposals/{pid}/reject")
    def reject_proposal(
        pid: uuid.UUID,
        body: RejectBody,
        reviewer_id: uuid.UUID = Depends(require_reviewer),
    ) -> dict:
        with db_session() as session:
            proposal = _get_live(session, pid)
            if proposal is None:
                raise HTTPException(status_code=404, detail="proposal not found")
            if proposal.status != "pending_review":
                raise HTTPException(
                    status_code=409,
                    detail=f"proposal already reviewed (status={proposal.status})",
                )
            service.reject_one(session, proposal, reviewer_id, body.reason)
            session.commit()
            return {"ok": True, "id": str(pid), "status": proposal.status}

    class _ItemFailed(Exception):
        def __init__(self, message: str | None):
            self.message = message or "approval failed"

    @app.post("/api/taxonomy/proposals/batch-approve")
    def batch_approve(
        body: BatchApproveBody,
        reviewer_id: uuid.UUID = Depends(require_reviewer),
    ) -> dict:
        """Batch approval: up to 50 items per request (422 before any processing
        otherwise). Each item is validated and applied inside its own savepoint;
        per-item results are returned and a single item's failure does not
        affect the others. Duplicate ids in one request are processed once and
        reported in ``warnings``."""
        if len(body.ids) > BATCH_MAX_ITEMS:
            return JSONResponse(
                status_code=422,
                content={"detail": f"batch limited to {BATCH_MAX_ITEMS} items per request"},
            )
        results: list[dict] = []
        warnings: list[dict] = []
        seen: set[uuid.UUID] = set()
        with db_session() as session:
            for pid in body.ids:
                if pid in seen:
                    warnings.append({"id": str(pid), "warning": "duplicate id in request; processed once"})
                    continue
                seen.add(pid)
                item = _get_live(session, pid)
                if item is None:
                    results.append({"id": str(pid), "ok": False, "error": "proposal not found"})
                    continue
                try:
                    with session.begin_nested():  # per-item savepoint
                        ok, error = service.approve_one(session, item, reviewer_id)
                        if not ok:
                            raise _ItemFailed(error)
                    results.append({"id": str(pid), "ok": True})
                except _ItemFailed as exc:
                    results.append({"id": str(pid), "ok": False, "error": exc.message})
            session.commit()
        return {"results": results, "warnings": warnings}

    return app
