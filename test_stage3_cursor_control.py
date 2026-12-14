#!/usr/bin/env python3
"""
Stage 3 / Hand-Controlled Mouse Movement Tests
==============================================
Verifies the full pipeline:
Camera -> HandTracker -> GestureRecognizer -> CursorController -> PyAutoGUI moveTo,
plus dashboard toggle coordination, immediate stop on OFF, permission diagnostics,
and single-thread / single-camera guarantees.
"""

import os
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cursor_controller import CursorController, check_macos_accessibility_permission
from gesture_recognition import GestureRecognizer, GestureType
from gui.dashboard import Dashboard
from hand_tracking import HandTracker
from jarvis_visuals import JarvisVisuals
from main import JARVISAISystem, JARVISSignals
from ui_holographic_overlay import HolographicUI


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_point_hand_data(index_x: float, index_y: float):
    """Build normalized hand_data representing a POINT gesture (only index extended)."""
    landmarks = [(0.5, 0.7, 0.0) for _ in range(21)]
    landmarks[HandTracker.THUMB_TIP] = (0.45, 0.65, 0.0)
    landmarks[HandTracker.PINKY_MCP] = (0.48, 0.68, 0.0)
    landmarks[HandTracker.INDEX_TIP] = (index_x, index_y, 0.0)
    return {
        "hands_detected": 1,
        "landmarks": [landmarks],
        "handedness": ["Right"],
        "bounding_boxes": [(100, 100, 150, 150)],
        "finger_states": [{
            "thumb": False,
            "index": True,
            "middle": False,
            "ring": False,
            "pinky": False,
        }],
    }


def _make_cursor_pipeline_jarvis():
    jarvis = JARVISAISystem.__new__(JARVISAISystem)
    jarvis.logger = MagicMock()
    jarvis.running = False
    jarvis.chat_mode_active = False
    jarvis._subsystem_lock = threading.RLock()
    jarvis._hand_tracking_enabled = True
    jarvis._gesture_recognition_enabled = True
    jarvis._cursor_control_enabled = True
    jarvis._clear_tracking_pending = False
    jarvis.signals = JARVISSignals()
    jarvis._video_thread = None
    jarvis._gesture_thread = None
    jarvis._voice_thread = None
    jarvis._greeting_thread = None

    jarvis.perf_monitor = MagicMock()
    jarvis.perf_monitor.fps = 30.0
    jarvis.voice_assistant = MagicMock()
    jarvis.voice_assistant.is_listening = False

    tracker = MagicMock()
    tracker.detected_hands = []
    tracker.THUMB_TIP = HandTracker.THUMB_TIP
    tracker.INDEX_TIP = HandTracker.INDEX_TIP
    tracker.draw_landmarks.side_effect = lambda f, hd: HandTracker.draw_landmarks(tracker, f, hd)
    jarvis.hand_tracker = tracker

    recognizer = GestureRecognizer.__new__(GestureRecognizer)
    recognizer.logger = MagicMock()
    recognizer.last_gesture = GestureType.NONE
    recognizer.locked_gesture = GestureType.NONE
    recognizer.stable_frames = 0
    recognizer.required_frames = 3
    recognizer.recognize = MagicMock(wraps=recognizer.recognize)
    jarvis.gesture_recognizer = recognizer

    with patch("cursor_controller.pyautogui.size", return_value=(1600, 1000)), \
         patch("cursor_controller.check_macos_accessibility_permission", return_value=(True, "ok")):
        cursor = CursorController()
    cursor.logger = MagicMock()
    cursor.update = MagicMock(wraps=cursor.update)
    jarvis.cursor_controller = cursor

    jarvis.holo_ui = HolographicUI()
    jarvis.holo_ui.show_hud = False
    jarvis.visuals = JarvisVisuals()
    jarvis.visuals.show_rings = False
    jarvis.visuals.show_particles = False

    jarvis._speak_and_wait = MagicMock(return_value=True)
    jarvis._voice_loop = MagicMock()
    return jarvis


