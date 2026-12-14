"""
JARVIS AI Dashboard
===================
Main PySide6 window with 5-panel layout reusing the JARVIS 2 dashboard UI.
Stage 1: Displays the existing live camera frames from JARVIS 3's single
capture loop via a thread-safe Qt signal/frame bridge.
"""

import os
import sys
import threading
import time
from typing import Dict

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QFont
from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout, QGridLayout,
    QLabel, QPushButton, QFrame, QSizePolicy, QSpacerItem, QSplitter,
    QGraphicsView, QGraphicsScene, QButtonGroup, QCheckBox
)

from .styles import JARVIS_DARK_THEME, JARVIS_COLORS, get_widget_style
from .webcam_widget import WebcamWidget
from .chat_widget import ChatPanel
from .health_bar import SystemHealthBar
from .terminal_widget import JarvisTerminalWidget
from system_monitor import SystemHealthMonitor


class SubsystemState:
    """Thread-safe state container for dashboard subsystem indicators."""

    def __init__(self):
        self._lock = threading.RLock()
        self._camera_enabled = True
        self._voice_enabled = False
        self._hand_tracking_enabled = False
        self._gesture_recognition_enabled = False
        self._cursor_control_enabled = False

    @property
    def camera_enabled(self) -> bool:
        with self._lock:
            return self._camera_enabled

    @camera_enabled.setter
    def camera_enabled(self, value: bool):
        with self._lock:
            self._camera_enabled = value

    @property
    def voice_enabled(self) -> bool:
        with self._lock:
            return self._voice_enabled

    @voice_enabled.setter
    def voice_enabled(self, value: bool):
        with self._lock:
            self._voice_enabled = value

    @property
    def hand_tracking_enabled(self) -> bool:
        with self._lock:
            return self._hand_tracking_enabled

    @hand_tracking_enabled.setter
    def hand_tracking_enabled(self, value: bool):
        with self._lock:
            self._hand_tracking_enabled = value

    @property
    def gesture_recognition_enabled(self) -> bool:
        with self._lock:
            return self._gesture_recognition_enabled

    @gesture_recognition_enabled.setter
    def gesture_recognition_enabled(self, value: bool):
        with self._lock:
            self._gesture_recognition_enabled = value

    @property
    def cursor_control_enabled(self) -> bool:
        with self._lock:
            return self._cursor_control_enabled

    @cursor_control_enabled.setter
    def cursor_control_enabled(self, value: bool):
        with self._lock:
            self._cursor_control_enabled = value


class ToggleSwitchGroup(QButtonGroup):
    """Toggle switch group displaying subsystem status in the dashboard layout."""

    toggled = Signal(str, bool)

    def __init__(self, subsystem_state, parent=None):
        super().__init__(parent)
        self._subsystem_state = subsystem_state
        self._container = QWidget(parent)
        self._switch_widgets: Dict[str, QWidget] = {}
        self._checkboxes: Dict[str, QCheckBox] = {}
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self._container)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(6)

        # Core Controls retains ONLY Camera visibly; Voice and Hand Tracking live in the
        # unified Voice Intelligence & Assistant Control Panel below Live Camera.
        primary_controls = [("Camera", True)]
        for name, initial_state in primary_controls:
            widget = self._create_toggle_widget(name, initial_state)
            self._switch_widgets[name] = widget
            self._checkboxes[name] = widget.findChild(QCheckBox, f"toggle_{name}")
            layout.addWidget(widget)

        # Hidden programmatic mirrors keep internal backend synchronization working uniformly.
        for name, initial_state in [
            ("Voice", False),
            ("Hand Tracking", False),
            ("Gesture Recognition", False),
            ("Cursor Control", False),
        ]:
            widget = self._create_toggle_widget(name, initial_state)
            widget.setParent(self._container)
            widget.setVisible(False)
            self._switch_widgets[name] = widget
            self._checkboxes[name] = widget.findChild(QCheckBox, f"toggle_{name}")

    def _create_toggle_widget(self, name: str, initial_state: bool) -> QWidget:
        container = QWidget()
        container.setObjectName(f"toggle_container_{name}")
        container.setStyleSheet("""
            QWidget {
                background-color: #0e1829;
                border: 1px solid #1b3854;
                border-radius: 7px;
                padding: 4px;
            }
            QWidget:hover {
                background-color: #132238;
                border: 1px solid #00c4dc;
            }
        """)

        hlayout = QHBoxLayout(container)
        hlayout.setContentsMargins(10, 5, 10, 5)
        hlayout.setSpacing(10)

        name_label = QLabel(name)
        name_label.setStyleSheet("""
            QLabel {
                color: #dff5ff;
                font-size: 11px;
                font-weight: 600;
                border: none;
                background: transparent;
            }
        """)
        hlayout.addWidget(name_label)
        hlayout.addItem(QSpacerItem(12, 0, QSizePolicy.Expanding, QSizePolicy.Minimum))

        status_label = QLabel("ON" if initial_state else "OFF")
        status_label.setObjectName(f"status_{name}")
        status_label.setStyleSheet(f"""
            QLabel {{
                color: {'#00ffbf' if initial_state else '#7b92a8'};
                font-family: monospace;
                font-size: 10px;
                font-weight: bold;
                min-width: 30px;
                border: none;
                background: transparent;
            }}
        """)
        status_label.setAlignment(Qt.AlignCenter)
        hlayout.addWidget(status_label)

        toggle_box = QCheckBox()
        toggle_box.setObjectName(f"toggle_{name}")
        toggle_box.setCursor(Qt.PointingHandCursor)
        toggle_box.setStyleSheet("""
            QCheckBox {
                width: 36px;
                height: 18px;
                spacing: 0px;
                padding: 0px;
                margin: 0px;
                border: none;
                background: transparent;
            }
            QCheckBox::indicator {
                width: 36px;
                height: 18px;
                border-radius: 9px;
                background-color: #243548;
                border: 1px solid #35506b;
                subcontrol-position: center;
                subcontrol-origin: center;
            }
            QCheckBox::indicator:checked {
                background-color: #00d8b4;
                border: 1px solid #00ffff;
            }
            QCheckBox::indicator:unchecked {
                background-color: #243548;
                border: 1px solid #35506b;
            }
        """)
        toggle_box.setChecked(initial_state)
        hlayout.addWidget(toggle_box)

        toggle_box._status_label = status_label
        toggle_box._name = name
        toggle_box.toggled.connect(lambda checked, n=name: self.toggled.emit(n, checked))

        def update_status(checked):
            status = toggle_box._status_label
            if checked:
                status.setText("ON")
                status.setStyleSheet("""
                    QLabel {
                        color: #00ffbf;
                        font-family: monospace;
                        font-size: 10px;
                        font-weight: bold;
                        min-width: 30px;
                        border: none;
                        background: transparent;
                    }
                """)
            else:
                status.setText("OFF")
                status.setStyleSheet("""
                    QLabel {
                        color: #7b92a8;
                        font-family: monospace;
                        font-size: 10px;
                        font-weight: bold;
                        min-width: 30px;
                        border: none;
                        background: transparent;
                    }
                """)

        toggle_box.toggled.connect(update_status)
        container.setLayout(hlayout)
        return container

    def set_state(self, name: str, enabled: bool):
        if name in self._checkboxes:
            checkbox = self._checkboxes[name]
            checkbox.blockSignals(True)
            checkbox.setChecked(enabled)
            checkbox.blockSignals(False)
            status = getattr(checkbox, "_status_label", None)
            if status is not None:
                status.setText("ON" if enabled else "OFF")
                color = "#00ff00" if enabled else "#ff4444"
                status.setStyleSheet(f"""
                    QLabel {{
                        color: {color};
                        font-family: monospace;
                        font-size: 10px;
                        min-width: 35px;
                    }}
                """)

    def is_enabled(self, name: str) -> bool:
        if name in self._checkboxes:
            return self._checkboxes[name].isChecked()
        return False

    def widget(self) -> QWidget:
        return self._container

    def container(self) -> QWidget:
        return self._container


