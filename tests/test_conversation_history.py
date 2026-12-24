import sqlite3

import pytest

from app.conversation_history import ConversationHistory


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "test_history.sqlite")
    conn = sqlite3.connect(path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS conversation_turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at DATETIME NOT NULL
        );
    """)
    conn.commit()
    conn.close()
    return path


def test_add_retrieve_and_copy_isolation(db_path):
    hist = ConversationHistory(db_path=db_path, max_turns=5)
    hist.add_turn("user", "Hello")
    hist.add_turn("assistant", "Hi there!")

    turns = hist.get_recent_turns()
    assert turns == [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Hi there!"},
    ]
    # Mutating the returned list must not affect internal history
    turns.clear()
    assert len(hist.get_recent_turns()) == 2


def test_persistence_across_instances(db_path):
    hist = ConversationHistory(db_path=db_path, max_turns=5)
    hist.add_turn("user", "Remember this")
    hist.add_turn("assistant", "I will!")

    restarted = ConversationHistory(db_path=db_path, max_turns=5)
    assert restarted.get_recent_turns() == [
        {"role": "user", "content": "Remember this"},
        {"role": "assistant", "content": "I will!"},
    ]


def test_max_turns_trimming(db_path):
    hist = ConversationHistory(db_path=db_path, max_turns=5)
    for i in range(10):
        hist.add_turn("user", f"Message {i}")

    turns = hist.get_recent_turns()
    assert [t["content"] for t in turns] == [f"Message {i}" for i in range(5, 10)]


def test_missing_table_starts_empty(tmp_path):
    empty_db = str(tmp_path / "empty.sqlite")
    sqlite3.connect(empty_db).close()

    hist = ConversationHistory(db_path=empty_db, max_turns=5)
    assert hist.get_recent_turns() == []
