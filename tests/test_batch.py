"""AC1: Batch approving 10 items where 1 has a conflict returns 9 successes
and 1 failure with reason (test passed)."""
from __future__ import annotations

from tests.conftest import REVIEWER_ID, seed_proposal


def test_batch_partial_success(authed_client, migrated_engine):
    # One already-approved create in dictionary 'industry' with term 'dup-term'.
    approved = seed_proposal(
        migrated_engine, dict_code="industry", proposal_type="create",
        status="approved", term="dup-term",
    )
    # Ten pending proposals: nine unique terms + one conflicting duplicate term.
    ids = [
        seed_proposal(migrated_engine, dict_code="industry", proposal_type="create",
                      term=f"term-{i}")
        for i in range(9)
    ]
    conflict_id = seed_proposal(
        migrated_engine, dict_code="industry", proposal_type="create", term="dup-term"
    )
    ids.append(conflict_id)

    resp = authed_client.post("/api/taxonomy/proposals/batch-approve", json={"ids": [str(i) for i in ids]})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    results = {r["id"]: r for r in body["results"]}
    assert len(body["results"]) == 10
    ok = [r for r in body["results"] if r["ok"]]
    failed = [r for r in body["results"] if not r["ok"]]
    assert len(ok) == 9
    assert len(failed) == 1
    assert failed[0]["id"] == str(conflict_id)
    assert failed[0].get("error"), "failure must carry a reason"
    assert "conflict" in failed[0]["error"].lower()
    # The 9 successes are genuinely applied (approved in DB).
    with migrated_engine.begin() as conn:
        n = conn.execute(
            __import__("sqlalchemy").text(
                "SELECT count(*) FROM taxonomy_proposal WHERE status='approved' AND id != :seed"
            ),
            {"seed": str(approved)},
        ).scalar_one()
    assert n == 9


def test_single_approve_conflict_returns_409(authed_client, migrated_engine):
    seed_proposal(migrated_engine, dict_code="industry", status="approved", term="dup-term")
    conflict_id = seed_proposal(migrated_engine, dict_code="industry", term="dup-term")
    resp = authed_client.post(f"/api/taxonomy/proposals/{conflict_id}/approve")
    assert resp.status_code == 409
    assert "conflict" in resp.json()["detail"].lower()