class HUDOverlay(QGraphicsView):
    """Frameless, scrollbar-free transparent overlay container for camera HUD status."""

    fps_updated = Signal(float)
    gesture_updated = Signal(str, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._last_fps = 0.0
        self._last_frame_count = 0
        self._last_gesture = "None"
        self._last_confidence = 0.0

        self.setSceneRect(0, 0, 250, 98)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        self.setCursor(Qt.ArrowCursor)
        self.setStyleSheet("QGraphicsView { background: transparent; border: none; }")
        self.viewport().setStyleSheet("background: transparent; border: none;")
        self.viewport().setAutoFillBackground(False)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def update_fps(self, fps: float, frame_count: int = 0):
        self._last_fps = fps
        self._last_frame_count = frame_count
        self.fps_updated.emit(fps)

    def update_gesture(self, gesture: str, confidence: float = 0.0):
        self._last_gesture = gesture
        self._last_confidence = confidence
        self.gesture_updated.emit(gesture, confidence)


class Dashboard(QMainWindow):
    """
    Main JARVIS AI Dashboard window reusing the 5-panel JARVIS 2 layout.

    Stage 1 connects solely to JARVISAISystem's existing frame bridge signal
    without creating any secondary VideoCapture or camera manager.
    """

    frame_ready = Signal()
    hand_data_updated = Signal(dict)
    gesture_detected = Signal(str, float)
    status_changed = Signal(str)
    system_status_changed = Signal(str, bool)
    shutdown_requested = Signal()

    def __init__(self, jarvis_system=None, health_monitor: SystemHealthMonitor = None, terminal_service=None):
        """Initialize the dashboard."""
        super().__init__()

        self._running = False
        self._show_hud = True
        self._current_fps = 0.0
        self._current_gesture = "None"
        self._gesture_confidence = 0.0
        self._jarvis_system = None
        self._connected_signals = None
        self._initial_terminal_service = terminal_service

        self.subsystem_state = SubsystemState()
        self._health_monitor = health_monitor if health_monitor is not None else SystemHealthMonitor(
            dashboard_state=self.subsystem_state
        )

        self._setup_ui()

        self.setWindowTitle("JARVIS AI Dashboard")
        self.setStyleSheet(JARVIS_DARK_THEME)
        self.setMinimumSize(1280, 720)
        self.resize(1400, 800)

        self._setup_status_bar()

        self._health_monitor.health_updated.connect(self._on_health_updated, Qt.QueuedConnection)
        self._health_signal_connected = True

        self._fps_timer = QTimer(self)
        self._fps_timer.timeout.connect(self._update_fps)
        self._fps_timer.start(200)

        if jarvis_system is not None:
            self.connect_to_jarvis_system(jarvis_system)

    def _setup_ui(self):
        """Set up the futuristic 3-column Stage 8 JARVIS Dashboard UI layout."""
        central_widget = QWidget(self)
        central_widget.setObjectName("centralWidget")
        self.setCentralWidget(central_widget)

        outer_layout = QVBoxLayout(central_widget)
        outer_layout.setContentsMargins(10, 8, 10, 8)
        outer_layout.setSpacing(8)

        # ===== TOP SYSTEM HEALTH BAR (Stage 13A) =====
        self._health_bar = SystemHealthBar(central_widget)
        outer_layout.addWidget(self._health_bar)

        self._main_splitter = QSplitter(Qt.Horizontal, central_widget)
        self._main_splitter.setChildrenCollapsible(False)

        # Initialize integrated AI Chat coordinator (provides Left history + Bottom-Middle input)
        self._chat_widget = ChatPanel(self)
        self._chat_widget.mode_changed.connect(self._on_mode_synced)

        # ===== LEFT COLUMN: JARVIS AI CHAT =====
        self._left_chat_panel = self._chat_widget.history_widget
        self._left_chat_panel.setMinimumWidth(290)

        # ===== MIDDLE COLUMN: LIVE CAMERA (top) + JARVIS AI ASSISTANT (bottom) =====
        self._middle_column = QWidget()
        middle_layout = QVBoxLayout(self._middle_column)
        middle_layout.setContentsMargins(0, 0, 0, 0)
        middle_layout.setSpacing(8)

        # -- LIVE CAMERA PANEL --
        self._camera_panel = QFrame()
        self._camera_panel.setObjectName("liveCameraPanel")
        self._camera_panel.setStyleSheet("""
            QFrame#liveCameraPanel {
                background-color: #0b1220;
                border: 1px solid #193a58;
                border-radius: 10px;
            }
        """)
        camera_panel_layout = QVBoxLayout(self._camera_panel)
        camera_panel_layout.setContentsMargins(10, 8, 10, 8)
        camera_panel_layout.setSpacing(6)

        cam_header = QHBoxLayout()
        cam_header.setContentsMargins(2, 0, 2, 0)
        cam_title = QLabel("LIVE CAMERA")
        cam_title.setFont(QFont("Helvetica", 10, QFont.Bold))
        cam_title.setStyleSheet("color: #00e5ff; letter-spacing: 0.8px; border: none; background: transparent;")

        self._vision_badge = QLabel("FACE TRACKING · AI VISION HUD")
        self._vision_badge.setFont(QFont("Helvetica", 8, QFont.Bold))
        self._vision_badge.setStyleSheet(
            "color: #7eeeff; background-color: #0d2236; "
            "border: 1px solid #1f4f73; border-radius: 4px; padding: 2px 8px;"
        )

        self._cam_fps_badge = QLabel("FPS: 0.0")
        self._cam_fps_badge.setFont(QFont("Helvetica", 8, QFont.Bold))
        self._cam_fps_badge.setStyleSheet(
            "color: #00ffbf; background-color: #0a252a; "
            "border: 1px solid #009c82; border-radius: 4px; padding: 2px 7px;"
        )

        cam_header.addWidget(cam_title)
        cam_header.addStretch()
        cam_header.addWidget(self._vision_badge)
        cam_header.addWidget(self._cam_fps_badge)
        camera_panel_layout.addLayout(cam_header)

        # Feed viewport with transparent AI Vision HUD overlay in top-left corner
        self._camera_feed_container = QWidget()
        feed_grid = QGridLayout(self._camera_feed_container)
        feed_grid.setContentsMargins(0, 0, 0, 0)

        self._webcam_widget = WebcamWidget()
        self._webcam_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        feed_grid.addWidget(self._webcam_widget, 0, 0)

        self._hud_overlay = HUDOverlay(self._camera_feed_container)
        self._hud_overlay.setFixedSize(250, 98)
        feed_grid.addWidget(self._hud_overlay, 0, 0, Qt.AlignTop | Qt.AlignLeft)

        camera_panel_layout.addWidget(self._camera_feed_container, 1)

        # Compact camera & emergency voice toolbar at bottom of LIVE CAMERA card
        cam_toolbar = QHBoxLayout()
        cam_toolbar.setContentsMargins(0, 0, 0, 0)
        cam_toolbar.setSpacing(6)

        self._btn_hud = QPushButton("H  HUD")
        self._btn_hud.setCheckable(True)
        self._btn_hud.setChecked(True)
        self._btn_hud.toggled.connect(self._on_hud_button_toggled)

        self._btn_screenshot = QPushButton("S  Screenshot")
        self._btn_screenshot.clicked.connect(self._on_screenshot_clicked)

        self._stop_voice_button = QPushButton("STOP Voice")
        self._stop_voice_button.setEnabled(self.subsystem_state.voice_enabled)
        self._stop_voice_button.setStyleSheet("""
            QPushButton {
                background-color: #291320;
                border: 1px solid #9e2d48;
                color: #ff9eb5;
            }
            QPushButton:hover {
                background-color: #3d192d;
                border: 1px solid #ff4d73;
                color: #ffffff;
            }
            QPushButton:disabled {
                background-color: #0e141f;
                border: 1px solid #1b2836;
                color: #4d6275;
            }
        """)
        self._stop_voice_button.clicked.connect(self._on_stop_voice_clicked)

        self._btn_quit = QPushButton("Q  Quit")
        self._btn_quit.clicked.connect(self.close)

        for btn in (self._btn_hud, self._btn_screenshot, self._stop_voice_button, self._btn_quit):
            btn.setMinimumHeight(26)
            btn.setCursor(Qt.PointingHandCursor)

        cam_toolbar.addWidget(self._btn_hud)
        cam_toolbar.addWidget(self._btn_screenshot)
        cam_toolbar.addStretch()
        cam_toolbar.addWidget(self._stop_voice_button)
        cam_toolbar.addWidget(self._btn_quit)
        camera_panel_layout.addLayout(cam_toolbar)

        middle_layout.addWidget(self._camera_panel, 3)

        # -- BOTTOM-MIDDLE: UNIFIED VOICE INTELLIGENCE & ASSISTANT CONTROL PANEL --
        self._assistant_panel = self._chat_widget.assistant_widget
        self._assistant_panel.voice_toggled.connect(self._on_assistant_voice_toggled)
        self._assistant_panel.mic_clicked.connect(self._on_assistant_mic_clicked)
        self._assistant_panel.hand_tracking_toggled.connect(self._on_assistant_hand_tracking_toggled)
        self._assistant_panel.set_voice_state(self.subsystem_state.voice_enabled, self._derive_voice_lifecycle_state())
        self._assistant_panel.set_hand_tracking_state(self.subsystem_state.hand_tracking_enabled)
        middle_layout.addWidget(self._assistant_panel, 2)

        # ===== RIGHT COLUMN: SYSTEM STATUS =====
        self._right_panel = QFrame()
        self._right_panel.setObjectName("systemStatusPanel")
        self._right_panel.setMinimumWidth(275)
        self._right_panel.setStyleSheet("""
            QFrame#systemStatusPanel {
                background-color: #0b1220;
                border: 1px solid #18344e;
                border-radius: 10px;
            }
        """)
        right_layout = QVBoxLayout(self._right_panel)
        right_layout.setContentsMargins(10, 10, 10, 10)
        right_layout.setSpacing(10)

        right_header = QLabel("SYSTEM STATUS")
        right_header.setFont(QFont("Helvetica", 10, QFont.Bold))
        right_header.setStyleSheet("color: #00e5ff; letter-spacing: 0.8px; border: none; background: transparent;")
        right_layout.addWidget(right_header)

        # Camera Status & FPS block
        cam_status_card = QFrame()
        cam_status_card.setStyleSheet("""
            QFrame {
                background-color: #08101c;
                border: 1px solid #18344e;
                border-radius: 8px;
            }
        """)
        cam_status_layout = QVBoxLayout(cam_status_card)
        cam_status_layout.setContentsMargins(10, 8, 10, 8)
        cam_status_layout.setSpacing(4)

        cam_status_title = QLabel("CAMERA & TELEMETRY")
        cam_status_title.setFont(QFont("Helvetica", 8, QFont.Bold))
        cam_status_title.setStyleSheet("color: #6bc6e6; border: none; background: transparent;")
        cam_status_layout.addWidget(cam_status_title)

        self._status_display = QLabel("Camera Feed: Waiting for frames...")
        self._status_display.setStyleSheet("""
            color: #d6ecff;
            font-family: monospace;
            font-size: 10px;
            border: none;
            background: transparent;
        """)
        self._status_display.setWordWrap(True)
        cam_status_layout.addWidget(self._status_display)
        right_layout.addWidget(cam_status_card)

        # Notifications block
        notify_card = QFrame()
        notify_card.setStyleSheet("""
            QFrame {
                background-color: #08101c;
                border: 1px solid #18344e;
                border-radius: 8px;
            }
        """)
        notify_layout = QVBoxLayout(notify_card)
        notify_layout.setContentsMargins(10, 8, 10, 8)
        notify_layout.setSpacing(4)

        notify_title = QLabel("NOTIFICATIONS")
        notify_title.setFont(QFont("Helvetica", 8, QFont.Bold))
        notify_title.setStyleSheet("color: #6bc6e6; border: none; background: transparent;")
        notify_layout.addWidget(notify_title)

        self._notify_display = QLabel("All systems operational\nStage 8: Futuristic Dashboard active")
        self._notify_display.setStyleSheet("""
            color: #c2dcf2;
            font-family: monospace;
            font-size: 10px;
            border: none;
            background: transparent;
        """)
        self._notify_display.setWordWrap(True)
        notify_layout.addWidget(self._notify_display)
        right_layout.addWidget(notify_card)

        # Core Controls block (ONLY 3 switches: Camera, Voice, Hand Tracking)
        controls_card = QFrame()
        controls_card.setObjectName("coreControlsCard")
        controls_card.setStyleSheet("""
            QFrame#coreControlsCard {
                background-color: #08101c;
                border: 1px solid #18344e;
                border-radius: 8px;
            }
        """)
        controls_card_layout = QVBoxLayout(controls_card)
        controls_card_layout.setContentsMargins(10, 8, 10, 8)
        controls_card_layout.setSpacing(6)

        controls_title = QLabel("CORE CONTROLS")
        controls_title.setFont(QFont("Helvetica", 8, QFont.Bold))
        controls_title.setStyleSheet("color: #6bc6e6; border: none; background: transparent;")
        controls_card_layout.addWidget(controls_title)

        self._toggle_group = ToggleSwitchGroup(self.subsystem_state, self)
        self._toggle_group.toggled.connect(self._on_subsystem_toggled)
        controls_card_layout.addWidget(self._toggle_group.widget())
        right_layout.addWidget(controls_card)

        # Embedded JARVIS Terminal inside the right-side System Operations panel (Stage 13B)
        self._right_layout = right_layout
        self._terminal_widget = JarvisTerminalWidget(
            terminal_service=self._initial_terminal_service,
            parent=self._right_panel,
        )
        self._terminal_widget.expand_toggled.connect(self._on_terminal_expand_toggled)
        right_layout.addWidget(self._terminal_widget, 1)

        # Hidden full-screen host sharing the single live JarvisTerminalWidget instance
        self._terminal_fullscreen_container = QWidget(central_widget)
        self._terminal_fullscreen_container.setObjectName("terminalFullscreenHost")
        self._terminal_fullscreen_container.setVisible(False)
        self._terminal_fullscreen_layout = QVBoxLayout(self._terminal_fullscreen_container)
        self._terminal_fullscreen_layout.setContentsMargins(10, 8, 10, 8)
        self._terminal_fullscreen_layout.setSpacing(0)

        # Assemble balanced 3-column splitter
        self._main_splitter.addWidget(self._left_chat_panel)
        self._main_splitter.addWidget(self._middle_column)
        self._main_splitter.addWidget(self._right_panel)
        self._main_splitter.setStretchFactor(0, 3)
        self._main_splitter.setStretchFactor(1, 5)
        self._main_splitter.setStretchFactor(2, 3)
        self._main_splitter.setSizes([350, 560, 320])

        outer_layout.addWidget(self._main_splitter, 1)
        self._create_menu()

    def _setup_status_bar(self):
        self.statusBar().setStyleSheet("background-color: #0a0a0f; color: #00ffff;")
        self.statusBar().showMessage("JARVIS AI Dashboard - Ready")

    def _create_menu(self):
        menubar = self.menuBar()
        menubar.setStyleSheet("background-color: #2a2a35; color: #00ffff;")

        file_menu = menubar.addMenu("File")
        quit_action = QAction("Quit", self)
        quit_action.setShortcut("Q")
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        view_menu = menubar.addMenu("View")
        self._action_toggle_hud = QAction("Toggle HUD", self, checkable=True)
        self._action_toggle_hud.setChecked(True)
        self._action_toggle_hud.triggered.connect(self._toggle_hud)
        view_menu.addAction(self._action_toggle_hud)

        help_menu = menubar.addMenu("Help")
        about_action = QAction("About", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    def _toggle_hud(self):
        self._show_hud = not self._show_hud
        self._hud_overlay.setVisible(self._show_hud)
        self._action_toggle_hud.setChecked(self._show_hud)
        self._btn_hud.blockSignals(True)
        self._btn_hud.setChecked(self._show_hud)
        self._btn_hud.blockSignals(False)
        if self._jarvis_system is not None and getattr(self._jarvis_system, "holo_ui", None) is not None:
            self._jarvis_system.holo_ui.show_hud = self._show_hud

    def _on_hud_button_toggled(self, checked: bool):
        self._show_hud = checked
        self._hud_overlay.setVisible(checked)
        self._action_toggle_hud.setChecked(checked)
        if self._jarvis_system is not None and getattr(self._jarvis_system, "holo_ui", None) is not None:
            self._jarvis_system.holo_ui.show_hud = bool(checked)

    def _show_about(self):
        from PySide6.QtWidgets import QMessageBox
        msg = QMessageBox(self)
        msg.setWindowTitle("About JARVIS AI Dashboard")
        msg.setText("JARVIS AI Dashboard v1.0\nPySide6 Desktop Interface")
        msg.setInformativeText("Live camera feed bridged from JARVIS core loop.")
        msg.setStyleSheet("background-color: #1a1a20; color: #00ffff;")
        msg.exec()

    def _derive_voice_lifecycle_state(self) -> str:
        """Read-only derivation of active voice lifecycle state for waveform display."""
        if not self.subsystem_state.voice_enabled:
            return "DISABLED"
        jarvis = self._jarvis_system
        if jarvis is not None:
            va = getattr(jarvis, "voice_assistant", None)
            tts_ev = getattr(jarvis, "_tts_active", None)
            if (va is not None and bool(getattr(va, "is_speaking", False))) or (
                tts_ev is not None and hasattr(tts_ev, "is_set") and bool(tts_ev.is_set())
            ):
                return "SPEAKING"
            if va is not None and bool(getattr(va, "is_listening", False)):
                return "LISTENING"
            if bool(getattr(jarvis, "_voice_processing", False)):
                return "PROCESSING"
        if hasattr(self, "_chat_widget") and getattr(self._chat_widget, "is_loading", False):
            return "PROCESSING"
        return "IDLE"

    def _sync_voice_intelligence_ui(self):
        if hasattr(self, "_assistant_panel") and self._assistant_panel is not None:
            self._assistant_panel.set_voice_state(
                self.subsystem_state.voice_enabled,
                self._derive_voice_lifecycle_state(),
            )

    def _update_fps(self):
        """Update FPS display and read-only voice waveform state."""
        fps = self._webcam_widget.get_fps()
        frame_count = self._webcam_widget.get_frame_count()
        self._current_fps = fps
        self._hud_overlay.update_fps(fps, frame_count)
        if hasattr(self, "_cam_fps_badge"):
            self._cam_fps_badge.setText(f"FPS: {fps:.1f}")
        if not self.subsystem_state.camera_enabled:
            self._status_display.setText("Camera Feed: PAUSED")
        elif frame_count > 0:
            self._status_display.setText(f"Camera Feed: LIVE\nFPS: {fps:.1f}\nFrames: {frame_count}")
        self._sync_voice_intelligence_ui()

    def set_fps(self, fps: float):
        self._current_fps = fps
        self._hud_overlay.update_fps(fps)

    def set_gesture(self, gesture: str, confidence: float = 0.0):
        self._current_gesture = gesture
        self._gesture_confidence = confidence
        self._hud_overlay.update_gesture(gesture, confidence)
        self.gesture_detected.emit(gesture, confidence)

    def set_status(self, message: str):
        self._status_display.setText(message)

    def add_notification(self, message: str, level: str = "info"):
        prefix = {
            "info": "INFO",
            "warning": "WARN",
            "error": "ERROR",
            "success": "OK",
        }.get(level, "INFO")
        self._notify_display.setText(f"[{prefix}] {message}")

    @property
    def camera_enabled(self) -> bool:
        return self.subsystem_state.camera_enabled

    @camera_enabled.setter
    def camera_enabled(self, value: bool):
        self._toggle_group.set_state("Camera", bool(value))
        self._on_subsystem_toggled("Camera", bool(value))

    @property
    def hand_tracking_enabled(self) -> bool:
        return self.subsystem_state.hand_tracking_enabled

    @hand_tracking_enabled.setter
    def hand_tracking_enabled(self, value: bool):
        self._toggle_group.set_state("Hand Tracking", bool(value))
        self._on_subsystem_toggled("Hand Tracking", bool(value))

    @property
    def gesture_recognition_enabled(self) -> bool:
        return self.subsystem_state.gesture_recognition_enabled

    @gesture_recognition_enabled.setter
    def gesture_recognition_enabled(self, value: bool):
        self._toggle_group.set_state("Gesture Recognition", bool(value))
        self._on_subsystem_toggled("Gesture Recognition", bool(value))

    @property
    def voice_enabled(self) -> bool:
        return self.subsystem_state.voice_enabled

    @voice_enabled.setter
    def voice_enabled(self, value: bool):
        self._toggle_group.set_state("Voice", bool(value))
        self._on_subsystem_toggled("Voice", bool(value))

    @property
    def cursor_control_enabled(self) -> bool:
        return self.subsystem_state.cursor_control_enabled

    @cursor_control_enabled.setter
    def cursor_control_enabled(self, value: bool):
        self._toggle_group.set_state("Cursor Control", bool(value))
        self._on_subsystem_toggled("Cursor Control", bool(value))

    def _on_stop_voice_clicked(self):
        """Immediately turn Voice OFF via STOP Voice button."""
        self.voice_enabled = False

    def _on_assistant_voice_toggled(self, enabled: bool):
        """Route Voice Intelligence microphone ON/OFF toggle through single master Voice control."""
        self.voice_enabled = bool(enabled)

    def _on_assistant_mic_clicked(self):
        """Fallback handler if mic_clicked is triggered programmatically."""
        self.voice_enabled = not self.voice_enabled

    def _on_assistant_hand_tracking_toggled(self, enabled: bool):
        """Route unified HAND TRACKING button through the single Hand Tracking control."""
        self.hand_tracking_enabled = bool(enabled)

    @property
    def current_mode(self) -> str:
        """Return the currently active dashboard mode ('chat', 'think', or 'agent')."""
        return self._chat_widget.current_mode

    def set_mode(self, mode):
        """Set active operating mode across dashboard UI and backend ModeManager."""
        self._chat_widget.set_mode(mode, sync_backend=True)
        if hasattr(self, "_health_monitor") and self._health_monitor is not None:
            self._health_monitor.refresh_now()

    def _on_screenshot_clicked(self):
        """Capture latest displayed camera frame via SystemController or notify safely."""
        if self._jarvis_system is not None and hasattr(self._jarvis_system, "system_controller"):
            try:
                self._jarvis_system.system_controller.take_screenshot()
                self.add_notification("Screenshot captured", "success")
                return
            except Exception as e:
                self.add_notification(f"Screenshot failed: {e}", "error")
                return
        self.add_notification("Screenshot action triggered", "info")

    def _set_backend_subsystem_state(self, name: str, enabled: bool):
        """Synchronize UI switch, SubsystemState, status badges, and JARVIS backend state."""
        enabled = bool(enabled)
        if name == "Camera":
            self.subsystem_state.camera_enabled = enabled
            self._toggle_group.set_state("Camera", enabled)
            if enabled:
                self._webcam_widget.start()
                self.set_status("Camera Feed: Waiting for frames...")
            else:
                self._webcam_widget.stop()
                self.set_status("Camera Feed: PAUSED")
        elif name == "Voice":
            self.subsystem_state.voice_enabled = enabled
            self._toggle_group.set_state("Voice", enabled)
            self._stop_voice_button.setEnabled(enabled)
            if self._jarvis_system is not None:
                self._jarvis_system.voice_enabled = enabled
            self._sync_voice_intelligence_ui()
        elif name == "Hand Tracking":
            self.subsystem_state.hand_tracking_enabled = enabled
            self._toggle_group.set_state("Hand Tracking", enabled)
            if hasattr(self, "_assistant_panel") and self._assistant_panel is not None:
                self._assistant_panel.set_hand_tracking_state(enabled)
            if self._jarvis_system is not None:
                self._jarvis_system.hand_tracking_enabled = enabled
        elif name == "Gesture Recognition":
            self.subsystem_state.gesture_recognition_enabled = enabled
            self._toggle_group.set_state("Gesture Recognition", enabled)
            if self._jarvis_system is not None:
                self._jarvis_system.gesture_recognition_enabled = enabled
                self._jarvis_system.scroll_control_enabled = enabled
        elif name == "Cursor Control":
            self.subsystem_state.cursor_control_enabled = enabled
            self._toggle_group.set_state("Cursor Control", enabled)
            if self._jarvis_system is not None:
                self._jarvis_system.cursor_control_enabled = enabled

    def _on_subsystem_toggled(self, subsystem_name: str, enabled: bool):
        """Handle dashboard subsystem toggle changes with prerequisite coordination."""
        enabled = bool(enabled)
        if subsystem_name == "Camera":
            self._set_backend_subsystem_state("Camera", enabled)
        elif subsystem_name == "Voice":
            self._set_backend_subsystem_state("Voice", enabled)
        elif subsystem_name == "Hand Tracking":
            # Single Hand Tracking switch controls the complete mouse pipeline:
            # ON enables Hand Tracking + Gesture Recognition + Cursor Control.
            # OFF disables all three immediately.
            self._set_backend_subsystem_state("Hand Tracking", enabled)
            self._set_backend_subsystem_state("Gesture Recognition", enabled)
            self._set_backend_subsystem_state("Cursor Control", enabled)
        elif subsystem_name == "Gesture Recognition":
            if enabled and not self.subsystem_state.hand_tracking_enabled:
                self._set_backend_subsystem_state("Hand Tracking", True)
            self._set_backend_subsystem_state("Gesture Recognition", enabled)
            if not enabled and self.subsystem_state.cursor_control_enabled:
                # Turning Gesture Recognition OFF immediately stops dependent cursor control
                self._set_backend_subsystem_state("Cursor Control", False)
        elif subsystem_name == "Cursor Control":
            if enabled:
                if not self.subsystem_state.hand_tracking_enabled:
                    self._set_backend_subsystem_state("Hand Tracking", True)
                if not self.subsystem_state.gesture_recognition_enabled:
                    self._set_backend_subsystem_state("Gesture Recognition", True)
            self._set_backend_subsystem_state("Cursor Control", enabled)

        if subsystem_name in ("Voice", "Hand Tracking", "Gesture Recognition", "Cursor Control") and self._jarvis_system is not None:
            logger = getattr(self._jarvis_system, "logger", None)
            if logger is not None:
                logger.info(
                    f"[DIAG][UI] {subsystem_name} switch changed -> ui_requested={enabled}, "
                    f"backend=(voice={self._jarvis_system.voice_enabled}, "
                    f"ht={self._jarvis_system.hand_tracking_enabled}, "
                    f"gr={self._jarvis_system.gesture_recognition_enabled}, "
                    f"cc={self._jarvis_system.cursor_control_enabled})"
                )

        if hasattr(self, "_health_monitor") and self._health_monitor is not None:
            self._health_monitor.refresh_now()

    def connect_to_jarvis_system(self, jarvis_system):
        """
        Connect the dashboard to JARVISAISystem's Qt signal frame bridge
        and synchronize initial dashboard subsystem states (all tracking OFF).
        """
        if self._connected_signals is not None:
            try:
                self._connected_signals.frame_ready.disconnect(self._webcam_widget.push_frame)
            except Exception:
                pass
            if hasattr(self._connected_signals, "chat_entry_added"):
                try:
                    self._connected_signals.chat_entry_added.disconnect(self._chat_widget.receive_external_message)
                except Exception:
                    pass
            if hasattr(self._connected_signals, "mode_changed"):
                try:
                    self._connected_signals.mode_changed.disconnect(self._chat_widget.set_mode)
                except Exception:
                    pass
            self._connected_signals = None

        self._jarvis_system = jarvis_system
        if jarvis_system is None:
            self._chat_widget.set_ai_backend(ai_chat=None, ai_lock=None, mode_manager=None)
            self._health_monitor.set_jarvis_system(None, self.subsystem_state)
            if hasattr(self, "_terminal_widget") and self._terminal_widget is not None:
                self._terminal_widget.set_backends(gateway=None, mode_manager=None)
            return

        # Reuse the existing AIChatModule, ModeManager, & OmniRoute/Ollama client
        self._chat_widget.set_ai_backend(
            ai_chat=getattr(jarvis_system, "ai_chat", None),
            ai_lock=getattr(jarvis_system, "_ai_chat_lock", None),
            mode_manager=getattr(jarvis_system, "mode_manager", None),
        )
        self._health_monitor.set_jarvis_system(jarvis_system, self.subsystem_state)
        if hasattr(self, "_terminal_widget") and self._terminal_widget is not None:
            self._terminal_widget.set_backends(
                gateway=getattr(jarvis_system, "tool_gateway", None),
                mode_manager=getattr(jarvis_system, "mode_manager", None),
            )

        # Sync initial dashboard switch states (Voice starts ON; Hand Tracking,
        # Gesture Recognition, Cursor Control, and Scroll Control start OFF in Dashboard mode).
        jarvis_system.voice_enabled = self.subsystem_state.voice_enabled
        jarvis_system.hand_tracking_enabled = self.subsystem_state.hand_tracking_enabled
        jarvis_system.gesture_recognition_enabled = self.subsystem_state.gesture_recognition_enabled
        jarvis_system.cursor_control_enabled = self.subsystem_state.cursor_control_enabled
        jarvis_system.scroll_control_enabled = self.subsystem_state.gesture_recognition_enabled
        self._sync_voice_intelligence_ui()

        signals = getattr(jarvis_system, "signals", None)
        if signals is not None and hasattr(signals, "frame_ready"):
            signals.frame_ready.connect(
                self._webcam_widget.push_frame,
                Qt.QueuedConnection,
            )
            if hasattr(signals, "chat_entry_added"):
                signals.chat_entry_added.connect(
                    self._chat_widget.receive_external_message,
                    Qt.QueuedConnection,
                )
            if hasattr(signals, "mode_changed"):
                signals.mode_changed.connect(
                    self._chat_widget.set_mode,
                    Qt.QueuedConnection,
                )
            self._connected_signals = signals
            self.add_notification("Connected to JARVIS live frame bridge", "success")

    def _on_health_updated(self, snapshot):
        """Apply incoming background system health snapshot onto top health bar."""
        if hasattr(self, "_health_bar") and self._health_bar is not None:
            self._health_bar.apply_snapshot(snapshot)

    def _on_mode_synced(self, mode_str: str):
        """Keep terminal prompt and health monitor synced when operating mode changes."""
        if hasattr(self, "_terminal_widget") and self._terminal_widget is not None:
            self._terminal_widget._refresh_prompt()
        if hasattr(self, "_health_monitor") and self._health_monitor is not None:
            self._health_monitor.refresh_now()

    def _on_terminal_expand_toggled(self, expanded: bool):
        """Expand or restore the single live JarvisTerminalWidget without losing session state."""
        central = self.centralWidget()
        if central is None or not hasattr(self, "_terminal_widget"):
            return
        if expanded:
            self._right_layout.removeWidget(self._terminal_widget)
            self._health_bar.hide()
            self._main_splitter.hide()
            self._terminal_fullscreen_layout.addWidget(self._terminal_widget)
            self._terminal_fullscreen_container.setGeometry(central.rect())
            self._terminal_fullscreen_container.show()
            self._terminal_fullscreen_container.raise_()
            self._terminal_widget._input_edit.setFocus()
        else:
            self._terminal_fullscreen_container.hide()
            self._terminal_fullscreen_layout.removeWidget(self._terminal_widget)
            self._right_layout.addWidget(self._terminal_widget, 1)
            self._health_bar.show()
            self._main_splitter.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if (
            hasattr(self, "_terminal_fullscreen_container")
            and self._terminal_fullscreen_container.isVisible()
            and self.centralWidget() is not None
        ):
            self._terminal_fullscreen_container.setGeometry(self.centralWidget().rect())

    def start(self):
        """Start dashboard display updates."""
        self._running = True
        self._webcam_widget.start()
        if hasattr(self, "_health_monitor") and self._health_monitor is not None:
            self._health_monitor.start()

    def stop(self):
        """Stop dashboard display updates."""
        self._running = False
        if self._fps_timer.isActive():
            self._fps_timer.stop()
        if hasattr(self, "_health_monitor") and self._health_monitor is not None:
            self._health_monitor.stop()
            if getattr(self, "_health_signal_connected", False):
                self._health_signal_connected = False
                try:
                    self._health_monitor.health_updated.disconnect(self._on_health_updated)
                except Exception:
                    pass
        self._webcam_widget.stop()
        if hasattr(self, "_terminal_widget") and self._terminal_widget is not None:
            self._terminal_widget.stop()
        if hasattr(self, "_chat_widget") and self._chat_widget is not None:
            self._chat_widget.stop()
        if self._connected_signals is not None:
            try:
                self._connected_signals.frame_ready.disconnect(self._webcam_widget.push_frame)
            except Exception:
                pass
            if hasattr(self._connected_signals, "chat_entry_added"):
                try:
                    self._connected_signals.chat_entry_added.disconnect(self._chat_widget.receive_external_message)
                except Exception:
                    pass
            if hasattr(self._connected_signals, "mode_changed"):
                try:
                    self._connected_signals.mode_changed.disconnect(self._chat_widget.set_mode)
                except Exception:
                    pass
            self._connected_signals = None

    def closeEvent(self, event):
        self.stop()
        self.shutdown_requested.emit()
        super().closeEvent(event)


class DashboardApp:
    """Application runner for the dashboard."""

    def __init__(self, dashboard: Dashboard):
        self._dashboard = dashboard
        self._running = False

    def run(self):
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)
        app.setStyleSheet(JARVIS_DARK_THEME)
        app.setPalette(get_widget_style())
        self._dashboard.show()
        self._running = True
        sys.exit(app.exec())

    def stop(self):
        self._running = False


def main():
    """Run the JARVIS 3 Dashboard with integrated JARVISAISystem."""
    from PySide6.QtWidgets import QApplication
    from main import JARVISAISystem

    app = QApplication(sys.argv)
    app.setStyleSheet(JARVIS_DARK_THEME)
    app.setPalette(get_widget_style())

    jarvis = JARVISAISystem()
    dashboard = Dashboard(jarvis_system=jarvis)
    dashboard.start()
    dashboard.show()

    jarvis.start_background(speak_greeting=True)

    exit_code = app.exec()
    try:
        jarvis.shutdown()
    except Exception:
        pass
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
