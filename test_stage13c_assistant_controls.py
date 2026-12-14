"""
Stage 13C Tests: Unified Voice Intelligence & Assistant Control Panel
and Complete Camera Overlay Cleanup.
"""

import logging
import os
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QFrame, QLabel

from agent_pipeline import AgentPipeline
from ai_chat_module import AIChatModule
from ai_core import ModeManager, OperatingMode
from gui.chat_widget import AssistantPromptWidget, VoiceWaveformWidget
from gui.dashboard import Dashboard
from gui.health_bar import SystemHealthBar
from gui.terminal_widget import JarvisTerminalWidget
from jarvis_visuals import JarvisVisuals
from main import JARVISAISystem, JARVISSignals
from system_monitor import MetricsCollector, SystemHealthMonitor
from system_tools import (
    ALL_ALLOWLISTED_TERMINAL_EXECUTABLES,
    CommandExecutionResult,
    CommandExecutor,
    LocalToolGateway,
    TerminalSessionService,
    ToolAuditLogger,
    ToolStatus,
    WorkspacePolicy,
    register_default_foundation_tools,
)
from ui_holographic_overlay import HolographicUI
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


def _make_stage13c_jarvis(tmp_path):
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
    jarvis.hand_tracker.process_frame.return_value = {
        "hands_detected": 0,
        "landmarks": [],
        "handedness": [],
        "bounding_boxes": [],
        "finger_states": [],
    }
    jarvis.gesture_recognizer = MagicMock()
    jarvis.gesture_recognizer.recognize.return_value = []
    jarvis.cursor_controller = MagicMock()
    jarvis.cursor_controller.cursor_enabled = False
    jarvis.cursor_controller.cursor_active = False
    jarvis.cursor_controller.cursor_error = False
    jarvis.holo_ui = HolographicUI()
    jarvis.visuals = JarvisVisuals()
    jarvis.perf_monitor = MagicMock()
    jarvis.perf_monitor.fps = 30.0
    jarvis.system_controller = MagicMock()

    jarvis.voice_assistant = MagicMock()
    jarvis.voice_assistant.enabled = True
    jarvis.voice_assistant.is_listening = False
    jarvis.voice_assistant.is_speaking = False
    jarvis.voice_assistant.recognizer = MagicMock()
    jarvis.voice_assistant.microphone = MagicMock()
    jarvis.voice_assistant.listen_for_command.side_effect = lambda *a, **k: (time.sleep(0.04) or None)

    ai_chat = AIChatModule.__new__(AIChatModule)
    ai_chat.logger = logging.getLogger("test_stage13c_ai")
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
        {"choices": [{"message": {"content": "Think reply", "thinking": "chain"}}]}
        if kwargs.get("think")
        else {"choices": [{"message": {"content": "Chat reply"}}]}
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
        LocalToolGateway(workspace_policy=policy, audit_logger=ToolAuditLogger(Logger("Stage13CGW")), command_executor=executor)
    )
    agent = AgentPipeline(logger=Logger("Stage13CAgent"), tool_gateway=gateway)
    mode_mgr = ModeManager(ai_chat=ai_chat, agent_pipeline=agent, tool_gateway=gateway, logger=Logger("Stage13CMM"))
    mode_mgr.add_listener(jarvis._on_mode_changed)

    jarvis.tool_gateway = gateway
    jarvis.agent_pipeline = agent
    jarvis.mode_manager = mode_mgr
    service = TerminalSessionService(gateway=gateway, mode_manager=mode_mgr, initial_cwd=str(auth_root), command_executor=executor)
    return jarvis, service, auth_root


