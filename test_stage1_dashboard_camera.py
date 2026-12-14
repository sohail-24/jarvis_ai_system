#!/usr/bin/env python3
"""
Stage 1 Tests — Live Camera Feed Inside JARVIS Dashboard
=========================================================
Verifies:
1. Dashboard opens cleanly and displays the JARVIS 2 5-panel layout.
2. Only ONE cv2.VideoCapture instance is used (inside JARVISAISystem._main_loop).
3. Existing camera processing and frame order remain unchanged.
4. Safe Qt signal/frame bridge delivers live processed frames across threads
   to WebcamWidget without freezing.
"""

import ast
import inspect
import os
import sys
import threading
import time
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gui.dashboard as dashboard_mod
import gui.webcam_widget as webcam_mod
from gui.dashboard import Dashboard
from gui.webcam_widget import WebcamWidget
from main import JARVISAISystem, JARVISSignals


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _make_minimal_jarvis_for_loop(frame_order_log=None):
    """Create a JARVISAISystem instance with mocked subsystems for _main_loop testing."""
    jarvis = JARVISAISystem.__new__(JARVISAISystem)
    jarvis.logger = MagicMock()
    jarvis.running = True
    jarvis.chat_mode_active = False
    jarvis.signals = JARVISSignals()
    jarvis._video_thread = None
    jarvis._gesture_thread = None

    jarvis.perf_monitor = MagicMock()
    jarvis.perf_monitor.fps = 30.0

    jarvis.voice_assistant = MagicMock()
    jarvis.voice_assistant.is_listening = False

    jarvis.hand_tracker = MagicMock()
    jarvis.gesture_recognizer = MagicMock()
    jarvis.cursor_controller = MagicMock()
    jarvis.holo_ui = MagicMock()
    jarvis.visuals = MagicMock()

    def record(name, return_value):
        def _fn(*args, **kwargs):
            if frame_order_log is not None:
                frame_order_log.append(name)
            return return_value
        return _fn

    jarvis.hand_tracker.process_frame.side_effect = record(
        "hand_tracker.process_frame",
        {"hands_detected": 0, "landmarks": [], "handedness": [], "bounding_boxes": [], "finger_states": []},
    )
    jarvis.gesture_recognizer.recognize.side_effect = record("gesture_recognizer.recognize", [])
    jarvis.cursor_controller.update.side_effect = record("cursor_controller.update", None)
    jarvis.holo_ui.create_overlay.side_effect = lambda frame, *a, **kw: (
        frame_order_log.append("holo_ui.create_overlay") if frame_order_log is not None else None,
        frame.copy(),
    )[1]
    jarvis.visuals.apply_effects.side_effect = lambda frame, *a, **kw: (
        frame_order_log.append("visuals.apply_effects") if frame_order_log is not None else None,
        frame.copy(),
    )[1]

    return jarvis


def test_no_second_videocapture_or_camera_manager_in_gui():
    """GUI modules must never define or reference VideoCapture or a separate camera manager."""
    forbidden = {"VideoCapture", "CameraManager", "CameraThread", "_camera_capture_loop"}
    for mod in (webcam_mod, dashboard_mod):
        tree = ast.parse(inspect.getsource(mod))
        identifiers = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                identifiers.add(node.id)
            elif isinstance(node, ast.Attribute):
                identifiers.add(node.attr)
            elif isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                identifiers.add(node.name)
        assert forbidden.isdisjoint(identifiers), f"Found forbidden camera symbols in {mod.__name__}: {forbidden & identifiers}"


def test_start_background_reuses_single_videocapture_and_wires_dashboard(qapp):
    """start_background launches _main_loop(show_opencv_window=False) with one VideoCapture."""
    jarvis = _make_minimal_jarvis_for_loop()
    jarvis.running = False
    jarvis._speak_and_wait = MagicMock(return_value=True)
    jarvis._voice_loop = MagicMock()
    jarvis._gesture_loop = MagicMock()

    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    frame[:, :, 0] = 180
    calls = {"count": 0}
    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True

    def fake_read():
        calls["count"] += 1
        if calls["count"] <= 3:
            return True, frame.copy()
        jarvis.running = False
        return False, None

    mock_cap.read.side_effect = fake_read

    with patch("main.cv2.VideoCapture", return_value=mock_cap) as vc_cls, \
         patch("main.cv2.flip", side_effect=lambda f, c: f), \
         patch("main.cv2.imshow") as mock_imshow:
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
        mock_cap.release.assert_called_once()
        mock_imshow.assert_not_called()

    assert dashboard._webcam_widget.get_frame_count() == 3
    pixmap = dashboard._webcam_widget._video_label.pixmap()
    assert pixmap is not None and not pixmap.isNull()
    dashboard.close()


