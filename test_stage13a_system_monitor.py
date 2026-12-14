"""
Stage 13A Tests: System Health Monitoring Engine & Top Dashboard Health Bar.
"""

import os
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtWidgets import QApplication

from gui.dashboard import Dashboard, SubsystemState
from gui.health_bar import SystemHealthBar
from system_monitor import (
    MetricsCollector,
    SUBSYSTEM_DISPLAY_ORDER,
    SubsystemHealthState,
    SystemHealthMonitor,
    SystemHealthSnapshot,
)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def wait_until(qapp, predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return predicate()


def make_mock_psutil(
    cpu_pct=34.5,
    physical_cores=8,
    logical_cores=10,
    vm_total=16 * (1024 ** 3),
    vm_used=10 * (1024 ** 3),
    vm_avail=6 * (1024 ** 3),
    vm_pct=62.5,
    disk_total=500 * (1024 ** 3),
    disk_used=200 * (1024 ** 3),
    disk_free=300 * (1024 ** 3),
    disk_pct=40.0,
    bytes_sent=10_000,
    bytes_recv=50_000,
    if_up=True,
):
    mock = MagicMock()
    mock.cpu_percent.return_value = cpu_pct
    mock.cpu_count.side_effect = lambda logical=True: logical_cores if logical else physical_cores
    mock.virtual_memory.return_value = SimpleNamespace(
        total=vm_total, used=vm_used, available=vm_avail, percent=vm_pct
    )
    mock.disk_usage.return_value = SimpleNamespace(
        total=disk_total, used=disk_used, free=disk_free, percent=disk_pct
    )
    mock.net_io_counters.return_value = SimpleNamespace(
        bytes_sent=bytes_sent, bytes_recv=bytes_recv
    )
    mock.net_if_stats.return_value = {"en0": SimpleNamespace(isup=if_up)}
    return mock


def make_mock_jarvis(
    running=True,
    ai_ok=True,
    voice_ok=True,
    voice_enabled=True,
    camera_ok=True,
    camera_streaming=True,
    ht_ok=True,
    ht_enabled=False,
    gr_enabled=False,
    cc_enabled=False,
    mode="chat",
    gateway_ok=True,
):
    jarvis = SimpleNamespace()
    jarvis.running = running
    jarvis.voice_enabled = voice_enabled
    jarvis.hand_tracking_enabled = ht_enabled
    jarvis.gesture_recognition_enabled = gr_enabled
    jarvis.cursor_control_enabled = cc_enabled
    jarvis._camera_open_error = not camera_ok
    jarvis._camera_stream_active = camera_streaming
    jarvis._video_thread = SimpleNamespace(is_alive=lambda: camera_streaming)

    jarvis.ai_chat = (
        SimpleNamespace(ai_client=object() if ai_ok else None, ai_client_available=ai_ok)
        if ai_ok is not None
        else None
    )
    jarvis.voice_assistant = (
        SimpleNamespace(
            recognizer=object() if voice_ok else None,
            microphone=object() if voice_ok else None,
            enabled=voice_enabled,
        )
        if voice_ok is not None
        else None
    )
    jarvis.hand_tracker = (
        SimpleNamespace(hands=object() if ht_ok else None)
        if ht_ok is not None
        else None
    )
    jarvis.gesture_recognizer = SimpleNamespace()
    jarvis.cursor_controller = SimpleNamespace(cursor_error=False)
    jarvis.tool_gateway = (
        SimpleNamespace(registry=object(), permissions=object(), workspace_policy=object())
        if gateway_ok
        else None
    )
    jarvis.mode_manager = SimpleNamespace(current_mode=SimpleNamespace(value=mode))
    return jarvis


def test_1_cpu_metric_collection():
    ps = make_mock_psutil(cpu_pct=81.2, physical_cores=8, logical_cores=12)
    collector = MetricsCollector(psutil_module=ps)
    cpu = collector.collect_cpu()

    assert cpu.available is True
    assert cpu.percent == 81.2
    assert cpu.core_count == 8
    assert cpu.logical_cores == 12
    assert cpu.status == "ELEVATED"
    ps.cpu_percent.assert_called_with(interval=None)


def test_2_ram_metric_collection():
    ps = make_mock_psutil(
        vm_total=32 * (1024 ** 3),
        vm_used=16 * (1024 ** 3),
        vm_avail=16 * (1024 ** 3),
        vm_pct=50.0,
    )
    collector = MetricsCollector(psutil_module=ps)
    ram = collector.collect_ram()

    assert ram.available is True
    assert ram.total_gb == 32.0
    assert ram.used_gb == 16.0
    assert ram.available_gb == 16.0
    assert ram.percent == 50.0
    assert ram.status == "NORMAL"


def test_3_disk_metric_collection():
    ps = make_mock_psutil(
        disk_total=1000 * (1024 ** 3),
        disk_used=920 * (1024 ** 3),
        disk_free=80 * (1024 ** 3),
        disk_pct=92.0,
    )
    collector = MetricsCollector(psutil_module=ps, disk_mount_point="/")
    disk = collector.collect_disk()

    assert disk.available is True
    assert disk.mount_point == "/"
    assert disk.total_gb == 1000.0
    assert disk.used_gb == 920.0
    assert disk.free_gb == 80.0
    assert disk.percent == 92.0
    assert disk.status == "CRITICAL"
    ps.disk_usage.assert_called_once_with("/")


def test_4_network_speed_calculation():
    now_holder = [100.0]
    ps = make_mock_psutil(bytes_sent=1000, bytes_recv=2000, if_up=True)
    collector = MetricsCollector(psutil_module=ps, clock=lambda: now_holder[0])

    first = collector.collect_network()
    assert first.available is True
    assert first.upload_bytes_per_sec == 0.0
    assert first.download_bytes_per_sec == 0.0
    assert first.bytes_sent == 1000
    assert first.bytes_recv == 2000

    # Advance clock by 2 seconds with +4096 bytes sent and +10240 bytes received
    now_holder[0] = 102.0
    ps.net_io_counters.return_value = SimpleNamespace(bytes_sent=5096, bytes_recv=12240)
    second = collector.collect_network()

    assert second.available is True
    assert second.upload_bytes_per_sec == 2048.0
    assert second.download_bytes_per_sec == 5120.0
    assert second.bytes_sent == 5096
    assert second.bytes_recv == 12240
    assert second.status == "ACTIVE"


def test_5_missing_metric_handling():
    ps = make_mock_psutil()
    ps.net_io_counters.return_value = None
    ps.net_if_stats.return_value = {}
    ps.virtual_memory.return_value = None
    ps.disk_usage.return_value = None
    ps.cpu_percent.return_value = None

    collector = MetricsCollector(psutil_module=ps)
    snap = collector.collect_snapshot()

    assert snap.cpu.available is False
    assert snap.cpu.status == "N/A"
    assert snap.ram.available is False
    assert snap.ram.status == "N/A"
    assert snap.disk.available is False
    assert snap.disk.status == "N/A"
    assert snap.network.available is False
    assert snap.network.status == "N/A"


def test_6_invalid_readings_and_exceptions():
    ps = make_mock_psutil(cpu_pct=float("nan"))
    ps.virtual_memory.side_effect = RuntimeError("memory sensor read failed")
    ps.disk_usage.return_value = SimpleNamespace(total=0, used=0, free=-10, percent=0)
    ps.net_io_counters.return_value = SimpleNamespace(bytes_sent=-5, bytes_recv=100)

    collector = MetricsCollector(psutil_module=ps)
    snap = collector.collect_snapshot()

    assert snap.cpu.available is False
    assert snap.ram.available is False
    assert "memory sensor read failed" in (snap.ram.error or "")
    assert snap.disk.available is False
    assert snap.network.available is False

    ps.cpu_percent.return_value = 145.0
    assert collector.collect_cpu().available is False


def test_7_subsystem_status_mapping():
    collector = MetricsCollector(psutil_module=make_mock_psutil())

    # Disconnected -> all 7 subsystems OFFLINE
    offline_map = collector.collect_subsystems(jarvis_system=None)
    assert tuple(offline_map.keys()) == SUBSYSTEM_DISPLAY_ORDER
    assert all(s.state == SubsystemHealthState.OFFLINE for s in offline_map.values())

    # Initialized Dashboard default: Hand Tracking/Gesture/Cursor OFF -> STANDBY (never ONLINE!)
    jarvis = make_mock_jarvis(
        running=True,
        ai_ok=True,
        voice_ok=True,
        voice_enabled=True,
        camera_ok=True,
        camera_streaming=True,
        ht_ok=True,
        ht_enabled=False,
        gr_enabled=False,
        cc_enabled=False,
        mode="chat",
        gateway_ok=True,
    )
    dash_state = SubsystemState()
    dash_state.camera_enabled = True
    dash_state.voice_enabled = True
    dash_state.hand_tracking_enabled = False
    dash_state.gesture_recognition_enabled = False
    dash_state.cursor_control_enabled = False

    default_map = collector.collect_subsystems(jarvis_system=jarvis, dashboard_state=dash_state)
    assert default_map["AI Chat"].state == SubsystemHealthState.ONLINE
    assert default_map["Voice Assistant"].state == SubsystemHealthState.ONLINE
    assert default_map["Camera"].state == SubsystemHealthState.ONLINE
    assert default_map["Hand Tracking"].state == SubsystemHealthState.STANDBY
    assert default_map["Gesture Recognition"].state == SubsystemHealthState.STANDBY
    assert default_map["Cursor Controller"].state == SubsystemHealthState.STANDBY
    assert default_map["System Tool Gateway"].state == SubsystemHealthState.STANDBY

    # Error states & Active tracking + AGENT mode
    err_jarvis = make_mock_jarvis(
        running=True,
        ai_ok=False,
        voice_ok=False,
        voice_enabled=True,
        camera_ok=False,
        camera_streaming=False,
        ht_ok=True,
        ht_enabled=True,
        gr_enabled=True,
        cc_enabled=True,
        mode="agent",
        gateway_ok=True,
    )
    dash_state.hand_tracking_enabled = True
    dash_state.gesture_recognition_enabled = True
    dash_state.cursor_control_enabled = True
    err_map = collector.collect_subsystems(jarvis_system=err_jarvis, dashboard_state=dash_state)
    assert err_map["AI Chat"].state == SubsystemHealthState.ERROR
    assert err_map["Voice Assistant"].state == SubsystemHealthState.ERROR
    assert err_map["Camera"].state == SubsystemHealthState.ERROR
    assert err_map["Hand Tracking"].state == SubsystemHealthState.ONLINE
    assert err_map["Gesture Recognition"].state == SubsystemHealthState.ONLINE
    assert err_map["Cursor Controller"].state == SubsystemHealthState.ONLINE
    assert err_map["System Tool Gateway"].state == SubsystemHealthState.ONLINE


def test_8_9_10_12_monitor_refresh_signal_non_blocking_and_clean_shutdown(qapp):
    collector_threads = []
    main_thread = threading.main_thread()

    base_collector = MetricsCollector(psutil_module=make_mock_psutil(cpu_pct=27.0))
    orig_collect = base_collector.collect_snapshot

    def spy_collect(*args, **kwargs):
        collector_threads.append(threading.current_thread())
        return orig_collect(*args, **kwargs)

    base_collector.collect_snapshot = spy_collect

    received = []
    monitor = SystemHealthMonitor(
        collector=base_collector,
        refresh_interval_seconds=0.2,
    )
    monitor.health_updated.connect(lambda snap: received.append(snap))

    monitor.start()
    try:
        assert monitor.is_running is True
        assert wait_until(qapp, lambda: len(received) >= 2, timeout=2.0)
        assert isinstance(received[-1], SystemHealthSnapshot)
        assert all(t is not main_thread for t in collector_threads)
    finally:
        t0 = time.monotonic()
        monitor.stop(timeout=1.5)
        elapsed = time.monotonic() - t0

    assert monitor.is_running is False
    assert elapsed < 1.0  # Wakes immediately via event instead of sleeping
    assert monitor._worker_thread is None


def test_11_dashboard_ui_integration_and_unavailable_display(qapp):
    mock_ps = make_mock_psutil(
        cpu_pct=42.0,
        vm_total=16 * (1024 ** 3),
        vm_used=8 * (1024 ** 3),
        vm_avail=8 * (1024 ** 3),
        vm_pct=50.0,
        disk_total=500 * (1024 ** 3),
        disk_used=250 * (1024 ** 3),
        disk_free=250 * (1024 ** 3),
        disk_pct=50.0,
        bytes_sent=12_345,
        bytes_recv=98_765,
    )
    collector = MetricsCollector(psutil_module=mock_ps)
    monitor = SystemHealthMonitor(collector=collector, refresh_interval_seconds=0.25)

    jarvis = make_mock_jarvis(running=True, mode="think")
    dashboard = Dashboard(jarvis_system=jarvis, health_monitor=monitor)
    dashboard.start()
    dashboard.show()

    try:
        # Verify refined Stage 13A layout hierarchy: SystemHealthBar at top (no legacy header), 3-column splitter below
        outer_layout = dashboard.centralWidget().layout()
        assert not hasattr(dashboard, "_header_bar")
        assert outer_layout.indexOf(dashboard._health_bar) == 0
        assert outer_layout.indexOf(dashboard._main_splitter) == 1
        assert outer_layout.count() == 2
        assert isinstance(dashboard._health_bar, SystemHealthBar)

        from PySide6.QtWidgets import QLabel
        all_labels = {lbl.text() for lbl in dashboard.findChildren(QLabel)}
        assert "JARVIS AI DASHBOARD" not in all_labels
        assert "NEURAL CORE · VISION · VOICE" not in all_labels
        right_labels = {lbl.text() for lbl in dashboard._right_panel.findChildren(QLabel)}
        assert "CAMERA & TELEMETRY" in right_labels
        assert "NOTIFICATIONS" in right_labels
        assert "CORE CONTROLS" in right_labels
        assert "SUBSYSTEM STATUS" not in right_labels

        assert wait_until(
            qapp,
            lambda: dashboard._health_bar.cpu_card.primary_label.text() == "42.0%",
            timeout=2.0,
        )
        assert "8.0 / 16.0 GB" in dashboard._health_bar.ram_card.primary_label.text()
        assert "250 / 500 GB" in dashboard._health_bar.disk_card.primary_label.text()
        assert dashboard._health_bar.jarvis_card.overall_badge.text() == "ONLINE"
        assert "Hand: STBY" in dashboard._health_bar.jarvis_card.subsystem_pills["Hand Tracking"].text()
        assert "Gate: ON" in dashboard._health_bar.jarvis_card.subsystem_pills["System Tool Gateway"].text()

        # Verify unavailable metrics render N/A cleanly
        mock_ps.cpu_percent.return_value = None
        mock_ps.virtual_memory.return_value = None
        monitor.refresh_now()
        assert wait_until(
            qapp,
            lambda: dashboard._health_bar.cpu_card.primary_label.text() == "N/A",
            timeout=2.0,
        )
        assert dashboard._health_bar.ram_card.primary_label.text() == "N/A"
    finally:
        dashboard.stop()
        dashboard.close()
        qapp.processEvents()

    assert monitor.is_running is False