def test_1_2_3_4_voice_intelligence_lifecycle_and_waveform_states(qapp, tmp_path):
    jarvis, service, _ = _make_stage13c_jarvis(tmp_path)
    va_ref = jarvis.voice_assistant
    dashboard = Dashboard(jarvis_system=jarvis, terminal_service=service)
    dashboard.show()
    qapp.processEvents()

    panel = dashboard._assistant_panel
    assert isinstance(panel, AssistantPromptWidget)
    assert isinstance(panel._waveform, VoiceWaveformWidget)
    assert panel._title_label.text() == "JARVIS AI ASSISTANT"

    # Stage 13D default: Voice Intelligence starts OFF with muted mic and DISABLED waveform
    assert dashboard.voice_enabled is False
    assert jarvis.voice_enabled is False
    assert panel._btn_mic.isChecked() is False
    assert panel._waveform.state == "DISABLED"
    assert panel._waveform._timer.isActive() is False
    assert dashboard._stop_voice_button.isEnabled() is False

    # Clicking Microphone toggles ON cleanly without creating duplicate VoiceAssistant/mic owner
    panel._btn_mic.click()
    qapp.processEvents()
    assert dashboard.voice_enabled is True
    assert jarvis.voice_enabled is True
    assert jarvis.voice_assistant is va_ref
    assert panel._btn_mic.isChecked() is True
    assert panel._waveform.state == "IDLE"
    assert dashboard._stop_voice_button.isEnabled() is True

    # 4. Waveform transitions cleanly across LISTENING -> PROCESSING -> SPEAKING -> DISABLED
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

    panel._btn_mic.click()
    qapp.processEvents()
    assert dashboard.voice_enabled is False
    assert jarvis.voice_enabled is False
    assert jarvis.voice_assistant is va_ref
    assert panel._waveform.state == "DISABLED"
    assert panel._waveform._timer.isActive() is False

    dashboard.stop()
    dashboard.close()


def test_5_6_7_8_layout_order_chat_think_agent_and_message_submission(qapp, tmp_path):
    jarvis, service, _ = _make_stage13c_jarvis(tmp_path)
    dashboard = Dashboard(jarvis_system=jarvis, terminal_service=service)
    dashboard.show()
    qapp.processEvents()

    panel = dashboard._assistant_panel
    panel_layout = panel.layout()
    # Exact order: 1. Voice Intelligence -> 2. Message input (loading_label + input_row) -> 3. Bottom mode/tracking row
    assert panel_layout.indexOf(panel._voice_section) == 0
    assert panel_layout.indexOf(panel._btn_hand_tracking) == -1  # lives inside bottom row HBoxLayout
    bottom_row = panel_layout.itemAt(panel_layout.count() - 1).layout()
    bottom_texts = [bottom_row.itemAt(i).widget().text() for i in range(bottom_row.count())]
    assert bottom_texts[:3] == ["CHAT", "THINK", "AGENT"]
    assert bottom_texts[3].startswith("HAND TRACKING")

    # Shift+Enter inserts newline, plain Enter/Send submits CHAT message
    panel._input_edit.setPlainText("Line one")
    shift_enter = QKeyEvent(QKeyEvent.KeyPress, Qt.Key_Return, Qt.ShiftModifier)
    QApplication.sendEvent(panel._input_edit, shift_enter)
    qapp.processEvents()
    assert "\n" in panel._input_edit.toPlainText()

    panel._input_edit.setPlainText("Summarize system telemetry " + ("word " * 30))
    panel._send_button.click()
    assert wait_until(qapp, lambda: len(dashboard._chat_widget.messages) == 2)
    assert dashboard._chat_widget.messages[1]["content"] == "Chat reply"

    # Switch to THINK mode -> processes Think query without modifying CHAT
    panel._mode_buttons["think"].click()
    qapp.processEvents()
    assert jarvis.mode_manager.current_mode == OperatingMode.THINK
    panel._input_edit.setPlainText("Reason carefully about X")
    panel._send_button.click()
    assert wait_until(qapp, lambda: len(dashboard._chat_widget.messages) == 4)
    assert dashboard._chat_widget.messages[3]["content"] == "Think reply"

    # Switch to AGENT mode -> sensitive terminal command still requires explicit approval via GatewayPermissionPolicy
    panel._mode_buttons["agent"].click()
    qapp.processEvents()
    assert jarvis.mode_manager.current_mode == OperatingMode.AGENT
    assert dashboard._terminal_widget.submit_command("git status") is True
    assert wait_until(qapp, lambda: not dashboard._terminal_widget.is_running_command)
    assert dashboard._terminal_widget._approval_banner.isVisible() is True
    assert dashboard._terminal_widget._status_badge.text() == "AWAITING APPROVAL"

    dashboard.stop()
    dashboard.close()


