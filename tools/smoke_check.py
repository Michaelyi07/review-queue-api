"""smoke_check.py — live-boot smoke: start the app with uvicorn on a real
PostgreSQL 16 database, then run the scripted sequence from the ticket:
list with filters -> approve -> reject without reason (422) -> batch of 10
with 1 conflict (per-item report). Prints raw request/response lines.

Run:  python tools/smoke_check.py
Requires DATABASE_URL (or TEST_DATABASE_URL) pointing at a disposable
PostgreSQL 16 database; the database is dropped/recreated and migrated per run.
"""
from __future__ import annotations

import os
import sys
import threading
import time
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import httpx
import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REVIEWER = {"X-User-Id": "00000000-0000-0000-0000-00000000000c", "X-User-Role": "knowledge_admin"}


def provision(url: str):
    admin_url = str(make_url(url).set(database="postgres"))
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT", future=True)
    dbname = make_url(url).database
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}"'))
        conn.execute(text(f'CREATE DATABASE "{dbname}"'))
    admin.dispose()
    cfg = Config(os.path.join(BASE, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BASE, "migrations"))
    os.environ["DATABASE_URL"] = url
    command.upgrade(cfg, "head")


def seed(url: str):
    engine = create_engine(url, future=True)
    now = "2026-12-12T08:00:00Z"
    rows = []
    with engine.begin() as conn:
        # one already-approved create (the conflict source)
        conn.execute(text(
            "INSERT INTO taxonomy_proposal (id, org_id, site_id, created_at, dict_code,"
            " proposal_type, source, status, proposed_content, proposer_name, proposed_at,"
            " reviewed_at, applied_at)"
            " VALUES (:id, gen_random_uuid(), gen_random_uuid(), :t, 'industry', 'create',"
            " 'employee', 'approved', CAST(:c AS jsonb), '员工甲（虚构）', :t, now(), now())"
        ), [{"id": str(uuid.uuid4()), "t": now, "c": '{"term":"dup-term","definition":"x","aliases":[]}'}])
        for i in range(10):
            term = "dup-term" if i == 9 else f"term-{i}"
            pid = str(uuid.uuid4())
            rows.append(pid)
            conn.execute(text(
                "INSERT INTO taxonomy_proposal (id, org_id, site_id, created_at, dict_code,"
                " proposal_type, source, status, proposed_content, proposer_name, proposed_at)"
                " VALUES (:id, gen_random_uuid(), gen_random_uuid(), :t, 'industry', 'create',"
                " :src, 'pending_review', CAST(:c AS jsonb), :p, :t)"
            ), [{"id": pid, "t": now, "src": "ai" if i % 2 else "employee",
                 "c": f'{{"term":"{term}","definition":"定义（虚构）","aliases":[]}}',
                 "p": "员工甲（虚构）" if i % 2 else "AI 助理（虚构）"}])
    engine.dispose()
    return rows


def main() -> int:
    url = os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql+psycopg2://postgres@127.0.0.1:5433/review_queue_smoke",
    )
    provision(url)
    pending_ids = seed(url)

    os.environ["DATABASE_URL"] = url
    from review_queue.api import create_app

    port = 8765
    config = uvicorn.Config(create_app(url), host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        time.sleep(0.1)
        if server.started:
            break

    base = f"http://127.0.0.1:{port}"
    ok = True
    with httpx.Client(base_url=base, headers=REVIEWER, timeout=30) as c:
        r = c.get("/api/taxonomy/proposals", params={"dict_code": "industry", "status": "pending_review", "page": 1, "page_size": 5})
        print(f"GET /api/taxonomy/proposals?dict_code=industry&status=pending_review&page_size=5 -> {r.status_code}")
        print(f"  body.total={r.json()['total']} items={len(r.json()['items'])}")
        r = c.post(f"/api/taxonomy/proposals/{pending_ids[0]}/approve")
        print(f"POST .../{pending_ids[0]}/approve -> {r.status_code} {r.json()}")
        r = c.post(f"/api/taxonomy/proposals/{pending_ids[1]}/reject", json={})
        print(f"POST .../{pending_ids[1]}/reject (no reason) -> {r.status_code}")
        assert r.status_code == 422
        r = c.post(f"/api/taxonomy/proposals/{pending_ids[1]}/reject", json={"reason": "证据不足（虚构）"})
        print(f"POST .../{pending_ids[1]}/reject (with reason) -> {r.status_code} {r.json()}")
        batch_ids = pending_ids[2:]  # 8 items; the last one carries the conflicting term
        r = c.post("/api/taxonomy/proposals/batch-approve", json={"ids": batch_ids})
        print(f"POST /api/taxonomy/proposals/batch-approve ({len(batch_ids)} items) -> {r.status_code}")
        for item in r.json()["results"]:
            print(f"  {item['id'][:8]}... ok={item['ok']}" + (f" error={item.get('error')}" if not item["ok"] else ""))
        n_ok = sum(1 for x in r.json()["results"] if x["ok"])
        n_fail = sum(1 for x in r.json()["results"] if not x["ok"])
        print(f"  summary: ok={n_ok} failed={n_fail}")
        ok &= n_fail == 1 and n_ok == len(batch_ids) - 1

    server.should_exit = True
    thread.join(timeout=10)
    print("SMOKE " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
