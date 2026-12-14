#!/usr/bin/env python3
"""
Stage 5 Tests — Controlled Two-Finger Vertical Scroll
=====================================================
Verifies:
1. Two-finger upward movement scrolls upward (positive pyautogui.scroll).
2. Two-finger downward movement scrolls downward (negative pyautogui.scroll).
3. Stationary hand does not scroll continuously.
4. Small landmark jitter within dead zone does not scroll.
5. Losing the hand / switching gestures resets the scroll baseline without jumps.
6. Supports both Left and Right hands and limits scroll speed.
7. POINT still moves the mouse and does not scroll; scroll and cursor gates are independent.
8. Disabling Hand Tracking immediately stops scrolling and tracking while camera keeps streaming.
"""

import os
import sys
import threading
import time
from unittest.mock import MagicMock, patch

import mediapipe as mp
import numpy as np
import pytest
from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cursor_controller import CursorController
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


def _make_cursor():
    with patch("cursor_controller.pyautogui.size", return_value=(1600, 1000)), \
         patch("cursor_controller.check_macos_accessibility_permission", return_value=(True, "ok")):
        cursor = CursorController()
    cursor.logger = MagicMock()
    cursor.cursor_enabled = True
    cursor.cursor_active = True
    cursor.scroll_enabled = True
    return cursor


def _two_finger_hand_data(y_pos: float, handedness: str = "Right"):
    landmarks = [(0.5, 0.7, 0.0) for _ in range(21)]
    landmarks[HandTracker.THUMB_TIP] = (0.45, 0.65, 0.0)
    landmarks[HandTracker.INDEX_TIP] = (0.48, y_pos, 0.0)
    landmarks[HandTracker.MIDDLE_TIP] = (0.52, y_pos, 0.0)
    return {
        "hands_detected": 1,
        "landmarks": [landmarks],
        "handedness": [handedness],
        "bounding_boxes": [(100, 100, 150, 150)],
        "finger_states": [{
            "thumb": False,
            "index": True,
            "middle": True,
            "ring": False,
            "pinky": False,
        }],
    }


def _point_hand_data(x_pos: float, y_pos: float, handedness: str = "Right"):
    landmarks = [(0.5, 0.7, 0.0) for _ in range(21)]
    landmarks[HandTracker.INDEX_TIP] = (x_pos, y_pos, 0.0)
    return {
        "hands_detected": 1,
        "landmarks": [landmarks],
        "handedness": [handedness],
        "bounding_boxes": [(100, 100, 150, 150)],
        "finger_states": [{
            "thumb": False,
            "index": True,
            "middle": False,
            "ring": False,
            "pinky": False,
        }],
    }


def _empty_hand_data():
    return {
        "hands_detected": 0,
        "landmarks": [],
        "handedness": [],
        "bounding_boxes": [],
        "finger_states": [],
    }


def test_two_finger_upward_movement_scrolls_upward():
    """Moving two fingers upward (decreasing y) triggers positive scroll without mouse moves/clicks."""
    recognizer = GestureRecognizer()
    cursor = _make_cursor()

    with patch("cursor_controller.pyautogui.scroll") as mock_scroll, \
         patch("cursor_controller.pyautogui.moveTo") as mock_move, \
         patch("cursor_controller.pyautogui.click") as mock_click:
        # 3 frames to lock TWO_FINGER at y=0.60, then upward moves (decreasing y)
        for y in (0.60, 0.60, 0.60, 0.52, 0.44):
            hd = _two_finger_hand_data(y, handedness="Right")
            gestures = recognizer.recognize(hd)
            cursor.update(gestures, hd)

        assert mock_scroll.call_count == 2
        for call_obj in mock_scroll.call_args_list:
            amount = call_obj.args[0]
            assert amount > 0
            assert abs(amount) <= cursor.max_scroll_speed
        mock_move.assert_not_called()
        mock_click.assert_not_called()