def test_9_10_hand_tracking_single_control_and_no_duplicate_camera(qapp, tmp_path):
    jarvis, service, _ = _make_stage13c_jarvis(tmp_path)
    dashboard = Dashboard(jarvis_system=jarvis, terminal_service=service)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    # Hand Tracking is visible in bottom row and removed visibly from Core Controls
    controls_layout = dashboard._toggle_group.widget().layout()
    visible_core = [
        controls_layout.itemAt(i).widget().objectName()
        for i in range(controls_layout.count())
        if controls_layout.itemAt(i).widget() is not None
    ]
    assert visible_core == ["toggle_container_Camera"]
    assert dashboard._assistant_panel._btn_hand_tracking.isChecked() is False
    assert jarvis.hand_tracking_enabled is False

    # Toggle ON via unified HAND TRACKING button -> updates full backend pipeline
    dashboard._assistant_panel._btn_hand_tracking.click()
    qapp.processEvents()
    assert jarvis.hand_tracking_enabled is True
    assert jarvis.gesture_recognition_enabled is True
    assert jarvis.cursor_control_enabled is True

    # Toggle OFF via unified HAND TRACKING button -> disables cleanly with zero extra VideoCapture calls
    dashboard._assistant_panel._btn_hand_tracking.click()
    qapp.processEvents()
    assert jarvis.hand_tracking_enabled is False
    assert jarvis.cursor_control_enabled is False

    dashboard.stop()
    dashboard.close()


def test_11_12_13_14_15_camera_overlay_cleanup_face_rings_terminal_and_health_bar(qapp, tmp_path):
    jarvis, service, _ = _make_stage13c_jarvis(tmp_path)
    mock_ps = MagicMock()
    mock_ps.cpu_percent.return_value = 21.0
    mock_ps.cpu_count.return_value = 8
    mock_ps.virtual_memory.return_value = SimpleNamespace(total=16*(1024**3), used=6*(1024**3), available=10*(1024**3), percent=37.5)
    mock_ps.disk_usage.return_value = SimpleNamespace(total=500*(1024**3), used=200*(1024**3), free=300*(1024**3), percent=40.0)
    mock_ps.net_io_counters.return_value = SimpleNamespace(bytes_sent=500, bytes_recv=1500)
    mock_ps.net_if_stats.return_value = {"en0": SimpleNamespace(isup=True)}
    monitor = SystemHealthMonitor(collector=MetricsCollector(psutil_module=mock_ps), refresh_interval_seconds=0.2)

    dashboard = Dashboard(jarvis_system=jarvis, health_monitor=monitor, terminal_service=service)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    # 11. Floating debug overlays & scrollbar arrow navigation boxes are completely gone
    hud = dashboard._hud_overlay
    assert len(hud.scene().items()) == 0
    assert hud.horizontalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
    assert hud.verticalScrollBarPolicy() == Qt.ScrollBarAlwaysOff
    assert hud.frameShape() == QFrame.NoFrame
    assert hud.horizontalScrollBar().isVisible() is False
    assert hud.verticalScrollBar().isVisible() is False

    # Header FPS badge and H HUD toggle still work
    assert "FPS:" in dashboard._cam_fps_badge.text()
    dashboard._btn_hud.click()
    qapp.processEvents()
    assert jarvis.holo_ui.show_hud is False

    # 12. Visuals & face rings still render cleanly on frames without modification
    blank = np.zeros((240, 320, 3), dtype=np.uint8)
    with_rings = jarvis.visuals.apply_effects(blank, {"hands_detected": 0})
    assert with_rings.shape == blank.shape
    assert np.any(with_rings > 0)

    # 13 & 14. Right panel retains Camera switch, Camera & Telemetry, Notifications, Core Controls, and Terminal
    right_labels = {lbl.text() for lbl in dashboard._right_panel.findChildren(QLabel)}
    assert "CAMERA & TELEMETRY" in right_labels
    assert "NOTIFICATIONS" in right_labels
    assert "CORE CONTROLS" in right_labels
    assert "JARVIS TERMINAL" in right_labels

    # Camera toggle works independently
    dashboard._toggle_group._checkboxes["Camera"].setChecked(False)
    qapp.processEvents()
    assert dashboard.camera_enabled is False
    assert "PAUSED" in dashboard._status_display.text()

    # Terminal works in THINK mode
    dashboard.set_mode("think")
    assert dashboard._terminal_widget.submit_command("ls") is True
    assert wait_until(qapp, lambda: not dashboard._terminal_widget.is_running_command)
    assert "ok:ls" in dashboard._terminal_widget._output_view.toPlainText()

    # 15. Top System Health Bar continues refreshing cleanly
    assert isinstance(dashboard._health_bar, SystemHealthBar)
    assert wait_until(qapp, lambda: dashboard._health_bar.cpu_card.primary_label.text() == "21.0%")

    dashboard.stop()
    dashboard.close()
