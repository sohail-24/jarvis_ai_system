"""
JARVIS 2.0 — Top System Health Bar (Stage 13A)
==============================================
Compact horizontal health bar rendered directly below the JARVIS header bar.
Displays real-time CPU, RAM, Disk, Network, and JARVIS Subsystem Health cards.
"""

from typing import Dict, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from system_monitor import (
    SUBSYSTEM_DISPLAY_ORDER,
    SubsystemHealthState,
    SystemHealthSnapshot,
    format_rate_bytes,
    format_total_bytes,
)


_STATE_COLORS: Dict[str, Tuple[str, str, str]] = {
    "ONLINE": ("#00ffbf", "#092c2a", "#00d8a8"),
    "NORMAL": ("#00ffbf", "#092c2a", "#00d8a8"),
    "ACTIVE": ("#00e5ff", "#092638", "#00c4dc"),
    "IDLE": ("#7eeeff", "#0d2036", "#1e4b6e"),
    "STANDBY": ("#ffd166", "#29210c", "#b88b28"),
    "ELEVATED": ("#ffd166", "#29210c", "#b88b28"),
    "OFFLINE": ("#7b92a8", "#0e1622", "#223548"),
    "N/A": ("#7b92a8", "#0e1622", "#223548"),
    "ERROR": ("#ff6b85", "#2b121c", "#d9435e"),
    "CRITICAL": ("#ff6b85", "#2b121c", "#d9435e"),
}

_SHORT_SUBSYSTEM_LABELS: Dict[str, str] = {
    "AI Chat": "AI",
    "Voice Assistant": "Voice",
    "Camera": "Cam",
    "Hand Tracking": "Hand",
    "Gesture Recognition": "Gest",
    "Cursor Controller": "Cursor",
    "System Tool Gateway": "Gate",
}


def _badge_stylesheet(state_key: str) -> str:
    fg, bg, border = _STATE_COLORS.get(state_key, _STATE_COLORS["N/A"])
    return (
        f"color: {fg}; background-color: {bg}; "
        f"border: 1px solid {border}; border-radius: 4px; padding: 1px 6px;"
    )


def _progress_stylesheet(chunk_color: str = "#00d8f0") -> str:
    return f"""
        QProgressBar {{
            background-color: #0b1524;
            border: 1px solid #18344e;
            border-radius: 3px;
            max-height: 6px;
            min-height: 6px;
            text-align: center;
        }}
        QProgressBar::chunk {{
            background-color: {chunk_color};
            border-radius: 2px;
        }}
    """


