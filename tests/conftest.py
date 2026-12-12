"""Test fixtures: provision a fresh PostgreSQL 16 database, run the real
Alembic migration (upgrade head), and clean rows between tests.

Environment:
  TEST_DATABASE_URL — URL of the test database (server must be reachable; the
  database itself is dropped/recreated per run).
  Default: postgresql+psycopg2://postgres@127.0.0.1:5433/review_queue_test
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ORG_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")
SITE_ID = uuid.UUID("00000000-0000-0000-0000-000000000002")
REVIEWER_ID = uuid.UUID("00000000-0000-0000-0000-00000000000c")
REVIEWER_HEADERS = {"X-User-Id": str(REVIEWER_ID), "X-User-Role": "knowledge_admin"}


def _test_url() -> str:
    return os.environ.get(
        "TEST_DATABASE_URL",
        "postgresql+psycopg2://postgres@127.0.0.1:5433/review_queue_test",
    )


@pytest.fixture(scope="session")
def db_url() -> str:
    url = _test_url()
    admin_url = str(make_url(url).set(database="postgres"))
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT", future=True)
    dbname = make_url(url).database
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}"'))
        conn.execute(text(f'CREATE DATABASE "{dbname}"'))
    admin.dispose()
    return url


@pytest.fixture(scope="session")
def alembic_cfg() -> Config:
    cfg = Config(os.path.join(BASE_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BASE_DIR, "migrations"))
    return cfg


@pytest.fixture(scope="session")
def migrated_engine(db_url: str, alembic_cfg: Config):
    os.environ["DATABASE_URL"] = db_url
    command.upgrade(alembic_cfg, "head")
    engine = create_engine(db_url, future=True)
    yield engine
    engine.dispose()
    command.downgrade(alembic_cfg, "base")


@pytest.fixture()
def clean_db(migrated_engine):
    """Yield nothing; truncate after each test so tests commit freely."""
    yield
    with migrated_engine.begin() as conn:
        conn.execute(text("TRUNCATE taxonomy_proposal CASCADE"))


@pytest.fixture()
def client(migrated_engine):
    from review_queue.api import create_app

    with TestClient(create_app(migrated_engine.url)) as c:
        yield c


def _authed(client):
    client.headers.update(REVIEWER_HEADERS)
    return client


@pytest.fixture()
def authed_client(client, clean_db):
    """Client with reviewer headers; DB truncated after each test."""
    return _authed(client)


@pytest.fixture()
def anon_client(client, clean_db):
    """Client without reviewer headers (RBAC negative paths)."""
    return client


SEED_T = datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc)


def seed_proposal(
    engine,
    *,
    dict_code: str = "industry",
    proposal_type: str = "create",
    source: str = "employee",
    status: str = "pending_review",
    term: str = "term-x",
    target_tag_id: uuid.UUID | None = None,
    created_at: datetime | None = None,
    proposer_name: str = "员工甲（虚构）",
    evidence: dict | None = None,
) -> uuid.UUID:
    """Insert one proposal row directly (seed helper; upstream tickets create
    proposals). Returns the row id."""
    pid = uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO taxonomy_proposal (id, org_id, site_id, created_at, created_by,"
                " dict_code, dict_id, target_tag_id, proposal_type, source, status,"
                " proposed_content, evidence, proposer_name, proposed_at)"
                " VALUES (:id, :org_id, :site_id, :created_at, NULL, :dict_code, :dict_id,"
                " :target_tag_id, :proposal_type, :source, :status, CAST(:content AS jsonb),"
                " CAST(:evidence AS jsonb), :proposer_name, :proposed_at)"
            ),
            {
                "id": str(pid),
                "org_id": str(ORG_ID),
                "site_id": str(SITE_ID),
                "created_at": (created_at or SEED_T).isoformat(),
                "dict_code": dict_code,
                "dict_id": None,
                "target_tag_id": str(target_tag_id) if target_tag_id else None,
                "proposal_type": proposal_type,
                "source": source,
                "status": status,
                "content": __import__("json").dumps(
                    {"term": term, "definition": f"{term} 的定义（虚构）", "aliases": []},
                    ensure_ascii=False,
                ),
                "evidence": __import__("json").dumps(evidence, ensure_ascii=False) if evidence else None,
                "proposer_name": proposer_name,
                "proposed_at": (created_at or SEED_T).isoformat(),
            },
        )
    return pid
