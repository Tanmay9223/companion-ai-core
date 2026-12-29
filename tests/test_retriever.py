import datetime
import sqlite3

import pytest

from app.memory_store import MemoryStore
from app.retriever import MemoryRetriever
from app.schema import ExtractedMemory
from tests.utils.db import create_test_db


@pytest.fixture
def setup(tmp_path):
    db_path = str(tmp_path / "test_retriever.sqlite")
    create_test_db(db_path)
    store = MemoryStore(db_path=db_path)
    retriever = MemoryRetriever(db_path=db_path)

    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="employer", value="Acme Corp",
            memory_type="employment", importance=0.8, confidence=1.0,
        ),
        source_text="I work at Acme Corp",
    )
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="favorite_color", value="blue",
            memory_type="preference", importance=0.4, confidence=1.0,
        ),
        source_text="My favorite color is blue",
    )
    store.insert_memory(
        ExtractedMemory(
            subject="user.sister", predicate="name", value="Neha",
            memory_type="relationship", importance=0.7, confidence=1.0,
        ),
        source_text="My sister Neha is visiting",
    )
    return store, retriever, db_path


def test_retrieves_relevant_and_excludes_irrelevant(setup):
    _, retriever, _ = setup
    results = retriever.retrieve_relevant_memories("How is sister Neha doing?")
    values = [r["value"] for r in results]
    assert "Neha" in values
    assert "blue" not in values


def test_respects_top_k(setup):
    _, retriever, _ = setup
    assert len(retriever.retrieve_relevant_memories("Acme sister Neha color", top_k=1)) == 1


def test_superseded_memories_not_retrieved(setup):
    store, retriever, _ = setup
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="employer", value="Globex",
            memory_type="employment", importance=0.8, confidence=1.0,
        ),
        source_text="I now work at Globex",
    )
    values = [r["value"] for r in retriever.retrieve_relevant_memories("Where does the user work now?")]
    assert "Globex" in values
    assert "Acme Corp" not in values


def test_retrieves_memory_ignoring_query_punctuation(setup):
    _, retriever, _ = setup
    values = [r["value"] for r in retriever.retrieve_relevant_memories("Do I still work at Acme? And how is Neha!")]
    assert "Acme Corp" in values
    assert "Neha" in values


def test_null_source_text_does_not_match_none_keyword(setup):
    store, retriever, _ = setup
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="pet", value="cat",
            memory_type="preference", importance=0.4, confidence=1.0,
        ),
        source_text=None,
    )
    values = [r["value"] for r in retriever.retrieve_relevant_memories("none")]
    assert "cat" not in values


def test_high_importance_recalled_without_keywords(setup):
    store, retriever, _ = setup
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="name", value="Tanmay",
            memory_type="identity", importance=0.95, confidence=1.0,
        ),
        source_text="My name is Tanmay",
    )
    # Short words <= 3 chars leave keyword set empty; high-importance facts must still surface
    values = [r["value"] for r in retriever.retrieve_relevant_memories("hi yo")]
    assert "Tanmay" in values


def test_recency_penalty_prefers_newer_matching_memory(setup):
    store, retriever, db_path = setup
    old_id, _ = store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="music_old", value="jazz vinyl",
            memory_type="preference", importance=0.6, confidence=1.0,
        ),
        source_text="I enjoy jazz vinyl",
    )
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="music_new", value="jazz piano",
            memory_type="preference", importance=0.6, confidence=1.0,
        ),
        source_text="I enjoy jazz piano",
    )
    # Backdate the first music memory so recency penalty pushes it behind the newer one
    old_ts = (datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=20)).isoformat()
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE memories SET last_accessed_at = ? WHERE id = ?", (old_ts, old_id))
    conn.commit()
    conn.close()

    results = retriever.retrieve_relevant_memories("jazz music", top_k=2)
    assert [r["value"] for r in results] == ["jazz piano", "jazz vinyl"]


def test_underscore_in_query_is_matched_literally_not_as_wildcard(setup):
    store, retriever, _ = setup
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="code", value="abcXdef",
            memory_type="preference", importance=0.4, confidence=1.0,
        ),
        source_text="My code is abcXdef",
    )
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="code_exact", value="abc_def",
            memory_type="preference", importance=0.4, confidence=1.0,
        ),
        source_text="My exact code is abc_def",
    )
    results = retriever.retrieve_relevant_memories("abc_def")
    assert [r["value"] for r in results] == ["abc_def"]


def test_short_keywords_are_matched(setup):
    store, retriever, _ = setup
    store.insert_memory(
        ExtractedMemory(
            subject="user.mother", predicate="name", value="Asha",
            memory_type="relationship", importance=0.6, confidence=1.0,
        ),
        source_text="I called my mom Asha yesterday",
    )
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="travel_target", value="UK",
            memory_type="plan", importance=0.5, confidence=1.0,
        ),
        source_text="Planning a trip to UK",
    )
    assert "Asha" in [r["value"] for r in retriever.retrieve_relevant_memories("how is my mom?")]
    assert "UK" in [r["value"] for r in retriever.retrieve_relevant_memories("trip to UK")]


def test_stop_words_including_user_do_not_match_unrelated_memories(setup):
    store, retriever, _ = setup
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="instrument", value="trumpet",
            memory_type="preference", importance=0.4, confidence=1.0,
        ),
        source_text="I play trumpet",
    )
    assert retriever.retrieve_relevant_memories("tell user something") == []
    assert retriever.retrieve_relevant_memories("what is that thing") == []


def test_whole_word_matching_rejects_substrings_and_splits_underscores(setup):
    store, retriever, _ = setup
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="pet_peeve", value="loud chewing",
            memory_type="preference", importance=0.4, confidence=1.0,
        ),
        source_text="loud chewing bothers me",
    )
    store.insert_memory(
        ExtractedMemory(
            subject="user", predicate="book", value="cataloging history",
            memory_type="preference", importance=0.4, confidence=1.0,
        ),
        source_text="Reading cataloging history",
    )
    # Substring 'cat' must not match 'cataloging', 'pet' must match 'pet_peeve', 'color' must match 'favorite_color'
    assert "cataloging history" not in [r["value"] for r in retriever.retrieve_relevant_memories("cat")]
    assert "loud chewing" in [r["value"] for r in retriever.retrieve_relevant_memories("pet")]
    assert "blue" in [r["value"] for r in retriever.retrieve_relevant_memories("color")]
    assert "loud chewing" not in [r["value"] for r in retriever.retrieve_relevant_memories("what is that thing with rockets")]
