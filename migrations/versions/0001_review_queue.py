"""create taxonomy_proposal

Revision ID: 0001_review_queue
Revises:
Create Date: 2026-12-12

Unified conventions: id (UUID), org_id, site_id, created_at, created_by,
updated_at, deleted_at (soft delete) — every column present verbatim.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0001_review_queue"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "taxonomy_proposal",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("org_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("site_id", UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("created_by", UUID(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True, index=True),
        sa.Column("dict_id", UUID(as_uuid=True), nullable=True, index=True),
        sa.Column("dict_code", sa.String(length=64), nullable=False),
        sa.Column("target_tag_id", UUID(as_uuid=True), nullable=True, index=True),
        sa.Column("proposal_type", sa.String(length=20), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False,
                  server_default="pending_review"),
        sa.Column("proposed_content", JSONB, nullable=False),
        sa.Column("evidence", JSONB, nullable=True),
        sa.Column("proposer_name", sa.String(length=128), nullable=False),
        sa.Column("proposed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_by", UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reject_reason", sa.Text(), nullable=True),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending_review', 'approved', 'rejected')",
            name="ck_taxonomy_proposal_status",
        ),
        sa.CheckConstraint(
            "proposal_type IN ('create', 'update', 'deprecate')",
            name="ck_taxonomy_proposal_type",
        ),
        sa.CheckConstraint(
            "source IN ('employee', 'ai')",
            name="ck_taxonomy_proposal_source",
        ),
    )
    op.create_index(
        "ix_taxonomy_proposal_dict_status", "taxonomy_proposal", ["dict_code", "status"]
    )
    op.create_index(
        "ix_taxonomy_proposal_status_created", "taxonomy_proposal", ["status", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_taxonomy_proposal_status_created", table_name="taxonomy_proposal")
    op.drop_index("ix_taxonomy_proposal_dict_status", table_name="taxonomy_proposal")
    op.drop_table("taxonomy_proposal")