def test_full_pipeline_moves_macos_pointer_when_hand_tracking_enabled(qapp):
    """Turning ONLY Hand Tracking ON enables all 3 switches and runs HandTracker -> GestureRecognizer -> CursorController -> pyautogui.moveTo."""
    jarvis = _make_cursor_pipeline_jarvis()
    hand_sequence = [
        _make_point_hand_data(0.75, 0.25),
        _make_point_hand_data(0.75, 0.25),
        _make_point_hand_data(0.75, 0.25),
        _make_point_hand_data(0.80, 0.20),
        _make_point_hand_data(0.85, 0.20),
    ]
    seq_idx = {"i": 0}

    def next_hand(frame):
        idx = min(seq_idx["i"], len(hand_sequence) - 1)
        seq_idx["i"] += 1
        return hand_sequence[idx]

    jarvis.hand_tracker.process_frame.side_effect = next_hand

    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    # Turn ONLY Hand Tracking ON -> auto-enables Gesture Recognition & Cursor Control visually and in backend
    ht_cb = dashboard._toggle_group._checkboxes["Hand Tracking"]
    ht_cb.setChecked(True)
    qapp.processEvents()

    assert jarvis.hand_tracking_enabled is True
    assert jarvis.gesture_recognition_enabled is True
    assert jarvis.cursor_control_enabled is True
    assert jarvis.cursor_controller.cursor_enabled is True
    assert jarvis.cursor_controller.cursor_active is True
    assert dashboard._toggle_group.is_enabled("Hand Tracking") is True
    assert dashboard._toggle_group.is_enabled("Gesture Recognition") is True
    assert dashboard._toggle_group.is_enabled("Cursor Control") is True
    assert dashboard._toggle_group._checkboxes["Hand Tracking"]._status_label.text() == "ON"
    assert dashboard._toggle_group._checkboxes["Gesture Recognition"]._status_label.text() == "ON"
    assert dashboard._toggle_group._checkboxes["Cursor Control"]._status_label.text() == "ON"

    raw_frame = np.zeros((240, 320, 3), dtype=np.uint8)
    calls = {"n": 0}
    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True

    def fake_read():
        calls["n"] += 1
        if calls["n"] <= len(hand_sequence):
            return True, raw_frame.copy()
        jarvis.running = False
        return False, None

    mock_cap.read.side_effect = fake_read

    with patch("main.cv2.VideoCapture", return_value=mock_cap) as vc_cls, \
         patch("main.cv2.flip", side_effect=lambda f, c: f), \
         patch("main.cv2.imshow"), \
         patch("cursor_controller.pyautogui.moveTo") as mock_move_to:
        jarvis.start_background(speak_greeting=False)
        deadline = time.time() + 3.0
        while jarvis._video_thread is not None and jarvis._video_thread.is_alive() and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.01)
        for _ in range(10):
            qapp.processEvents()
            time.sleep(0.01)

    jarvis.shutdown()
    vc_cls.assert_called_once_with(0)

    # First 2 frames build stability, frames 3..5 emit POINT and call moveTo
    assert mock_move_to.call_count == 3
    moved_x, moved_y = mock_move_to.call_args_list[-1].args
    # Started at center (800, 500); target is right/up (~1360, ~200)
    assert moved_x > 800
    assert moved_y < 500

    loop_logs = [str(c) for c in jarvis.logger.info.call_args_list if "[DIAG][Loop]" in str(c)]
    assert any(
        "ht_enabled=True, gr_enabled=True, cc_enabled=True" in s
        and "gestures=['point']" in s
        and "point_coords=[(0.75, 0.25)]" in s
        for s in loop_logs
    )

    cursor_logs = [str(c) for c in jarvis.cursor_controller.logger.info.call_args_list if "[DIAG][Cursor]" in str(c)]
    assert any(
        "cursor_enabled=True" in s
        and "cursor_active=True" in s
        and "hand_coords=" in s
        and "screen_coords=" in s
        and "move_executed=True" in s
        for s in cursor_logs
    )
    dashboard.close()


