#!/usr/bin/env python3
"""
JARVIS 2.0 — System Health Monitoring Models (Stage 13A)
=========================================================
Canonical read-only data models for macOS system metrics and
JARVIS runtime subsystem health states.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, Optional


class SubsystemHealthState(str, Enum):
    ONLINE = "ONLINE"
    STANDBY = "STANDBY"
    OFFLINE = "OFFLINE"
    ERROR = "ERROR"


class MetricCardStatus(str, Enum):
    NORMAL = "NORMAL"
    ELEVATED = "ELEVATED"
    CRITICAL = "CRITICAL"
    UNAVAILABLE = "N/A"


@dataclass(frozen=True)
class CpuMetrics:
    percent: Optional[float] = None
    core_count: Optional[int] = None
    logical_cores: Optional[int] = None
    status: str = MetricCardStatus.UNAVAILABLE.value
    available: bool = False
    error: Optional[str] = None


@dataclass(frozen=True)
class RamMetrics:
    total_bytes: Optional[int] = None
    used_bytes: Optional[int] = None
    available_bytes: Optional[int] = None
    percent: Optional[float] = None
    used_gb: Optional[float] = None
    total_gb: Optional[float] = None
    available_gb: Optional[float] = None
    status: str = MetricCardStatus.UNAVAILABLE.value
    available: bool = False
    error: Optional[str] = None


@dataclass(frozen=True)
class DiskMetrics:
    mount_point: str = "/"
    total_bytes: Optional[int] = None
    used_bytes: Optional[int] = None
    free_bytes: Optional[int] = None
    percent: Optional[float] = None
    used_gb: Optional[float] = None
    total_gb: Optional[float] = None
    free_gb: Optional[float] = None
    status: str = MetricCardStatus.UNAVAILABLE.value
    available: bool = False
    error: Optional[str] = None


@dataclass(frozen=True)
class NetworkMetrics:
    upload_bytes_per_sec: Optional[float] = None
    download_bytes_per_sec: Optional[float] = None
    bytes_sent: Optional[int] = None
    bytes_recv: Optional[int] = None
    interface_count: int = 0
    status: str = MetricCardStatus.UNAVAILABLE.value
    available: bool = False
    error: Optional[str] = None


@dataclass(frozen=True)
class SubsystemHealthSnapshot:
    name: str
    state: SubsystemHealthState
    detail: str = ""


@dataclass(frozen=True)
class SystemHealthSnapshot:
    cpu: CpuMetrics
    ram: RamMetrics
    disk: DiskMetrics
    network: NetworkMetrics
    subsystems: Dict[str, SubsystemHealthSnapshot] = field(default_factory=dict)
    overall_state: SubsystemHealthState = SubsystemHealthState.OFFLINE
    online_count: int = 0
    standby_count: int = 0
    offline_count: int = 0
    error_count: int = 0
    total_subsystems: int = 0
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
