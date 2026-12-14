"""
Stage 8 Tests: Futuristic 3-Column JARVIS Dashboard Redesign & Master Switch Behavior.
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
from PySide6.QtWidgets import QApplication, QLabel

from ai_chat_module import AIChatModule
from gui.chat_widget import AssistantPromptWidget, ChatHistoryWidget, JarvisAvatarWidget
from gui.dashboard import Dashboard
from gui.webcam_widget import WebcamWidget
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


def make_stage8_jarvis():
    jarvis = JARVISAISystem.__new__(JARVISAISystem)
    jarvis.logger = MagicMock()
    jarvis.running = False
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
    jarvis.chat_mode_active = False
    jarvis.chat_mode_history = []
    jarvis._video_thread = None
    jarvis._gesture_thread = None
    jarvis._voice_thread = None
    jarvis._greeting_thread = None

    jarvis.hand_tracker = MagicMock()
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
    jarvis.holo_ui = MagicMock()
    jarvis.holo_ui.create_overlay.side_effect = lambda f, *a, **kw: f
    jarvis.visuals = MagicMock()
    jarvis.visuals.apply_effects.side_effect = lambda f, *a, **kw: f
    jarvis.perf_monitor = MagicMock()
    jarvis.perf_monitor.fps = 30.0
    jarvis.system_controller = MagicMock()
    jarvis.voice_assistant = MagicMock()
    jarvis.voice_assistant.enabled = True
    jarvis.voice_assistant.is_listening = False
    jarvis.voice_assistant.recognizer = MagicMock()
    jarvis.voice_assistant.microphone = MagicMock()
    jarvis.voice_assistant.listen_for_command.side_effect = lambda *a, **k: (time.sleep(0.05) or None)

    ai_chat = AIChatModule.__new__(AIChatModule)
    ai_chat.logger = logging.getLogger("test_stage8_ai")
    ai_chat.conversation_history = []
    ai_chat.max_history = 20
    ai_chat.knowledge_base = AIChatModule._init_knowledge_base(ai_chat)
    ai_chat.jokes = []
    ai_chat.fun_facts = []
    ai_chat.ai_client = MagicMock()
    ai_chat.ai_client_available = True
    ai_chat.ai_client.chat.return_value = {"choices": [{"message": {"content": "Stage 8 AI reply"}}]}
    jarvis.ai_chat = ai_chat

    jarvis._tts_active = threading.Event()
    jarvis._tts_discard_window_active = False
    jarvis._tts_post_discard_seconds = 0.3
    jarvis._tts_last_completion_time = 0.0
    jarvis._audio_settling_seconds = 0.1
    return jarvis


def test_three_column_layout_and_bottom_middle_assistant_panel(qapp):
    dashboard = Dashboard()
    dashboard.show()
    qapp.processEvents()

    splitter = dashboard._main_splitter
    assert splitter.count() == 3

    # Column 0: Left -> JARVIS AI CHAT
    left_col = splitter.widget(0)
    assert isinstance(left_col, ChatHistoryWidget)
    assert left_col.findChild(JarvisAvatarWidget) is not None
    assert left_col._scroll_area is dashboard._chat_widget._scroll_area

    # Column 1: Middle -> LIVE CAMERA (top) + JARVIS AI ASSISTANT (bottom)
    mid_col = splitter.widget(1)
    assert mid_col is dashboard._middle_column
    mid_layout = mid_col.layout()
    assert mid_layout.indexOf(dashboard._camera_panel) == 0
    assert mid_layout.indexOf(dashboard._assistant_panel) == 1
    assert isinstance(dashboard._assistant_panel, AssistantPromptWidget)
    assert isinstance(dashboard._webcam_widget, WebcamWidget)
    assert dashboard._hud_overlay.parentWidget() is dashboard._camera_feed_container
    # Camera floating debug boxes (GESTURE: None / FPS: 30.0) removed while header FPS badge preserved
    assert len(dashboard._hud_overlay.scene().items()) == 0
    assert "FPS:" in dashboard._cam_fps_badge.text()

    # Assistant panel preserves Send + input + mode buttons, without removed Commands/Voice/Gesture/Files buttons
    assert not hasattr(dashboard, "_btn_commands")
    assert not hasattr(dashboard, "_btn_voice")
    assert not hasattr(dashboard, "_btn_gesture")
    assert not hasattr(dashboard, "_btn_files")
    assert not hasattr(dashboard._assistant_panel, "_btn_commands")
    assert not hasattr(dashboard._assistant_panel, "_btn_voice")
    assert not hasattr(dashboard._assistant_panel, "_btn_gesture")
    assert not hasattr(dashboard._assistant_panel, "_btn_files")
    assert set(dashboard._assistant_panel._mode_buttons.keys()) == {"chat", "think", "agent"}
    assert dashboard._assistant_panel._send_button.text() == "Send"
    assert dashboard._assistant_panel._input_edit.placeholderText() == "Ask JARVIS anything..."

    # Column 2: Right -> SYSTEM STATUS
    right_col = splitter.widget(2)
    assert right_col is dashboard._right_panel

    dashboard.stop()
    dashboard.close()


def test_core_controls_has_only_three_visible_switches_and_no_gesture_cards(qapp):
    dashboard = Dashboard()
    dashboard.show()
    qapp.processEvents()

    # Core Controls layout must display ONLY Camera visibly (Voice & Hand Tracking live in Assistant Panel)
    controls_layout = dashboard._toggle_group.widget().layout()
    visible_containers = [
        controls_layout.itemAt(i).widget().objectName()
        for i in range(controls_layout.count())
        if controls_layout.itemAt(i).widget() is not None
    ]
    assert visible_containers == [
        "toggle_container_Camera",
    ]
    assert dashboard._toggle_group._switch_widgets["Voice"].isHidden()
    assert dashboard._toggle_group._switch_widgets["Hand Tracking"].isHidden()
    assert dashboard._toggle_group._switch_widgets["Gesture Recognition"].isHidden()
    assert dashboard._toggle_group._switch_widgets["Cursor Control"].isHidden()

    # Duplicate right-side SUBSYSTEM STATUS card and old Gesture Controls cards must be absent
    all_label_texts = {lbl.text() for lbl in dashboard.findChildren(QLabel)}
    assert "SUBSYSTEM STATUS" not in all_label_texts
    assert "CAMERA & TELEMETRY" in all_label_texts
    assert "NOTIFICATIONS" in all_label_texts
    assert "CORE CONTROLS" in all_label_texts
    for removed_text in ("Swipe Left/Right", "Swipe Up/Down", "Pinch", "Swipe + Pinch", "Gesture Controls"):
        assert removed_text not in all_label_texts

    dashboard.stop()
    dashboard.close()


def test_hand_tracking_master_switch_and_status_indicators(qapp):
    jarvis = make_stage8_jarvis()
    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.show()
    qapp.processEvents()

    ht_cb = dashboard._toggle_group._checkboxes["Hand Tracking"]
    ht_cb.setChecked(True)
    qapp.processEvents()

    assert jarvis.hand_tracking_enabled is True
    assert jarvis.gesture_recognition_enabled is True
    assert jarvis.cursor_control_enabled is True
    assert jarvis.scroll_control_enabled is True
    assert jarvis.cursor_controller.cursor_enabled is True
    assert jarvis.cursor_controller.cursor_active is True
    assert dashboard.subsystem_state.gesture_recognition_enabled is True
    assert dashboard.subsystem_state.cursor_control_enabled is True

    # Turn OFF via Core Controls Hand Tracking switch -> stops full hand pipeline, preserves Camera & Voice
    ht_cb.setChecked(False)
    qapp.processEvents()

    assert jarvis.hand_tracking_enabled is False
    assert jarvis.gesture_recognition_enabled is False
    assert jarvis.cursor_control_enabled is False
    assert jarvis.scroll_control_enabled is False
    assert jarvis.cursor_controller.cursor_enabled is False
    assert dashboard.subsystem_state.gesture_recognition_enabled is False
    assert dashboard.subsystem_state.cursor_control_enabled is False
    assert dashboard.camera_enabled is True
    assert dashboard.voice_enabled is False

    dashboard.stop()
    dashboard.close()


def test_camera_voice_switches_and_no_duplicate_camera_or_threads(qapp):
    jarvis = make_stage8_jarvis()
    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    # Camera switch pauses/resumes display cleanly without extra cameras
    dashboard._toggle_group._checkboxes["Camera"].setChecked(False)
    qapp.processEvents()
    assert dashboard.camera_enabled is False
    assert "PAUSED" in dashboard._status_display.text()

    dashboard._toggle_group._checkboxes["Camera"].setChecked(True)
    qapp.processEvents()
    assert dashboard.camera_enabled is True

    # Voice toggles cleanly via Microphone / backend hook
    dashboard._toggle_group._checkboxes["Voice"].setChecked(True)
    qapp.processEvents()
    assert jarvis.voice_enabled is True
    assert dashboard._toggle_group.is_enabled("Voice") is True

    dashboard._toggle_group._checkboxes["Voice"].setChecked(False)
    qapp.processEvents()
    assert jarvis.voice_enabled is False

    # Single VideoCapture and no duplicate background threads across repeated start_background calls
    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True
    frame = np.zeros((240, 320, 3), dtype=np.uint8)
    reads = {"n": 0}

    def fake_read():
        reads["n"] += 1
        if reads["n"] <= 3:
            return True, frame.copy()
        jarvis.running = False
        return False, None

    mock_cap.read.side_effect = fake_read

    with patch("main.cv2.VideoCapture", return_value=mock_cap) as vc_cls, \
         patch("main.cv2.flip", side_effect=lambda f, c: f):
        jarvis.start_background(speak_greeting=False)
        vt1 = jarvis._video_thread
        gt1 = jarvis._greeting_thread
        jarvis.start_background(speak_greeting=False)
        assert jarvis._video_thread is vt1
        assert jarvis._greeting_thread is gt1

        deadline = time.monotonic() + 2.0
        while jarvis._video_thread.is_alive() and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.01)

    jarvis.shutdown()
    vc_cls.assert_called_once_with(0)
    dashboard.stop()
    dashboard.close()


def test_redesigned_dashboard_ai_chat_and_action_buttons(qapp):
    jarvis = make_stage8_jarvis()
    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.show()
    qapp.processEvents()

    # Turn Voice OFF, then send typed prompt from Bottom-Middle input -> displays in Left Column chat
    dashboard.voice_enabled = False
    dashboard._chat_widget._input_edit.setPlainText("Status report")
    dashboard._assistant_panel._send_button.click()
    assert wait_until(qapp, lambda: len(dashboard._chat_widget.messages) == 2)

    user_msg = dashboard._chat_widget.messages[0]
    ai_msg = dashboard._chat_widget.messages[1]
    assert user_msg["role"] == "user" and user_msg["alignment"] == "right"
    assert ai_msg["role"] == "assistant" and ai_msg["alignment"] == "left"
    assert ai_msg["content"] == "Stage 8 AI reply"
    assert jarvis.voice_enabled is False

    dashboard.stop()
    dashboard.close()