def test_two_finger_downward_movement_scrolls_downward_left_and_right_hands():
    """Moving two fingers downward (increasing y) triggers negative scroll for both Left and Right hands."""
    for hand_side in ("Left", "Right"):
        recognizer = GestureRecognizer()
        cursor = _make_cursor()

        with patch("cursor_controller.pyautogui.scroll") as mock_scroll, \
             patch("cursor_controller.pyautogui.moveTo") as mock_move, \
             patch("cursor_controller.pyautogui.click") as mock_click:
            for y in (0.30, 0.30, 0.30, 0.40, 0.55):
                hd = _two_finger_hand_data(y, handedness=hand_side)
                gestures = recognizer.recognize(hd)
                cursor.update(gestures, hd)

            assert mock_scroll.call_count == 2
            for call_obj in mock_scroll.call_args_list:
                amount = call_obj.args[0]
                assert amount < 0
                assert abs(amount) <= cursor.max_scroll_speed
            mock_move.assert_not_called()
            mock_click.assert_not_called()


def test_stationary_hand_and_small_jitter_do_not_scroll():
    """Holding two fingers stationary or with tiny jitter inside dead zone must not scroll."""
    recognizer = GestureRecognizer()
    cursor = _make_cursor()

    with patch("cursor_controller.pyautogui.scroll") as mock_scroll:
        # Establish baseline at 0.50, then stationary + micro-jitter (< 0.012 dead zone)
        for y in (0.50, 0.50, 0.50, 0.50, 0.503, 0.497, 0.502, 0.500):
            hd = _two_finger_hand_data(y)
            gestures = recognizer.recognize(hd)
            cursor.update(gestures, hd)

        mock_scroll.assert_not_called()


def test_losing_hand_resets_baseline_without_scroll_jump():
    """Losing the hand resets last_scroll_y so reappearing at a new y sets a fresh baseline."""
    recognizer = GestureRecognizer()
    cursor = _make_cursor()

    with patch("cursor_controller.pyautogui.scroll") as mock_scroll:
        # Lock at 0.30
        for y in (0.30, 0.30, 0.30):
            hd = _two_finger_hand_data(y)
            cursor.update(recognizer.recognize(hd), hd)
        assert cursor.last_scroll_y == pytest.approx(0.30)

        # Hand lost -> resets baseline
        empty = _empty_hand_data()
        cursor.update(recognizer.recognize(empty), empty)
        assert cursor.last_scroll_y is None
        assert cursor.scroll_velocity == 0.0

        # Reappears far away at 0.80 -> must NOT scroll on first locked frame
        for y in (0.80, 0.80, 0.80):
            hd = _two_finger_hand_data(y)
            cursor.update(recognizer.recognize(hd), hd)
        mock_scroll.assert_not_called()
        assert cursor.last_scroll_y == pytest.approx(0.80)


def test_point_moves_mouse_without_scrolling_and_gates_are_independent():
    """POINT moves mouse without scrolling; Cursor OFF allows scroll; Scroll OFF allows POINT."""
    recognizer = GestureRecognizer()
    cursor = _make_cursor()

    with patch("cursor_controller.pyautogui.moveTo") as mock_move, \
         patch("cursor_controller.pyautogui.scroll") as mock_scroll:
        # 1. POINT moves cursor and never scrolls
        for _ in range(3):
            hd = _point_hand_data(0.75, 0.25)
            cursor.update(recognizer.recognize(hd), hd)
        assert mock_move.call_count == 1
        mock_scroll.assert_not_called()

        # 2. Cursor OFF + Scroll ON: TWO_FINGER still scrolls, no moveTo
        mock_move.reset_mock()
        cursor.cursor_enabled = False
        cursor.cursor_active = False
        cursor.scroll_enabled = True
        for y in (0.60, 0.60, 0.60, 0.50):
            hd = _two_finger_hand_data(y)
            cursor.update(recognizer.recognize(hd), hd)
        assert mock_scroll.call_count == 1
        mock_move.assert_not_called()

        # 3. Cursor ON + Scroll OFF: POINT moves cursor, TWO_FINGER does not scroll
        mock_scroll.reset_mock()
        cursor.cursor_enabled = True
        cursor.cursor_active = True
        cursor.scroll_enabled = False
        for y in (0.50, 0.50, 0.50, 0.35):
            hd = _two_finger_hand_data(y)
            cursor.update(recognizer.recognize(hd), hd)
        mock_scroll.assert_not_called()

        for _ in range(3):
            hd = _point_hand_data(0.80, 0.20)
            cursor.update(recognizer.recognize(hd), hd)
        assert mock_move.call_count == 1


