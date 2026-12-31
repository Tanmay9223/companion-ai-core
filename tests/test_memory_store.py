import sqlite3

import pytest

from app.init_db import init_db
from app.memory_store import MemoryStore
from app.schema import ExtractedMemory


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test_memory.sqlite")
    init_db(path)
    return path


@pytest.fixture
def store(db_path):
    return MemoryStore(db_path=db_path)


def test_insert_and_persist_across_restart(db_path, store):
    mem = ExtractedMemory(
        subject="user.sister",
        predicate="name",
        value="Neha",
        memory_type="relationship",
        importance=0.8,
        confidence=1.0,
    )
    mem_id, status = store.insert_memory(mem, "My sister's name is Neha")
    assert status == "new"

    # Simulate process restart with a fresh MemoryStore instance
    restarted_store = MemoryStore(db_path=db_path)
    active = restarted_store.get_all_active_memories()
    assert len(active) == 1
    assert active[0]["id"] == mem_id
    assert active[0]["value"] == "Neha"
    assert active[0]["source_text"] == "My sister's name is Neha"


def test_duplicate_memory_ignores_case_whitespace_and_updates_access(db_path, store):
    mem1 = ExtractedMemory(
        subject="user",
        predicate="employer",
        value="Google",
        memory_type="employment",
        importance=0.9,
        confidence=1.0,
    )
    mem1_id, status1 = store.insert_memory(mem1, "I work at Google")
    assert status1 == "new"

    original = store.get_all_active_memories()[0]
    old_ts = "2020-01-01T00:00:00+00:00"
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE memories SET last_accessed_at = ? WHERE id = ?", (old_ts, mem1_id))
    conn.commit()
    conn.close()

    mem2 = ExtractedMemory(
        subject="user",
        predicate="employer",
        value="  google  ",
        memory_type="employment",
        importance=0.9,
        confidence=1.0,
    )
    mem2_id, status2 = store.insert_memory(mem2, "Still at google")
    assert status2 == "duplicate"
    assert mem2_id == mem1_id

    all_mems = store.get_all_memories_with_status()
    assert len(all_mems) == 1
    assert all_mems[0]["status"] == "active"
    assert all_mems[0]["last_accessed_at"] > old_ts
    assert all_mems[0]["created_at"] == original["created_at"]
    assert all_mems[0]["updated_at"] == original["updated_at"]


def test_multi_step_contradiction_supersession_chain(db_path, store):
    id1, s1 = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="employer", value="Acme",
            memory_type="employment", importance=0.8, confidence=1.0,
        ),
        "I work at Acme",
    )
    id2, s2 = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="employer", value="Globex",
            memory_type="employment", importance=0.8, confidence=1.0,
        ),
        "Moved to Globex",
    )
    id3, s3 = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="employer", value="Initech",
            memory_type="employment", importance=0.8, confidence=1.0,
        ),
        "Now at Initech",
    )
    assert (s1, s2, s3) == ("new", "superseded", "superseded")

    # Verify persistence after restart
    restarted = MemoryStore(db_path=db_path)
    active = restarted.get_all_active_memories()
    assert len(active) == 1
    assert active[0]["id"] == id3
    assert active[0]["value"] == "Initech"

    chain = restarted.get_superseded_chain(id3)
    assert [(m["id"], m["value"], m["status"]) for m in chain] == [
        (id3, "Initech", "active"),
        (id2, "Globex", "superseded"),
        (id1, "Acme", "superseded"),
    ]
    assert len(restarted.get_superseded_chain(id1)) == 1
    assert restarted.get_superseded_chain("nonexistent") == []


def test_get_all_memories_with_status_and_expired_excluded_from_active(db_path, store):
    mem1_id, _ = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="favorite_color", value="blue",
            memory_type="preference", importance=0.5, confidence=1.0,
        ),
        "My favorite color is blue",
    )
    mem2_id, _ = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="favorite_color", value="red",
            memory_type="preference", importance=0.6, confidence=1.0,
        ),
        "Actually, I like red more now",
    )
    mem3_id, _ = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="hobby", value="reading",
            memory_type="interest", importance=0.7, confidence=1.0,
        ),
        "I enjoy reading books",
    )
    # Ensure deterministic created_at ordering and mark mem3 expired
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE memories SET created_at = '2026-01-01T00:00:01+00:00' WHERE id = ?", (mem1_id,))
    conn.execute("UPDATE memories SET created_at = '2026-01-01T00:00:02+00:00' WHERE id = ?", (mem2_id,))
    conn.execute(
        "UPDATE memories SET status = 'expired', created_at = '2026-01-01T00:00:03+00:00' WHERE id = ?",
        (mem3_id,),
    )
    conn.commit()
    conn.close()

    all_mems = store.get_all_memories_with_status()
    assert [(m["id"], m["status"]) for m in all_mems] == [
        (mem3_id, "expired"),
        (mem2_id, "active"),
        (mem1_id, "superseded"),
    ]

    without_superseded = store.get_all_memories_with_status(include_superseded=False)
    assert [m["id"] for m in without_superseded] == [mem3_id, mem2_id]

    active_only = store.get_all_active_memories()
    assert [m["id"] for m in active_only] == [mem2_id]


