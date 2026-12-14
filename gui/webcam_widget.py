"""
JARVIS AI Webcam Widget
=======================
OpenCV frame display in Qt widget fed by JARVIS's existing camera loop via Qt signals.
Does NOT create any VideoCapture or separate camera manager.
"""

from collections import deque
import time
from typing import Optional

import cv2
import numpy as np
from PySide6.QtCore import Qt, Signal, Slot, QTimer, QMutex, QMutexLocker
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QWidget, QLabel, QVBoxLayout, QSizePolicy


class WebcamWidget(QWidget):
    """
    Qt widget that displays OpenCV video frames received via Qt signal/slot bridge.
    """

    frame_updated = Signal()
    error_occurred = Signal(str)

    def __init__(self, parent=None):
        """Initialize the webcam display widget."""
        super().__init__(parent)

        self._frame: Optional[np.ndarray] = None
        self._frame_lock = QMutex()
        self._render_pending = False
        self._running = True
        self._show_fps = False
        self._frame_timestamps = deque(maxlen=60)
        self._frame_count = 0

        self._setup_ui()

    def _setup_ui(self):
        """Set up the widget UI."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._video_label = QLabel(self)
        self._video_label.setAlignment(Qt.AlignCenter)
        self._video_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._video_label.setMinimumSize(320, 240)
        self._video_label.setStyleSheet("""
            background-color: #0a0a0f;
            border: 1px solid #404050;
            border-radius: 8px;
        """)

        self._status_label = QLabel(self)
        self._status_label.setAlignment(Qt.AlignBottom | Qt.AlignCenter)
        self._status_label.setStyleSheet("""
            background-color: rgba(0, 0, 0, 128);
            color: #00ffff;
            font-size: 10px;
            padding: 2px;
        """)
        self._status_label.setFixedHeight(20)
        self._status_label.setVisible(False)

        layout.addWidget(self._video_label)
        layout.addWidget(self._status_label)
        self.setMinimumSize(320, 240)

    @Slot(object)
    def push_frame(self, frame: np.ndarray):
        """
        Receive a BGR frame (called on Qt main thread via QueuedConnection)
        and schedule coalesced rendering.
        """
        if frame is None:
            return

        with QMutexLocker(self._frame_lock):
            if not self._running:
                return
            self._frame = frame
            self._frame_count += 1
            self._frame_timestamps.append(time.time())
            should_schedule = not self._render_pending
            if should_schedule:
                self._render_pending = True

        if should_schedule:
            QTimer.singleShot(0, self._update_display)

    def _update_display(self):
        """Render the latest frame onto the QLabel (Qt main thread)."""
        with QMutexLocker(self._frame_lock):
            self._render_pending = False
            if not self._running or self._frame is None:
                return
            frame = self._frame.copy()

        try:
            rgb_frame = np.ascontiguousarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            h, w, ch = rgb_frame.shape
            bytes_per_line = ch * w

            qimage = QImage(rgb_frame.data, w, h, bytes_per_line, QImage.Format_RGB888).copy()
            pixmap = QPixmap.fromImage(qimage)

            target_size = self._video_label.size()
            if target_size.width() > 0 and target_size.height() > 0:
                pixmap = pixmap.scaled(
                    target_size,
                    Qt.KeepAspectRatio,
                    Qt.SmoothTransformation,
                )

            self._video_label.setPixmap(pixmap)

            if self._show_fps and self._status_label.isVisible():
                self._status_label.setText(f"FPS: {self.get_fps():.1f} | Resolution: {w}x{h}")

            self.frame_updated.emit()

        except Exception as e:
            self.error_occurred.emit(str(e))

    def start(self):
        """Enable frame display."""
        with QMutexLocker(self._frame_lock):
            self._running = True

    def stop(self):
        """Stop frame display."""
        with QMutexLocker(self._frame_lock):
            self._running = False
            self._render_pending = False

    def set_show_fps(self, show: bool):
        """Set whether to show FPS overlay."""
        self._show_fps = show
        self._status_label.setVisible(show)

    def set_frame(self, frame: np.ndarray):
        """Set and render a frame synchronously (for testing)."""
        if frame is None:
            return
        with QMutexLocker(self._frame_lock):
            self._frame = frame
            self._frame_count += 1
            self._frame_timestamps.append(time.time())
        self._update_display()

    def get_current_frame(self) -> Optional[np.ndarray]:
        """Get a copy of the latest frame."""
        with QMutexLocker(self._frame_lock):
            return self._frame.copy() if self._frame is not None else None

    def get_fps(self) -> float:
        """Compute recent received frame rate in FPS."""
        with QMutexLocker(self._frame_lock):
            if len(self._frame_timestamps) < 2:
                return 0.0
            now = time.time()
            recent = sum(1 for ts in self._frame_timestamps if now - ts <= 1.0)
            return float(recent)

    def get_frame_count(self) -> int:
        """Return total frames received by the widget."""
        with QMutexLocker(self._frame_lock):
            return self._frame_count
