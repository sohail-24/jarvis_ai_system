#!/usr/bin/env python3
"""
JARVIS 2.0 — Tool Gateway Audit Logger
======================================
Records structured audit events cleanly while redacting all credentials,
tokens, passwords, and sensitive environment values.
Compatible with both single-argument custom utils.Logger and stdlib logging.Logger.
"""

import re
from typing import Any, Dict, List, Optional

from utils import Logger
from .tool_models import AuditEvent


SENSITIVE_KEY_TERMS = (
    "password",
    "passwd",
    "secret",
    "api_key",
    "apikey",
    "token",
    "auth",
    "bearer",
    "credential",
    "private_key",
    "cookie",
    "jarvis_local_api_key",
)

BEARER_OR_KEY_PATTERN = re.compile(
    r"(?i)\b(bearer\s+[A-Za-z0-9._\-]+|sk-[A-Za-z0-9_\-]+|omni-[A-Za-z0-9_\-]+)"
)


def redact_value(key: Optional[str], value: Any) -> Any:
    """Recursively redact secrets from dicts, lists, and strings."""
    if key and any(term in str(key).lower() for term in SENSITIVE_KEY_TERMS):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {k: redact_value(str(k), v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(None, item) for item in value]
    if isinstance(value, str):
        return BEARER_OR_KEY_PATTERN.sub("[REDACTED]", value)
    return value


class ToolAuditLogger:
    """Structured security audit trail for all LocalToolGateway operations."""

    def __init__(self, logger: Optional[Any] = None):
        self._logger = logger if logger is not None else Logger("ToolAudit")
        self._events: List[AuditEvent] = []

    @property
    def events(self) -> List[AuditEvent]:
        return list(self._events)

    def _emit_info(self, message: str) -> None:
        self._logger.info(message)

    def _emit_warning(self, message: str) -> None:
        self._logger.warning(message)

    def _emit_error(self, message: str) -> None:
        self._logger.error(message)

    def record(self, event: AuditEvent) -> AuditEvent:
        """Sanitize, store, and log an AuditEvent safely using single-argument logger calls."""
        sanitized_result = str(redact_value("result", event.execution_result))
        sanitized_reason = (
            str(redact_value("reason", event.failure_reason))
            if event.failure_reason is not None
            else None
        )
        sanitized_resource = (
            str(redact_value("resource", event.target_resource))
            if event.target_resource is not None
            else None
        )
        clean_event = AuditEvent(
            request_id=event.request_id,
            active_mode=event.active_mode,
            tool_name=event.tool_name,
            operation=event.operation,
            target_resource=sanitized_resource,
            permission_decision=event.permission_decision,
            approval_reference=event.approval_reference,
            execution_result=sanitized_result,
            duration_seconds=round(float(event.duration_seconds), 4),
            failure_reason=sanitized_reason,
            timestamp=event.timestamp,
        )
        self._events.append(clean_event)

        summary = (
            f"[AUDIT] req={clean_event.request_id} | mode={clean_event.active_mode} | "
            f"tool={clean_event.tool_name} | op={clean_event.operation} | "
            f"resource={clean_event.target_resource} | perm={clean_event.permission_decision} | "
            f"approval={clean_event.approval_reference} | status={clean_event.execution_result} | "
            f"dur={clean_event.duration_seconds:.3f}s"
            + (f" | err={clean_event.failure_reason}" if clean_event.failure_reason else "")
        )
        if clean_event.permission_decision in ("REJECTED", "CANCELLED"):
            self._emit_warning(summary)
        elif clean_event.execution_result == "FAILED":
            self._emit_error(summary)
        else:
            self._emit_info(summary)
        return clean_event
