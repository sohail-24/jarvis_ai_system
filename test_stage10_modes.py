"""
JARVIS 2.0 Tests: Independent CHAT, THINK, and AGENT Modes + Voice/Typed/Dashboard Integration.
All network/AI calls and audio hardware are mocked cleanly.
"""

import logging
import os
import sys
import threading
import time
from unittest.mock import MagicMock

import pytest
import requests

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtWidgets import QApplication

from agent_pipeline import (
    ActionRiskLevel,
    AgentPipeline,
    AgentToolRegistry,
    ExecutionStatus,
    ToolSpec,
)
from ai_chat_module import AIChatModule
from ai_core import AIChatClient, ModeManager, OperatingMode
from gui.dashboard import Dashboard
from main import JARVISAISystem, JARVISSignals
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


def _make_response(status_code=200, json_data=None, text=""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


def make_test_ai_chat():
    cfg = Config()
    ai_chat = AIChatModule.__new__(AIChatModule)
    ai_chat.logger = logging.getLogger("test_modes_aichat")
    ai_chat.conversation_history = []
    ai_chat.max_history = 20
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
    ai_chat.think_timeout = cfg.ollama_think_timeout
    ai_chat.last_think_error = None
    ai_chat.ai_client = AIChatClient(
        ollama_base_url=cfg.ollama_base_url,
        ollama_model=cfg.ollama_model,
        model_config=ai_chat.model_config,
        ollama_think=cfg.ollama_think,
        ollama_num_predict=cfg.ollama_num_predict,
        ollama_think_num_predict=cfg.ollama_think_num_predict,
        ollama_think_timeout=cfg.ollama_think_timeout,
    )
    ai_chat.ai_client_available = True
    return ai_chat


def make_mode_jarvis(ai_chat=None, agent_pipeline=None):
    jarvis = JARVISAISystem.__new__(JARVISAISystem)
    jarvis.logger = MagicMock()
    jarvis.running = True
    jarvis.signals = JARVISSignals()
    jarvis._voice_lock = threading.RLock()
    jarvis._voice_enabled = True
    jarvis._voice_generation = 0
    jarvis._ai_chat_lock = threading.RLock()
    jarvis._subsystem_lock = threading.RLock()
    jarvis._hand_tracking_enabled = False
    jarvis._gesture_recognition_enabled = False
    jarvis._cursor_control_enabled = False
    jarvis._scroll_control_enabled = False
    jarvis._clear_tracking_pending = False
    jarvis.chat_mode_active = False
    jarvis.chat_mode_history = []
    jarvis._tts_active = threading.Event()
    jarvis._tts_last_completion_time = 0.0
    jarvis._tts_discard_window_active = False
    jarvis._tts_post_discard_seconds = 0.3
    jarvis._audio_settling_seconds = 0.1
    jarvis._last_command_time = 0.0
    jarvis._command_cooldown = 0.0
    jarvis._interrupted = False
    jarvis.voice_assistant = MagicMock()
    jarvis.voice_assistant.enabled = True
    jarvis.system_controller = MagicMock()
    jarvis.ai_chat = ai_chat or make_test_ai_chat()
    jarvis.agent_pipeline = agent_pipeline or AgentPipeline()
    jarvis.mode_manager = ModeManager(
        ai_chat=jarvis.ai_chat,
        agent_pipeline=jarvis.agent_pipeline,
        default_mode=OperatingMode.CHAT,
    )
    jarvis.mode_manager.add_listener(jarvis._on_mode_changed)
    jarvis._speak_and_wait = MagicMock(return_value=True)
    return jarvis


# ---------------------------------------------------------------------------
# 1. CHAT MODE TESTS
# ---------------------------------------------------------------------------
def test_chat_mode_is_default_and_uses_optimized_ollama_and_history():
    ai_chat = make_test_ai_chat()
    ai_client_ref = ai_chat.ai_client
    mm = ModeManager(ai_chat=ai_chat, agent_pipeline=AgentPipeline())

    assert mm.current_mode == OperatingMode.CHAT

    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        return_value=_make_response(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {"role": "assistant", "content": "Fast Chat response"},
                "done": True,
            },
        )
    )

    reply = mm.process_request("Explain Docker containers")
    assert reply == "Fast Chat response"
    payload = ai_chat.ai_client.router.ollama_session.post.call_args.kwargs["json"]
    assert payload["model"] == "qwen3.5:latest"
    assert payload["think"] is False
    assert payload["options"]["num_predict"] == 256
    assert len(ai_chat.conversation_history) == 2

    # Switching modes must NOT replace AIChatClient or clear conversation history
    mm.set_mode(OperatingMode.THINK)
    mm.set_mode(OperatingMode.AGENT)
    mm.set_mode(OperatingMode.CHAT)
    assert ai_chat.ai_client is ai_client_ref
    assert len(ai_chat.conversation_history) == 2


