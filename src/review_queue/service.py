"""Review decision service: conflict detection and apply-on-approve.

Integration points (stub boundary, per the ticket's dependency note):
  * ``apply_to_tag_center`` — the sibling Dictionary & Tag Center ticket owns
    taxonomy_dict / taxonomy_tag and their write path. In this ticket the call
    is a documented stub: recording ``applied_at`` marks the proposal as handed
    to the tag center. The core team replaces the stub body with the real
    tag-center service call; its signature is the contract.
  * Conflict detection below approximates the sibling's live tag uniqueness
    (one live code per dictionary) with an approved-proposal registry check,
    so the queue is self-contained and testable on a real PostgreSQL 16
    database without the sibling's tables. Same delegation contract as above.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from review_queue.models import TaxonomyProposal


def detect_conflict(session: Session, proposal: TaxonomyProposal) -> str | None:
    """Return a conflict reason string, or None when the proposal is applicable.

    create   : conflicts when an already-approved create proposal in the same
               dictionary carries the same term (stub for the sibling's live
               per-dictionary term uniqueness).
    update   : conflicts when target_tag_id is missing (nothing to update).
    deprecate: conflicts when target_tag_id is missing.
    """
    if proposal.proposal_type == "create":
        term = (proposal.proposed_content or {}).get("term")
        if not term:
            return "proposed_content.term is required for create proposals"
        for _pid, content in _approved_creates(session, proposal):
            if (content or {}).get("term") == term:
                return (
                    f"term conflict: term '{term}' already approved in dictionary "
                    f"'{proposal.dict_code}'"
                )
        return None
    if proposal.proposal_type in ("update", "deprecate"):
        if proposal.target_tag_id is None:
            return (
                f"target_tag_id is required for {proposal.proposal_type} proposals "
                "(target tag missing)"
            )
        return None
    return f"unknown proposal_type '{proposal.proposal_type}'"


def _approved_creates(session: Session, proposal: TaxonomyProposal):
    stmt = (
        select(TaxonomyProposal.id, TaxonomyProposal.proposed_content)
        .where(
            TaxonomyProposal.dict_code == proposal.dict_code,
            TaxonomyProposal.proposal_type == "create",
            TaxonomyProposal.status == "approved",
            TaxonomyProposal.deleted_at.is_(None),
            TaxonomyProposal.id != proposal.id,
        )
    )
    return session.execute(stmt).all()


def apply_to_tag_center(session: Session, proposal: TaxonomyProposal) -> None:
    """Stub: hand the approved proposal to the sibling tag-center write path.

    Contract: called exactly once per approved proposal, inside the same
    transaction as the status change, before ``applied_at`` is stamped. The
    core team replaces the body with the real tag-center service call.
    """
    return None


def approve_one(
    session: Session, proposal: TaxonomyProposal, reviewer_id: uuid.UUID
) -> tuple[bool, str | None]:
    """Approve a single pending proposal. Returns (ok, error_reason).

    Runs inside the caller's transaction (per-item savepoint in batch mode).
    """
    if proposal.status != "pending_review":
        return False, f"proposal already reviewed (status={proposal.status})"
    conflict = detect_conflict(session, proposal)
    if conflict:
        return False, conflict
    proposal.status = "approved"
    proposal.reviewed_by = reviewer_id
    proposal.reviewed_at = datetime.now(timezone.utc)
    apply_to_tag_center(session, proposal)
    proposal.applied_at = datetime.now(timezone.utc)
    return True, None


def reject_one(
    session: Session, proposal: TaxonomyProposal, reviewer_id: uuid.UUID, reason: str
) -> None:
    """Reject a pending proposal, storing the reason verbatim."""
    proposal.status = "rejected"
    proposal.reviewed_by = reviewer_id
    proposal.reviewed_at = datetime.now(timezone.utc)
    proposal.reject_reason = reason
