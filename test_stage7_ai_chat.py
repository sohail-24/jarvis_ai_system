"""
Stage 7 Tests: Integrated AI Chat Interface inside JARVIS Dashboard.
"""

import logging
import os
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea

from ai_chat_module import AIChatModule
from gui.chat_widget import ChatPanel
from gui.dashboard import Dashboard
from main import JARVISAISystem, JARVISSignals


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


def make_mock_ai_chat():
    ai_chat = AIChatModule.__new__(AIChatModule)
    ai_chat.logger = logging.getLogger("test_stage7_aichat")
    ai_chat.conversation_history = []
    ai_chat.max_history = 20
    ai_chat.knowledge_base = AIChatModule._init_knowledge_base(ai_chat)
    ai_chat.jokes = AIChatModule._init_jokes(ai_chat)
    ai_chat.fun_facts = AIChatModule._init_fun_facts(ai_chat)
    ai_chat.external_ai = None
    ai_chat.ai_client = MagicMock()
    ai_chat.ai_client_available = True
    return ai_chat


def make_test_jarvis_for_chat(ai_chat=None):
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
    jarvis.ai_chat = ai_chat or make_mock_ai_chat()
    jarvis._speak_and_wait = MagicMock(return_value=True)
    return jarvis


def test_dashboard_embeds_chat_panel_and_preserves_existing_components(qapp):
    dashboard = Dashboard()
    chat = dashboard._chat_widget
    assert isinstance(chat, ChatPanel)
    assert isinstance(chat._scroll_area, QScrollArea)
    assert chat._input_edit.placeholderText() == "Ask JARVIS anything..."
    assert chat._send_button.text() == "Send"

    # Chat history sits in Left Column and Assistant composer sits in Bottom-Middle
    assert dashboard._main_splitter.count() == 3
    assert chat.history_widget.parentWidget() is dashboard._main_splitter
    assert chat.assistant_widget.parentWidget() is dashboard._middle_column
    middle_layout = dashboard._middle_column.layout()
    assert middle_layout.indexOf(dashboard._camera_panel) < middle_layout.indexOf(chat.assistant_widget)

    # Toggling HUD OFF must not hide the chat history or assistant input panel
    dashboard.show()
    qapp.processEvents()
    dashboard._toggle_hud()
    qapp.processEvents()
    assert not dashboard._hud_overlay.isVisible()
    assert chat.history_widget.isVisible()
    assert chat.assistant_widget.isVisible()
    assert dashboard._webcam_widget is not None
    assert dashboard._toggle_group is not None
    assert dashboard._notify_display is not None

    dashboard.stop()
    dashboard.close()


def test_typed_message_and_enter_vs_shift_enter(qapp):
    dashboard = Dashboard()
    jarvis = make_test_jarvis_for_chat()
    jarvis.ai_chat.ai_client.chat.return_value = {
        "choices": [{"message": {"content": "Hello Sir, systems are ready."}}]
    }
    dashboard.connect_to_jarvis_system(jarvis)
    dashboard.voice_enabled = True
    qapp.processEvents()
    chat = dashboard._chat_widget

    # Shift + Enter inserts a newline without sending
    chat._input_edit.setPlainText("Line one")
    cursor = chat._input_edit.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    chat._input_edit.setTextCursor(cursor)
    QTest.keyClick(chat._input_edit, Qt.Key_Return, Qt.ShiftModifier)
    qapp.processEvents()

    assert "\n" in chat._input_edit.toPlainText()
    assert len(chat.messages) == 0
    jarvis.ai_chat.ai_client.chat.assert_not_called()

    # Plain Enter submits message cleanly via background thread
    QTest.keyClick(chat._input_edit, Qt.Key_Return)
    assert wait_until(qapp, lambda: len(chat.messages) == 2)

    assert chat.messages[0]["role"] == "user"
    assert chat.messages[0]["alignment"] == "right"
    assert chat.messages[0]["timestamp"]
    assert chat.messages[1]["role"] == "assistant"
    assert chat.messages[1]["alignment"] == "left"
    assert chat.messages[1]["content"] == "Hello Sir, systems are ready."
    assert chat.messages[1]["timestamp"]
    assert jarvis.ai_chat.ai_client.chat.call_count == 1
    assert chat.is_loading is False

    dashboard.stop()
    dashboard.close()


def test_empty_and_whitespace_input_ignored(qapp):
    dashboard = Dashboard()
    jarvis = make_test_jarvis_for_chat()
    dashboard.connect_to_jarvis_system(jarvis)
    dashboard.voice_enabled = True
    qapp.processEvents()
    chat = dashboard._chat_widget

    for text in ("", "   ", "\n\t  \n"):
        chat._input_edit.setPlainText(text)
        chat._send_button.click()
        qapp.processEvents()

    assert len(chat.messages) == 0
    assert chat.is_loading is False
    jarvis.ai_chat.ai_client.chat.assert_not_called()

    dashboard.stop()
    dashboard.close()


