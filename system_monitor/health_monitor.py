#!/usr/bin/env python3
"""
JARVIS 2.0 — Background System Health Monitor (Stage 13A)
=========================================================
Runs periodic non-blocking telemetry collection on a background worker thread
and emits snapshots to the Qt Dashboard via Qt Signals.
"""

import threading
from typing import Any, Optional

from PySide6.QtCore import QObject, Signal

from .health_models import SystemHealthSnapshot
from .metrics_collector import MetricsCollector


class SystemHealthMonitor(QObject):
    """
    Asynchronous background health monitor with Qt Signal delivery.

    Never executes system metric collection on the Qt main/UI thread during
    scheduled refreshes. Cleanly stops and joins its worker thread on shutdown.
    """

    health_updated = Signal(object)  # SystemHealthSnapshot
    monitoring_error = Signal(str)

    DEFAULT_REFRESH_INTERVAL_SECONDS = 2.0
    MIN_REFRESH_INTERVAL_SECONDS = 0.2

    def __init__(
        self,
        collector: Optional[MetricsCollector] = None,
        refresh_interval_seconds: float = DEFAULT_REFRESH_INTERVAL_SECONDS,
        jarvis_system: Optional[Any] = None,
        dashboard_state: Optional[Any] = None,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self._collector = collector or MetricsCollector()
        self._refresh_interval = max(self.MIN_REFRESH_INTERVAL_SECONDS, float(refresh_interval_seconds))
        self._jarvis_system = jarvis_system
        self._dashboard_state = dashboard_state

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._worker_thread: Optional[threading.Thread] = None
        self._running = False
        self._latest_snapshot: Optional[SystemHealthSnapshot] = None

    @property
    def refresh_interval_seconds(self) -> float:
        with self._lock:
            return self._refresh_interval

    @refresh_interval_seconds.setter
    def refresh_interval_seconds(self, value: float) -> None:
        with self._lock:
            self._refresh_interval = max(self.MIN_REFRESH_INTERVAL_SECONDS, float(value))
            self._wake_event.set()

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._running

    @property
    def latest_snapshot(self) -> Optional[SystemHealthSnapshot]:
        with self._lock:
            return self._latest_snapshot

    def set_jarvis_system(
        self,
        jarvis_system: Optional[Any],
        dashboard_state: Optional[Any] = None,
    ) -> None:
        """Attach or detach the JARVIS runtime instance for read-only inspection."""
        with self._lock:
            self._jarvis_system = jarvis_system
            self._dashboard_state = dashboard_state
            self._wake_event.set()

    def refresh_now(self) -> None:
        """Wake the background worker to perform an immediate off-thread refresh."""
        with self._lock:
            if self._running:
                self._wake_event.set()

    def collect_once(self) -> SystemHealthSnapshot:
        """Collect a single snapshot using current references and emit signal."""
        with self._lock:
            jarvis_ref = self._jarvis_system
            dash_state_ref = self._dashboard_state
        snapshot = self._collector.collect_snapshot(
            jarvis_system=jarvis_ref,
            dashboard_state=dash_state_ref,
        )
        with self._lock:
            self._latest_snapshot = snapshot
        try:
            self.health_updated.emit(snapshot)
        except RuntimeError:
            pass
        return snapshot

    def start(self) -> None:
        """Start the background monitoring worker if not already active."""
        with self._lock:
            if self._running and self._worker_thread is not None and self._worker_thread.is_alive():
                return
            self._stop_event.clear()
            self._wake_event.clear()
            self._running = True
            self._collector.prime()
            self._worker_thread = threading.Thread(
                target=self._worker_loop,
                name="jarvis-system-health-monitor",
                daemon=True,
            )
            self._worker_thread.start()

    def _worker_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.collect_once()
            except Exception as exc:
                try:
                    self.monitoring_error.emit(str(exc))
                except RuntimeError:
                    pass

            with self._lock:
                interval = self._refresh_interval

            # Wait in a single event wait so stop() or refresh_now() wakes immediately
            self._wake_event.wait(timeout=interval)
            self._wake_event.clear()

    def stop(self, timeout: float = 2.0) -> None:
        """Stop monitoring cleanly and join the background worker thread."""
        with self._lock:
            self._running = False
            self._stop_event.set()
            self._wake_event.set()
            worker = self._worker_thread
            self._worker_thread = None

        if worker is not None and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=max(0.1, float(timeout)))