def test_dashboard_opens_and_displays_frame(qapp):
    """Dashboard opens successfully and WebcamWidget renders pushed frames."""
    jarvis = _make_minimal_jarvis_for_loop()
    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    assert dashboard.isVisible()
    assert isinstance(dashboard._webcam_widget, WebcamWidget)

    test_frame = np.zeros((480, 640, 3), dtype=np.uint8)
    test_frame[:, :, 1] = 200  # green frame
    dashboard._webcam_widget.set_frame(test_frame)
    qapp.processEvents()

    pixmap = dashboard._webcam_widget._video_label.pixmap()
    assert pixmap is not None
    assert not pixmap.isNull()
    assert dashboard._webcam_widget.get_frame_count() == 1

    dashboard.close()


def test_cross_thread_signal_bridge_streams_continuously_with_single_capture(qapp):
    """
    JARVISAISystem._main_loop runs with a single cv2.VideoCapture(0), preserves
    the exact frame processing order, and streams multiple live frames through
    the Qt signal bridge into the Dashboard without freezing.
    """
    order_log = []
    jarvis = _make_minimal_jarvis_for_loop(frame_order_log=order_log)

    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.hand_tracking_enabled = True
    dashboard.gesture_recognition_enabled = True
    dashboard.cursor_control_enabled = True
    dashboard.start()
    dashboard.show()
    qapp.processEvents()

    # Build 5 distinct synthetic BGR frames
    frames = []
    for i in range(5):
        img = np.zeros((720, 1280, 3), dtype=np.uint8)
        img[:, :, i % 3] = 50 + i * 40
        frames.append(img)

    read_idx = {"i": 0}
    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True

    def fake_read():
        idx = read_idx["i"]
        if idx < len(frames):
            read_idx["i"] += 1
            order_log.append("cap.read")
            return True, frames[idx].copy()
        jarvis.running = False
        return False, None

    mock_cap.read.side_effect = fake_read

    received_frames = []
    jarvis.signals.frame_ready.connect(lambda f: received_frames.append(f), Qt.QueuedConnection)

    with patch("main.cv2.VideoCapture", return_value=mock_cap) as vc_cls, \
         patch("main.cv2.flip", wraps=lambda f, code: (order_log.append("cv2.flip"), f[:, ::-1, :])[1]), \
         patch("main.cv2.imshow") as mock_imshow:

        worker = threading.Thread(
            target=jarvis._main_loop,
            kwargs={"show_opencv_window": False},
            daemon=True,
        )
        worker.start()

        deadline = time.time() + 3.0
        while worker.is_alive() and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.01)

        # Drain queued Qt signals on main thread
        for _ in range(10):
            qapp.processEvents()
            time.sleep(0.01)

        assert not worker.is_alive()
        vc_cls.assert_called_once_with(0)
        mock_cap.release.assert_called_once()
        mock_imshow.assert_not_called()

    # Verify exact processing order on first frame
    expected_prefix = [
        "cap.read",
        "cv2.flip",
        "hand_tracker.process_frame",
        "gesture_recognizer.recognize",
        "cursor_controller.update",
        "holo_ui.create_overlay",
        "visuals.apply_effects",
    ]
    assert order_log[:len(expected_prefix)] == expected_prefix

    # Verify continuous frame updates reached both signal bridge and WebcamWidget
    assert len(received_frames) == 5
    assert dashboard._webcam_widget.get_frame_count() == 5
    pixmap = dashboard._webcam_widget._video_label.pixmap()
    assert pixmap is not None and not pixmap.isNull()

    # Verify latest frame matches last processed overlay
    latest = dashboard._webcam_widget.get_current_frame()
    assert latest is not None
    assert latest.shape == (720, 1280, 3)

    dashboard.close()


def test_opencv_window_mode_preserved():
    """Verify show_opencv_window=True still uses cv2.imshow and cv2.waitKey."""
    jarvis = _make_minimal_jarvis_for_loop()

    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    mock_cap = MagicMock()
    mock_cap.isOpened.return_value = True
    mock_cap.read.return_value = (True, frame)

    with patch("main.cv2.VideoCapture", return_value=mock_cap) as vc_cls, \
         patch("main.cv2.imshow") as mock_imshow, \
         patch("main.cv2.waitKey", return_value=ord("q")), \
         patch("main.cv2.destroyAllWindows") as mock_destroy:
        jarvis._main_loop(show_opencv_window=True)

    vc_cls.assert_called_once_with(0)
    mock_imshow.assert_called_once()
    mock_cap.release.assert_called_once()
    mock_destroy.assert_called_once()