# ---------------------------------------------------------------------------
# 2. THINK MODE TESTS
# ---------------------------------------------------------------------------
def test_think_mode_sends_reasoning_tokens_timeout_and_preserves_history_without_cot():
    ai_chat = make_test_ai_chat()
    mm = ModeManager(ai_chat=ai_chat, agent_pipeline=AgentPipeline())
    mm.set_mode(OperatingMode.THINK)

    # Prior Chat turn exists in shared conversation history
    ai_chat._add_to_history("user", "What is TCP?")
    ai_chat._add_to_history("assistant", "Transmission Control Protocol.")

    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        return_value=_make_response(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {
                    "role": "assistant",
                    "thinking": "PRIVATE INTERNAL SCRATCHPAD MUST NOT LEAK",
                    "content": "TCP uses a 3-way handshake to synchronize sequence numbers.",
                },
                "done": True,
                "done_reason": "stop",
                "eval_count": 180,
            },
        )
    )

    reply = mm.process_request("Why does it need a 3-way handshake?")
    assert reply == "TCP uses a 3-way handshake to synchronize sequence numbers."
    assert "PRIVATE INTERNAL SCRATCHPAD" not in reply

    call = ai_chat.ai_client.router.ollama_session.post.call_args
    payload = call.kwargs["json"]
    timeout = call.kwargs["timeout"]
    assert payload["think"] is True
    assert payload["options"]["num_predict"] == 2048
    assert timeout == (3.0, 150.0)
    # History included prior context and recorded final user/assistant turn (no CoT)
    assert any(m["content"] == "What is TCP?" for m in payload["messages"])
    assert len(ai_chat.conversation_history) == 4


def test_think_mode_timeout_and_empty_answer_never_silently_fallback_to_chat():
    ai_chat = make_test_ai_chat()
    mm = ModeManager(ai_chat=ai_chat, agent_pipeline=AgentPipeline())
    mm.set_mode(OperatingMode.THINK)
    ai_chat._process_query = MagicMock(return_value="SHOULD NEVER BE CALLED")

    # 1. ReadTimeout -> returns explicit Think error, zero Chat fallback
    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        side_effect=requests.exceptions.ReadTimeout("timed out after 120s")
    )
    ai_chat.ai_client.session.post = MagicMock()
    err1 = mm.process_request("hello deep question")
    assert err1.startswith("Think mode error:")
    ai_chat._process_query.assert_not_called()
    ai_chat.ai_client.session.post.assert_not_called()

    # 2. Thinking exhausted num_predict with empty content (done_reason='length')
    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        return_value=_make_response(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {"role": "assistant", "thinking": "long thought...", "content": ""},
                "done": True,
                "done_reason": "length",
                "eval_count": 2048,
            },
        )
    )
    err2 = mm.process_request("Prove P vs NP")
    assert err2.startswith("Think mode error:")
    assert "exhausted token budget" in err2.lower()
    ai_chat._process_query.assert_not_called()

    # 3. Model does not support thinking -> explicit error, zero retry as non-thinking Chat
    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        return_value=_make_response(400, {"error": "model does not support thinking"}, text="does not support thinking")
    )
    err3 = mm.process_request("Analyze this")
    assert err3.startswith("Think mode error:")
    assert ai_chat.ai_client.router.ollama_session.post.call_count == 1
    ai_chat._process_query.assert_not_called()


# ---------------------------------------------------------------------------
# 3. AGENT MODE TESTS
# ---------------------------------------------------------------------------
def test_agent_mode_routes_independently_enforces_permissions_and_verifies_execution():
    executed_calls = []
    registry = AgentToolRegistry()
    registry.register(
        ToolSpec(
            name="inspect_workspace",
            description="Safe read-only inspection",
            risk_level=ActionRiskLevel.READ_ONLY,
            requires_approval=True,
            validator=lambda args: None if args.get("scope") == "workspace" else (_ for _ in ()).throw(ValueError("bad scope")),
            handler=lambda args: executed_calls.append(args) or "workspace ok: 3 logs",
        )
    )

    pipeline = AgentPipeline(registry=registry)
    ai_chat = make_test_ai_chat()
    ai_chat.ai_client.router.ollama_session.post = MagicMock()
    mm = ModeManager(ai_chat=ai_chat, agent_pipeline=pipeline)
    mm.set_mode(OperatingMode.AGENT)

    # 1. Request enters Agent pipeline cleanly without calling Chat or Think LLM
    plan_reply = mm.process_request("Check workspace logs")
    ai_chat.ai_client.router.ollama_session.post.assert_not_called()
    assert "Permission Required" in plan_reply
    assert len(executed_calls) == 0
    pending_id = pipeline.permissions.latest_pending_plan_id()
    assert pending_id is not None

    # 2. Explicit user approval executes bounded validated tool and verifies result
    verified_reply = mm.process_request(f"approve {pending_id}")
    assert len(executed_calls) == 1
    assert "Verified" in verified_reply
    assert "workspace ok: 3 logs" in verified_reply

    # 3. General unimplemented autonomous action never pretends execution succeeded
    unavail_plan = mm.process_request("Delete all production files on disk")
    assert "Permission Required" in unavail_plan
    pending2 = pipeline.permissions.latest_pending_plan_id()
    after_approve = mm.process_request(f"approve {pending2}")
    assert "Not Executed" in after_approve
    assert "No task completion was claimed" in after_approve


