from unittest.mock import MagicMock, patch

import pytest

from app.llm_adapter import LLMAdapter


@pytest.fixture
def mock_env(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)


def test_init_without_keys_uses_mock_mode(mock_env, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    openai_adapter = LLMAdapter()
    assert openai_adapter.client is None
    assert openai_adapter.generate_response("sys", "hello") == "[Mock] hello"

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    gemini_adapter = LLMAdapter()
    assert gemini_adapter.client is None
    assert gemini_adapter.generate_response("sys", "hello") == "[Mock] hello"


def test_generate_response_openai_success_and_custom_model(mock_env, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test_openai_key")
    monkeypatch.setenv("LLM_MODEL", "gpt-custom")

    mock_client = MagicMock()
    mock_choice = MagicMock()
    mock_choice.message.content = "  success response  "
    mock_client.chat.completions.create.return_value = MagicMock(choices=[mock_choice])

    with patch("openai.OpenAI", return_value=mock_client) as mock_openai:
        adapter = LLMAdapter()
        result = adapter.generate_response(
            "system prompt", "user prompt", history=[{"role": "user", "content": "hi"}]
        )

    mock_openai.assert_called_once_with(api_key="test_openai_key")
    assert adapter.model == "gpt-custom"
    assert result == "success response"
    mock_client.chat.completions.create.assert_called_once_with(
        model="gpt-custom",
        messages=[
            {"role": "system", "content": "system prompt"},
            {"role": "user", "content": "hi"},
            {"role": "user", "content": "user prompt"},
        ],
        temperature=0.8,
    )


def test_generate_response_openai_default_history_and_error(mock_env, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test_openai_key")

    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = RuntimeError("API error")

    with patch("openai.OpenAI", return_value=mock_client):
        adapter = LLMAdapter()
        result = adapter.generate_response("system", "user")

    assert result == "I'm having trouble thinking right now. Could you try again?"
    assert len(mock_client.chat.completions.create.call_args.kwargs["messages"]) == 2


def test_generate_response_gemini_success_and_custom_model(mock_env, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GOOGLE_API_KEY", "test_google_key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-custom")

    mock_client = MagicMock()
    mock_client.models.generate_content.return_value = MagicMock(text="  gemini success  ")

    with patch("google.genai.Client", return_value=mock_client) as mock_genai:
        adapter = LLMAdapter()
        history = [{"role": "user", "content": "hi user"}, {"role": "model", "content": "hi model"}]
        result = adapter.generate_response("system prompt", "user prompt", history=history)

    mock_genai.assert_called_once_with(api_key="test_google_key")
    assert adapter.model == "gemini-custom"
    assert result == "gemini success"
    call_kwargs = mock_client.models.generate_content.call_args.kwargs
    assert call_kwargs["model"] == "gemini-custom"
    assert [c.role for c in call_kwargs["contents"]] == ["user", "model", "user"]
    assert call_kwargs["contents"][2].parts[0].text == "user prompt"
    assert call_kwargs["config"].system_instruction == "system prompt"


def test_generate_response_gemini_error(mock_env, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GOOGLE_API_KEY", "test_google_key")

    mock_client = MagicMock()
    mock_client.models.generate_content.side_effect = RuntimeError("Gemini error")

    with patch("google.genai.Client", return_value=mock_client):
        adapter = LLMAdapter()
        result = adapter.generate_response("system", "user")

    assert result == "I'm having trouble thinking right now. Could you try again?"


def test_generate_response_retries_and_falls_back_on_persona_break(mock_env, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test_openai_key")

    mock_client = MagicMock()
    # First call breaks character; retry recovers in character
    c1 = MagicMock(message=MagicMock(content="As an AI language model, I cannot feel rain."))
    c2 = MagicMock(message=MagicMock(content="I love rainy evenings over hot afternoons."))
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[c1]),
        MagicMock(choices=[c2]),
    ]

    with patch("openai.OpenAI", return_value=mock_client):
        adapter = LLMAdapter()
        recovered = adapter.generate_response("sys", "Do you like rain?")
    assert recovered == "I love rainy evenings over hot afternoons."
    assert mock_client.chat.completions.create.call_count == 2

    # Persistent persona break falls back safely without leaking boilerplate
    mock_client.chat.completions.create.side_effect = [
        MagicMock(choices=[c1]),
        MagicMock(choices=[c1]),
    ]
    with patch("openai.OpenAI", return_value=mock_client):
        adapter = LLMAdapter()
        fallback = adapter.generate_response("sys", "Who are you?")
    assert "as an ai language model" not in fallback.lower()
    assert "what's on your mind" in fallback.lower()
