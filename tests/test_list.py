"""AC3: Filter and pagination parameters take effect correctly (test passed)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.conftest import SEED_T, seed_proposal


def _seed_matrix(migrated_engine):
    """9 proposals across dict/type/source/status combos, distinct timestamps."""
    specs = [
        ("industry", "create", "employee", "pending_review"),
        ("industry", "update", "employee", "pending_review"),
        ("industry", "create", "ai", "pending_review"),
        ("demand", "create", "employee", "pending_review"),
        ("demand", "deprecate", "ai", "approved"),
        ("demand", "create", "ai", "rejected"),
        ("capability", "update", "ai", "pending_review"),
        ("capability", "create", "employee", "pending_review"),
        ("capability", "deprecate", "employee", "pending_review"),
    ]
    for i, (dc, t, s, st) in enumerate(specs):
        seed_proposal(
            migrated_engine, dict_code=dc, proposal_type=t, source=s, status=st,
            term=f"term-{i}", created_at=SEED_T + timedelta(minutes=i),
        )


def test_filter_each_dimension_alone(authed_client, migrated_engine):
    _seed_matrix(migrated_engine)
    r = authed_client.get("/api/taxonomy/proposals", params={"dict_code": "industry"})
    assert r.status_code == 200 and r.json()["total"] == 3
    assert all(it["dict_code"] == "industry" for it in r.json()["items"])
    r = authed_client.get("/api/taxonomy/proposals", params={"type": "update"})
    assert r.json()["total"] == 2
    assert all(it["proposal_type"] == "update" for it in r.json()["items"])
    r = authed_client.get("/api/taxonomy/proposals", params={"source": "ai"})
    assert r.json()["total"] == 4
    assert all(it["source"] == "ai" for it in r.json()["items"])
    r = authed_client.get("/api/taxonomy/proposals", params={"status": "pending_review"})
    assert r.json()["total"] == 7
    assert all(it["status"] == "pending_review" for it in r.json()["items"])


def test_filter_combined(authed_client, migrated_engine):
    _seed_matrix(migrated_engine)
    r = authed_client.get(
        "/api/taxonomy/proposals",
        params={"dict_code": "industry", "type": "create", "source": "employee", "status": "pending_review"},
    )
    body = r.json()
    assert body["total"] == 1
    assert body["items"][0]["dict_code"] == "industry"
    assert body["items"][0]["proposal_type"] == "create"
    assert body["items"][0]["source"] == "employee"


def test_unknown_filter_value_returns_empty_set_not_error(authed_client, migrated_engine):
    _seed_matrix(migrated_engine)
    for params in ({"dict_code": "no-such-dict"}, {"type": "no-such-type"},
                   {"source": "no-such-source"}, {"status": "no-such-status"}):
        r = authed_client.get("/api/taxonomy/proposals", params=params)
        assert r.status_code == 200
        assert r.json()["total"] == 0 and r.json()["items"] == []


def test_pagination_boundaries_and_stability(authed_client, migrated_engine):
    n = 12
    for i in range(n):
        seed_proposal(
            migrated_engine, dict_code="industry", term=f"t-{i:02d}",
            created_at=SEED_T + timedelta(minutes=i),
        )
    page_size = 5
    seen_ids: list[str] = []
    totals = []
    for page in (1, 2, 3):
        r = authed_client.get(
            "/api/taxonomy/proposals", params={"page": page, "page_size": page_size}
        )
        body = r.json()
        assert body["page"] == page and body["page_size"] == page_size
        totals.append(body["total"])
        seen_ids.extend(it["id"] for it in body["items"])
    assert totals == [n, n, n]  # total is the full count on every page
    assert len(seen_ids) == n and len(set(seen_ids)) == n  # stable, no dup/miss
    r = authed_client.get("/api/taxonomy/proposals", params={"page": 4, "page_size": page_size})
    assert r.status_code == 200 and r.json()["items"] == [] and r.json()["total"] == n


def test_pagination_respects_filters(authed_client, migrated_engine):
    _seed_matrix(migrated_engine)
    r = authed_client.get(
        "/api/taxonomy/proposals", params={"dict_code": "industry", "page": 1, "page_size": 2}
    )
    body = r.json()
    assert body["total"] == 3 and len(body["items"]) == 2  # window within filter
