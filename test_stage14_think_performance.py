#!/usr/bin/env python3
"""
JARVIS 2.0 — Stage 14 Tests: Think Engine, Adaptive Effort, Streaming, Clock & History
All AI network calls and Qt display run cleanly mocked/offscreen.
"""

from datetime import datetime
import json
import logging
import os
import sys
import threading
import time
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import pytest
import requests

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtWidgets import QApplication

from agent_pipeline import AgentPipeline
from ai_chat_module import AIChatModule
from ai_core import (
    AIChatClient,
    AIProviderRouter,
    APIError,
    ModeManager,
    OperatingMode,
    build_clock_context_instruction,
    format_datetime_answer,
    get_system_clock_snapshot,
    select_bounded_history,
    trim_history_store,
)
from gui.chat_widget import ChatPanel
from utils import Config


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def wait_until(qapp, predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return predicate()


def _make_json_response(status_code=200, json_data=None, text=""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


def _make_ndjson_response(chunks, status_code=200):
    lines = [json.dumps(c) for c in chunks]
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = "\n".join(lines)
    resp.iter_lines.return_value = iter(lines)
    return resp


def _make_sse_response(events, status_code=200):
    lines = []
    for ev in events:
        if ev == "[DONE]":
            lines.append("data: [DONE]")
        else:
            lines.append(f"data: {json.dumps(ev)}")
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = "\n".join(lines)
    resp.iter_lines.return_value = iter(lines)
    return resp


def _make_ai_chat():
    cfg = Config()
    ai_chat = AIChatModule.__new__(AIChatModule)
    ai_chat.logger = logging.getLogger("test_stage14_aichat")
    ai_chat.conversation_history = []
    ai_chat.max_history = 20
    ai_chat.max_history_turns = cfg.ollama_history_max_turns
    ai_chat.max_history_chars = cfg.ollama_history_max_chars
    ai_chat.timezone = cfg.timezone
    ai_chat.knowledge_base = AIChatModule._init_knowledge_base(ai_chat)
    ai_chat.jokes = AIChatModule._init_jokes(ai_chat)
    ai_chat.fun_facts = AIChatModule._init_fun_facts(ai_chat)
    ai_chat.external_ai = None
    ai_chat.model_config = {
        "default": cfg.ollama_model,
        "general": cfg.ollama_model,
        "devops": cfg.ollama_devops_model,
    }
    ai_chat.selected_model_category = "default"
    ai_chat.voice_num_predict = cfg.ollama_voice_num_predict
    ai_chat.typed_num_predict = cfg.ollama_typed_num_predict
    ai_chat.detailed_num_predict = cfg.ollama_detailed_num_predict
    ai_chat.think_num_predict = cfg.ollama_think_num_predict
    ai_chat.think_quick_num_predict = cfg.ollama_think_quick_num_predict
    ai_chat.think_deep_num_predict = cfg.ollama_think_deep_num_predict
    ai_chat.think_timeout = cfg.ollama_think_timeout
    ai_chat.keep_alive = cfg.ollama_keep_alive
    ai_chat.last_think_error = None
    ai_chat.ai_client = AIChatClient(
        ollama_base_url=cfg.ollama_base_url,
        ollama_model=cfg.ollama_model,
        model_config=ai_chat.model_config,
        ollama_think=cfg.ollama_think,
        ollama_num_predict=cfg.ollama_num_predict,
        ollama_think_num_predict=cfg.ollama_think_num_predict,
        ollama_think_timeout=cfg.ollama_think_timeout,
        ollama_think_quick_num_predict=cfg.ollama_think_quick_num_predict,
        ollama_think_deep_num_predict=cfg.ollama_think_deep_num_predict,
        ollama_keep_alive=cfg.ollama_keep_alive,
    )
    ai_chat.ai_client_available = True
    return ai_chat


# ---------------------------------------------------------------------------
# A. THINK ENGINE OPTIMIZATION, EXHAUSTION RECOVERY & STREAM SEPARATION
# ---------------------------------------------------------------------------
def test_ndjson_streaming_separates_thinking_from_final_content_and_records_timings():
    client = AIChatClient(ollama_keep_alive="5m")
    client.omniroute_available = False

    chunks = [
        {"model": "qwen3.5:latest", "message": {"role": "assistant", "thinking": "Step 1: hidden "}},
        {"model": "qwen3.5:latest", "message": {"role": "assistant", "thinking": "scratchpad "}},
        {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Hello "}},
        {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "world."}},
        {
            "model": "qwen3.5:latest",
            "message": {"role": "assistant", "content": ""},
            "done": True,
            "done_reason": "stop",
            "total_duration": 2_500_000_000,
            "load_duration": 200_000_000,
            "prompt_eval_duration": 150_000_000,
            "eval_duration": 2_100_000_000,
            "prompt_eval_count": 40,
            "eval_count": 12,
        },
    ]
    client.router.ollama_session.post = MagicMock(return_value=_make_ndjson_response(chunks))

    emitted = []
    res = client.chat(
        messages=[{"role": "user", "content": "Say hi"}],
        think=True,
        require_thinking=True,
        max_tokens=2048,
        stream_callback=emitted.append,
    )

    assert emitted == ["Hello ", "world."]
    final_content = res["choices"][0]["message"]["content"]
    assert final_content == "Hello world."
    assert "hidden" not in final_content
    assert "scratchpad" not in final_content

    payload = client.router.ollama_session.post.call_args.kwargs["json"]
    assert payload["stream"] is True
    assert payload["keep_alive"] == "5m"
    assert client.router.ollama_session.post.call_args.kwargs["stream"] is True

    metrics = client.router.last_metrics
    assert metrics["streamed"] is True
    assert metrics["thinking_chars"] == len("Step 1: hidden scratchpad ")
    assert metrics["answer_chars"] == len("Hello world.")
    assert metrics["ttft_s"] is not None
    assert metrics["thinking_duration_s"] is not None
    assert metrics["answer_duration_s"] is not None
    assert metrics["load_duration_s"] == 0.2
    assert metrics["prompt_eval_duration_s"] == 0.15
    assert metrics["eval_duration_s"] == 2.1
    assert metrics["done_reason"] == "stop"


def test_think_budget_exhaustion_recovers_once_inside_think_never_chat_fallback():
    ai_chat = _make_ai_chat()
    ai_chat._process_query = MagicMock(return_value="CHAT FALLBACK FORBIDDEN")

    # 1st attempt at 'quick' (1536) exhausts in thinking; 2nd bounded THINK retry (3584) succeeds
    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        side_effect=[
            _make_json_response(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "thinking": "Long internal trace", "content": ""},
                    "done": True,
                    "done_reason": "length",
                    "eval_count": 1536,
                },
            ),
            _make_json_response(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "thinking": "Focused trace", "content": "Final Think Answer"},
                    "done": True,
                    "done_reason": "stop",
                    "eval_count": 612,
                },
            ),
        ]
    )

    answer = ai_chat.process_think_query("Explain Python asyncio scheduling", effort="quick")
    assert answer == "Final Think Answer"
    assert ai_chat.last_think_error is None
    ai_chat._process_query.assert_not_called()
    assert ai_chat.ai_client.router.ollama_session.post.call_count == 2
    first_payload = ai_chat.ai_client.router.ollama_session.post.call_args_list[0].kwargs["json"]
    retry_payload = ai_chat.ai_client.router.ollama_session.post.call_args_list[1].kwargs["json"]
    assert first_payload["think"] is True
    assert first_payload["options"]["num_predict"] == 1536
    assert retry_payload["think"] is True
    assert retry_payload["options"]["num_predict"] == 3584


