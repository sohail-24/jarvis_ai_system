"""
JARVIS AI Integrated Chat Widgets (Stage 8 Split Layout)
========================================================
Left Column:  ChatHistoryWidget   (JARVIS Avatar, Welcome Card, Scrollable History)
Bottom-Middle: AssistantPromptWidget (Input, Send, Loading Indicator, Quick Actions)
Controller:   ChatPanel            (Coordinates worker thread, queued signals & shared state)
"""

from datetime import datetime
import math
import threading
from typing import Dict, List, Optional

from PySide6.QtCore import Qt, QSize, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap, QPolygonF, QRadialGradient
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class JarvisAvatarWidget(QWidget):
    """Compact glowing concentric-ring JARVIS neural core emblem."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(40, 40)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        cx, cy = self.width() / 2.0, self.height() / 2.0
        grad = QRadialGradient(cx, cy, 19)
        grad.setColorAt(0.0, QColor(0, 255, 255, 210))
        grad.setColorAt(0.45, QColor(0, 170, 230, 110))
        grad.setColorAt(1.0, QColor(7, 15, 28, 0))
        painter.setBrush(grad)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(1, 1, 38, 38)

        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(0, 229, 255, 220), 1.6))
        painter.drawEllipse(4, 4, 32, 32)

        painter.setPen(QPen(QColor(0, 140, 255, 200), 1.3))
        painter.drawEllipse(9, 9, 22, 22)

        painter.setBrush(QColor(0, 255, 255))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(16, 16, 8, 8)


class ChatInputEdit(QPlainTextEdit):
    """Multi-line chat input where Enter sends and Shift+Enter inserts a newline."""

    submit_requested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setPlaceholderText("Ask JARVIS anything...")
        self.setMinimumHeight(40)
        self.setMaximumHeight(86)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setTabChangesFocus(True)
        self.setStyleSheet("""
            QPlainTextEdit {
                background-color: #09101d;
                color: #eaf7ff;
                border: 1px solid #1e3e5c;
                border-radius: 8px;
                padding: 7px 10px;
                font-size: 11px;
                selection-background-color: #0078ff;
            }
            QPlainTextEdit:focus {
                border: 1px solid #00e5ff;
                background-color: #0b1424;
            }
        """)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            if event.modifiers() & Qt.ShiftModifier:
                super().keyPressEvent(event)
                return
            event.accept()
            self.submit_requested.emit()
            return
        super().keyPressEvent(event)


class ChatMessageBubble(QFrame):
    """Single styled message bubble with role label and timestamp."""

    def __init__(
        self,
        role: str,
        text: str,
        timestamp: str,
        source: str = "text",
        parent=None,
    ):
        super().__init__(parent)
        is_user = role == "user"
        self.setObjectName("userBubble" if is_user else "assistantBubble")
        self.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Minimum)

        if is_user:
            self.setStyleSheet("""
                QFrame#userBubble {
                    background-color: #0c2738;
                    border: 1px solid #00c4dc;
                    border-radius: 10px;
                }
            """)
            sender_text = "YOU · VOICE" if source == "voice" else "YOU"
            sender_color = "#00ffff"
            body_color = "#edfcff"
        else:
            self.setStyleSheet("""
                QFrame#assistantBubble {
                    background-color: #101929;
                    border: 1px solid #1f3c58;
                    border-radius: 10px;
                }
            """)
            sender_text = "JARVIS · VOICE" if source == "voice" else "JARVIS"
            sender_color = "#38e8ff"
            body_color = "#dbe9f6"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 7)
        layout.setSpacing(3)

        meta_layout = QHBoxLayout()
        meta_layout.setContentsMargins(0, 0, 0, 0)
        meta_layout.setSpacing(8)

        sender_label = QLabel(sender_text)
        sender_label.setFont(QFont("Helvetica", 8, QFont.Bold))
        sender_label.setStyleSheet(f"color: {sender_color}; border: none; background: transparent;")

        time_label = QLabel(timestamp)
        time_label.setFont(QFont("Helvetica", 8))
        time_label.setStyleSheet("color: #6d8ba6; border: none; background: transparent;")

        meta_layout.addWidget(sender_label)
        meta_layout.addStretch()
        meta_layout.addWidget(time_label)

        body_label = QLabel(text)
        body_label.setWordWrap(True)
        body_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        body_label.setStyleSheet(
            f"color: {body_color}; font-size: 11px; border: none; background: transparent;"
        )
        self._body_label = body_label

        layout.addLayout(meta_layout)
        layout.addWidget(body_label)

    def set_text(self, text: str) -> None:
        """Update bubble text cleanly on the Qt main thread during streaming."""
        self._body_label.setText(text)


class ChatHistoryWidget(QFrame):
    """Left Column — JARVIS AI CHAT panel with avatar, welcome card & scrollable history."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("leftChatPanel")
        self.setStyleSheet("""
            QFrame#leftChatPanel {
                background-color: #0b1220;
                border: 1px solid #18344e;
                border-radius: 10px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        header_row.setContentsMargins(2, 0, 2, 0)

        self._header_label = QLabel("JARVIS AI CHAT")
        self._header_label.setFont(QFont("Helvetica", 10, QFont.Bold))
        self._header_label.setStyleSheet("color: #00e5ff; letter-spacing: 0.8px; border: none; background: transparent;")

        self._history_badge = QLabel("MODE: CHAT")
        self._history_badge.setFont(QFont("Helvetica", 8, QFont.Bold))
        self._history_badge.setStyleSheet(
            "color: #00e5ff; background-color: #0a2634; "
            "border: 1px solid #00a8b5; border-radius: 4px; padding: 1px 6px;"
        )

        header_row.addWidget(self._header_label)
        header_row.addStretch()
        header_row.addWidget(self._history_badge)
        layout.addLayout(header_row)

        # Avatar & welcome banner
        welcome_card = QFrame()
        welcome_card.setObjectName("jarvisWelcomeCard")
        welcome_card.setStyleSheet("""
            QFrame#jarvisWelcomeCard {
                background-color: #0e192c;
                border: 1px solid #1d4668;
                border-radius: 8px;
            }
        """)
        welcome_layout = QHBoxLayout(welcome_card)
        welcome_layout.setContentsMargins(8, 8, 8, 8)
        welcome_layout.setSpacing(10)

        self._avatar = JarvisAvatarWidget(welcome_card)
        welcome_layout.addWidget(self._avatar)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        welcome_title = QLabel("JARVIS Neural Core")
        welcome_title.setFont(QFont("Helvetica", 10, QFont.Bold))
        welcome_title.setStyleSheet("color: #00ffff; border: none; background: transparent;")

        welcome_msg = QLabel("Welcome back, Sir. Ask a question or issue a voice command.")
        welcome_msg.setWordWrap(True)
        welcome_msg.setStyleSheet("color: #9cb9d4; font-size: 10px; border: none; background: transparent;")

        text_col.addWidget(welcome_title)
        text_col.addWidget(welcome_msg)
        welcome_layout.addLayout(text_col, 1)
        layout.addWidget(welcome_card)

        self._scroll_area = QScrollArea()
        self._scroll_area.setWidgetResizable(True)
        self._scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._scroll_area.setStyleSheet("""
            QScrollArea {
                background-color: #070c16;
                border: 1px solid #152b42;
                border-radius: 8px;
            }
            QScrollBar:vertical {
                background: #080e1a;
                width: 7px;
                margin: 2px;
            }
            QScrollBar::handle:vertical {
                background: #214563;
                border-radius: 3px;
                min-height: 20px;
            }
            QScrollBar::handle:vertical:hover {
                background: #00e5ff;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
        """)

        self._messages_container = QWidget()
        self._messages_container.setStyleSheet("background-color: #070c16; border: none;")
        self._messages_layout = QVBoxLayout(self._messages_container)
        self._messages_layout.setContentsMargins(8, 8, 8, 8)
        self._messages_layout.setSpacing(8)
        self._messages_layout.addStretch()

        self._scroll_area.setWidget(self._messages_container)
        layout.addWidget(self._scroll_area, 1)


def _build_mic_icon(enabled: bool) -> QIcon:
    """Render a crisp vector microphone icon (illuminated cyan when ON, muted slashed when OFF)."""
    from PySide6.QtCore import QPointF

    pm = QPixmap(22, 22)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)

    color = QColor("#00ffff") if enabled else QColor("#6d849c")
    pen = QPen(color, 1.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(QColor(0, 229, 255, 65) if enabled else Qt.NoBrush)

    # Mic capsule
    p.drawRoundedRect(8, 3, 6, 9, 3, 3)
    # Receiver arc & stem
    p.setBrush(Qt.NoBrush)
    p.drawArc(5, 6, 12, 9, 180 * 16, 180 * 16)
    p.drawLine(QPointF(11, 15), QPointF(11, 19))
    p.drawLine(QPointF(7.5, 19), QPointF(14.5, 19))

    if not enabled:
        slash_pen = QPen(QColor("#ff6b85"), 1.7, Qt.SolidLine, Qt.RoundCap)
        p.setPen(slash_pen)
        p.drawLine(QPointF(4, 18), QPointF(18, 4))

    p.end()
    return QIcon(pm)


def _build_send_icon() -> QIcon:
    """Render a crisp forward arrow/send icon."""
    from PySide6.QtCore import QPointF

    pm = QPixmap(16, 16)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#00ffff"))
    poly = QPolygonF([
        QPointF(2.0, 2.5),
        QPointF(14.5, 8.0),
        QPointF(2.0, 13.5),
        QPointF(4.8, 8.0),
    ])
    p.drawPolygon(poly)
    p.end()
    return QIcon(pm)


class VoiceWaveformWidget(QWidget):
    """
    State-driven voice activity indicator synced strictly to JARVIS voice lifecycle states.

    States:
    - IDLE: subtle static waveform
    - LISTENING: animated cyan waveform
    - PROCESSING: flowing cyan/purple animation
    - SPEAKING: stronger animated cyan/emerald waveform while JARVIS speaks
    - DISABLED: muted inactive waveform

    Note: visualizes voice lifecycle state rather than raw microphone PCM amplitude.
    """

    VALID_STATES = ("IDLE", "LISTENING", "PROCESSING", "SPEAKING", "DISABLED")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("voiceWaveformWidget")
        self.setMinimumHeight(24)
        self.setMaximumHeight(28)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._state: str = "DISABLED"
        self._phase: float = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance_animation)
        self.setToolTip("Voice activity state indicator (state-driven, not raw audio amplitude)")

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str) -> None:
        normalized = (state or "IDLE").strip().upper()
        if normalized not in self.VALID_STATES:
            normalized = "IDLE"
        if normalized == self._state:
            return
        self._state = normalized
        if normalized in ("LISTENING", "PROCESSING", "SPEAKING"):
            if not self._timer.isActive():
                self._timer.start(55)
        else:
            if self._timer.isActive():
                self._timer.stop()
            self._phase = 0.0
        self.update()

    def stop(self) -> None:
        if self._timer.isActive():
            self._timer.stop()

    def _advance_animation(self) -> None:
        self._phase = (self._phase + 0.35) % (math.tau * 4)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w = float(self.width())
        h = float(self.height())
        cy = h / 2.0

        dot_color = QColor("#2a4d69") if self._state == "DISABLED" else QColor("#00b8d4")
        painter.setBrush(dot_color)
        painter.setPen(Qt.NoPen)
        for offset in (6.0, 14.0):
            if w > 80:
                painter.drawEllipse(int(offset - 1.5), int(cy - 1.5), 3, 3)
                painter.drawEllipse(int(w - offset - 1.5), int(cy - 1.5), 3, 3)

        if self._state == "DISABLED":
            base_color = QColor("#354b5e")
            amp = 0.0
        elif self._state == "IDLE":
            base_color = QColor("#00c4dc")
            amp = 2.0
        elif self._state == "LISTENING":
            base_color = QColor("#00ffff")
            amp = max(4.0, (h * 0.36))
        elif self._state == "PROCESSING":
            base_color = QColor("#b86bff")
            amp = max(3.5, (h * 0.32))
        else:  # SPEAKING
            base_color = QColor("#00ffbf")
            amp = max(5.0, (h * 0.44))

        left_x = 24.0 if w > 80 else 6.0
        right_x = max(left_x + 16.0, w - (24.0 if w > 80 else 6.0))
        mid_span = right_x - left_x
        bar_count = 17

        pen = QPen(base_color, 2.0, Qt.SolidLine, Qt.RoundCap)
        painter.setPen(pen)

        shoulder = min(18.0, mid_span * 0.16)
        painter.drawLine(int(left_x), int(cy), int(left_x + shoulder), int(cy))
        painter.drawLine(int(right_x - shoulder), int(cy), int(right_x), int(cy))

        wave_start = left_x + shoulder + 3.0
        wave_end = right_x - shoulder - 3.0
        wave_span = max(10.0, wave_end - wave_start)
        bar_step = wave_span / float(max(1, bar_count - 1))

        for i in range(bar_count):
            x = wave_start + i * bar_step
            norm = (i / float(max(1, bar_count - 1))) * 2.0 - 1.0
            envelope = max(0.18, 1.0 - (norm * norm))
            if self._state == "DISABLED":
                half_h = 1.0
            elif self._state == "IDLE":
                half_h = 2.2 * envelope
            elif self._state == "PROCESSING":
                # Flowing cyan/purple wave alternation
                bar_col = QColor("#00e5ff") if (i + int(self._phase * 2)) % 2 == 0 else QColor("#b86bff")
                painter.setPen(QPen(bar_col, 2.0, Qt.SolidLine, Qt.RoundCap))
                half_h = (2.0 + amp * abs(math.cos(self._phase * 1.4 - i * 0.45))) * envelope
            elif self._state == "SPEAKING":
                half_h = (2.5 + amp * abs(math.sin(self._phase * 1.9 + i * 0.55))) * envelope
            else:  # LISTENING
                half_h = (2.0 + amp * abs(math.sin(self._phase + i * 0.5))) * envelope
            painter.drawLine(int(x), int(cy - half_h), int(x), int(cy + half_h))


class AssistantPromptWidget(QFrame):
    """
    Bottom-Middle — Refined JARVIS AI Assistant Control Panel (Stage 13D):
      1. Single compact Voice Intelligence header (core icon, title, waveform, single Mic ON/OFF button)
      2. Large comfortable Message Input + modern arrow Send button
      3. Equally aligned Bottom Control Row: [ CHAT ] [ THINK ] [ AGENT ] [ HAND TRACKING ]
    """

    voice_toggled = Signal(bool)
    mic_clicked = Signal()
    hand_tracking_toggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("assistantPromptPanel")
        self.setStyleSheet("""
            QFrame#assistantPromptPanel {
                background-color: #0b1220;
                border: 1px solid #193854;
                border-radius: 10px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(7)

        # ===== SECTION 1: COMPACT VOICE INTELLIGENCE HEADER =====
        self._voice_section = QFrame(self)
        self._voice_section.setObjectName("voiceIntelligenceCard")
        self._voice_section.setFixedHeight(42)
        self._voice_section.setStyleSheet("""
            QFrame#voiceIntelligenceCard {
                background-color: #07111e;
                border: 1px solid #134a66;
                border-radius: 8px;
            }
        """)
        voice_header = QHBoxLayout(self._voice_section)
        voice_header.setContentsMargins(10, 4, 8, 4)
        voice_header.setSpacing(8)

        voice_dot = QLabel("◉")
        voice_dot.setStyleSheet("color: #00ffff; font-size: 12px; border: none; background: transparent;")

        self._title_label = QLabel("JARVIS AI ASSISTANT")
        self._title_label.setFont(QFont("Helvetica", 9, QFont.Bold))
        self._title_label.setStyleSheet("color: #00e5ff; letter-spacing: 0.9px; border: none; background: transparent;")

        self._waveform = VoiceWaveformWidget(self._voice_section)

        self._voice_state_label = QLabel("OFF")
        self._voice_state_label.setObjectName("voiceStateLabel")
        self._voice_state_label.setFont(QFont("Helvetica", 7, QFont.Bold))
        self._voice_state_label.setStyleSheet(
            "color: #7b92a8; background-color: #0e1622; border: 1px solid #223548; border-radius: 4px; padding: 1px 6px;"
        )

        self._status_badge = QLabel("CHAT · READY")
        self._status_badge.setFont(QFont("Helvetica", 7, QFont.Bold))
        self._status_badge.setStyleSheet(
            "color: #00ffff; background-color: #0b2634; "
            "border: 1px solid #00a8b5; border-radius: 4px; padding: 1px 6px;"
        )

        # Single master Voice ON/OFF control: Microphone icon button (OFF by default)
        self._btn_mic = QPushButton("")
        self._btn_mic.setObjectName("voiceMicButton")
        self._btn_mic.setAccessibleName("Voice Microphone")
        self._btn_mic.setCheckable(True)
        self._btn_mic.setChecked(False)
        self._btn_mic.setCursor(Qt.PointingHandCursor)
        self._btn_mic.setFixedSize(32, 28)
        self._btn_mic.setIconSize(QSize(18, 18))
        self._btn_mic.setToolTip("Voice Intelligence: OFF (click microphone to enable)")
        self._btn_mic.setStyleSheet("""
            QPushButton#voiceMicButton {
                background-color: #0e1726;
                border: 1px solid #253b52;
                border-radius: 7px;
                min-width: 30px; min-height: 26px; padding: 2px;
            }
            QPushButton#voiceMicButton:checked {
                background-color: #083344;
                border: 1px solid #00ffff;
            }
            QPushButton#voiceMicButton:hover {
                border: 1px solid #40ffff;
                background-color: #13253b;
            }
        """)
        self._btn_mic.setIcon(_build_mic_icon(False))
        self._btn_mic.toggled.connect(self._on_mic_toggled)

        voice_header.addWidget(voice_dot)
        voice_header.addWidget(self._title_label)
        voice_header.addWidget(self._waveform, 1)
        voice_header.addWidget(self._voice_state_label)
        voice_header.addWidget(self._status_badge)
        voice_header.addWidget(self._btn_mic)
        layout.addWidget(self._voice_section)

        # ===== SECTION 2: TEXT INPUT SECTION =====
        self._loading_label = QLabel("JARVIS is thinking...")
        self._loading_label.setFont(QFont("Helvetica", 9, QFont.Bold))
        self._loading_label.setStyleSheet(
            "color: #00ffff; background-color: #0c2231; "
            "border: 1px solid #174c66; border-radius: 5px; padding: 3px 8px;"
        )
        self._loading_label.setVisible(False)
        layout.addWidget(self._loading_label)

        input_row = QHBoxLayout()
        input_row.setContentsMargins(0, 0, 0, 0)
        input_row.setSpacing(6)

        self._input_edit = ChatInputEdit()

        self._send_button = QPushButton("Send")
        self._send_button.setIcon(_build_send_icon())
        self._send_button.setIconSize(QSize(14, 14))
        self._send_button.setMinimumWidth(78)
        self._send_button.setMaximumWidth(92)
        self._send_button.setMinimumHeight(48)
        self._send_button.setCursor(Qt.PointingHandCursor)
        self._send_button.setToolTip("Send message (Enter) · Newline (Shift+Enter)")
        self._send_button.setStyleSheet("""
            QPushButton {
                background-color: #0b4c63;
                color: #ecfcff;
                border: 1px solid #00e5ff;
                border-radius: 8px;
                font-weight: bold;
                min-width: 74px;
                padding: 4px 10px;
            }
            QPushButton:hover {
                background-color: #116887;
                border: 1px solid #40ffff;
            }
            QPushButton:pressed {
                background-color: #08394a;
            }
            QPushButton:disabled {
                background-color: #121c27;
                color: #4f6778;
                border: 1px solid #1e2d3b;
            }
        """)

        input_row.addWidget(self._input_edit, 1)
        input_row.addWidget(self._send_button)
        layout.addLayout(input_row, 1)

        # ===== SECTION 3: EQUALLY ALIGNED BOTTOM CONTROL ROW =====
        # [ CHAT ] [ THINK ] [ AGENT ] [ HAND TRACKING ]
        mode_row = QHBoxLayout()
        mode_row.setContentsMargins(0, 0, 0, 0)
        mode_row.setSpacing(6)

        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)

        self._btn_mode_chat = QPushButton("CHAT")
        self._btn_mode_think = QPushButton("THINK")
        self._btn_mode_agent = QPushButton("AGENT")

        self._mode_buttons: Dict[str, QPushButton] = {
            "chat": self._btn_mode_chat,
            "think": self._btn_mode_think,
            "agent": self._btn_mode_agent,
        }

        mode_styles = {
            "chat": """
                QPushButton {
                    background-color: #0c1422; color: #6e92ad;
                    border: 1px solid #1a324a; border-radius: 7px;
                    font-size: 10px; font-weight: bold; min-height: 28px; min-width: 56px;
                }
                QPushButton:hover { background-color: #112236; border: 1px solid #00e5ff; color: #d8f8ff; }
                QPushButton:checked {
                    background-color: #083344; color: #00ffff;
                    border: 2px solid #00ffff;
                }
            """,
            "think": """
                QPushButton {
                    background-color: #110f20; color: #8c7ead;
                    border: 1px solid #28214a; border-radius: 7px;
                    font-size: 10px; font-weight: bold; min-height: 28px; min-width: 56px;
                }
                QPushButton:hover { background-color: #1d1738; border: 1px solid #b86bff; color: #f1e6ff; }
                QPushButton:checked {
                    background-color: #261447; color: #e2baff;
                    border: 2px solid #b86bff;
                }
            """,
            "agent": """
                QPushButton {
                    background-color: #0a1714; color: #71a691;
                    border: 1px solid #193b2f; border-radius: 7px;
                    font-size: 10px; font-weight: bold; min-height: 28px; min-width: 56px;
                }
                QPushButton:hover { background-color: #0f2922; border: 1px solid #00e68c; color: #e2fff3; }
                QPushButton:checked {
                    background-color: #0a3829; color: #00ff9d;
                    border: 2px solid #00ff9d;
                }
            """,
        }

        for mode_key, btn in self._mode_buttons.items():
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(mode_styles[mode_key])
            self._mode_group.addButton(btn)
            mode_row.addWidget(btn, 1)

        self._btn_mode_chat.setChecked(True)

        self._btn_hand_tracking = QPushButton("HAND TRACKING · OFF")
        self._btn_hand_tracking.setObjectName("assistantHandTrackingButton")
        self._btn_hand_tracking.setCheckable(True)
        self._btn_hand_tracking.setChecked(False)
        self._btn_hand_tracking.setCursor(Qt.PointingHandCursor)
        self._btn_hand_tracking.setStyleSheet("""
            QPushButton#assistantHandTrackingButton {
                background-color: #12151f; color: #8e9fb3;
                border: 1px solid #2c3e52; border-radius: 7px;
                font-size: 9px; font-weight: bold; min-height: 28px; min-width: 104px; padding: 2px 6px;
            }
            QPushButton#assistantHandTrackingButton:hover {
                background-color: #1d212b; border: 1px solid #ffb84d; color: #ffe7bf;
            }
            QPushButton#assistantHandTrackingButton:checked {
                background-color: #241b0a; color: #ffd166;
                border: 2px solid #00e5ff;
            }
        """)
        self._btn_hand_tracking.toggled.connect(self._on_hand_tracking_button_toggled)
        mode_row.addWidget(self._btn_hand_tracking, 1)

        layout.addLayout(mode_row)

    def _on_hand_tracking_button_toggled(self, checked: bool) -> None:
        enabled = bool(checked)
        self._btn_hand_tracking.setText("HAND TRACKING · ON" if enabled else "HAND TRACKING · OFF")
        self.hand_tracking_toggled.emit(enabled)

    def _on_mic_toggled(self, checked: bool) -> None:
        enabled = bool(checked)
        self._apply_voice_visuals(enabled, "IDLE" if enabled else "DISABLED")
        self.voice_toggled.emit(enabled)

    def _apply_voice_visuals(self, enabled: bool, lifecycle_state: str) -> None:
        self._btn_mic.blockSignals(True)
        self._btn_mic.setChecked(enabled)
        self._btn_mic.setIcon(_build_mic_icon(enabled))
        self._btn_mic.setToolTip(
            "Voice Intelligence: ON (click microphone to mute)"
            if enabled
            else "Voice Intelligence: OFF (click microphone to enable)"
        )
        self._btn_mic.blockSignals(False)

        self._voice_section.setStyleSheet(
            """
            QFrame#voiceIntelligenceCard {
                background-color: #071625;
                border: 1px solid #00d8f0;
                border-radius: 8px;
            }
            """
            if enabled
            else """
            QFrame#voiceIntelligenceCard {
                background-color: #07111e;
                border: 1px solid #16334c;
                border-radius: 8px;
            }
            """
        )

        norm_state = (lifecycle_state or ("IDLE" if enabled else "DISABLED")).strip().upper()
        if not enabled:
            norm_state = "DISABLED"
        self._waveform.set_state(norm_state)
        self._voice_state_label.setText("OFF" if norm_state == "DISABLED" else norm_state)
        state_style = {
            "IDLE": "color: #00e5ff; background-color: #092234; border: 1px solid #1c4e6e;",
            "LISTENING": "color: #00ffff; background-color: #0a3444; border: 1px solid #00ffff;",
            "PROCESSING": "color: #d59eff; background-color: #241342; border: 1px solid #b86bff;",
            "SPEAKING": "color: #00ffbf; background-color: #092c2a; border: 1px solid #00d8a8;",
            "DISABLED": "color: #7b92a8; background-color: #0e1622; border: 1px solid #223548;",
        }.get(norm_state, "color: #00e5ff; background-color: #092234; border: 1px solid #1c4e6e;")
        self._voice_state_label.setStyleSheet(f"{state_style} border-radius: 4px; padding: 1px 6px;")

    def set_voice_state(self, enabled: bool, lifecycle_state: Optional[str] = None) -> None:
        enabled = bool(enabled)
        target_state = lifecycle_state if lifecycle_state is not None else ("IDLE" if enabled else "DISABLED")
        self._apply_voice_visuals(enabled, target_state)

    def set_hand_tracking_state(self, enabled: bool) -> None:
        on = bool(enabled)
        self._btn_hand_tracking.blockSignals(True)
        self._btn_hand_tracking.setChecked(on)
        self._btn_hand_tracking.setText("HAND TRACKING · ON" if on else "HAND TRACKING · OFF")
        self._btn_hand_tracking.blockSignals(False)


