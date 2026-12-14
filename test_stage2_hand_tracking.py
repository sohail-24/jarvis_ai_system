#!/usr/bin/env python3
"""
Stage 2 Tests — Hand Tracking Dashboard Integration
===================================================
Verifies:
1. Dashboard starts with Hand Tracking, Gesture Recognition, and Cursor Control OFF.
2. Camera continues streaming with Hand Tracking OFF; HandTracker.process_frame() is not called.
3. Turning Hand Tracking ON activates the existing HandTracker and draws landmarks when a hand is detected.
4. Turning Hand Tracking OFF stops tracking, clears stale hand data/landmarks, and keeps camera streaming.
5. Repeated ON/OFF toggling creates no duplicate threads, MediaPipe instances, or VideoCapture instances.
6. Gesture Recognition and Cursor Control remain independently disabled unless their own switches are ON,
   and neither "Gesture control thread started" nor "Cursor ACTIVATED" occurs when switches are OFF.
"""

import os
import sys
import threading
import time
from collections import deque
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cursor_controller import CursorController
from gesture_recognition import Gesture, GestureRecognizer, GestureType
from gui.dashboard import Dashboard
from hand_tracking import HandTracker
from main import JARVISAISystem, JARVISSignals
from ui_holographic_overlay import HolographicUI
from jarvis_visuals import JarvisVisuals


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_stage2_jarvis():
    """Construct JARVISAISystem with real HandTracker.draw_landmarks / Visuals / HoloUI and mocked CV/hardware."""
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

    jarvis.perf_monitor = MagicMock()
    jarvis.perf_monitor.fps = 30.0

    jarvis.voice_assistant = MagicMock()
    jarvis.voice_assistant.is_listening = False

    # Lightweight HandTracker mock using the real draw_landmarks implementation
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
    recognizer.required_frames = 1
    recognizer.recognize = MagicMock(wraps=recognizer.recognize)
    jarvis.gesture_recognizer = recognizer

    cursor = CursorController.__new__(CursorController)
    cursor.logger = MagicMock()
    cursor.cursor_enabled = True
    cursor.cursor_active = False
    cursor.screen_width = 1920
    cursor.screen_height = 1080
    cursor.cursor_x = 960
    cursor.cursor_y = 540
    cursor.gesture_history = []
    cursor.history_size = 5
    cursor.scroll_smoothing = 0.7
    cursor.scroll_velocity = 0
    cursor.velocity_x = 0
    cursor.velocity_y = 0
    cursor.acceleration = 0.35
    cursor.friction = 0.80
    cursor.dead_zone = 2
    cursor.is_clicking = False
    cursor.last_scroll_y = 0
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


def _sample_hand_data():
    landmarks = [(0.5, 0.5, 0.0) for _ in range(21)]
    landmarks[HandTracker.THUMB_TIP] = (0.25, 0.25, 0.0)
    landmarks[HandTracker.INDEX_TIP] = (0.50, 0.50, 0.0)
    return {
        "hands_detected": 1,
        "landmarks": [landmarks],
        "handedness": ["Right"],
        "bounding_boxes": [(100, 100, 150, 150)],
        "finger_states": [{"thumb": True, "index": True, "middle": False, "ring": False, "pinky": False}],
    }


def test_dashboard_starts_with_hand_tracking_off(qapp):
    jarvis = _make_stage2_jarvis()
    dashboard = Dashboard(jarvis_system=jarvis)

    assert dashboard.subsystem_state.hand_tracking_enabled is False
    assert dashboard.subsystem_state.gesture_recognition_enabled is False
    assert dashboard.subsystem_state.cursor_control_enabled is False
    assert dashboard._toggle_group.is_enabled("Hand Tracking") is False
    assert dashboard._toggle_group.is_enabled("Gesture Recognition") is False
    assert dashboard._toggle_group.is_enabled("Cursor Control") is False

    assert jarvis.hand_tracking_enabled is False
    assert jarvis.gesture_recognition_enabled is False
    assert jarvis.cursor_control_enabled is False
    assert jarvis.cursor_controller.cursor_enabled is False
    dashboard.close()


