import datetime
import sqlite3
import uuid

import pytest

from app.memory_store import MemoryStore
from app.retriever import MemoryRetriever
from app.schema import ExtractedMemory
from tests.utils.db import create_test_db


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test_decay.sqlite")
    create_test_db(path)
    return path


@pytest.fixture
def store(db_path):
    return MemoryStore(db_path=db_path)


def _insert_old_memory(db_path, subject, predicate, value, memory_type, days_old, status="active", importance=0.5):
    old_date = (datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=days_old)).isoformat()
    conn = sqlite3.connect(db_path)
    mem_id = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO memories (
               id, namespace, subject, predicate, value, memory_type,
               source_text, importance, created_at, updated_at, last_accessed_at, status
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (mem_id, "user", subject, predicate, value, memory_type,
         value, importance, old_date, old_date, old_date, status),
    )
    conn.commit()
    conn.close()
    return mem_id


def test_decay_expires_old_plans_and_events_at_boundary(db_path, store):
    _insert_old_memory(db_path, "user", "interview", "Acme next Thursday", "plan", 31)
    _insert_old_memory(db_path, "user", "concert", "Rock show", "event", 45)
    _insert_old_memory(db_path, "user", "trip", "Paris next month", "plan", 29)
    superseded_id = _insert_old_memory(
        db_path, "user", "old_plan", "Canceled flight", "plan", 90, status="superseded"
    )

    expired = store.decay_stale_memories(max_age_days=30)
    assert expired == 2

    active = store.get_all_active_memories()
    assert [m["value"] for m in active] == ["Paris next month"]

    # Superseded rows remain superseded (never overwritten to expired)
    conn = sqlite3.connect(db_path)
    status = conn.execute("SELECT status FROM memories WHERE id = ?", (superseded_id,)).fetchone()[0]
    conn.close()
    assert status == "superseded"

    # Expired memories are excluded from retrieval
    retriever = MemoryRetriever(db_path=db_path)
    assert retriever.retrieve_relevant_memories("Acme interview") == []


def test_decay_does_not_expire_identity_facts(db_path, store):
    _insert_old_memory(db_path, "user", "name", "Tanmay", "identity", 90)

    assert store.decay_stale_memories(max_age_days=30) == 0
    assert [m["value"] for m in store.get_all_active_memories()] == ["Tanmay"]


def test_decay_rejects_negative_and_handles_zero_days(db_path, store):
    with pytest.raises(ValueError, match="non-negative"):
        store.decay_stale_memories(max_age_days=-1)

    _insert_old_memory(db_path, "user", "call", "Call bank", "plan", 1)
    assert store.decay_stale_memories(max_age_days=0) == 1


def test_decay_protects_high_importance_and_reconfirmed_plans(db_path, store):
    import json

    _insert_old_memory(db_path, "user", "event", "got married", "event", 31, importance=1.0)
    _insert_old_memory(db_path, "user", "milestone", "graduated", "event", 31, importance=0.8)
    plan_id = _insert_old_memory(db_path, "user", "plan", "go to Paris", "plan", 31, importance=0.5)
    accessed_only_id = _insert_old_memory(db_path, "user", "errand", "buy lamp", "plan", 31, importance=0.5)

    # Record timestamps before duplicate re-confirmation
    conn = sqlite3.connect(db_path)
    orig_created, orig_updated = conn.execute(
        "SELECT created_at, updated_at FROM memories WHERE id = ?", (plan_id,)
    ).fetchone()
    # Bump only last_accessed_at on the unconfirmed plan — must still expire
    conn.execute(
        "UPDATE memories SET last_accessed_at = ? WHERE id = ?",
        (datetime.datetime.now(datetime.UTC).isoformat(), accessed_only_id),
    )
    conn.commit()
    conn.close()

    dup_id, dup_status = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="plan", value="go to Paris",
            memory_type="plan", importance=0.5, confidence=1.0,
        ),
        "Still planning to go to Paris",
    )
    assert dup_id == plan_id
    assert dup_status == "duplicate"

    conn = sqlite3.connect(db_path)
    created_after, updated_after, metadata_raw = conn.execute(
        "SELECT created_at, updated_at, metadata FROM memories WHERE id = ?", (plan_id,)
    ).fetchone()
    conn.close()
    assert created_after == orig_created
    assert updated_after == orig_updated
    assert metadata_raw is not None
    assert "last_confirmed_at" in json.loads(metadata_raw)

    expired = store.decay_stale_memories(max_age_days=30)
    assert expired == 1
    active_values = {m["value"] for m in store.get_all_active_memories()}
    assert active_values == {"got married", "graduated", "go to Paris"}
