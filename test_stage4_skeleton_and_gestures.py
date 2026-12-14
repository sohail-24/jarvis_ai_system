#!/usr/bin/env python3
"""
Stage 4 Tests — Full 21-Landmark Skeleton & Gesture Accuracy
============================================================
Verifies:
1. HandTracker.draw_landmarks() draws all 21 landmarks and all MediaPipe HAND_CONNECTIONS.
2. Fingertips and joints are rendered in distinct colors for both Left and Right hands.
3. Landmarks align accurately on the dashboard camera frame.
4. POINT gesture moves the cursor via CursorController -> pyautogui.moveTo.
5. Ordinary TWO_FINGER pose does NOT emit GestureType.TWO_FINGER / scroll_y and does NOT scroll.
6. Ambiguous poses do not move, scroll, or click.
7. Disabling Hand Tracking immediately stops tracking, gestures, and cursor actions while keeping camera streaming.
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
from gesture_recognition import Gesture, GestureRecognizer, GestureType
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


def _make_21_landmarks(offset_x: float = 0.0):
    """Build 21 well-separated normalized (0..1) landmarks for one hand."""
    coords = [
        (0.25, 0.80, 0.0),  # 0 WRIST
        (0.18, 0.72, 0.0),  # 1 THUMB_CMC
        (0.14, 0.62, 0.0),  # 2 THUMB_MCP
        (0.11, 0.52, 0.0),  # 3 THUMB_IP
        (0.08, 0.42, 0.0),  # 4 THUMB_TIP
        (0.20, 0.55, 0.0),  # 5 INDEX_MCP
        (0.20, 0.42, 0.0),  # 6 INDEX_PIP
        (0.20, 0.30, 0.0),  # 7 INDEX_DIP
        (0.20, 0.18, 0.0),  # 8 INDEX_TIP
        (0.26, 0.54, 0.0),  # 9 MIDDLE_MCP
        (0.27, 0.40, 0.0),  # 10 MIDDLE_PIP
        (0.28, 0.28, 0.0),  # 11 MIDDLE_DIP
        (0.29, 0.16, 0.0),  # 12 MIDDLE_TIP
        (0.32, 0.56, 0.0),  # 13 RING_MCP
        (0.34, 0.44, 0.0),  # 14 RING_PIP
        (0.35, 0.34, 0.0),  # 15 RING_DIP
        (0.36, 0.24, 0.0),  # 16 RING_TIP
        (0.38, 0.60, 0.0),  # 17 PINKY_MCP
        (0.41, 0.50, 0.0),  # 18 PINKY_PIP
        (0.43, 0.42, 0.0),  # 19 PINKY_DIP
        (0.45, 0.34, 0.0),  # 20 PINKY_TIP
    ]
    return [(x + offset_x, y, z) for (x, y, z) in coords]


def _make_cursor_controller():
    with patch("cursor_controller.pyautogui.size", return_value=(1600, 1000)), \
         patch("cursor_controller.check_macos_accessibility_permission", return_value=(True, "ok")):
        cursor = CursorController()
    cursor.logger = MagicMock()
    cursor.cursor_enabled = True
    cursor.cursor_active = True
    return cursor


def test_draw_landmarks_renders_all_21_points_and_connections_for_both_hands():
    """All 21 landmarks, distinct fingertip vs joint colors, and HAND_CONNECTIONS render for Left & Right hands."""
    tracker = HandTracker.__new__(HandTracker)
    tracker.mp_hands = mp.solutions.hands
    tracker.FINGER_TIPS = HandTracker.FINGER_TIPS

    left_lms = _make_21_landmarks(offset_x=0.0)
    right_lms = _make_21_landmarks(offset_x=0.45)

    hand_data = {
        "hands_detected": 2,
        "landmarks": [left_lms, right_lms],
        "handedness": ["Left", "Right"],
        "bounding_boxes": [(40, 60, 260, 320), (340, 60, 260, 320)],
        "finger_states": [],
    }

    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    output = tracker.draw_landmarks(frame, hand_data)

    # Input frame must remain untouched
    assert np.all(frame == 0)

    tip_set = set(HandTracker.FINGER_TIPS)
    h, w = frame.shape[:2]

    for hand_lms in (left_lms, right_lms):
        # Verify all 21 landmarks are drawn with distinct colors for fingertips vs joints
        for idx, (nx, ny, _) in enumerate(hand_lms):
            px, py = int(nx * w), int(ny * h)
            b, g, r = [int(v) for v in output[py, px]]
            if idx in tip_set:
                # Fingertip: bright green (0, 255, 0)
                assert g > 200 and r < 50 and b < 50, f"Fingertip {idx} unexpected BGR={(b, g, r)}"
            else:
                # Joint/wrist: orange (0, 165, 255)
                assert r > 200 and g > 100 and b < 50, f"Joint {idx} unexpected BGR={(b, g, r)}"

        # Verify connecting lines along HAND_CONNECTIONS (midpoint between connected nodes)
        for a, b_idx in mp.solutions.hands.HAND_CONNECTIONS:
            ax, ay = int(hand_lms[a][0] * w), int(hand_lms[a][1] * h)
            bx, by = int(hand_lms[b_idx][0] * w), int(hand_lms[b_idx][1] * h)
            mx, my = (ax + bx) // 2, (ay + by) // 2
            assert np.any(output[my, mx] > 0), f"Missing connection line for {(a, b_idx)}"


def test_ordinary_two_finger_pose_does_not_scroll_or_click():
    """Stationary two-finger pose and scroll_enabled=False must NOT scroll, move, or click."""
    recognizer = GestureRecognizer()
    cursor = _make_cursor_controller()

    lms = _make_21_landmarks()
    lms[HandTracker.INDEX_TIP] = (0.20, 0.25, 0.0)
    lms[HandTracker.MIDDLE_TIP] = (0.32, 0.25, 0.0)

    hand_data = {
        "hands_detected": 1,
        "landmarks": [lms],
        "handedness": ["Right"],
        "bounding_boxes": [(40, 60, 260, 320)],
        "finger_states": [{
            "thumb": False,
            "index": True,
            "middle": True,
            "ring": False,
            "pinky": False,
        }],
    }

    with patch("cursor_controller.pyautogui.scroll") as mock_scroll, \
         patch("cursor_controller.pyautogui.moveTo") as mock_move, \
         patch("cursor_controller.pyautogui.click") as mock_click:
        # Stationary TWO_FINGER pose across multiple frames must not scroll
        cursor.scroll_enabled = True
        for _ in range(6):
            gestures = recognizer.recognize(hand_data)
            cursor.update(gestures, hand_data)

        # Moving TWO_FINGER pose when scroll_enabled=False must not scroll
        cursor.scroll_enabled = False
        for y in (0.16, 0.24, 0.34, 0.44):
            lms[HandTracker.INDEX_TIP] = (0.20, y, 0.0)
            lms[HandTracker.MIDDLE_TIP] = (0.32, y, 0.0)
            gestures = recognizer.recognize(hand_data)
            cursor.update(gestures, hand_data)

        mock_scroll.assert_not_called()
        mock_move.assert_not_called()
        mock_click.assert_not_called()


def test_point_moves_cursor_and_ambiguous_pose_does_not():
    """POINT moves cursor; ambiguous poses return no gesture and never move, scroll, or click."""
    recognizer = GestureRecognizer()
    cursor = _make_cursor_controller()
    lms = _make_21_landmarks()

    ambiguous_hand_data = {
        "hands_detected": 1,
        "landmarks": [lms],
        "handedness": ["Right"],
        "bounding_boxes": [(40, 60, 260, 320)],
        "finger_states": [{
            "thumb": True,
            "index": True,
            "middle": True,
            "ring": True,
            "pinky": False,
        }],
    }

    point_hand_data = {
        "hands_detected": 1,
        "landmarks": [lms],
        "handedness": ["Right"],
        "bounding_boxes": [(40, 60, 260, 320)],
        "finger_states": [{
            "thumb": False,
            "index": True,
            "middle": False,
            "ring": False,
            "pinky": False,
        }],
    }

    with patch("cursor_controller.pyautogui.moveTo") as mock_move, \
         patch("cursor_controller.pyautogui.scroll") as mock_scroll, \
         patch("cursor_controller.pyautogui.click") as mock_click:
        # 2 POINT frames interrupted by ambiguous frame must reset stability (no premature move)
        for hd in (point_hand_data, point_hand_data, ambiguous_hand_data, point_hand_data):
            g = recognizer.recognize(hd)
            assert g == []
            cursor.update(g, hd)
        mock_move.assert_not_called()

        # 3 consecutive POINT frames move the cursor
        for _ in range(3):
            g = recognizer.recognize(point_hand_data)
            cursor.update(g, point_hand_data)

        assert mock_move.call_count >= 1
        mock_scroll.assert_not_called()
        mock_click.assert_not_called()


def test_disabling_hand_tracking_stops_tracking_and_cursor_keeps_camera_streaming(qapp):
    """Turning Hand Tracking OFF stops process_frame, cursor movement, and landmarks while camera continues."""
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

    lms = _make_21_landmarks()
    point_hd = {
        "hands_detected": 1,
        "landmarks": [lms],
        "handedness": ["Right"],
        "bounding_boxes": [(40, 60, 260, 320)],
        "finger_states": [{"thumb": False, "index": True, "middle": False, "ring": False, "pinky": False}],
    }
    tracker = MagicMock()
    tracker.detected_hands = []
    tracker.THUMB_TIP = HandTracker.THUMB_TIP
    tracker.INDEX_TIP = HandTracker.INDEX_TIP
    tracker.FINGER_TIPS = HandTracker.FINGER_TIPS
    tracker.mp_hands = mp.solutions.hands
    tracker.process_frame.return_value = point_hd
    tracker.draw_landmarks.side_effect = lambda f, hd: HandTracker.draw_landmarks(tracker, f, hd)
    jarvis.hand_tracker = tracker

    jarvis.gesture_recognizer = GestureRecognizer()
    jarvis.cursor_controller = _make_cursor_controller()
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

    ht_cb = dashboard._toggle_group._checkboxes["Hand Tracking"]
    ht_cb.setChecked(True)
    qapp.processEvents()

    raw_frame = np.zeros((480, 640, 3), dtype=np.uint8)
    state = {"n": 0}
    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True

    def fake_read():
        state["n"] += 1
        if state["n"] <= 4:
            return True, raw_frame.copy()
        if state["n"] == 5:
            # Disable Hand Tracking mid-stream
            jarvis.hand_tracking_enabled = False
            jarvis.gesture_recognition_enabled = False
            jarvis.cursor_control_enabled = False
        if state["n"] <= 7:
            return True, raw_frame.copy()
        jarvis.running = False
        return False, None

    mock_cap.read.side_effect = fake_read

    with patch("main.cv2.VideoCapture", return_value=mock_cap) as vc_cls, \
         patch("main.cv2.flip", side_effect=lambda f, c: f), \
         patch("main.cv2.imshow"), \
         patch("cursor_controller.pyautogui.moveTo") as mock_move, \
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
    # Only frames 1..4 ran tracking; frames 5..7 skipped it while still streaming
    assert tracker.process_frame.call_count == 4
    assert dashboard._webcam_widget.get_frame_count() == 7
    assert mock_move.call_count == 2  # frames 3 and 4 only; stopped on frames 5..7
    mock_scroll.assert_not_called()

    # Final frame rendered after OFF has no landmark pixels
    latest = dashboard._webcam_widget.get_current_frame()
    assert latest is not None
    ix, iy = int(lms[HandTracker.INDEX_TIP][0] * 640), int(lms[HandTracker.INDEX_TIP][1] * 480)
    assert np.all(latest[iy, ix] == 0)
    dashboard.close()