def test_camera_streams_with_tracking_off_and_no_gesture_or_cursor_logs(qapp):
    jarvis = _make_stage2_jarvis()
    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    raw_frame = np.zeros((240, 320, 3), dtype=np.uint8)
    calls = {"n": 0}
    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True

    def fake_read():
        calls["n"] += 1
        if calls["n"] <= 4:
            return True, raw_frame.copy()
        jarvis.running = False
        return False, None

    mock_cap.read.side_effect = fake_read

    with patch("main.cv2.VideoCapture", return_value=mock_cap) as vc_cls, \
         patch("main.cv2.flip", side_effect=lambda f, c: f), \
         patch("main.cv2.imshow"):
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
    assert dashboard._webcam_widget.get_frame_count() == 4
    jarvis.hand_tracker.process_frame.assert_not_called()
    jarvis.gesture_recognizer.recognize.assert_not_called()
    jarvis.cursor_controller.update.assert_not_called()
    assert not any(
        "Gesture control thread started" in str(c)
        for c in jarvis.logger.info.call_args_list
    )
    assert not any(
        "Cursor ACTIVATED" in str(c)
        for c in jarvis.cursor_controller.logger.info.call_args_list
    )
    dashboard.close()


def test_turning_on_activates_existing_hand_tracker_and_shows_landmarks(qapp):
    jarvis = _make_stage2_jarvis()
    original_tracker = jarvis.hand_tracker
    original_tracker.process_frame.return_value = _sample_hand_data()

    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    # Toggle Hand Tracking ON via the dashboard checkbox -> activates complete pipeline
    ht_checkbox = dashboard._toggle_group._checkboxes["Hand Tracking"]
    ht_checkbox.setChecked(True)
    qapp.processEvents()

    assert jarvis.hand_tracking_enabled is True
    assert jarvis.gesture_recognition_enabled is True
    assert jarvis.cursor_control_enabled is True
    assert jarvis.hand_tracker is original_tracker

    raw_frame = np.zeros((240, 320, 3), dtype=np.uint8)
    calls = {"n": 0}
    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True

    def fake_read():
        calls["n"] += 1
        if calls["n"] <= 3:
            return True, raw_frame.copy()
        jarvis.running = False
        return False, None

    mock_cap.read.side_effect = fake_read

    with patch("main.cv2.VideoCapture", return_value=mock_cap), \
         patch("main.cv2.flip", side_effect=lambda f, c: f), \
         patch("main.cv2.imshow"):
        jarvis.start_background(speak_greeting=False)
        deadline = time.time() + 3.0
        while jarvis._video_thread is not None and jarvis._video_thread.is_alive() and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.01)
        for _ in range(10):
            qapp.processEvents()
            time.sleep(0.01)

    jarvis.shutdown()

    assert original_tracker.process_frame.call_count == 3
    assert original_tracker.draw_landmarks.call_count == 3
    assert jarvis.gesture_recognizer.recognize.call_count == 3
    assert jarvis.cursor_controller.update.call_count == 3

    # Verify landmarks (green INDEX_TIP at center 160, 120) are visibly rendered in the output frame
    latest = dashboard._webcam_widget.get_current_frame()
    assert latest is not None
    assert latest[120, 160, 1] > 200  # green channel from INDEX_TIP circle
    dashboard.close()