class ChatPanel(QWidget):
    """
    Integrated AI Chat coordinator spanning Left Column history and Bottom-Middle prompt input.

    All UI updates occur exclusively on the Qt main thread via queued signals.
    """

    _ai_stream_chunk = Signal(int, str)
    _ai_status_updated = Signal(int, str)
    _ai_response_ready = Signal(int, str)
    _ai_error_ready = Signal(int, str)
    mode_changed = Signal(str)

    _MODE_BADGE_STYLES = {
        "chat": (
            "#00ffff",
            "color: #00ffff; background-color: #0b2634; border: 1px solid #00a8b5; border-radius: 4px; padding: 1px 6px;",
        ),
        "think": (
            "#d59eff",
            "color: #d59eff; background-color: #241342; border: 1px solid #b86bff; border-radius: 4px; padding: 1px 6px;",
        ),
        "agent": (
            "#00ff9d",
            "color: #00ff9d; background-color: #0a3326; border: 1px solid #00e68c; border-radius: 4px; padding: 1px 6px;",
        ),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ai_chat = None
        self._ai_lock: Optional[threading.Lock] = None
        self._mode_manager = None
        self._current_mode: str = "chat"
        self._running = True
        self._is_loading = False
        self._request_counter = 0
        self._active_request_id = 0
        self._loading_step = 0
        self._messages: List[Dict[str, str]] = []
        self._streaming_bubbles: Dict[int, Dict[str, Any]] = {}

        self.history_widget = ChatHistoryWidget(parent)
        self.assistant_widget = AssistantPromptWidget(parent)

        # Preserve direct attribute accessors used across tests and dashboard wiring
        self._scroll_area = self.history_widget._scroll_area
        self._messages_container = self.history_widget._messages_container
        self._messages_layout = self.history_widget._messages_layout
        self._input_edit = self.assistant_widget._input_edit
        self._send_button = self.assistant_widget._send_button
        self._loading_label = self.assistant_widget._loading_label
        self._status_badge = self.assistant_widget._status_badge
        self._mode_buttons = self.assistant_widget._mode_buttons

        for mode_key, btn in self._mode_buttons.items():
            btn.toggled.connect(lambda checked, mk=mode_key: self._on_mode_button_toggled(mk, checked))

        self._input_edit.submit_requested.connect(self.submit_message)
        self._send_button.clicked.connect(self.submit_message)

        self._ai_stream_chunk.connect(self._on_ai_stream_chunk, Qt.QueuedConnection)
        self._ai_status_updated.connect(self._on_ai_status_updated, Qt.QueuedConnection)
        self._ai_response_ready.connect(self._on_ai_response_ready, Qt.QueuedConnection)
        self._ai_error_ready.connect(self._on_ai_error_ready, Qt.QueuedConnection)

        self._loading_timer = QTimer(self)
        self._loading_timer.timeout.connect(self._advance_loading_indicator)

    def set_ai_backend(self, ai_chat=None, ai_lock: Optional[threading.Lock] = None, mode_manager=None):
        """Attach the shared AIChatModule and ModeManager instances without creating duplicates."""
        self._ai_chat = ai_chat
        self._ai_lock = ai_lock
        self._mode_manager = mode_manager
        if mode_manager is not None:
            self.set_mode(mode_manager.current_mode.value, sync_backend=False)

    @property
    def current_mode(self) -> str:
        """Return currently selected mode string ('chat', 'think', or 'agent')."""
        return self._current_mode

    def _on_mode_button_toggled(self, mode_key: str, checked: bool):
        if checked:
            self.set_mode(mode_key, sync_backend=True)

    def set_mode(self, mode, sync_backend: bool = True):
        """Activate exactly one mode ('chat', 'think', or 'agent') and update mode styling."""
        normalized = (getattr(mode, "value", mode) or "chat").strip().lower()
        if normalized not in self._mode_buttons:
            return

        changed = self._current_mode != normalized
        self._current_mode = normalized

        for mk, btn in self._mode_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(mk == normalized)
            btn.blockSignals(False)

        _, badge_style = self._MODE_BADGE_STYLES[normalized]
        self.history_widget._history_badge.setText(f"MODE: {normalized.upper()}")
        self.history_widget._history_badge.setStyleSheet(badge_style)
        state_word = "ACTIVE" if self._is_loading else "READY"
        self._status_badge.setText(f"{normalized.upper()} · {state_word}")
        self._status_badge.setStyleSheet(badge_style)

        if sync_backend and self._mode_manager is not None:
            self._mode_manager.set_mode(normalized)
        if changed:
            self.mode_changed.emit(normalized)

    @property
    def messages(self) -> List[Dict[str, str]]:
        """Return a copy of displayed chat messages."""
        return list(self._messages)

    @property
    def is_loading(self) -> bool:
        """Whether an AI response request is currently in flight."""
        return self._is_loading

    def _insert_bubble(
        self,
        role: str,
        text: str,
        source: str = "text",
        timestamp: Optional[str] = None,
    ):
        """Create and insert a chat bubble widget plus message-history record."""
        normalized_role = "user" if role == "user" else "assistant"
        ts = timestamp or datetime.now().strftime("%H:%M")

        row_widget = QWidget()
        row_widget.setStyleSheet("background: transparent; border: none;")
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(0, 0, 0, 0)
        row_layout.setSpacing(6)

        bubble = ChatMessageBubble(normalized_role, text, ts, source=source)
        viewport_width = max(180, self._scroll_area.viewport().width())
        bubble.setMaximumWidth(max(160, int(viewport_width * 0.85)))

        if normalized_role == "user":
            row_layout.addStretch(1)
            row_layout.addWidget(bubble)
            alignment = "right"
        else:
            row_layout.addWidget(bubble)
            row_layout.addStretch(1)
            alignment = "left"

        insert_index = max(0, self._messages_layout.count() - 1)
        self._messages_layout.insertWidget(insert_index, row_widget)

        entry = {
            "role": normalized_role,
            "content": text,
            "timestamp": ts,
            "source": source,
            "alignment": alignment,
        }
        self._messages.append(entry)
        QTimer.singleShot(0, self._scroll_to_bottom)
        return bubble, entry

    def append_message(
        self,
        role: str,
        text: str,
        source: str = "text",
        timestamp: Optional[str] = None,
    ):
        """Append a styled chat bubble aligned right for user and left for JARVIS."""
        cleaned = (text or "").strip()
        if not cleaned:
            return
        self._insert_bubble(role=role, text=cleaned, source=source, timestamp=timestamp)

    def receive_external_message(self, role: str, text: str, source: str = "voice"):
        """Display voice-originated queries/responses without triggering duplicate AI or TTS calls."""
        if not self._running:
            return
        self.append_message(role=role, text=text, source=source)

    def _scroll_to_bottom(self):
        scrollbar = self._scroll_area.verticalScrollBar()
        if scrollbar is not None:
            scrollbar.setValue(scrollbar.maximum())

    def _set_loading(self, loading: bool):
        self._is_loading = loading
        self._send_button.setEnabled(not loading)
        self._loading_label.setVisible(loading)
        mode_upper = self._current_mode.upper()
        if loading:
            self._loading_step = 0
            prefix = "Agent is planning" if self._current_mode == "agent" else "JARVIS is thinking"
            self._loading_label.setText(f"{prefix}.")
            self._status_badge.setText(f"{mode_upper} · BUSY")
            if not self._loading_timer.isActive():
                self._loading_timer.start(350)
        else:
            if self._loading_timer.isActive():
                self._loading_timer.stop()
            self._status_badge.setText(f"{mode_upper} · READY")

    def _advance_loading_indicator(self):
        self._loading_step = (self._loading_step % 3) + 1
        prefix = "Agent is planning" if self._current_mode == "agent" else "JARVIS is thinking"
        self._loading_label.setText(prefix + ("." * self._loading_step))

    def submit_message(self):
        """Send the current user input to the existing AIChatModule on a background thread."""
        if not self._running or self._is_loading:
            return

        query = self._input_edit.toPlainText().strip()
        if not query:
            return

        self._input_edit.clear()
        self.append_message(role="user", text=query, source="text")

        self._request_counter += 1
        request_id = self._request_counter
        self._active_request_id = request_id
        self._set_loading(True)

        worker = threading.Thread(
            target=self._run_ai_request,
            args=(request_id, query),
            name=f"jarvis-chat-{request_id}",
            daemon=True,
        )
        worker.start()

    def _call_backend_for_request(self, request_id: int, query: str) -> str:
        def on_chunk(delta: str):
            if self._running and request_id == self._active_request_id and delta:
                self._emit_stream_chunk(request_id, delta)

        def on_status(status_text: str):
            if self._running and request_id == self._active_request_id and status_text:
                try:
                    self._ai_status_updated.emit(request_id, status_text)
                except RuntimeError:
                    pass

        if self._mode_manager is not None:
            try:
                return self._mode_manager.process_request(
                    query,
                    source="text",
                    stream_callback=on_chunk,
                    status_callback=on_status,
                )
            except TypeError as exc:
                msg = str(exc)
                if "status_callback" not in msg and "stream_callback" not in msg:
                    raise
                try:
                    return self._mode_manager.process_request(query, source="text", stream_callback=on_chunk)
                except TypeError as exc2:
                    if "stream_callback" not in str(exc2):
                        raise
                    return self._mode_manager.process_request(query, source="text")

        try:
            return self._ai_chat.process_query(query, stream_callback=on_chunk)
        except TypeError as exc:
            if "stream_callback" not in str(exc):
                raise
            return self._ai_chat.process_query(query)

    def _on_ai_status_updated(self, request_id: int, status_text: str):
        if not self._running or not self._is_loading or request_id != self._active_request_id:
            return
        self._loading_label.setText(f"{status_text}...")

    def _run_ai_request(self, request_id: int, query: str):
        """Execute active mode request off the Qt main thread and emit queued result signals."""
        if not self._running or request_id != self._active_request_id:
            return

        if self._mode_manager is None and self._ai_chat is None:
            self._emit_error(request_id, "AI Chat Module is not connected yet.")
            return

        try:
            lock = self._ai_lock
            if lock is not None:
                with lock:
                    response = self._call_backend_for_request(request_id, query)
            else:
                response = self._call_backend_for_request(request_id, query)

            if not self._running or request_id != self._active_request_id:
                return

            if not response or not str(response).strip():
                self._emit_error(request_id, "I did not receive a response. Please try again.")
                return

            self._emit_response(request_id, str(response).strip())
        except Exception as e:
            self._emit_error(request_id, f"AI request failed: {e}")

    def _emit_stream_chunk(self, request_id: int, delta: str):
        if not self._running:
            return
        try:
            self._ai_stream_chunk.emit(request_id, delta)
        except RuntimeError:
            pass

    def _emit_response(self, request_id: int, response: str):
        if not self._running:
            return
        try:
            self._ai_response_ready.emit(request_id, response)
        except RuntimeError:
            pass

    def _emit_error(self, request_id: int, message: str):
        if not self._running:
            return
        try:
            self._ai_error_ready.emit(request_id, message)
        except RuntimeError:
            pass

    def _on_ai_stream_chunk(self, request_id: int, delta: str):
        if not self._running or request_id != self._active_request_id or not delta:
            return
        state = self._streaming_bubbles.get(request_id)
        if state is None:
            initial_text = delta.lstrip()
            if not initial_text:
                return
            bubble, entry = self._insert_bubble(role="assistant", text=initial_text, source="text")
            self._streaming_bubbles[request_id] = {
                "bubble": bubble,
                "entry": entry,
                "buffer": delta,
            }
        else:
            state["buffer"] += delta
            text = state["buffer"].strip()
            state["bubble"].set_text(text)
            state["entry"]["content"] = text
            QTimer.singleShot(0, self._scroll_to_bottom)

    def _on_ai_response_ready(self, request_id: int, response: str):
        if not self._running or request_id != self._active_request_id:
            self._streaming_bubbles.pop(request_id, None)
            return
        self._set_loading(False)
        stream_state = self._streaming_bubbles.pop(request_id, None)
        if stream_state is not None:
            stream_state["bubble"].set_text(response)
            stream_state["entry"]["content"] = response
            QTimer.singleShot(0, self._scroll_to_bottom)
        else:
            self.append_message(role="assistant", text=response, source="text")

    def _on_ai_error_ready(self, request_id: int, error_message: str):
        if not self._running or request_id != self._active_request_id:
            self._streaming_bubbles.pop(request_id, None)
            return
        self._streaming_bubbles.pop(request_id, None)
        self._set_loading(False)
        self.append_message(role="assistant", text=error_message, source="text")

    def cancel_pending(self):
        """Invalidate any in-flight AI request so late results are discarded safely."""
        self._active_request_id += 1
        self._streaming_bubbles.clear()
        self._set_loading(False)

    def stop(self):
        """Stop timers and ignore late worker callbacks during shutdown."""
        self._running = False
        self.cancel_pending()
        if hasattr(self.assistant_widget, "_waveform"):
            self.assistant_widget._waveform.stop()
