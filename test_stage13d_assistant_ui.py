"""
Stage 13D Tests: Refined JARVIS AI Assistant UI, Default-OFF Voice Intelligence,
Single Microphone Master Toggle, Independent State Management, and Full Regression Checks.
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
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel

from agent_pipeline import AgentPipeline
from ai_chat_module import AIChatModule
from ai_core import ModeManager, OperatingMode
from gui.chat_widget import AssistantPromptWidget, VoiceWaveformWidget
from gui.dashboard import Dashboard
from gui.health_bar import SystemHealthBar
from gui.terminal_widget import JarvisTerminalWidget
from main import JARVISAISystem, JARVISSignals
from system_monitor import MetricsCollector, SystemHealthMonitor
from system_tools import (
    ALL_ALLOWLISTED_TERMINAL_EXECUTABLES,
    CommandExecutionResult,
    CommandExecutor,
    LocalToolGateway,
    TerminalSessionService,
    ToolAuditLogger,
    WorkspacePolicy,
    register_default_foundation_tools,
)
from utils import Logger


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def wait_until(qapp, predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return predicate()


def _make_stage13d_jarvis(tmp_path):
    jarvis = JARVISAISystem.__new__(JARVISAISystem)
    jarvis.logger = MagicMock()
    jarvis.running = True
    jarvis.signals = JARVISSignals()
    jarvis._subsystem_lock = threading.RLock()
    jarvis._hand_tracking_enabled = False
    jarvis._gesture_recognition_enabled = False
    jarvis._cursor_control_enabled = False
    jarvis._scroll_control_enabled = False
    jarvis._clear_tracking_pending = False
    jarvis._voice_lock = threading.RLock()
    jarvis._voice_enabled = True
    jarvis._voice_generation = 0
    jarvis._ai_chat_lock = threading.RLock()
    jarvis._camera_open_error = False
    jarvis._camera_stream_active = True
    jarvis.chat_mode_active = False
    jarvis.chat_mode_history = []
    jarvis._video_thread = None
    jarvis._gesture_thread = None
    jarvis._voice_thread = None
    jarvis._greeting_thread = None
    jarvis._tts_active = threading.Event()
    jarvis._tts_discard_window_active = False
    jarvis._tts_post_discard_seconds = 0.3
    jarvis._tts_last_completion_time = 0.0
    jarvis._audio_settling_seconds = 0.1

    jarvis.hand_tracker = MagicMock()
    jarvis.hand_tracker.hands = object()
    jarvis.hand_tracker.detected_hands = []
    jarvis.gesture_recognizer = MagicMock()
    jarvis.cursor_controller = MagicMock()
    jarvis.cursor_controller.cursor_enabled = False
    jarvis.cursor_controller.cursor_active = False
    jarvis.cursor_controller.cursor_error = False
    jarvis.holo_ui = MagicMock(show_hud=True)
    jarvis.visuals = MagicMock()
    jarvis.perf_monitor = MagicMock(fps=30.0)
    jarvis.system_controller = MagicMock()

    jarvis.voice_assistant = MagicMock()
    jarvis.voice_assistant.enabled = True
    jarvis.voice_assistant.is_listening = False
    jarvis.voice_assistant.is_speaking = False
    jarvis.voice_assistant.recognizer = MagicMock()
    jarvis.voice_assistant.microphone = MagicMock()

    ai_chat = AIChatModule.__new__(AIChatModule)
    ai_chat.logger = logging.getLogger("test_stage13d_ai")
    ai_chat.conversation_history = []
    ai_chat.max_history = 20
    ai_chat.knowledge_base = AIChatModule._init_knowledge_base(ai_chat)
    ai_chat.jokes = []
    ai_chat.fun_facts = []
    ai_chat.ai_client = MagicMock()
    ai_chat.ai_client_available = True
    ai_chat.voice_num_predict = 128
    ai_chat.typed_num_predict = 256
    ai_chat.detailed_num_predict = 512
    ai_chat.think_num_predict = 2048
    ai_chat.think_timeout = 150
    ai_chat.last_think_error = None
    ai_chat.ai_client.chat.side_effect = lambda messages, **kwargs: (
        {"choices": [{"message": {"content": "Think reply 13D", "thinking": "trace"}}]}
        if kwargs.get("think")
        else {"choices": [{"message": {"content": "Chat reply 13D"}}]}
    )
    jarvis.ai_chat = ai_chat

    auth_root = tmp_path / "jarvis"
    auth_root.mkdir(parents=True, exist_ok=True)
    policy = WorkspacePolicy(authorized_workspaces=[str(auth_root)])
    executor = CommandExecutor(
        workspace_policy=policy,
        allow_live_execution=True,
        allowed_executables=ALL_ALLOWLISTED_TERMINAL_EXECUTABLES,
        runner=lambda req, env: CommandExecutionResult(
            success=True, returncode=0, stdout=f"ok:{req.executable}", stderr="", dry_run=False
        ),
    )
    gateway = register_default_foundation_tools(
        LocalToolGateway(workspace_policy=policy, audit_logger=ToolAuditLogger(Logger("Stage13DGW")), command_executor=executor)
    )
    agent = AgentPipeline(logger=Logger("Stage13DAgent"), tool_gateway=gateway)
    mode_mgr = ModeManager(ai_chat=ai_chat, agent_pipeline=agent, tool_gateway=gateway, logger=Logger("Stage13DMM"))
    mode_mgr.add_listener(jarvis._on_mode_changed)

    jarvis.tool_gateway = gateway
    jarvis.agent_pipeline = agent
    jarvis.mode_manager = mode_mgr
    service = TerminalSessionService(gateway=gateway, mode_manager=mode_mgr, initial_cwd=str(auth_root), command_executor=executor)
    return jarvis, service, auth_root


def test_1_2_3_voice_defaults_off_single_mic_toggle_and_waveform_states(qapp, tmp_path):
    jarvis, service, _ = _make_stage13d_jarvis(tmp_path)
    mic_ref = jarvis.voice_assistant.microphone
    va_ref = jarvis.voice_assistant

    dashboard = Dashboard(jarvis_system=jarvis, terminal_service=service)
    dashboard.show()
    qapp.processEvents()

    panel = dashboard._assistant_panel
    assert isinstance(panel, AssistantPromptWidget)
    assert isinstance(panel._waveform, VoiceWaveformWidget)

    # Only the microphone toggle exists in Voice Intelligence (no secondary Voice checkbox switch)
    assert not hasattr(panel, "_voice_toggle")
    assert panel.findChild(QCheckBox, "voiceIntelligenceToggle") is None
    assert panel._title_label.text() == "JARVIS AI ASSISTANT"

    # 1. Voice Intelligence MUST default to OFF
    assert dashboard.voice_enabled is False
    assert jarvis.voice_enabled is False
    assert panel._btn_mic.isChecked() is False
    assert panel._voice_state_label.text() == "OFF"
    assert panel._waveform.state == "DISABLED"
    assert panel._waveform._timer.isActive() is False

    # 2 & 15. Microphone button controls single existing VoiceAssistant / mic instance cleanly
    panel._btn_mic.click()
    qapp.processEvents()
    assert dashboard.voice_enabled is True
    assert jarvis.voice_enabled is True
    assert jarvis.voice_assistant is va_ref
    assert jarvis.voice_assistant.microphone is mic_ref
    assert panel._btn_mic.isChecked() is True
    assert panel._waveform.state == "IDLE"
    assert panel._waveform._timer.isActive() is False

    # 3. Waveform lifecycle transitions
    jarvis.voice_assistant.is_listening = True
    dashboard._sync_voice_intelligence_ui()
    assert panel._waveform.state == "LISTENING"
    assert panel._waveform._timer.isActive() is True

    jarvis.voice_assistant.is_listening = False
    jarvis._voice_processing = True
    dashboard._sync_voice_intelligence_ui()
    assert panel._waveform.state == "PROCESSING"
    assert panel._waveform._timer.isActive() is True

    jarvis._voice_processing = False
    jarvis.voice_assistant.is_speaking = True
    dashboard._sync_voice_intelligence_ui()
    assert panel._waveform.state == "SPEAKING"
    assert panel._waveform._timer.isActive() is True

    # Toggle back OFF -> muted mic, timer stops
    panel._btn_mic.click()
    qapp.processEvents()
    assert dashboard.voice_enabled is False
    assert jarvis.voice_enabled is False
    assert panel._waveform.state == "DISABLED"
    assert panel._waveform._timer.isActive() is False

    dashboard.stop()
    dashboard.close()


def test_4_5_6_text_input_with_voice_off_and_on_enter_vs_shift_enter(qapp, tmp_path):
    jarvis, service, _ = _make_stage13d_jarvis(tmp_path)
    dashboard = Dashboard(jarvis_system=jarvis, terminal_service=service)
    dashboard.show()
    qapp.processEvents()

    panel = dashboard._assistant_panel
    # 4. Text input works when Voice Intelligence is OFF
    assert dashboard.voice_enabled is False
    assert panel._input_edit.placeholderText() == "Ask JARVIS anything..."
    assert panel._send_button.text() == "Send"
    assert not panel._send_button.icon().isNull()

    # 6. Shift+Enter inserts newline, Enter sends
    panel._input_edit.setPlainText("First line")
    shift_enter = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Return, Qt.ShiftModifier)
    QApplication.sendEvent(panel._input_edit, shift_enter)
    qapp.processEvents()
    assert "\n" in panel._input_edit.toPlainText()

    panel._input_edit.setPlainText("Explain container orchestration")
    plain_enter = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Return, Qt.NoModifier)
    QApplication.sendEvent(panel._input_edit, plain_enter)
    assert wait_until(qapp, lambda: len(dashboard._chat_widget.messages) == 2)
    assert dashboard._chat_widget.messages[1]["content"] == "Chat reply 13D"

    # 5. Text input also works cleanly with Voice ON
    panel._btn_mic.click()
    qapp.processEvents()
    assert dashboard.voice_enabled is True
    panel._input_edit.setPlainText("Compare TCP and UDP")
    panel._send_button.click()
    assert wait_until(qapp, lambda: len(dashboard._chat_widget.messages) == 4)
    assert dashboard._chat_widget.messages[3]["content"] == "Chat reply 13D"

    dashboard.stop()
    dashboard.close()


def test_7_8_9_independent_modes_and_single_hand_tracking_control(qapp, tmp_path):
    jarvis, service, _ = _make_stage13d_jarvis(tmp_path)
    dashboard = Dashboard(jarvis_system=jarvis, terminal_service=service)
    dashboard.show()
    qapp.processEvents()

    panel = dashboard._assistant_panel

    # 8. Exactly ONE visible master Hand Tracking control (removed visibly from Core Controls)
    controls_layout = dashboard._toggle_group.widget().layout()
    visible_core = [
        controls_layout.itemAt(i).widget().objectName()
        for i in range(controls_layout.count())
        if controls_layout.itemAt(i).widget() is not None
    ]
    assert visible_core == ["toggle_container_Camera"]
    assert panel._btn_hand_tracking.isChecked() is False
    assert panel._btn_hand_tracking.text() == "HAND TRACKING · OFF"
    assert panel._btn_mode_chat.isChecked() is True

    # Toggle Hand Tracking ON -> updates ON label & backend independently of AI mode
    panel._btn_hand_tracking.click()
    qapp.processEvents()
    assert panel._btn_hand_tracking.text() == "HAND TRACKING · ON"
    assert jarvis.hand_tracking_enabled is True
    assert panel._btn_mode_chat.isChecked() is True

    # 7 & 9. Switching CHAT -> THINK -> AGENT does NOT change Voice or Hand Tracking state!
    panel._mode_buttons["think"].click()
    qapp.processEvents()
    assert jarvis.mode_manager.current_mode == OperatingMode.THINK
    assert jarvis.hand_tracking_enabled is True
    assert dashboard.voice_enabled is False
    assert panel._btn_hand_tracking.isChecked() is True

    panel._mode_buttons["agent"].click()
    qapp.processEvents()
    assert jarvis.mode_manager.current_mode == OperatingMode.AGENT
    assert jarvis.hand_tracking_enabled is True
    assert dashboard.voice_enabled is False

    # Toggle Hand Tracking OFF -> Camera stays ON
    panel._btn_hand_tracking.click()
    qapp.processEvents()
    assert panel._btn_hand_tracking.text() == "HAND TRACKING · OFF"
    assert jarvis.hand_tracking_enabled is False
    assert dashboard.camera_enabled is True

    dashboard.stop()
    dashboard.close()


def test_10_11_12_13_14_camera_terminal_health_bar_security_and_shutdown(qapp, tmp_path):
    jarvis, service, _ = _make_stage13d_jarvis(tmp_path)
    mock_ps = MagicMock()
    mock_ps.cpu_percent.return_value = 19.5
    mock_ps.cpu_count.return_value = 8
    mock_ps.virtual_memory.return_value = SimpleNamespace(total=16*(1024**3), used=6*(1024**3), available=10*(1024**3), percent=37.5)
    mock_ps.disk_usage.return_value = SimpleNamespace(total=500*(1024**3), used=200*(1024**3), free=300*(1024**3), percent=40.0)
    mock_ps.net_io_counters.return_value = SimpleNamespace(bytes_sent=100, bytes_recv=500)
    mock_ps.net_if_stats.return_value = {"en0": SimpleNamespace(isup=True)}
    monitor = SystemHealthMonitor(collector=MetricsCollector(psutil_module=mock_ps), refresh_interval_seconds=0.2)

    dashboard = Dashboard(jarvis_system=jarvis, health_monitor=monitor, terminal_service=service)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    # 10 & 12. Health Bar refreshes + Camera switch preserved
    assert isinstance(dashboard._health_bar, SystemHealthBar)
    assert wait_until(qapp, lambda: dashboard._health_bar.cpu_card.primary_label.text() == "19.5%")
    right_labels = {lbl.text() for lbl in dashboard._right_panel.findChildren(QLabel)}
    assert {"CAMERA & TELEMETRY", "NOTIFICATIONS", "CORE CONTROLS", "JARVIS TERMINAL"}.issubset(right_labels)

    dashboard._toggle_group._checkboxes["Camera"].setChecked(False)
    qapp.processEvents()
    assert dashboard.camera_enabled is False

    # 11 & 13. Terminal functionality & AGENT approval security remain intact
    dashboard.set_mode("agent")
    assert isinstance(dashboard._terminal_widget, JarvisTerminalWidget)
    assert dashboard._terminal_widget.submit_command("git status") is True
    assert wait_until(qapp, lambda: not dashboard._terminal_widget.is_running_command)
    assert dashboard._terminal_widget._approval_banner.isVisible() is True
    assert dashboard._terminal_widget._status_badge.text() == "AWAITING APPROVAL"

    dashboard._terminal_widget.approve_pending_command()
    assert wait_until(qapp, lambda: not dashboard._terminal_widget.is_running_command and dashboard._terminal_widget._status_badge.text() == "COMPLETED")
    assert "ok:git" in dashboard._terminal_widget._output_view.toPlainText()

    # Forbidden shell command rejected cleanly
    assert dashboard._terminal_widget.submit_command("bash -c id") is True
    assert wait_until(qapp, lambda: not dashboard._terminal_widget.is_running_command)
    assert dashboard._terminal_widget._status_badge.text() == "REJECTED"

    # 14. Clean shutdown stops health monitor, waveform timer, and terminal worker
    dashboard.stop()
    dashboard.close()
    qapp.processEvents()
    assert monitor.is_running is False
    assert dashboard._assistant_panel._waveform._timer.isActive() is False
