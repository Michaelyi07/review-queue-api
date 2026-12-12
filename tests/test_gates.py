"""Batch cap (50/request), dedup warnings, not-found handling, RBAC gate,
and migration schema checks (unified convention columns verbatim)."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from tests.conftest import seed_proposal


def test_batch_over_50_items_422_before_processing(authed_client, migrated_engine):
    ids = [seed_proposal(migrated_engine, term=f"t-{i}") for i in range(51)]
    resp = authed_client.post(
        "/api/taxonomy/proposals/batch-approve", json={"ids": [str(i) for i in ids]}
    )
    assert resp.status_code == 422
    with migrated_engine.begin() as conn:
        n = conn.execute(
            text("SELECT count(*) FROM taxonomy_proposal WHERE status='approved'")
        ).scalar_one()
    assert n == 0  # nothing processed when the cap is exceeded


def test_batch_exactly_50_ok(authed_client, migrated_engine):
    ids = [seed_proposal(migrated_engine, term=f"t-{i}") for i in range(50)]
    resp = authed_client.post(
        "/api/taxonomy/proposals/batch-approve", json={"ids": [str(i) for i in ids]}
    )
    assert resp.status_code == 200
    assert all(r["ok"] for r in resp.json()["results"])
    assert len(resp.json()["results"]) == 50


def test_batch_dedup_with_warning(authed_client, migrated_engine):
    pid = seed_proposal(migrated_engine, term="only-one")
    resp = authed_client.post(
        "/api/taxonomy/proposals/batch-approve",
        json={"ids": [str(pid), str(pid), str(pid)]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["results"]) == 1 and body["results"][0]["ok"] is True
    assert len(body["warnings"]) == 2
    assert body["warnings"][0]["id"] == str(pid)


def test_batch_single_failure_does_not_affect_others(authed_client, migrated_engine):
    ok_id = seed_proposal(migrated_engine, term="fine")
    missing_id = str(uuid.uuid4())
    already_id = seed_proposal(migrated_engine, term="done", status="approved")
    resp = authed_client.post(
        "/api/taxonomy/proposals/batch-approve",
        json={"ids": [str(ok_id), missing_id, str(already_id)]},
    )
    assert resp.status_code == 200
    results = {r["id"]: r for r in resp.json()["results"]}
    assert results[str(ok_id)]["ok"] is True
    assert results[missing_id]["ok"] is False and "not found" in results[missing_id]["error"]
    assert results[str(already_id)]["ok"] is False and "already reviewed" in results[str(already_id)]["error"]


def test_single_approve_and_already_reviewed(authed_client, migrated_engine):
    pid = seed_proposal(migrated_engine, term="solo")
    r1 = authed_client.post(f"/api/taxonomy/proposals/{pid}/approve")
    assert r1.status_code == 200 and r1.json()["status"] == "approved"
    r2 = authed_client.post(f"/api/taxonomy/proposals/{pid}/approve")
    assert r2.status_code == 409 and "already reviewed" in r2.json()["detail"]


def test_review_requires_reviewer_role(anon_client, migrated_engine):
    pid = seed_proposal(migrated_engine, term="rbac")
    # no identity headers
    client = anon_client
    assert client.post(f"/api/taxonomy/proposals/{pid}/approve").status_code == 403
    assert client.post(f"/api/taxonomy/proposals/{pid}/reject", json={"reason": "x"}).status_code == 403
    assert client.post(
        "/api/taxonomy/proposals/batch-approve", json={"ids": [str(pid)]}
    ).status_code == 403
    # wrong role
    client.headers.update({"X-User-Id": str(uuid.uuid4()), "X-User-Role": "member"})
    assert client.post(f"/api/taxonomy/proposals/{pid}/approve").status_code == 403


def test_migration_schema_convention_columns(migrated_engine):
    """Unified convention columns must exist verbatim on taxonomy_proposal."""
    with migrated_engine.connect() as conn:
        cols = {row[0] for row in conn.execute(text(
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_name='taxonomy_proposal'"
        ))}
    expected = {
        "id", "org_id", "site_id", "created_at", "created_by", "updated_at", "deleted_at",
        "dict_id", "dict_code", "target_tag_id", "proposal_type", "source", "status",
        "proposed_content", "evidence", "proposer_name", "proposed_at",
        "reviewed_by", "reviewed_at", "reject_reason", "applied_at",
    }
    assert expected <= cols


def test_openapi_documents_four_endpoints(migrated_engine):
    from review_queue.api import create_app
    app = create_app(migrated_engine.url)
    paths = app.openapi()["paths"]
    assert "/api/taxonomy/proposals" in paths
    assert "/api/taxonomy/proposals/{pid}/approve" in paths
    assert "/api/taxonomy/proposals/{pid}/reject" in paths
    assert "/api/taxonomy/proposals/batch-approve" in paths