def test_agent_argument_validation_and_restricted_tool_blocked():
    pipeline = AgentPipeline()
    with pytest.raises(ValueError):
        pipeline.registry.register(
            ToolSpec(
                name="raw_shell",
                description="Unsafe",
                risk_level=ActionRiskLevel.RESTRICTED,
                requires_approval=True,
                validator=lambda a: None,
            )
        )
    with pytest.raises(ValueError):
        pipeline.registry.validate_arguments("inspect_workspace", {"scope": "etc_passwd"})


# ---------------------------------------------------------------------------
# 4. VOICE, TYPED INPUT, AND DASHBOARD INTEGRATION TESTS
# ---------------------------------------------------------------------------
def test_dashboard_mode_selector_and_voice_typed_shared_mode_pipeline(qapp):
    jarvis = make_mode_jarvis()
    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.show()
    qapp.processEvents()

    chat = dashboard._chat_widget
    assert dashboard.current_mode == "chat"
    assert chat._mode_buttons["chat"].isChecked() is True
    assert "CHAT" in chat.history_widget._history_badge.text()

    # Click [ THINK ] in dashboard UI -> updates ModeManager + purple styling, preserves history
    chat._mode_buttons["think"].click()
    qapp.processEvents()
    assert jarvis.mode_manager.current_mode == OperatingMode.THINK
    assert dashboard.current_mode == "think"
    assert "THINK" in chat.history_widget._history_badge.text()

    jarvis.ai_chat.ai_client.router.ollama_session.post = MagicMock(
        side_effect=[
            _make_response(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "content": "Typed Think output"},
                    "done": True,
                },
            ),
            _make_response(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "content": "Voice Think output"},
                    "done": True,
                },
            ),
        ]
    )

    # Typed input uses THINK mode
    chat._input_edit.setPlainText("Analyze memory hierarchy")
    chat.submit_message()
    assert wait_until(qapp, lambda: len(chat.messages) == 2)
    assert chat.messages[1]["content"] == "Typed Think output"
    assert jarvis.ai_chat.ai_client.router.ollama_session.post.call_args_list[0].kwargs["json"]["think"] is True

    # Enable Voice Intelligence (defaults to OFF in Stage 13D), then verify voice + typed parity
    dashboard.voice_enabled = True
    qapp.processEvents()

    # Voice input ALSO uses active THINK mode, appears once in chat, speaks once
    jarvis._process_voice_command("jarvis explain virtual memory")
    assert wait_until(qapp, lambda: len(chat.messages) == 4)
    assert chat.messages[2]["source"] == "voice"
    assert chat.messages[3]["content"] == "Voice Think output"
    assert jarvis.ai_chat.ai_client.router.ollama_session.post.call_args_list[1].kwargs["json"]["think"] is True
    assert jarvis._speak_and_wait.call_count == 1

    # Switch to [ AGENT ] via dashboard button -> voice command routes through AgentPipeline cleanly
    chat._mode_buttons["agent"].click()
    qapp.processEvents()
    assert jarvis.mode_manager.current_mode == OperatingMode.AGENT
    assert "AGENT" in chat.history_widget._history_badge.text()

    jarvis._process_voice_command("jarvis check workspace logs")
    assert wait_until(qapp, lambda: len(chat.messages) == 6)
    assert "Permission Required" in chat.messages[5]["content"]

    # Turn Voice OFF -> spoken command ignored, typed Agent request still works, camera unaffected
    dashboard.voice_enabled = False
    qapp.processEvents()
    prev_speak = jarvis._speak_and_wait.call_count
    jarvis._process_voice_command("jarvis cancel")
    assert jarvis._speak_and_wait.call_count == prev_speak

    chat._input_edit.setPlainText("cancel")
    chat.submit_message()
    assert wait_until(qapp, lambda: len(chat.messages) == 8)
    assert "cancelled" in chat.messages[7]["content"].lower()
    assert dashboard.camera_enabled is True

    dashboard.stop()
    dashboard.close()


def test_voice_interruption_prevents_stale_think_response_tts(qapp):
    jarvis = make_mode_jarvis()
    jarvis.mode_manager.set_mode(OperatingMode.THINK)

    started = threading.Event()
    release = threading.Event()

    def slow_think_post(*_args, **_kwargs):
        started.set()
        release.wait(timeout=2.0)
        return _make_response(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {"role": "assistant", "content": "Late stale Think reply"},
                "done": True,
            },
        )

    jarvis.ai_chat.ai_client.router.ollama_session.post = MagicMock(side_effect=slow_think_post)

    t = threading.Thread(target=jarvis._process_voice_command, args=("jarvis explain paxos",), daemon=True)
    t.start()
    assert started.wait(timeout=1.0)

    # User disables Voice before slow Think finishes -> stale reply must NOT be spoken
    jarvis.voice_enabled = False
    release.set()
    t.join(timeout=2.0)

    jarvis._speak_and_wait.assert_not_called()
