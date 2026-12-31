from unittest.mock import MagicMock, patch

from app import cli
from app.conversation_history import ConversationHistory
from app.init_db import init_db
from app.memory_store import MemoryStore
from app.persona_manager import PersonaManager
from app.retriever import MemoryRetriever
from app.schema import ExtractedMemory, ExtractionResult


def test_cli_main_handles_commands_and_persists_turn_and_memory(tmp_path, monkeypatch, capsys):
    db_path = str(tmp_path / "cli.sqlite")
    monkeypatch.setenv("LOG_PATH", str(tmp_path / "companion.log"))
    init_db(db_path)

    mock_adapter = MagicMock()
    mock_adapter.generate_response.return_value = "Nice to hear you're at Acme!"

    mock_extractor = MagicMock()
    mock_extractor.extract_memories.return_value = ExtractionResult(
        is_memory_worthy=True,
        memories=[
            ExtractedMemory(
                subject="user",
                predicate="employer",
                value="Acme",
                memory_type="employment",
                importance=0.9,
                confidence=1.0,
            )
        ],
    )

    inputs = iter([
        "/help",
        "/debug",
        "I work at Acme",
        "/memories",
        "/history",
        "/debug",
        "/exit",
    ])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    with patch("app.cli.init_db", side_effect=lambda: init_db(db_path)), \
         patch("app.cli.LLMAdapter", return_value=mock_adapter), \
         patch("app.cli.MemoryExtractor", return_value=mock_extractor), \
         patch("app.cli.MemoryStore", return_value=MemoryStore(db_path=db_path)), \
         patch("app.cli.MemoryRetriever", return_value=MemoryRetriever(db_path=db_path)), \
         patch("app.cli.PersonaManager", return_value=PersonaManager(config_path="config/persona.yaml")), \
         patch("app.cli.ConversationHistory", return_value=ConversationHistory(db_path=db_path)):
        cli.main()

    out = capsys.readouterr().out
    assert "--- Commands ---" in out
    assert "Debug mode: ON" in out
    assert "[Debug] System prompt (" in out
    assert "[Debug] Memory: user employer = Acme (new)" in out
    assert "Syra: Nice to hear you're at Acme!" in out
    assert "--- Active Memories ---" in out
    assert "[employment] user → employer = Acme" in out
    assert "--- All Memories (including superseded/expired) ---" in out
    assert "● [active] user → employer = Acme" in out
    assert "Debug mode: OFF" in out
    assert "Goodbye!" in out

    # Verify persistence across fresh instances
    restarted_store = MemoryStore(db_path=db_path)
    assert [m["value"] for m in restarted_store.get_all_active_memories()] == ["Acme"]
    restarted_hist = ConversationHistory(db_path=db_path)
    assert [t["content"] for t in restarted_hist.get_recent_turns()] == [
        "I work at Acme",
        "Nice to hear you're at Acme!",
    ]


def _run_cli_turn(tmp_path, monkeypatch, user_msg: str, reply: str, log_content: str | None = None):
    db_path = str(tmp_path / "cli_log.sqlite")
    log_path = tmp_path / "custom" / "audit.log"
    init_db(db_path)

    monkeypatch.setenv("LOG_PATH", str(log_path))
    if log_content is None:
        monkeypatch.delenv("LOG_CONTENT", raising=False)
    else:
        monkeypatch.setenv("LOG_CONTENT", log_content)

    mock_adapter = MagicMock()
    mock_adapter.generate_response.return_value = reply

    mock_extractor = MagicMock()
    mock_extractor.extract_memories.return_value = ExtractionResult(
        is_memory_worthy=True,
        memories=[
            ExtractedMemory(
                subject="user",
                predicate="secret_hobby",
                value="secret-origami",
                memory_type="preference",
                importance=0.7,
                confidence=1.0,
            )
        ],
    )

    inputs = iter(["/debug", user_msg, "/exit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    with patch("app.cli.init_db", side_effect=lambda: init_db(db_path)), \
         patch("app.cli.LLMAdapter", return_value=mock_adapter), \
         patch("app.cli.MemoryExtractor", return_value=mock_extractor), \
         patch("app.cli.MemoryStore", return_value=MemoryStore(db_path=db_path)), \
         patch("app.cli.MemoryRetriever", return_value=MemoryRetriever(db_path=db_path)), \
         patch("app.cli.PersonaManager", return_value=PersonaManager(config_path="config/persona.yaml")), \
         patch("app.cli.ConversationHistory", return_value=ConversationHistory(db_path=db_path)):
        cli.main()

    return log_path


def test_import_cli_does_not_create_companion_log(tmp_path, monkeypatch):
    import importlib

    monkeypatch.chdir(tmp_path)
    importlib.reload(cli)
    assert not (tmp_path / "companion.log").exists()


def test_cli_logging_redacts_content_by_default_and_uses_0600_rotating_handler(tmp_path, monkeypatch):
    import logging
    import stat
    from logging.handlers import RotatingFileHandler

    log_path = _run_cli_turn(
        tmp_path,
        monkeypatch,
        user_msg="my private diary secret message",
        reply="private reply about diary",
        log_content=None,
    )
    assert log_path.exists()
    mode = stat.S_IMODE(log_path.stat().st_mode)
    assert mode == 0o600

    logger = logging.getLogger("companion_ai")
    assert any(isinstance(h, RotatingFileHandler) for h in logger.handlers)

    text = log_path.read_text(encoding="utf-8")
    assert "my private diary secret message" not in text
    assert "private reply about diary" not in text
    assert "secret-origami" not in text
    assert "You are Syra" not in text
    assert "Retrieved 0 memories" in text
    assert "['new']" in text


def test_cli_logging_includes_content_when_log_content_is_1(tmp_path, monkeypatch):
    log_path = _run_cli_turn(
        tmp_path,
        monkeypatch,
        user_msg="my opted-in message",
        reply="opted-in reply",
        log_content="1",
    )
    text = log_path.read_text(encoding="utf-8")
    assert "my opted-in message" in text
    assert "opted-in reply" in text
    assert "secret-origami" in text
    assert "You are Syra" in text