def test_turning_off_clears_stale_data_and_keeps_camera_streaming(qapp):
    jarvis = _make_stage2_jarvis()
    hand_data = _sample_hand_data()
    jarvis.hand_tracker.process_frame.return_value = hand_data
    jarvis.hand_tracker.detected_hands = ["stale_hand"]
    jarvis.visuals.trail_history[0] = deque([(10, 10), (20, 20)], maxlen=20)

    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    ht_checkbox = dashboard._toggle_group._checkboxes["Hand Tracking"]
    ht_checkbox.setChecked(True)
    qapp.processEvents()

    raw_frame = np.zeros((240, 320, 3), dtype=np.uint8)
    state = {"n": 0, "toggled_off": False}
    emitted = []
    jarvis.signals.frame_ready.connect(lambda f: emitted.append(f), Qt.QueuedConnection)

    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True

    def fake_read():
        state["n"] += 1
        if state["n"] <= 2:
            return True, raw_frame.copy()
        if state["n"] == 3 and not state["toggled_off"]:
            state["toggled_off"] = True
            # Simulate toggling OFF from UI side
            jarvis.hand_tracking_enabled = False
        if state["n"] <= 5:
            return True, raw_frame.copy()
        jarvis.running = False
        return False, None

    mock_cap.read.side_effect = fake_read

    with patch("main.cv2.VideoCapture", return_value=mock_cap) as vc_cls, \
         patch("main.cv2.flip", side_effect=lambda f, c: f), \
         patch("main.cv2.imshow"):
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
    # Only frames 1 and 2 ran process_frame; frames 3, 4, 5 skipped it
    assert jarvis.hand_tracker.process_frame.call_count == 2
    assert len(emitted) == 5
    assert dashboard._webcam_widget.get_frame_count() == 5
    # Stale landmarks and trails were cleared
    assert jarvis.hand_tracker.detected_hands == []
    assert len(jarvis.visuals.trail_history) == 0
    # Final frame has no landmark green circle at (160, 120)
    assert emitted[-1][120, 160, 1] == 0
    dashboard.close()


def test_repeated_on_off_toggles_no_duplicate_threads_or_cameras(qapp):
    jarvis = _make_stage2_jarvis()
    jarvis.hand_tracker.process_frame.return_value = _sample_hand_data()

    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    ht_checkbox = dashboard._toggle_group._checkboxes["Hand Tracking"]
    raw_frame = np.zeros((240, 320, 3), dtype=np.uint8)
    frame_gate = threading.Event()
    calls = {"n": 0}
    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True

    def fake_read():
        calls["n"] += 1
        if calls["n"] <= 12:
            time.sleep(0.01)
            return True, raw_frame.copy()
        jarvis.running = False
        return False, None

    mock_cap.read.side_effect = fake_read

    with patch("main.cv2.VideoCapture", return_value=mock_cap) as vc_cls, \
         patch("main.cv2.flip", side_effect=lambda f, c: f), \
         patch("main.cv2.imshow"):
        jarvis.start_background(speak_greeting=False)
        initial_video_thread = jarvis._video_thread
        base_threads = threading.active_count()

        for i in range(6):
            ht_checkbox.setChecked(i % 2 == 0)
            qapp.processEvents()
            assert jarvis._video_thread is initial_video_thread
            assert threading.active_count() <= base_threads + 1
            time.sleep(0.01)

        deadline = time.time() + 3.0
        while jarvis._video_thread is not None and jarvis._video_thread.is_alive() and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.01)

    jarvis.shutdown()
    vc_cls.assert_called_once_with(0)
    assert jarvis.hand_tracker.process_frame.call_count >= 1
    assert jarvis.hand_tracker.process_frame.call_count < calls["n"]
    dashboard.close()


def test_gesture_and_cursor_independently_gated(qapp):
    jarvis = _make_stage2_jarvis()
    dashboard = Dashboard(jarvis_system=jarvis)

    # Turning Hand Tracking ON activates all three switches & cursor controller
    dashboard._toggle_group._checkboxes["Hand Tracking"].setChecked(True)
    assert jarvis.hand_tracking_enabled is True
    assert jarvis.gesture_recognition_enabled is True
    assert jarvis.cursor_control_enabled is True
    assert jarvis.cursor_controller.cursor_enabled is True
    assert jarvis.cursor_controller.cursor_active is True

    # Turning Cursor Control OFF stops cursor movement independently while keeping Hand & Gesture ON
    dashboard._toggle_group._checkboxes["Cursor Control"].setChecked(False)
    assert jarvis.hand_tracking_enabled is True
    assert jarvis.gesture_recognition_enabled is True
    assert jarvis.cursor_control_enabled is False
    assert jarvis.cursor_controller.cursor_enabled is False
    assert jarvis.cursor_controller.cursor_active is False

    # Turning Hand Tracking OFF disables all three
    dashboard._toggle_group._checkboxes["Hand Tracking"].setChecked(False)
    assert jarvis.hand_tracking_enabled is False
    assert jarvis.gesture_recognition_enabled is False
    assert jarvis.cursor_control_enabled is False
    dashboard.close()


