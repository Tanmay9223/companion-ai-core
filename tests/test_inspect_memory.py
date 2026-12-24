import sqlite3

from app.inspect_memory import main
from tests.utils.db import create_test_db


def test_main_no_db(tmp_path, monkeypatch, capsys):
    missing_db = str(tmp_path / "missing.sqlite")
    monkeypatch.setattr("app.inspect_memory.DB_PATH", missing_db)

    main()

    out = capsys.readouterr().out
    assert f"No database found at {missing_db}. Run the chat loop first." in out


def test_main_with_real_db_prints_all_statuses_and_truncates_turns(tmp_path, monkeypatch, capsys):
    db_path = str(tmp_path / "inspect.sqlite")
    create_test_db(db_path)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.executemany(
        """INSERT INTO memories (
               id, namespace, subject, predicate, value, memory_type,
               source_text, importance, created_at, updated_at, last_accessed_at, status
           ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            ("1", "user", "user", "name", "Alice", "identity", "I am Alice", 0.9,
             "2026-01-01T00:00:00", "2026-01-01T00:00:00", "2026-01-01T00:00:00", "active"),
            ("2", "user", "user", "city", "NYC", "identity", "I live in NYC", 0.8,
             "2026-01-01T00:00:00", "2026-02-01T00:00:00", "2026-01-01T00:00:00", "superseded"),
            ("3", "user", "user", "plan", "meeting", "plan", "Meeting tomorrow", 0.5,
             "2026-01-01T00:00:00", "2026-03-01T00:00:00", "2026-01-01T00:00:00", "expired"),
        ],
    )
    cursor.execute("""
        CREATE TABLE conversation_turns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at DATETIME NOT NULL
        );
    """)
    long_msg = "Hello, Alice! " + "x" * 90
    cursor.executemany(
        "INSERT INTO conversation_turns (role, content, created_at) VALUES (?, ?, ?)",
        [
            ("user", "Hi, Syra", "2026-01-01T00:00:00"),
            ("assistant", long_msg, "2026-01-01T00:00:01"),
        ],
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr("app.inspect_memory.DB_PATH", db_path)
    main()

    out = capsys.readouterr().out
    assert "ACTIVE MEMORIES (1)" in out
    assert "[identity] user → name = Alice" in out
    assert "SUPERSEDED MEMORIES (1)" in out
    assert 'source="I live in NYC"' in out
    assert "EXPIRED MEMORIES (1)" in out
    assert "[plan] user → plan = meeting" in out
    assert "RECENT CONVERSATION TURNS (last 2)" in out
    assert "[You] Hi, Syra" in out
    assert f"[Syra] {long_msg[:80]}…" in out


def test_main_without_conversation_turns_table(tmp_path, monkeypatch, capsys):
    db_path = str(tmp_path / "no_turns.sqlite")
    create_test_db(db_path)
    monkeypatch.setattr("app.inspect_memory.DB_PATH", db_path)

    main()

    out = capsys.readouterr().out
    assert "ACTIVE MEMORIES (0)" in out
    assert "(No conversation_turns table found)" in out