def test_think_exhaustion_at_deep_cap_reports_error_cleanly_without_cot():
    ai_chat = _make_ai_chat()
    ai_chat._process_query = MagicMock(return_value="FORBIDDEN")
    ai_chat.ai_client.omniroute_available = False
    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        return_value=_make_json_response(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {"role": "assistant", "thinking": "SECRET_COT_TRACE", "content": ""},
                "done": True,
                "done_reason": "length",
                "eval_count": 3584,
            },
        )
    )

    err = ai_chat.process_think_query(
        "Design a sharded multi-region zero-downtime Postgres migration strategy",
    )
    assert err.startswith("Think mode error:")
    assert "exhausted token budget" in err.lower()
    assert "SECRET_COT_TRACE" not in err
    assert ai_chat.ai_client.router.ollama_session.post.call_count == 1
    ai_chat._process_query.assert_not_called()


# ---------------------------------------------------------------------------
# B. ADAPTIVE REASONING EFFORT + KEEP_ALIVE + FALLBACK RULES
# ---------------------------------------------------------------------------
def test_adaptive_think_effort_levels_and_deep_escalation():
    router = AIProviderRouter()
    assert router.classify_think_effort("briefly summarize HTTP") == "quick"
    assert router.classify_think_effort("Why does TCP use sequence numbers in connections?") == "balanced"
    assert router.classify_think_effort("Compare Raft and Paxos leader election safety") == "deep"

    tier_q, tok_q, to_q = router.resolve_think_budget("anything", effort="quick")
    assert (tier_q, tok_q, to_q) == ("quick", 1536, 150)

    tier_b, tok_b, to_b = router.resolve_think_budget("Why does it need a 3-way handshake?")
    assert (tier_b, tok_b, to_b) == ("balanced", 2048, 150)

    tier_d, tok_d, to_d = router.resolve_think_budget("Compare Raft and Paxos safety")
    assert (tier_d, tok_d, to_d) == ("deep", 3584, 180)