def test_disabling_hand_tracking_immediately_stops_scrolling(qapp):
    """Turning Hand Tracking OFF stops TWO_FINGER recognition and scrolling while camera keeps streaming."""
    jarvis = JARVISAISystem.__new__(JARVISAISystem)
    jarvis.logger = MagicMock()
    jarvis.running = False
    jarvis.chat_mode_active = False
    jarvis._subsystem_lock = threading.RLock()
    jarvis._hand_tracking_enabled = True
    jarvis._gesture_recognition_enabled = True
    jarvis._cursor_control_enabled = True
    jarvis._scroll_control_enabled = True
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

    y_seq = [0.60, 0.60, 0.60, 0.48, 0.36, 0.24]
    idx = {"i": 0}
    tracker = MagicMock()
    tracker.detected_hands = []
    tracker.THUMB_TIP = HandTracker.THUMB_TIP
    tracker.INDEX_TIP = HandTracker.INDEX_TIP
    tracker.FINGER_TIPS = HandTracker.FINGER_TIPS
    tracker.mp_hands = mp.solutions.hands
    tracker.process_frame.side_effect = lambda f: _two_finger_hand_data(y_seq[min(idx["i"], len(y_seq) - 1)])
    tracker.draw_landmarks.side_effect = lambda f, hd: HandTracker.draw_landmarks(tracker, f, hd)
    jarvis.hand_tracker = tracker

    jarvis.gesture_recognizer = GestureRecognizer()
    jarvis.cursor_controller = _make_cursor()
    jarvis.holo_ui = HolographicUI()
    jarvis.holo_ui.show_hud = False
    jarvis.visuals = JarvisVisuals()
    jarvis.visuals.show_rings = False
    jarvis.visuals.show_particles = False
    jarvis._speak_and_wait = MagicMock(return_value=True)
    jarvis._voice_loop = MagicMock()

    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    dashboard._toggle_group._checkboxes["Hand Tracking"].setChecked(True)
    qapp.processEvents()

    raw_frame = np.zeros((480, 640, 3), dtype=np.uint8)
    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True

    def fake_read():
        cur = idx["i"]
        if cur < len(y_seq):
            if cur == 4:
                # Turn Hand Tracking OFF before frames 5 and 6
                jarvis.hand_tracking_enabled = False
                jarvis.gesture_recognition_enabled = False
                jarvis.cursor_control_enabled = False
                jarvis.scroll_control_enabled = False
            idx["i"] += 1
            return True, raw_frame.copy()
        jarvis.running = False
        return False, None

    mock_cap.read.side_effect = fake_read

    with patch("main.cv2.VideoCapture", return_value=mock_cap) as vc_cls, \
         patch("main.cv2.flip", side_effect=lambda f, c: f), \
         patch("main.cv2.imshow"), \
         patch("cursor_controller.pyautogui.scroll") as mock_scroll:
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
    # Only frame 4 scrolled (frames 1-3 locked baseline, frames 5-6 had Hand Tracking OFF)
    assert mock_scroll.call_count == 1
    assert mock_scroll.call_args.args[0] > 0
    assert tracker.process_frame.call_count == 4
    assert dashboard._webcam_widget.get_frame_count() == 6
    assert jarvis.cursor_controller.last_scroll_y is None
    dashboard.close()