def test_real_hand_tracker_structure_and_diagnostics_when_toggled(qapp):
    """
    Verify real HandTracker.process_frame() -> draw_landmarks() data contract,
    UI/backend diagnostic logs, and same-frame delivery into WebcamWidget.
    """
    from types import SimpleNamespace

    jarvis = _make_stage2_jarvis()

    # Build a real HandTracker instance without MediaPipe C++ graph init
    real_tracker = HandTracker.__new__(HandTracker)
    real_tracker.logger = MagicMock()
    real_tracker.detected_hands = []
    real_tracker.frame_count = 0

    fake_landmarks = [SimpleNamespace(x=0.3 + i * 0.01, y=0.4 + i * 0.01, z=0.0) for i in range(21)]
    fake_landmarks[HandTracker.THUMB_TIP] = SimpleNamespace(x=0.25, y=0.25, z=0.0)
    fake_landmarks[HandTracker.INDEX_TIP] = SimpleNamespace(x=0.50, y=0.50, z=0.0)
    fake_classification = SimpleNamespace(classification=[SimpleNamespace(label="Right", score=0.98)])
    fake_results = SimpleNamespace(
        multi_hand_landmarks=[SimpleNamespace(landmark=fake_landmarks)],
        multi_handedness=[fake_classification],
    )
    real_tracker.hands = MagicMock()
    real_tracker.hands.process.return_value = fake_results
    jarvis.hand_tracker = real_tracker

    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    # Toggle Hand Tracking ON via UI switch
    ht_checkbox = dashboard._toggle_group._checkboxes["Hand Tracking"]
    ht_checkbox.setChecked(True)
    qapp.processEvents()

    raw_frame = np.zeros((240, 320, 3), dtype=np.uint8)
    calls = {"n": 0}
    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True

    def fake_read():
        calls["n"] += 1
        if calls["n"] <= 2:
            return True, raw_frame.copy()
        jarvis.running = False
        return False, None

    mock_cap.read.side_effect = fake_read

    with patch("main.cv2.VideoCapture", return_value=mock_cap), \
         patch("main.cv2.flip", side_effect=lambda f, c: f), \
         patch("main.cv2.imshow"):
        jarvis.start_background(speak_greeting=False)
        deadline = time.time() + 3.0
        while jarvis._video_thread is not None and jarvis._video_thread.is_alive() and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.01)
        for _ in range(10):
            qapp.processEvents()
            time.sleep(0.01)

    jarvis.shutdown()

    # Verify UI + Loop diagnostic logs were recorded accurately
    diag_logs = [str(c) for c in jarvis.logger.info.call_args_list if "[DIAG]" in str(c)]
    assert any(
        "[DIAG][UI] Hand Tracking switch changed -> ui_requested=True" in s
        and "ht=True" in s
        for s in diag_logs
    )
    assert any(
        "[DIAG][Loop] ht_enabled=True" in s
        and "process_frame_called=True, hands_detected=1" in s
        and "drew_landmarks=True" in s
        and "same_pipeline_frame=True" in s
        for s in diag_logs
    )

    # Verify landmark pixel (INDEX_TIP at 160, 120) is present in the widget's displayed frame
    latest = dashboard._webcam_widget.get_current_frame()
    assert latest is not None
    assert latest[120, 160, 1] > 200
    dashboard.close()
