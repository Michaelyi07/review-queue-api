"""SQLAlchemy 2 typed models for the Taxonomy Review Queue.

Table:
  - taxonomy_proposal  a proposed dictionary/tag change awaiting review

Unified conventions: every business table carries id (UUID), org_id, site_id,
created_at, created_by, updated_at, deleted_at (soft delete).

Status vocabulary: pending_review / approved / rejected.
  pending_review is the sibling ticket (dictionary & tag center) status word,
  reused verbatim; approved / rejected are the outcomes of the review actions
  this ticket implements (批量通过与驳回).
Proposal type vocabulary: create / update / deprecate (sibling review-queue
page data contract, verbatim). Source vocabulary: employee / ai (verbatim).
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.sql import func

PROPOSAL_STATUSES = ("pending_review", "approved", "rejected")
PROPOSAL_TYPES = ("create", "update", "deprecate")
PROPOSAL_SOURCES = ("employee", "ai")


class Base(DeclarativeBase):
    pass


class ConventionMixin:
    """Unified per-ticket columns shared by every business table."""

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    org_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    site_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, onupdate=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


class TaxonomyProposal(ConventionMixin, Base):
    """A proposed dictionary/tag change awaiting a reviewer decision."""

    __tablename__ = "taxonomy_proposal"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending_review', 'approved', 'rejected')",
            name="ck_taxonomy_proposal_status",
        ),
        CheckConstraint(
            "proposal_type IN ('create', 'update', 'deprecate')",
            name="ck_taxonomy_proposal_type",
        ),
        CheckConstraint(
            "source IN ('employee', 'ai')",
            name="ck_taxonomy_proposal_source",
        ),
        Index("ix_taxonomy_proposal_dict_status", "dict_code", "status"),
        Index("ix_taxonomy_proposal_status_created", "status", "created_at"),
    )

    # Integration columns (sibling ticket owns taxonomy_dict / taxonomy_tag):
    # values are recorded here; referential enforcement stays with the owning
    # ticket, so no cross-ticket FK is created in this repo (stub boundary).
    dict_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)
    dict_code: Mapped[str] = mapped_column(String(64), nullable=False)
    target_tag_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True, index=True)

    proposal_type: Mapped[str] = mapped_column(String(20), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending_review")

    # {"term": str, "definition": str, "aliases": [str, ...]}
    proposed_content: Mapped[dict] = mapped_column(JSONB, nullable=False)
    # Evidence snippet; mandatory for source='ai' (validated upstream / at seed).
    evidence: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    proposer_name: Mapped[str] = mapped_column(String(128), nullable=False)
    proposed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