class MetricHealthCard(QFrame):
    """Compact telemetry card displaying metric title, reading, detail, progress bar, and status."""

    def __init__(self, card_id: str, title: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName(f"healthCard_{card_id}")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(165)
        self.setFixedHeight(74)
        self.setStyleSheet(f"""
            QFrame#healthCard_{card_id} {{
                background-color: #08101c;
                border: 1px solid #18344e;
                border-radius: 8px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(3)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)

        self.title_label = QLabel(title)
        self.title_label.setFont(QFont("Helvetica", 8, QFont.Bold))
        self.title_label.setStyleSheet("color: #6bc6e6; letter-spacing: 0.7px; border: none; background: transparent;")

        self.status_badge = QLabel("N/A")
        self.status_badge.setObjectName(f"healthBadge_{card_id}")
        self.status_badge.setFont(QFont("Helvetica", 7, QFont.Bold))
        self.status_badge.setAlignment(Qt.AlignCenter)
        self.status_badge.setStyleSheet(_badge_stylesheet("N/A"))

        top_row.addWidget(self.title_label)
        top_row.addStretch()
        top_row.addWidget(self.status_badge)
        layout.addLayout(top_row)

        self.primary_label = QLabel("--")
        self.primary_label.setObjectName(f"healthPrimary_{card_id}")
        self.primary_label.setFont(QFont("Menlo", 10, QFont.Bold))
        self.primary_label.setStyleSheet("color: #e6f7ff; border: none; background: transparent;")
        layout.addWidget(self.primary_label)

        self.detail_label = QLabel("Awaiting reading")
        self.detail_label.setObjectName(f"healthDetail_{card_id}")
        self.detail_label.setFont(QFont("Helvetica", 8))
        self.detail_label.setStyleSheet("color: #8ab0cc; border: none; background: transparent;")
        layout.addWidget(self.detail_label)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setObjectName(f"healthProgress_{card_id}")
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet(_progress_stylesheet("#00d8f0"))
        layout.addWidget(self.progress_bar)

    def set_reading(
        self,
        primary_text: str,
        detail_text: str,
        status_text: str,
        progress_value: Optional[int] = None,
    ) -> None:
        self.primary_label.setText(primary_text)
        self.detail_label.setText(detail_text)
        self.status_badge.setText(status_text)
        self.status_badge.setStyleSheet(_badge_stylesheet(status_text))

        if progress_value is None:
            self.progress_bar.setValue(0)
            self.progress_bar.setStyleSheet(_progress_stylesheet("#243548"))
        else:
            clamped = max(0, min(100, int(progress_value)))
            self.progress_bar.setValue(clamped)
            if status_text in ("CRITICAL", "ERROR"):
                chunk = "#ff5c7a"
            elif status_text == "ELEVATED":
                chunk = "#ffd166"
            else:
                chunk = "#00e5ff"
            self.progress_bar.setStyleSheet(_progress_stylesheet(chunk))


class JarvisStatusHealthCard(QFrame):
    """Compact summary card displaying overall and per-subsystem JARVIS health states."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("healthCard_jarvis_status")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(290)
        self.setFixedHeight(74)
        self.setStyleSheet("""
            QFrame#healthCard_jarvis_status {
                background-color: #08101c;
                border: 1px solid #18344e;
                border-radius: 8px;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)

        self.title_label = QLabel("JARVIS STATUS")
        self.title_label.setFont(QFont("Helvetica", 8, QFont.Bold))
        self.title_label.setStyleSheet("color: #6bc6e6; letter-spacing: 0.7px; border: none; background: transparent;")

        self.summary_label = QLabel("0/7 ONLINE")
        self.summary_label.setObjectName("healthPrimary_jarvis_status")
        self.summary_label.setFont(QFont("Menlo", 8, QFont.Bold))
        self.summary_label.setStyleSheet("color: #d6ecff; border: none; background: transparent;")

        self.overall_badge = QLabel("OFFLINE")
        self.overall_badge.setObjectName("healthBadge_jarvis_status")
        self.overall_badge.setFont(QFont("Helvetica", 7, QFont.Bold))
        self.overall_badge.setAlignment(Qt.AlignCenter)
        self.overall_badge.setStyleSheet(_badge_stylesheet("OFFLINE"))

        top_row.addWidget(self.title_label)
        top_row.addWidget(self.summary_label)
        top_row.addStretch()
        top_row.addWidget(self.overall_badge)
        layout.addLayout(top_row)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(4)
        grid.setVerticalSpacing(3)

        self.subsystem_pills: Dict[str, QLabel] = {}
        for idx, name in enumerate(SUBSYSTEM_DISPLAY_ORDER):
            short = _SHORT_SUBSYSTEM_LABELS.get(name, name)
            pill = QLabel(f"{short}: OFF")
            pill.setObjectName(f"healthSubsystem_{name.replace(' ', '_')}")
            pill.setFont(QFont("Helvetica", 7, QFont.Bold))
            pill.setAlignment(Qt.AlignCenter)
            pill.setToolTip(f"{name}: OFFLINE")
            pill.setStyleSheet(_badge_stylesheet("OFFLINE"))
            row_idx = 0 if idx < 4 else 1
            col_idx = idx if idx < 4 else (idx - 4)
            grid.addWidget(pill, row_idx, col_idx)
            self.subsystem_pills[name] = pill

        layout.addLayout(grid)

    def apply_subsystems(self, snapshot: SystemHealthSnapshot) -> None:
        overall = snapshot.overall_state.value
        self.overall_badge.setText(overall)
        self.overall_badge.setStyleSheet(_badge_stylesheet(overall))
        self.summary_label.setText(
            f"{snapshot.online_count}/{snapshot.total_subsystems} ONLINE · {snapshot.standby_count} STBY"
        )

        short_code = {
            SubsystemHealthState.ONLINE: "ON",
            SubsystemHealthState.STANDBY: "STBY",
            SubsystemHealthState.OFFLINE: "OFF",
            SubsystemHealthState.ERROR: "ERR",
        }
        for name, pill in self.subsystem_pills.items():
            sub = snapshot.subsystems.get(name)
            short = _SHORT_SUBSYSTEM_LABELS.get(name, name)
            if sub is None:
                pill.setText(f"{short}: OFF")
                pill.setToolTip(f"{name}: OFFLINE")
                pill.setStyleSheet(_badge_stylesheet("OFFLINE"))
            else:
                state_str = sub.state.value
                pill.setText(f"{short}: {short_code.get(sub.state, state_str)}")
                detail_suffix = f" ({sub.detail})" if sub.detail else ""
                pill.setToolTip(f"{name}: {state_str}{detail_suffix}")
                pill.setStyleSheet(_badge_stylesheet(state_str))


class SystemHealthBar(QFrame):
    """Horizontal top health bar containing CPU, RAM, DISK, NETWORK, and JARVIS STATUS cards."""

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setObjectName("systemHealthBar")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(86)
        self.setStyleSheet("""
            QFrame#systemHealthBar {
                background-color: #0a1222;
                border: 1px solid #193a59;
                border-radius: 10px;
            }
        """)

        row = QHBoxLayout(self)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(8)

        self.cpu_card = MetricHealthCard("cpu", "CPU", self)
        self.ram_card = MetricHealthCard("ram", "RAM", self)
        self.disk_card = MetricHealthCard("disk", "DISK", self)
        self.network_card = MetricHealthCard("network", "NETWORK", self)
        self.jarvis_card = JarvisStatusHealthCard(self)

        row.addWidget(self.cpu_card, 2)
        row.addWidget(self.ram_card, 2)
        row.addWidget(self.disk_card, 2)
        row.addWidget(self.network_card, 2)
        row.addWidget(self.jarvis_card, 3)

    def apply_snapshot(self, snapshot: SystemHealthSnapshot) -> None:
        """Render a collected SystemHealthSnapshot onto all 5 health bar cards."""
        if snapshot is None:
            return

        # 1. CPU
        cpu = snapshot.cpu
        if cpu.available and cpu.percent is not None:
            core_text = f"{cpu.core_count} cores" if cpu.core_count else "cores N/A"
            if cpu.logical_cores and cpu.core_count and cpu.logical_cores != cpu.core_count:
                core_text = f"{cpu.core_count}C / {cpu.logical_cores}T"
            self.cpu_card.set_reading(
                primary_text=f"{cpu.percent:.1f}%",
                detail_text=f"{core_text} · {cpu.status}",
                status_text=cpu.status,
                progress_value=int(round(cpu.percent)),
            )
        else:
            self.cpu_card.set_reading("N/A", cpu.error or "CPU unavailable", "N/A", None)

        # 2. RAM
        ram = snapshot.ram
        if ram.available and ram.percent is not None and ram.used_gb is not None and ram.total_gb is not None:
            avail_txt = f"{ram.available_gb:.1f} GB free" if ram.available_gb is not None else "RAM active"
            self.ram_card.set_reading(
                primary_text=f"{ram.used_gb:.1f} / {ram.total_gb:.1f} GB",
                detail_text=f"{ram.percent:.1f}% · {avail_txt}",
                status_text=ram.status,
                progress_value=int(round(ram.percent)),
            )
        else:
            self.ram_card.set_reading("N/A", ram.error or "RAM unavailable", "N/A", None)

        # 3. DISK
        disk = snapshot.disk
        if disk.available and disk.percent is not None and disk.used_gb is not None and disk.total_gb is not None:
            free_txt = f"{disk.free_gb:.1f} GB free" if disk.free_gb is not None else disk.mount_point
            self.disk_card.set_reading(
                primary_text=f"{disk.used_gb:.0f} / {disk.total_gb:.0f} GB",
                detail_text=f"{disk.percent:.1f}% · {free_txt} ({disk.mount_point})",
                status_text=disk.status,
                progress_value=int(round(disk.percent)),
            )
        else:
            self.disk_card.set_reading("N/A", disk.error or "Disk unavailable", "N/A", None)

        # 4. NETWORK
        net = snapshot.network
        if net.available:
            up_str = format_rate_bytes(net.upload_bytes_per_sec)
            down_str = format_rate_bytes(net.download_bytes_per_sec)
            sent_str = format_total_bytes(net.bytes_sent)
            recv_str = format_total_bytes(net.bytes_recv)
            total_rate = float(net.upload_bytes_per_sec or 0.0) + float(net.download_bytes_per_sec or 0.0)
            # Logarithmic-like visual scale capped cleanly for 0..10 MB/s activity feedback
            activity_pct = min(100, int((total_rate / (1024.0 * 1024.0)) * 20.0)) if total_rate > 0 else (10 if net.status == "ACTIVE" else 0)
            self.network_card.set_reading(
                primary_text=f"↑ {up_str}  ↓ {down_str}",
                detail_text=f"Sent {sent_str} · Recv {recv_str}",
                status_text=net.status,
                progress_value=activity_pct,
            )
        else:
            self.network_card.set_reading("N/A", net.error or "Network unavailable", "N/A", None)

        # 5. JARVIS STATUS
        self.jarvis_card.apply_subsystems(snapshot)