def test_reuses_existing_ai_chat_module_and_preserves_multi_turn_history(qapp):
    dashboard = Dashboard()
    jarvis = make_test_jarvis_for_chat()

    seen_histories = []

    def fake_chat(messages, **_kwargs):
        seen_histories.append(list(messages))
        turn = len(seen_histories)
        return {"choices": [{"message": {"content": f"Reply #{turn}"}}]}

    jarvis.ai_chat.ai_client.chat.side_effect = fake_chat
    dashboard.connect_to_jarvis_system(jarvis)
    dashboard.voice_enabled = True
    qapp.processEvents()
    chat = dashboard._chat_widget

    assert chat._ai_chat is jarvis.ai_chat

    # Turn 1
    chat._input_edit.setPlainText("Tell me about Python")
    chat.submit_message()
    assert wait_until(qapp, lambda: len(chat.messages) == 2)

    # Turn 2 — should include prior user+assistant messages from existing conversation_history
    chat._input_edit.setPlainText("Why is it popular?")
    chat.submit_message()
    assert wait_until(qapp, lambda: len(chat.messages) == 4)

    assert len(jarvis.ai_chat.conversation_history) == 4
    assert [m["content"] for m in chat.messages] == [
        "Tell me about Python",
        "Reply #1",
        "Why is it popular?",
        "Reply #2",
    ]
    assert any(m["content"] == "tell me about python" for m in seen_histories[1])
    assert any(m["content"] == "Reply #1" for m in seen_histories[1])

    dashboard.stop()
    dashboard.close()


def test_loading_indicator_api_failure_and_interrupted_shutdown_safe(qapp):
    dashboard = Dashboard()
    jarvis = make_test_jarvis_for_chat()
    started = threading.Event()
    release = threading.Event()

    def slow_fail(*_args, **_kwargs):
        started.set()
        release.wait(timeout=2.0)
        raise RuntimeError("Simulated AI timeout")

    jarvis.ai_chat.process_query = slow_fail
    dashboard.connect_to_jarvis_system(jarvis)
    dashboard.voice_enabled = True
    qapp.processEvents()
    chat = dashboard._chat_widget

    chat._input_edit.setPlainText("Test loading and failure")
    chat.submit_message()
    assert started.wait(timeout=1.0)
    qapp.processEvents()

    # Non-blocking UI shows loading indicator while request runs off main thread
    assert chat.is_loading is True
    assert not chat._loading_label.isHidden()
    assert chat._send_button.isEnabled() is False

    release.set()
    assert wait_until(qapp, lambda: len(chat.messages) == 2)

    assert chat.is_loading is False
    assert chat._loading_label.isHidden()
    assert chat._send_button.isEnabled() is True
    assert "Simulated AI timeout" in chat.messages[1]["content"]

    # Interrupted request on shutdown never updates closed widget or raises
    started2 = threading.Event()
    release2 = threading.Event()

    def slow_interrupt(*_args, **_kwargs):
        started2.set()
        release2.wait(timeout=2.0)
        return "Late answer after close"

    jarvis.ai_chat.process_query = slow_interrupt
    chat._input_edit.setPlainText("Question before shutdown")
    chat.submit_message()
    assert started2.wait(timeout=1.0)

    dashboard.stop()
    release2.set()
    time.sleep(0.05)
    qapp.processEvents()
    dashboard.close()

    assert all(m["content"] != "Late answer after close" for m in chat.messages)


def test_voice_queries_sync_to_chat_without_duplicate_calls_and_voice_off_keeps_typed_chat(qapp):
    dashboard = Dashboard()
    jarvis = make_test_jarvis_for_chat()
    jarvis.ai_chat.ai_client.chat.return_value = {
        "choices": [{"message": {"content": "Python is a versatile language."}}]
    }
    dashboard.connect_to_jarvis_system(jarvis)
    dashboard.voice_enabled = True
    qapp.processEvents()
    chat = dashboard._chat_widget

    # Voice query invokes AI once, speaks once, and displays in chat panel without re-querying
    jarvis._process_voice_command("jarvis what is python")
    assert wait_until(qapp, lambda: len(chat.messages) == 2)

    assert chat.messages[0]["role"] == "user"
    assert chat.messages[0]["source"] == "voice"
    assert chat.messages[0]["content"] == "what is python"
    assert chat.messages[1]["role"] == "assistant"
    assert chat.messages[1]["source"] == "voice"
    assert chat.messages[1]["content"] == "Python is a versatile language."
    assert jarvis.ai_chat.ai_client.chat.call_count == 1
    assert jarvis._speak_and_wait.call_count == 1

    # Turn Voice OFF: voice commands must be ignored, but typed chat must keep working
    dashboard.voice_enabled = False
    qapp.processEvents()
    assert jarvis.voice_enabled is False

    jarvis._process_voice_command("jarvis explain docker")
    qapp.processEvents()
    assert jarvis.ai_chat.ai_client.chat.call_count == 1
    assert jarvis._speak_and_wait.call_count == 1

    jarvis.ai_chat.ai_client.chat.return_value = {
        "choices": [{"message": {"content": "Typed chat works cleanly with Voice OFF."}}]
    }
    chat._input_edit.setPlainText("Explain containers")
    chat.submit_message()
    assert wait_until(qapp, lambda: len(chat.messages) == 4)

    assert chat.messages[2]["role"] == "user"
    assert chat.messages[2]["source"] == "text"
    assert chat.messages[3]["content"] == "Typed chat works cleanly with Voice OFF."
    assert jarvis.ai_chat.ai_client.chat.call_count == 2
    assert jarvis._speak_and_wait.call_count == 1
    assert jarvis.voice_enabled is False

    dashboard.stop()
    dashboard.close()
