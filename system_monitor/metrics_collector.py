#!/usr/bin/env python3
"""
JARVIS 2.0 — macOS System & Subsystem Metrics Collector (Stage 13A)
===================================================================
Read-only metrics collection for CPU, RAM, primary macOS volume Disk,
Network throughput/totals, and JARVIS subsystem runtime health.
"""

import math
import time
from typing import Any, Callable, Dict, Optional, Tuple

try:
    import psutil as _default_psutil
except ImportError:
    _default_psutil = None

from .health_models import (
    CpuMetrics,
    DiskMetrics,
    MetricCardStatus,
    NetworkMetrics,
    RamMetrics,
    SubsystemHealthSnapshot,
    SubsystemHealthState,
    SystemHealthSnapshot,
)


SUBSYSTEM_DISPLAY_ORDER: Tuple[str, ...] = (
    "AI Chat",
    "Voice Assistant",
    "Camera",
    "Hand Tracking",
    "Gesture Recognition",
    "Cursor Controller",
    "System Tool Gateway",
)

BYTES_PER_GB = float(1024 ** 3)


def _is_valid_number(value: Any) -> bool:
    if value is None or isinstance(value, bool):
        return False
    if not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value))


def _classify_usage_status(percent: float) -> str:
    if percent >= 90.0:
        return MetricCardStatus.CRITICAL.value
    if percent >= 75.0:
        return MetricCardStatus.ELEVATED.value
    return MetricCardStatus.NORMAL.value


def format_rate_bytes(bytes_per_sec: Optional[float]) -> str:
    """Format byte rate into compact human-readable units."""
    if not _is_valid_number(bytes_per_sec) or float(bytes_per_sec) < 0:
        return "N/A"
    rate = float(bytes_per_sec)
    if rate >= 1024 * 1024:
        return f"{rate / (1024 * 1024):.1f} MB/s"
    if rate >= 1024:
        return f"{rate / 1024:.1f} KB/s"
    return f"{rate:.0f} B/s"


def format_total_bytes(num_bytes: Optional[int]) -> str:
    """Format cumulative bytes into compact human-readable units."""
    if not _is_valid_number(num_bytes) or float(num_bytes) < 0:
        return "N/A"
    val = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if val < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{val:.0f} {unit}"
            return f"{val:.1f} {unit}"
        val /= 1024.0
    return "N/A"