def test_dashboard_switch_coordination_and_immediate_stop(qapp):
    """Turning OFF Cursor, Gesture, or Hand Tracking immediately stops downstream processing."""
    jarvis = _make_cursor_pipeline_jarvis()
    jarvis.hand_tracker.process_frame.return_value = _make_point_hand_data(0.75, 0.25)

    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    ht_cb = dashboard._toggle_group._checkboxes["Hand Tracking"]
    gr_cb = dashboard._toggle_group._checkboxes["Gesture Recognition"]
    cc_cb = dashboard._toggle_group._checkboxes["Cursor Control"]

    # 1. Gesture Recognition ON auto-enables Hand Tracking, leaves Cursor OFF
    gr_cb.setChecked(True)
    qapp.processEvents()
    assert ht_cb.isChecked() is True
    assert cc_cb.isChecked() is False
    assert jarvis.hand_tracking_enabled is True
    assert jarvis.gesture_recognition_enabled is True
    assert jarvis.cursor_control_enabled is False

    # 2. Cursor Control ON enables mouse movement
    cc_cb.setChecked(True)
    qapp.processEvents()
    assert jarvis.cursor_control_enabled is True

    # 3. Turning Cursor Control OFF stops cursor immediately, keeps Hand & Gesture ON
    cc_cb.setChecked(False)
    qapp.processEvents()
    assert jarvis.cursor_control_enabled is False
    assert jarvis.cursor_controller.cursor_enabled is False
    assert jarvis.cursor_controller.cursor_active is False
    assert jarvis.hand_tracking_enabled is True
    assert jarvis.gesture_recognition_enabled is True

    # 4. Turning Hand Tracking OFF stops Gesture & Cursor as well
    cc_cb.setChecked(True)
    qapp.processEvents()
    ht_cb.setChecked(False)
    qapp.processEvents()
    assert jarvis.hand_tracking_enabled is False
    assert jarvis.gesture_recognition_enabled is False
    assert jarvis.cursor_control_enabled is False
    assert gr_cb.isChecked() is False
    assert cc_cb.isChecked() is False
    dashboard.close()


def test_no_move_to_when_cursor_control_off_and_no_duplicate_threads(qapp):
    """When Cursor Control is OFF, moveTo is never called; repeated start_background spawns no duplicates."""
    jarvis = _make_cursor_pipeline_jarvis()
    jarvis.hand_tracker.process_frame.return_value = _make_point_hand_data(0.8, 0.2)

    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    dashboard._toggle_group._checkboxes["Gesture Recognition"].setChecked(True)
    qapp.processEvents()
    assert jarvis.cursor_control_enabled is False

    raw_frame = np.zeros((240, 320, 3), dtype=np.uint8)
    calls = {"n": 0}
    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True

    def fake_read():
        calls["n"] += 1
        if calls["n"] <= 5:
            return True, raw_frame.copy()
        jarvis.running = False
        return False, None

    mock_cap.read.side_effect = fake_read

    with patch("main.cv2.VideoCapture", return_value=mock_cap) as vc_cls, \
         patch("main.cv2.flip", side_effect=lambda f, c: f), \
         patch("main.cv2.imshow"), \
         patch("cursor_controller.pyautogui.moveTo") as mock_move_to:
        jarvis.start_background(speak_greeting=False)
        first_vt = jarvis._video_thread
        jarvis.start_background(speak_greeting=False)
        assert jarvis._video_thread is first_vt

        deadline = time.time() + 3.0
        while jarvis._video_thread is not None and jarvis._video_thread.is_alive() and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.01)

    jarvis.shutdown()
    vc_cls.assert_called_once_with(0)
    mock_move_to.assert_not_called()
    assert jarvis.gesture_recognizer.recognize.call_count == 5
    assert jarvis.cursor_controller.cursor_enabled is False
    dashboard.close()


def test_macos_accessibility_permission_diagnostic():
    granted, detail = check_macos_accessibility_permission()
    assert isinstance(detail, str)
    assert granted in (True, False, None)
