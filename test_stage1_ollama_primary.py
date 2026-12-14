"""
JARVIS 2.0 — Stage 1 Tests: Ollama Primary AI Integration & OmniRoute Fallback.
All API calls are mocked (no live external/network calls required).
"""

import logging
import os
import sys
from unittest.mock import MagicMock

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))

from ai_chat_module import AIChatModule
from ai_core.ai_client import AIChatClient, APIError, ConfigurationError


def _make_response(status_code=200, json_data=None, text=""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


def test_default_model_and_model_selection_config(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_DEVOPS_MODEL", raising=False)
    monkeypatch.setenv("OMNIROUTE_BASE_URL", "https://omniroute.example/v1")
    monkeypatch.setenv("JARVIS_LOCAL_API_KEY", "test-key")
    monkeypatch.setenv("JARVIS_MODEL", "omni-model")

    client = AIChatClient()
    assert client.default_model == "qwen3.5:latest"
    assert client.router.ollama_base_url == "http://localhost:11434"
    assert client.select_model() == "qwen3.5:latest"
    assert client.select_model(category="devops") == "devops-qwen:v1"
    assert client.omniroute_model == "omni-model"
    # Credentials must NEVER be added to the local Ollama HTTP session
    assert "Authorization" not in client.router.ollama_session.headers
    assert "Authorization" in client.session.headers
    client.close()


def test_ollama_available_is_selected_as_primary(monkeypatch):
    monkeypatch.setenv("OMNIROUTE_BASE_URL", "https://omniroute.example/v1")
    monkeypatch.setenv("JARVIS_LOCAL_API_KEY", "test-key")
    monkeypatch.setenv("JARVIS_MODEL", "omni-model")

    client = AIChatClient()
    client.router.ollama_session.post = MagicMock(
        return_value=_make_response(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {"role": "assistant", "content": "Hello from local Ollama"},
                "done": True,
            },
        )
    )
    client.session.post = MagicMock()

    result = client.chat([{"role": "user", "content": "Hi"}])
    assert result["choices"][0]["message"]["content"] == "Hello from local Ollama"
    assert result["provider"] == "ollama"
    assert client.router.last_provider == "ollama"
    assert client.router.last_fallback_reason is None
    client.router.ollama_session.post.assert_called_once()
    sent_payload = client.router.ollama_session.post.call_args.kwargs["json"]
    assert sent_payload["model"] == "qwen3.5:latest"
    assert sent_payload["stream"] is False
    client.session.post.assert_not_called()
    client.close()


def test_ollama_unavailable_falls_back_to_omniroute_and_logs(monkeypatch, caplog):
    monkeypatch.setenv("OMNIROUTE_BASE_URL", "https://omniroute.example/v1")
    monkeypatch.setenv("JARVIS_LOCAL_API_KEY", "test-key")
    monkeypatch.setenv("JARVIS_MODEL", "omni-fallback-model")

    client = AIChatClient()
    client.router.ollama_session.post = MagicMock(
        side_effect=requests.exceptions.ConnectionError("Connection refused")
    )
    client.session.post = MagicMock(
        return_value=_make_response(
            200,
            {"choices": [{"message": {"content": "Reply from OmniRoute fallback"}}]},
        )
    )

    with caplog.at_level(logging.INFO, logger="AIClient"):
        result = client.chat([{"role": "user", "content": "Test fallback"}])

    assert result["choices"][0]["message"]["content"] == "Reply from OmniRoute fallback"
    assert client.router.last_provider == "omniroute"
    assert "Cannot reach Ollama" in (client.router.last_fallback_reason or "")
    client.session.post.assert_called_once()
    sent_payload = client.session.post.call_args.kwargs["json"]
    assert sent_payload["model"] == "omni-fallback-model"
    assert any("falling back to OmniRoute" in rec.getMessage() for rec in caplog.records)
    client.close()


def test_slow_or_error_ollama_response_does_not_silently_fallback(monkeypatch, caplog):
    monkeypatch.setenv("OMNIROUTE_BASE_URL", "https://omniroute.example/v1")
    monkeypatch.setenv("JARVIS_LOCAL_API_KEY", "test-key")
    monkeypatch.setenv("JARVIS_MODEL", "omni-fallback-model")

    client = AIChatClient()
    client.session.post = MagicMock()

    # 1. Slow response (ReadTimeout) -> must NOT fall back silently to OmniRoute
    client.router.ollama_session.post = MagicMock(
        side_effect=requests.exceptions.ReadTimeout("timed out reading body")
    )
    with caplog.at_level(logging.ERROR, logger="AIClient"):
        with pytest.raises(APIError):
            client.chat([{"role": "user", "content": "Slow prompt"}])
    client.session.post.assert_not_called()
    assert any("without fallback" in rec.getMessage() for rec in caplog.records)

    # 2. Ollama 404/500 payload error -> must NOT fall back silently to OmniRoute
    caplog.clear()
    client.router.ollama_session.post = MagicMock(
        return_value=_make_response(404, {"error": "model not found"}, text="model not found")
    )
    with caplog.at_level(logging.ERROR, logger="AIClient"):
        with pytest.raises(APIError):
            client.chat([{"role": "user", "content": "Bad model"}], model="missing:latest")
    client.session.post.assert_not_called()
    assert any("without fallback" in rec.getMessage() for rec in caplog.records)
    client.close()


def test_ai_chat_module_preserves_conversation_history_via_ollama(monkeypatch):
    monkeypatch.delenv("OMNIROUTE_BASE_URL", raising=False)
    monkeypatch.delenv("JARVIS_LOCAL_API_KEY", raising=False)

    ai_mod = AIChatModule()
    assert ai_mod.ai_client_available is True
    assert ai_mod.ai_client.omniroute_available is False
    assert ai_mod.model_config["devops"] == "devops-qwen:v1"

    observed_messages = []

    def fake_ollama_post(url, json=None, timeout=None):
        observed_messages.append(list(json["messages"]))
        turn = len(observed_messages)
        return _make_response(
            200,
            {
                "model": json["model"],
                "message": {"role": "assistant", "content": f"Ollama answer #{turn}"},
                "done": True,
            },
        )

    ai_mod.ai_client.router.ollama_session.post = MagicMock(side_effect=fake_ollama_post)

    r1 = ai_mod.process_query("Explain containers")
    r2 = ai_mod.process_query("How do pods relate?", model_category="devops")

    assert r1 == "Ollama answer #1"
    assert r2 == "Ollama answer #2"
    assert len(ai_mod.conversation_history) == 4
    assert ai_mod.conversation_history[0]["content"] == "explain containers"
    assert ai_mod.conversation_history[1]["content"] == "Ollama answer #1"
    # Second turn passed prior history and selected devops-qwen:v1 explicitly
    assert any(m["content"] == "Ollama answer #1" for m in observed_messages[1])
    assert ai_mod.ai_client.router.last_model == "devops-qwen:v1"
    ai_mod.cleanup()


def test_missing_omniroute_and_unavailable_ollama_raises_clear_error(monkeypatch):
    monkeypatch.delenv("OMNIROUTE_BASE_URL", raising=False)
    monkeypatch.delenv("JARVIS_LOCAL_API_KEY", raising=False)

    client = AIChatClient()
    client.router.ollama_session.post = MagicMock(
        side_effect=requests.exceptions.ConnectionError("refused")
    )
    with pytest.raises(APIError, match="no fallback configured"):
        client.chat([{"role": "user", "content": "Hello"}])
    client.close()