class MetricsCollector:
    """
    Collects actual macOS hardware/OS telemetry and read-only JARVIS subsystem health.

    All metric reads are bounded, non-blocking, and fault-tolerant so missing
    sensors or exceptions yield structured N/A / ERROR states instead of crashes.
    """

    def __init__(
        self,
        psutil_module: Optional[Any] = None,
        disk_mount_point: str = "/",
        clock: Optional[Callable[[], float]] = None,
    ):
        self._psutil = psutil_module if psutil_module is not None else _default_psutil
        self._disk_mount_point = disk_mount_point
        self._clock = clock or time.monotonic
        self._cpu_primed = False
        self._prev_net_counters: Optional[Tuple[int, int, float]] = None

    def prime(self) -> None:
        """Prime baseline counters without sleeping or blocking."""
        if self._psutil is None:
            return
        try:
            self._psutil.cpu_percent(interval=None)
            self._cpu_primed = True
        except Exception:
            pass
        try:
            io = self._psutil.net_io_counters()
            if io is not None and _is_valid_number(getattr(io, "bytes_sent", None)) and _is_valid_number(getattr(io, "bytes_recv", None)):
                self._prev_net_counters = (int(io.bytes_sent), int(io.bytes_recv), float(self._clock()))
        except Exception:
            pass

    def collect_cpu(self) -> CpuMetrics:
        if self._psutil is None:
            return CpuMetrics(error="psutil unavailable")
        try:
            pct = self._psutil.cpu_percent(interval=None)
            self._cpu_primed = True
            if not _is_valid_number(pct):
                return CpuMetrics(error="Invalid CPU percentage reading")
            pct_f = float(pct)
            if pct_f < 0.0 or pct_f > 100.0:
                return CpuMetrics(error=f"Out-of-range CPU reading: {pct_f}")

            physical = None
            logical = None
            try:
                physical = self._psutil.cpu_count(logical=False)
                logical = self._psutil.cpu_count(logical=True)
            except Exception:
                pass

            core_count = int(physical) if _is_valid_number(physical) and int(physical) > 0 else (
                int(logical) if _is_valid_number(logical) and int(logical) > 0 else None
            )
            logical_count = int(logical) if _is_valid_number(logical) and int(logical) > 0 else core_count

            return CpuMetrics(
                percent=round(pct_f, 1),
                core_count=core_count,
                logical_cores=logical_count,
                status=_classify_usage_status(pct_f),
                available=True,
            )
        except Exception as exc:
            return CpuMetrics(error=str(exc))

    def collect_ram(self) -> RamMetrics:
        if self._psutil is None:
            return RamMetrics(error="psutil unavailable")
        try:
            vm = self._psutil.virtual_memory()
            if vm is None:
                return RamMetrics(error="virtual_memory returned None")

            total = getattr(vm, "total", None)
            avail = getattr(vm, "available", None)
            used = getattr(vm, "used", None)
            pct = getattr(vm, "percent", None)

            if not (_is_valid_number(total) and _is_valid_number(avail)):
                return RamMetrics(error="Missing RAM total/available metrics")

            total_i = int(total)
            avail_i = int(avail)
            if total_i <= 0 or avail_i < 0:
                return RamMetrics(error="Invalid RAM capacity reading")

            if _is_valid_number(used) and int(used) >= 0:
                used_i = int(used)
            else:
                used_i = max(0, total_i - avail_i)

            if _is_valid_number(pct) and 0.0 <= float(pct) <= 100.0:
                pct_f = float(pct)
            else:
                pct_f = max(0.0, min(100.0, (used_i / float(total_i)) * 100.0))

            return RamMetrics(
                total_bytes=total_i,
                used_bytes=used_i,
                available_bytes=avail_i,
                percent=round(pct_f, 1),
                used_gb=round(used_i / BYTES_PER_GB, 2),
                total_gb=round(total_i / BYTES_PER_GB, 2),
                available_gb=round(avail_i / BYTES_PER_GB, 2),
                status=_classify_usage_status(pct_f),
                available=True,
            )
        except Exception as exc:
            return RamMetrics(error=str(exc))

    def collect_disk(self) -> DiskMetrics:
        if self._psutil is None:
            return DiskMetrics(mount_point=self._disk_mount_point, error="psutil unavailable")
        try:
            du = self._psutil.disk_usage(self._disk_mount_point)
            if du is None:
                return DiskMetrics(mount_point=self._disk_mount_point, error="disk_usage returned None")

            total = getattr(du, "total", None)
            used = getattr(du, "used", None)
            free = getattr(du, "free", None)
            pct = getattr(du, "percent", None)

            if not (_is_valid_number(total) and _is_valid_number(free)):
                return DiskMetrics(mount_point=self._disk_mount_point, error="Missing disk capacity fields")

            total_i = int(total)
            free_i = int(free)
            if total_i <= 0 or free_i < 0:
                return DiskMetrics(mount_point=self._disk_mount_point, error="Invalid disk capacity reading")

            if _is_valid_number(used) and int(used) >= 0:
                used_i = int(used)
            else:
                used_i = max(0, total_i - free_i)

            if _is_valid_number(pct) and 0.0 <= float(pct) <= 100.0:
                pct_f = float(pct)
            else:
                pct_f = max(0.0, min(100.0, (used_i / float(total_i)) * 100.0))

            return DiskMetrics(
                mount_point=self._disk_mount_point,
                total_bytes=total_i,
                used_bytes=used_i,
                free_bytes=free_i,
                percent=round(pct_f, 1),
                used_gb=round(used_i / BYTES_PER_GB, 1),
                total_gb=round(total_i / BYTES_PER_GB, 1),
                free_gb=round(free_i / BYTES_PER_GB, 1),
                status=_classify_usage_status(pct_f),
                available=True,
            )
        except Exception as exc:
            return DiskMetrics(mount_point=self._disk_mount_point, error=str(exc))

    def collect_network(self) -> NetworkMetrics:
        if self._psutil is None:
            return NetworkMetrics(error="psutil unavailable")
        try:
            active_interfaces = 0
            try:
                if_stats = self._psutil.net_if_stats()
                if isinstance(if_stats, dict):
                    if not if_stats:
                        return NetworkMetrics(interface_count=0, error="No network interfaces detected")
                    active_interfaces = sum(
                        1
                        for iface, st in if_stats.items()
                        if iface != "lo0" and getattr(st, "isup", False)
                    )
            except Exception:
                # net_if_stats is optional if counters still succeed
                active_interfaces = 0

            io = self._psutil.net_io_counters()
            if io is None:
                return NetworkMetrics(interface_count=active_interfaces, error="No network I/O counters available")

            sent = getattr(io, "bytes_sent", None)
            recv = getattr(io, "bytes_recv", None)
            if not (_is_valid_number(sent) and _is_valid_number(recv)):
                return NetworkMetrics(interface_count=active_interfaces, error="Missing network byte counters")

            sent_i = int(sent)
            recv_i = int(recv)
            if sent_i < 0 or recv_i < 0:
                return NetworkMetrics(interface_count=active_interfaces, error="Negative network byte counters")

            now = float(self._clock())
            up_rate = 0.0
            down_rate = 0.0
            if self._prev_net_counters is not None:
                prev_sent, prev_recv, prev_ts = self._prev_net_counters
                dt = now - prev_ts
                if dt > 0:
                    up_rate = max(0.0, (sent_i - prev_sent) / dt)
                    down_rate = max(0.0, (recv_i - prev_recv) / dt)

            self._prev_net_counters = (sent_i, recv_i, now)
            status = "ACTIVE" if (up_rate > 0.0 or down_rate > 0.0 or active_interfaces > 0) else "IDLE"

            return NetworkMetrics(
                upload_bytes_per_sec=round(up_rate, 1),
                download_bytes_per_sec=round(down_rate, 1),
                bytes_sent=sent_i,
                bytes_recv=recv_i,
                interface_count=active_interfaces,
                status=status,
                available=True,
            )
        except Exception as exc:
            return NetworkMetrics(error=str(exc))

    def collect_subsystems(
        self,
        jarvis_system: Optional[Any] = None,
        dashboard_state: Optional[Any] = None,
    ) -> Dict[str, SubsystemHealthSnapshot]:
        """Inspect actual JARVIS subsystem initialization and runtime states read-only."""
        if jarvis_system is None:
            return {
                name: SubsystemHealthSnapshot(name=name, state=SubsystemHealthState.OFFLINE, detail="Not connected")
                for name in SUBSYSTEM_DISPLAY_ORDER
            }

        running = bool(getattr(jarvis_system, "running", False))
        snapshots: Dict[str, SubsystemHealthSnapshot] = {}

        # 1. AI Chat
        ai_chat = getattr(jarvis_system, "ai_chat", None)
        if ai_chat is None:
            snapshots["AI Chat"] = SubsystemHealthSnapshot("AI Chat", SubsystemHealthState.OFFLINE, "Module missing")
        else:
            ai_avail = getattr(ai_chat, "ai_client_available", False)
            ai_client = getattr(ai_chat, "ai_client", None)
            if not ai_avail or ai_client is None:
                snapshots["AI Chat"] = SubsystemHealthSnapshot("AI Chat", SubsystemHealthState.ERROR, "AI client unavailable")
            else:
                snapshots["AI Chat"] = SubsystemHealthSnapshot("AI Chat", SubsystemHealthState.ONLINE, "Provider ready")

        # 2. Voice Assistant
        va = getattr(jarvis_system, "voice_assistant", None)
        voice_flag = getattr(jarvis_system, "voice_enabled", False)
        if dashboard_state is not None and hasattr(dashboard_state, "voice_enabled"):
            voice_flag = bool(dashboard_state.voice_enabled) and bool(voice_flag)
        if va is None:
            snapshots["Voice Assistant"] = SubsystemHealthSnapshot("Voice Assistant", SubsystemHealthState.OFFLINE, "Module missing")
        else:
            va_rec = getattr(va, "recognizer", None)
            va_mic = getattr(va, "microphone", None)
            va_enabled = bool(getattr(va, "enabled", True))
            if va_rec is None or va_mic is None:
                snapshots["Voice Assistant"] = SubsystemHealthSnapshot("Voice Assistant", SubsystemHealthState.ERROR, "Mic/STT uninitialized")
            elif voice_flag and va_enabled and running:
                snapshots["Voice Assistant"] = SubsystemHealthSnapshot("Voice Assistant", SubsystemHealthState.ONLINE, "Listening active")
            else:
                snapshots["Voice Assistant"] = SubsystemHealthSnapshot("Voice Assistant", SubsystemHealthState.STANDBY, "Voice OFF / Idle")

        # 3. Camera
        cam_enabled = True
        if dashboard_state is not None and hasattr(dashboard_state, "camera_enabled"):
            cam_enabled = bool(dashboard_state.camera_enabled)
        cam_error = bool(getattr(jarvis_system, "_camera_open_error", False))
        cam_streaming = bool(getattr(jarvis_system, "_camera_stream_active", False))
        vt = getattr(jarvis_system, "_video_thread", None)
        vt_alive = vt is not None and hasattr(vt, "is_alive") and bool(vt.is_alive())
        if cam_error:
            snapshots["Camera"] = SubsystemHealthSnapshot("Camera", SubsystemHealthState.ERROR, "Camera open failed")
        elif not cam_enabled:
            snapshots["Camera"] = SubsystemHealthSnapshot("Camera", SubsystemHealthState.STANDBY, "Feed paused")
        elif running and (cam_streaming or vt_alive):
            snapshots["Camera"] = SubsystemHealthSnapshot("Camera", SubsystemHealthState.ONLINE, "Streaming")
        elif not running:
            snapshots["Camera"] = SubsystemHealthSnapshot("Camera", SubsystemHealthState.STANDBY, "Waiting to start")
        else:
            snapshots["Camera"] = SubsystemHealthSnapshot("Camera", SubsystemHealthState.OFFLINE, "Capture inactive")

        # 4. Hand Tracking
        ht = getattr(jarvis_system, "hand_tracker", None)
        ht_enabled = bool(getattr(jarvis_system, "hand_tracking_enabled", False))
        if dashboard_state is not None and hasattr(dashboard_state, "hand_tracking_enabled"):
            ht_enabled = bool(dashboard_state.hand_tracking_enabled) and ht_enabled
        if ht is None:
            snapshots["Hand Tracking"] = SubsystemHealthSnapshot("Hand Tracking", SubsystemHealthState.OFFLINE, "Module missing")
        elif getattr(ht, "hands", object()) is None:
            snapshots["Hand Tracking"] = SubsystemHealthSnapshot("Hand Tracking", SubsystemHealthState.ERROR, "Tracker init failed")
        elif ht_enabled and running:
            snapshots["Hand Tracking"] = SubsystemHealthSnapshot("Hand Tracking", SubsystemHealthState.ONLINE, "Tracking active")
        else:
            snapshots["Hand Tracking"] = SubsystemHealthSnapshot("Hand Tracking", SubsystemHealthState.STANDBY, "Tracking OFF")

        # 5. Gesture Recognition
        gr = getattr(jarvis_system, "gesture_recognizer", None)
        gr_enabled = bool(getattr(jarvis_system, "gesture_recognition_enabled", False))
        if dashboard_state is not None and hasattr(dashboard_state, "gesture_recognition_enabled"):
            gr_enabled = bool(dashboard_state.gesture_recognition_enabled) and gr_enabled
        if gr is None:
            snapshots["Gesture Recognition"] = SubsystemHealthSnapshot("Gesture Recognition", SubsystemHealthState.OFFLINE, "Module missing")
        elif ht_enabled and gr_enabled and running:
            snapshots["Gesture Recognition"] = SubsystemHealthSnapshot("Gesture Recognition", SubsystemHealthState.ONLINE, "Recognizing")
        else:
            snapshots["Gesture Recognition"] = SubsystemHealthSnapshot("Gesture Recognition", SubsystemHealthState.STANDBY, "Standby")

        # 6. Cursor Controller
        cc = getattr(jarvis_system, "cursor_controller", None)
        cc_enabled = bool(getattr(jarvis_system, "cursor_control_enabled", False))
        if dashboard_state is not None and hasattr(dashboard_state, "cursor_control_enabled"):
            cc_enabled = bool(dashboard_state.cursor_control_enabled) and cc_enabled
        if cc is None:
            snapshots["Cursor Controller"] = SubsystemHealthSnapshot("Cursor Controller", SubsystemHealthState.OFFLINE, "Module missing")
        elif bool(getattr(cc, "cursor_error", False)):
            snapshots["Cursor Controller"] = SubsystemHealthSnapshot("Cursor Controller", SubsystemHealthState.ERROR, "Controller error")
        elif ht_enabled and gr_enabled and cc_enabled and running:
            snapshots["Cursor Controller"] = SubsystemHealthSnapshot("Cursor Controller", SubsystemHealthState.ONLINE, "Pointer active")
        else:
            snapshots["Cursor Controller"] = SubsystemHealthSnapshot("Cursor Controller", SubsystemHealthState.STANDBY, "Standby")

        # 7. System Tool Gateway
        gateway = getattr(jarvis_system, "tool_gateway", None)
        mode_mgr = getattr(jarvis_system, "mode_manager", None)
        active_mode = ""
        if mode_mgr is not None and hasattr(mode_mgr, "current_mode"):
            curr = mode_mgr.current_mode
            active_mode = getattr(curr, "value", str(curr)).lower()
        if gateway is None:
            snapshots["System Tool Gateway"] = SubsystemHealthSnapshot("System Tool Gateway", SubsystemHealthState.OFFLINE, "Gateway missing")
        elif (
            getattr(gateway, "registry", None) is None
            or getattr(gateway, "permissions", None) is None
            or getattr(gateway, "workspace_policy", None) is None
        ):
            snapshots["System Tool Gateway"] = SubsystemHealthSnapshot("System Tool Gateway", SubsystemHealthState.ERROR, "Incomplete policy")
        elif active_mode in ("agent", "think"):
            snapshots["System Tool Gateway"] = SubsystemHealthSnapshot(
                "System Tool Gateway",
                SubsystemHealthState.ONLINE,
                f"Active ({active_mode.upper()})",
            )
        else:
            snapshots["System Tool Gateway"] = SubsystemHealthSnapshot(
                "System Tool Gateway",
                SubsystemHealthState.STANDBY,
                "Guarding (CHAT)",
            )

        return snapshots

    def collect_snapshot(
        self,
        jarvis_system: Optional[Any] = None,
        dashboard_state: Optional[Any] = None,
    ) -> SystemHealthSnapshot:
        """Collect complete system and JARVIS subsystem snapshot safely."""
        cpu = self.collect_cpu()
        ram = self.collect_ram()
        disk = self.collect_disk()
        network = self.collect_network()
        subsystems = self.collect_subsystems(jarvis_system=jarvis_system, dashboard_state=dashboard_state)

        online_count = sum(1 for s in subsystems.values() if s.state == SubsystemHealthState.ONLINE)
        standby_count = sum(1 for s in subsystems.values() if s.state == SubsystemHealthState.STANDBY)
        offline_count = sum(1 for s in subsystems.values() if s.state == SubsystemHealthState.OFFLINE)
        error_count = sum(1 for s in subsystems.values() if s.state == SubsystemHealthState.ERROR)
        total = len(subsystems)

        if error_count > 0:
            overall = SubsystemHealthState.ERROR
        elif online_count > 0:
            overall = SubsystemHealthState.ONLINE
        elif standby_count > 0:
            overall = SubsystemHealthState.STANDBY
        else:
            overall = SubsystemHealthState.OFFLINE

        return SystemHealthSnapshot(
            cpu=cpu,
            ram=ram,
            disk=disk,
            network=network,
            subsystems=subsystems,
            overall_state=overall,
            online_count=online_count,
            standby_count=standby_count,
            offline_count=offline_count,
            error_count=error_count,
            total_subsystems=total,
        )
