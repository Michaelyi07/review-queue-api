"""AC2: Rejecting without providing a reason returns 422 (test passed)."""
from __future__ import annotations

from tests.conftest import REVIEWER_ID, seed_proposal


def _reject(client, pid: uuid.UUID | str, body: dict):
    return client.post(f"/api/taxonomy/proposals/{pid}/reject", json=body)


import uuid


def test_reject_missing_reason_422(authed_client, migrated_engine):
    pid = seed_proposal(migrated_engine)
    resp = authed_client.post(f"/api/taxonomy/proposals/{pid}/reject", json={})
    assert resp.status_code == 422


def test_reject_blank_reason_422(authed_client, migrated_engine):
    pid = seed_proposal(migrated_engine)
    for blank in ("", "   ", "\t\n"):
        resp = authed_client.post(f"/api/taxonomy/proposals/{pid}/reject", json={"reason": blank})
        assert resp.status_code == 422, f"blank reason {blank!r} must 422"


def test_reject_valid_reason_200_and_stored_verbatim(authed_client, migrated_engine):
    pid = seed_proposal(migrated_engine)
    reason = "  与现有词条重复，且证据不足（虚构示例） "
    resp = authed_client.post(f"/api/taxonomy/proposals/{pid}/reject", json={"reason": reason})
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True and body["status"] == "rejected"
    item = authed_client.get("/api/taxonomy/proposals", params={"status": "rejected"}).json()
    row = next(r for r in item["items"] if r["id"] == str(pid))
    assert row["reject_reason"] == reason  # stored verbatim
    assert row["reviewed_by"] is not None and row["reviewed_at"] is not None


def test_reject_missing_reason_422_and_no_state_change(authed_client, migrated_engine):
    pid = seed_proposal(migrated_engine)
    before = authed_client.get("/api/taxonomy/proposals", params={"status": "pending_review"}).json()["total"]
    authed_client.post(f"/api/taxonomy/proposals/{pid}/reject", json={})
    after = authed_client.get("/api/taxonomy/proposals", params={"status": "pending_review"}).json()["total"]
    assert before == after  # 422 happens at the request boundary, no state change