def test_omniroute_sse_streaming_fallback_only_on_ollama_unavailability():
    client = AIChatClient(
        base_url="http://127.0.0.1:20128/v1",
        api_key="test-key",
        default_model="gemini/gemini-3-flash-preview",
    )
    client.router.ollama_session.post = MagicMock(
        side_effect=requests.exceptions.ConnectionError("Ollama down")
    )
    client.session.post = MagicMock(
        return_value=_make_sse_response(
            [
                {"model": "gemini/gemini-3-flash-preview", "choices": [{"delta": {"content": "Omni "}}]},
                {"model": "gemini/gemini-3-flash-preview", "choices": [{"delta": {"content": "Stream"}}]},
                "[DONE]",
            ]
        )
    )

    chunks = []
    res = client.chat(messages=[{"role": "user", "content": "hi"}], stream_callback=chunks.append)
    assert chunks == ["Omni ", "Stream"]
    assert res["choices"][0]["message"]["content"] == "Omni Stream"
    assert client.router.last_provider == "omniroute"

    # Slow ReadTimeout must NOT silently failover to OmniRoute
    client.session.post.reset_mock()
    client.router.ollama_session.post = MagicMock(
        side_effect=requests.exceptions.ReadTimeout("slow think inference")
    )
    with pytest.raises(APIError):
        client.chat(messages=[{"role": "user", "content": "hi"}], require_thinking=True)
    client.session.post.assert_not_called()