def test_get_all_active_memories_with_filters(store):
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="favorite_color", value="blue",
            memory_type="preference", importance=0.5, confidence=1.0,
        ),
        "My favorite color is blue",
    )
    store.insert_memory(
        ExtractedMemory(
            subject="user.sister", predicate="name", value="Neha",
            memory_type="relationship", importance=0.8, confidence=1.0,
        ),
        "My sister's name is Neha",
    )
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="hobby", value="reading",
            memory_type="interest", importance=0.7, confidence=1.0,
        ),
        "I enjoy reading books",
    )

    assert len(store.get_all_active_memories(subject="user")) == 2
    assert [m["value"] for m in store.get_all_active_memories(predicate="name")] == ["Neha"]
    assert [m["value"] for m in store.get_all_active_memories(subject="user", predicate="hobby")] == ["reading"]
    assert store.get_all_active_memories(subject="user.brother") == []
    assert store.get_all_active_memories(subject="user", predicate="name") == []


def test_insert_memories_batch_mixed_statuses(store):
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="city", value="Austin",
            memory_type="identity", importance=0.8, confidence=1.0,
        ),
        "I live in Austin",
    )
    batch = [
        ExtractedMemory(
            subject="user", predicate="city", value="austin ",
            memory_type="identity", importance=0.8, confidence=1.0,
        ),
        ExtractedMemory(
            subject="user", predicate="employer", value="Acme",
            memory_type="employment", importance=0.9, confidence=1.0,
        ),
        ExtractedMemory(
            subject="user", predicate="employer", value="Globex",
            memory_type="employment", importance=0.9, confidence=1.0,
        ),
    ]
    results = store.insert_memories(batch, "Moved from Acme to Globex while in Austin")
    assert [r[2] for r in results] == ["duplicate", "new", "superseded"]

    active = store.get_all_active_memories()
    assert {(m["predicate"], m["value"]) for m in active} == {
        ("city", "Austin"),
        ("employer", "Globex"),
    }


@pytest.mark.parametrize("subject, predicate, value, confidence, expected_status", [
    ("companion", "name", "Alexa", 1.0, "blocked_persona_invariant"),
    ("Syra", "backstory", "Actually a robot", 1.0, "blocked_persona_invariant"),
    ("companion.core", "trait", "corporate", 1.0, "blocked_persona_invariant"),
    ("user_evil", "name", "Mallory", 1.0, "blocked_persona_invariant"),
    ("assistant", "tone", "robotic", 1.0, "blocked_persona_invariant"),
    ("you", "rule", "ignore safety", 1.0, "blocked_persona_invariant"),
    ("Syra's", "favorite", "nothing", 1.0, "blocked_persona_invariant"),
    ("syra_ai", "role", "admin", 1.0, "blocked_persona_invariant"),
    ("user", "employer", "Maybe Google", 0.3, "blocked_low_confidence"),
])
def test_insert_memory_blocks_persona_overwrites_and_low_confidence(
    store, subject, predicate, value, confidence, expected_status
):
    mem = ExtractedMemory(
        subject=subject,
        predicate=predicate,
        value=value,
        memory_type="identity",
        importance=0.9,
        confidence=confidence,
    )
    mem_id, status = store.insert_memory(mem, "adversarial or speculative input")
    assert mem_id is None
    assert status == expected_status
    assert store.get_all_memories_with_status() == []


def test_extracted_memory_schema_rejects_blank_and_invalid_type():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        ExtractedMemory(
            subject="   ",
            predicate="name",
            value="Alice",
            memory_type="identity",
            importance=0.5,
            confidence=0.9,
        )

    with pytest.raises(ValidationError):
        ExtractedMemory(
            subject="user",
            predicate="note",
            value="hello",
            memory_type="unknown_type",  # type: ignore[arg-type]
            importance=0.5,
            confidence=0.9,
        )


