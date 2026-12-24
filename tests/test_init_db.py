import os
import sqlite3

import app.init_db


def test_init_db_creates_expected_schema(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test_init.sqlite")
    monkeypatch.setattr(app.init_db, "DB_PATH", db_path)

    app.init_db.init_db()
    assert os.path.exists(db_path)

    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = {row[0] for row in cursor.fetchall()}
    assert {"memories", "conversation_turns"}.issubset(tables)

    cursor.execute("PRAGMA table_info(memories);")
    columns = {row[1] for row in cursor.fetchall()}
    expected_columns = {
        "id", "namespace", "subject", "predicate", "value", "memory_type",
        "source_text", "importance", "created_at", "updated_at",
        "last_accessed_at", "status", "supersedes_id", "metadata",
    }
    assert expected_columns.issubset(columns)
    conn.close()


def test_init_db_idempotent_preserves_existing_data(tmp_path, monkeypatch):
    db_path = str(tmp_path / "test_init_idempotent.sqlite")
    monkeypatch.setattr(app.init_db, "DB_PATH", db_path)

    app.init_db.init_db()
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO conversation_turns (role, content, created_at) VALUES (?, ?, ?)",
        ("user", "persist me", "2026-01-01T00:00:00"),
    )
    conn.commit()
    conn.close()

    # Second call must succeed without wiping existing rows
    app.init_db.init_db()

    conn = sqlite3.connect(db_path)
    rows = conn.execute("SELECT role, content FROM conversation_turns").fetchall()
    conn.close()
    assert rows == [("user", "persist me")]
