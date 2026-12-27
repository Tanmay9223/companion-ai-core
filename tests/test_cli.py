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
