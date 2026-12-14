"""
Stage 9 Tests: Ollama Qwen 3.5 Inference Optimization (think toggle, num_predict, telemetry).
All HTTP/API interactions are mocked (no live external calls).
"""

import logging
import os
import sys
from unittest.mock import MagicMock

import pytest
import requests

sys.path.insert(0, os.path.dirname(__file__))

from ai_chat_module import AIChatModule
from ai_core.ai_client import AIChatClient
from utils import Config


def _make_response(status_code=200, json_data=None, text=""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


def test_default_thinking_disabled_and_num_predict_512_in_config_and_payload(monkeypatch):
    monkeypatch.delenv("OLLAMA_THINK", raising=False)
    monkeypatch.delenv("OLLAMA_NUM_PREDICT", raising=False)
    monkeypatch.setenv("OMNIROUTE_BASE_URL", "https://omniroute.example/v1")
    monkeypatch.setenv("JARVIS_LOCAL_API_KEY", "test-key")
    monkeypatch.setenv("JARVIS_MODEL", "omni-model")

    cfg = Config()
    assert cfg.ollama_model == "qwen3.5:latest"
    assert cfg.ollama_think is False
    assert cfg.ollama_num_predict == 512

    client = AIChatClient(ollama_think=cfg.ollama_think, ollama_num_predict=cfg.ollama_num_predict)
    client.router.ollama_session.post = MagicMock(
        return_value=_make_response(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {"role": "assistant", "content": "Good afternoon, Sir."},
                "done": True,
                "total_duration": 1800000000,
                "load_duration": 200000000,
                "prompt_eval_count": 14,
                "eval_count": 12,
                "eval_duration": 900000000,
            },
        )
    )

    res = client.chat([{"role": "user", "content": "Hello Jarvis"}])
    assert res["choices"][0]["message"]["content"] == "Good afternoon, Sir."
    payload = client.router.ollama_session.post.call_args.kwargs["json"]
    assert payload["model"] == "qwen3.5:latest"
    assert payload["stream"] is False
    assert payload["think"] is False
    assert payload["options"]["num_predict"] == 512
    assert res["metrics"]["generated_tokens"] == 12
    assert res["metrics"]["total_duration_s"] == 1.8
    client.close()


def test_complex_reasoning_can_enable_thinking_and_override_token_limit(monkeypatch):
    monkeypatch.setenv("OLLAMA_THINK", "false")
    monkeypatch.setenv("OLLAMA_NUM_PREDICT", "512")

    client = AIChatClient()
    client.router.ollama_session.post = MagicMock(
        return_value=_make_response(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {"role": "assistant", "content": "Detailed analysis complete."},
                "done": True,
                "prompt_eval_count": 30,
                "eval_count": 210,
                "eval_duration": 4200000000,
                "total_duration": 4500000000,
            },
        )
    )

    res = client.chat(
        [{"role": "user", "content": "Analyze distributed consensus tradeoffs"}],
        think=True,
        max_tokens=1024,
    )
    payload = client.router.ollama_session.post.call_args.kwargs["json"]
    assert payload["think"] is True
    assert payload["options"]["num_predict"] == 1024
    assert res["metrics"]["think"] is True
    client.close()


def test_capability_probe_and_unsupported_think_fallback_for_non_thinking_models():
    client = AIChatClient()

    # 1. Model capability probe via /api/show detects unsupported 'thinking'
    client.router.ollama_session.post = MagicMock(
        side_effect=[
            _make_response(200, {"capabilities": ["completion"]}),
            _make_response(
                200,
                {
                    "model": "llama3.2:latest",
                    "message": {"role": "assistant", "content": "Reply without think param"},
                    "done": True,
                },
            ),
        ]
    )

    caps = client.router.probe_model_capabilities("llama3.2:latest")
    assert caps == ["completion"]

    res = client.chat([{"role": "user", "content": "Hi"}], model="llama3.2:latest")
    assert res["choices"][0]["message"]["content"] == "Reply without think param"
    chat_payload = client.router.ollama_session.post.call_args_list[1].kwargs["json"]
    assert "think" not in chat_payload

    # 2. If not probed ahead of time and Ollama rejects 'think' with 400, router retries cleanly
    client.router.ollama_session.post = MagicMock(
        side_effect=[
            _make_response(400, {"error": "model does not support thinking"}, text="does not support thinking"),
            _make_response(
                200,
                {
                    "model": "custom-model:latest",
                    "message": {"role": "assistant", "content": "Recovered reply"},
                    "done": True,
                },
            ),
        ]
    )
    res2 = client.chat([{"role": "user", "content": "Hi"}], model="custom-model:latest")
    assert res2["choices"][0]["message"]["content"] == "Recovered reply"
    first_payload = client.router.ollama_session.post.call_args_list[0].kwargs["json"]
    retry_payload = client.router.ollama_session.post.call_args_list[1].kwargs["json"]
    assert first_payload["think"] is False
    assert "think" not in retry_payload
    client.close()


def test_telemetry_logs_provider_model_thinking_duration_and_tokens(caplog):
    client = AIChatClient()
    client.router.ollama_session.post = MagicMock(
        return_value=_make_response(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {"role": "assistant", "content": "Done"},
                "done": True,
                "total_duration": 2050000000,
                "eval_duration": 1480000000,
                "prompt_eval_count": 14,
                "eval_count": 32,
            },
        )
    )

    with caplog.at_level(logging.INFO, logger="AIClient"):
        client.chat([{"role": "user", "content": "Hello"}])

    messages = [r.getMessage() for r in caplog.records]
    assert any(
        "provider=ollama" in m
        and "model=qwen3.5:latest" in m
        and "think=False" in m
        and "total=2.05s" in m
        and "generated_tokens=32" in m
        for m in messages
    )
    client.close()


def test_omniroute_fallback_excludes_ollama_only_parameters_and_preserves_history(monkeypatch):
    monkeypatch.setenv("OMNIROUTE_BASE_URL", "https://omniroute.example/v1")
    monkeypatch.setenv("JARVIS_LOCAL_API_KEY", "test-key")
    monkeypatch.setenv("JARVIS_MODEL", "omni-fallback")

    ai_mod = AIChatModule()
    ai_mod.ai_client.router.ollama_session.post = MagicMock(
        side_effect=requests.exceptions.ConnectionError("connection refused")
    )
    ai_mod.ai_client.session.post = MagicMock(
        return_value=_make_response(
            200,
            {
                "model": "omni-fallback",
                "choices": [{"message": {"content": "Fallback response"}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 6},
            },
        )
    )

    reply = ai_mod.process_query("Tell me a status summary")
    assert reply == "Fallback response"
    omni_payload = ai_mod.ai_client.session.post.call_args.kwargs["json"]
    assert "think" not in omni_payload
    assert omni_payload["messages"][0]["role"] == "system"
    assert len(ai_mod.conversation_history) == 2
    assert ai_mod.conversation_history[1]["content"] == "Fallback response"
    ai_mod.cleanup()
