#!/usr/bin/env python3
"""
JARVIS 2.0 — Tool Gateway Structured Models
===========================================
Defines canonical risk classifications, operation types, execution statuses,
tool definitions, requests (with operation/argument/resource fingerprints),
responses, and audit event records.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import hashlib
import json
from typing import Any, Callable, Dict, FrozenSet, Optional
import uuid


class ToolRiskLevel(str, Enum):
    READ_ONLY = "read_only"
    LOW_RISK = "low_risk"
    SENSITIVE = "sensitive"
    RESTRICTED = "restricted"


class ToolOperation(str, Enum):
    READ = "read"
    INSPECT = "inspect"
    EXECUTE = "execute"
    WRITE = "write"
    DELETE = "delete"


class ToolStatus(str, Enum):
    PENDING = "PENDING"
    AWAITING_PERMISSION = "AWAITING_PERMISSION"
    APPROVED = "APPROVED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    NOT_EXECUTED = "NOT_EXECUTED"


@dataclass
class ToolRequest:
    tool_name: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    operating_mode: str = "agent"
    requested_resource: Optional[str] = None
    operation: ToolOperation = ToolOperation.READ
    risk_level: Optional[ToolRiskLevel] = None
    approval_reference: Optional[str] = None
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])

    def fingerprint(self) -> str:
        """Return deterministic SHA-256 hash bound to tool, operation, arguments, and resource."""
        payload = {
            "tool_name": self.tool_name,
            "operation": self.operation.value if isinstance(self.operation, Enum) else str(self.operation),
            "arguments": self.arguments or {},
            "requested_resource": self.requested_resource,
        }
        canonical = json.dumps(payload, sort_keys=True, default=str)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class ToolDefinition:
    name: str
    description: str
    allowed_modes: FrozenSet[str]
    risk_level: ToolRiskLevel
    operation: ToolOperation = ToolOperation.READ
    requires_approval: bool = True
    argument_schema: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    allow_extra_args: bool = False
    validator: Optional[Callable[[Dict[str, Any]], None]] = None
    handler: Optional[Callable[[ToolRequest], Any]] = None


@dataclass
class ToolResponse:
    request_id: str
    status: ToolStatus
    result: Any = None
    error: Optional[str] = None
    duration_seconds: float = 0.0
    verified: bool = False
    approval_reference: Optional[str] = None
    tool_name: str = ""


@dataclass
class AuditEvent:
    request_id: str
    active_mode: str
    tool_name: str
    operation: str
    target_resource: Optional[str]
    permission_decision: str
    approval_reference: Optional[str]
    execution_result: str
    duration_seconds: float
    failure_reason: Optional[str] = None
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