# ---------------------------------------------------------------------------
# E. SYSTEM CLOCK CONTEXT & DATE/TIME ACCURACY (OFFLINE, ASIA/KOLKATA)
# ---------------------------------------------------------------------------
def test_offline_system_clock_asia_kolkata_and_stale_history_resistance():
    now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
    snap = get_system_clock_snapshot("Asia/Kolkata", now_override=now_ist)
    assert snap["weekday"] == now_ist.strftime("%A")
    assert snap["date_long"] == now_ist.strftime("%B %d, %Y")
    assert snap["tz_abbr"] in ("IST", "+0530")

    instr = build_clock_context_instruction("Asia/Kolkata", now_override=now_ist)
    assert snap["weekday"] in instr
    assert snap["date_long"] in instr
    assert "Asia/Kolkata" in instr

    # Non-clock words must not falsely trigger clock shortcut
    assert format_datetime_answer("How do I update postgres schema?") is None
    assert format_datetime_answer("Explain time complexity of quicksort") is None

    ai_chat = _make_ai_chat()
    mm = ModeManager(ai_chat=ai_chat)
    # Seed misleading 2024 history (simulating stale assistant/user context)
    ai_chat._add_to_history("user", "Today is Wednesday, October 16th, 2024.")
    ai_chat._add_to_history("assistant", "Yes, Wednesday, October 16, 2024.")

    for src in ("text", "voice"):
        reply = mm.process_request("what is today's date?", source=src)
        assert now_ist.strftime("%A") in reply
        assert now_ist.strftime("%B %d, %Y") in reply
        assert "2024" not in reply

        t_reply = mm.process_request("what time is it right now?", source=src)
        assert "time" in t_reply.lower()

    # For THINK or general AI queries, authoritative live clock is injected into system prompt
    captured_payloads = []

    def capture_post(url, json=None, timeout=None, **kwargs):
        captured_payloads.append(json)
        return _make_json_response(
            200,
            {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Verified answer"}, "done": True},
        )

    ai_chat.ai_client.router.ollama_session.post = MagicMock(side_effect=capture_post)
    mm.set_mode(OperatingMode.THINK)
    mm.process_request("Verify what day of week today is", source="voice")
    assert len(captured_payloads) == 1
    sys_prompt = captured_payloads[0]["messages"][0]["content"]
    assert now_ist.strftime("%A") in sys_prompt
    assert now_ist.strftime("%B %d, %Y") in sys_prompt
    assert "Asia/Kolkata" in sys_prompt


# ---------------------------------------------------------------------------
# F. CONVERSATION HISTORY OPTIMIZATION
# ---------------------------------------------------------------------------
def test_conversation_history_sliding_window_char_budget_and_mode_preservation():
    history = []
    for i in range(12):
        history.append({"role": "user", "content": f"Question {i}: " + ("x" * 600)})
        history.append({"role": "assistant", "content": f"Answer {i}: " + ("y" * 600)})

    bounded = select_bounded_history(history, max_turns=10, max_chars=3000)
    assert len(bounded) <= 10
    assert sum(len(m["content"]) for m in bounded) <= 3000
    assert bounded[-1]["content"].startswith("Answer 11:")
    assert bounded[0]["role"] == "user"

    # trim_history_store preserves bounded storage size
    store = list(history)
    trim_history_store(store, max_entries=10, max_total_chars=3000)
    assert len(store) <= 10
    assert sum(len(m["content"]) for m in store) <= 3000

    # Oversized single entry truncated cleanly without crashing
    huge = [{"role": "user", "content": "A" * 5000}]
    clipped = select_bounded_history(huge, max_turns=4, max_chars=1200, max_single_chars=800)
    assert len(clipped) == 1
    assert "[truncated]" in clipped[0]["content"]
    assert len(clipped[0]["content"]) <= 800


# ---------------------------------------------------------------------------
# C. UI CHAT PANEL STREAMING INTEGRATION (QT MAIN THREAD SAFE, ZERO DUPES)
# ---------------------------------------------------------------------------
def test_chat_panel_progressive_streaming_updates_single_bubble_cleanly(qapp):
    ai_chat = _make_ai_chat()
    mm = ModeManager(ai_chat=ai_chat)
    panel = ChatPanel()
    panel.set_ai_backend(ai_chat=ai_chat, ai_lock=threading.Lock(), mode_manager=mm)
    panel.show()
    qapp.processEvents()

    chunks = [
        {"model": "qwen3.5:latest", "message": {"role": "assistant", "thinking": "INTERNAL_NOISE"}},
        {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "First part "}},
        {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "second part."}},
        {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop"},
    ]
    ai_chat.ai_client.router.ollama_session.post = MagicMock(return_value=_make_ndjson_response(chunks))

    panel._input_edit.setPlainText("Explain caching")
    panel.submit_message()

    assert wait_until(qapp, lambda: (not panel.is_loading) and len(panel.messages) == 2)
    assert len(panel.messages) == 2  # Exactly 1 user bubble + 1 assistant bubble (no duplicates)
    assert panel.messages[1]["content"] == "First part second part."
    assert "INTERNAL_NOISE" not in panel.messages[1]["content"]
    panel.stop()