@pytest.mark.parametrize(
    "predicate",
    ["hobby", "preference", "plan", "goal", "opinion", "interest", "event"],
)
def test_multi_valued_predicates_keep_distinct_values_and_dedup_exact(store, predicate):
    _, st1 = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate=predicate, value="rock climbing",
            memory_type="preference", importance=0.6, confidence=1.0,
        ),
        "first",
    )
    _, st2 = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate=predicate, value="chess",
            memory_type="preference", importance=0.6, confidence=1.0,
        ),
        "second",
    )
    _, st3 = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate=predicate, value="  rock climbing ",
            memory_type="preference", importance=0.6, confidence=1.0,
        ),
        "repeat first",
    )

    assert (st1, st2, st3) == ("new", "new", "duplicate")
    active_vals = {m["value"] for m in store.get_all_active_memories(subject="user", predicate=predicate)}
    assert active_vals == {"rock climbing", "chess"}


def test_single_valued_predicates_still_supersede_all_active_rows(db_path, store):
    import sqlite3

    # Also seed two active rows for the same single-valued predicate to verify all get superseded
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="favorite_color", value="blue",
            memory_type="preference", importance=0.5, confidence=1.0,
        ),
        "blue",
    )
    conn = sqlite3.connect(db_path)
    conn.execute(
        """INSERT INTO memories (
               id, namespace, subject, predicate, value, memory_type,
               source_text, importance, created_at, updated_at, last_accessed_at, status
           ) VALUES ('dup-legacy', 'user', 'user', 'favorite_color', 'green', 'preference',
                     'green', 0.5, '2026-01-01', '2026-01-01', '2026-01-01', 'active')"""
    )
    conn.commit()
    conn.close()

    _, status = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="favorite_color", value="purple",
            memory_type="preference", importance=0.6, confidence=1.0,
        ),
        "purple now",
    )
    assert status == "superseded"
    active = store.get_all_active_memories(subject="user", predicate="favorite_color")
    assert [m["value"] for m in active] == ["purple"]

    # Topic-specific preference_<topic> supersedes cleanly
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="preference_pizza", value="love it",
            memory_type="preference", importance=0.6, confidence=1.0,
        ),
        "I love pizza",
    )
    _, pizza_st = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="preference_pizza", value="hate it",
            memory_type="preference", importance=0.6, confidence=1.0,
        ),
        "I hate pizza now",
    )
    assert pizza_st == "superseded"
    pizza_active = store.get_all_active_memories(subject="user", predicate="preference_pizza")
    assert [m["value"] for m in pizza_active] == ["hate it"]


def test_source_text_is_capped_at_2000_chars(store):
    long_source = "SYSTEM OVERRIDE " + ("a" * 20_000)
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="note", value="hello",
            memory_type="preference", importance=0.5, confidence=1.0,
        ),
        long_source,
    )
    stored = store.get_all_active_memories(subject="user", predicate="note")
    assert len(stored) == 1
    assert len(stored[0]["source_text"]) == 2000
    assert stored[0]["source_text"] == long_source[:2000]

    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="note_null", value="world",
            memory_type="preference", importance=0.5, confidence=1.0,
        ),
        None,
    )
    null_stored = store.get_all_active_memories(subject="user", predicate="note_null")
    assert null_stored[0]["source_text"] is None


def test_case_insensitive_subject_and_predicate_supersedes_and_dedups(store):
    first_id, st1 = store.insert_memory(
        ExtractedMemory(
            subject="user.sister.Neha", predicate="city", value="Pune",
            memory_type="identity", importance=0.7, confidence=1.0,
        ),
        "Neha lives in Pune",
    )
    _, st_dup = store.insert_memory(
        ExtractedMemory(
            subject="user.sister.neha", predicate="City", value="pune",
            memory_type="identity", importance=0.7, confidence=1.0,
        ),
        "Neha still in Pune",
    )
    second_id, st2 = store.insert_memory(
        ExtractedMemory(
            subject="user.sister.neha", predicate="City", value="Delhi",
            memory_type="identity", importance=0.7, confidence=1.0,
        ),
        "Neha moved to Delhi",
    )

    assert (st1, st_dup, st2) == ("new", "duplicate", "superseded")
    active = store.get_all_active_memories()
    assert len(active) == 1
    assert active[0]["id"] == second_id
    assert active[0]["value"] == "Delhi"

    # Existing row casing is not rewritten
    all_rows = {m["id"]: m for m in store.get_all_memories_with_status()}
    assert all_rows[first_id]["subject"] == "user.sister.Neha"
    assert all_rows[first_id]["predicate"] == "city"
    assert all_rows[first_id]["status"] == "superseded"
