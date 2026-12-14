#!/usr/bin/env python3
"""
JARVIS 2.0 — Centralized Gateway Permission Manager
===================================================
Enforces operating-mode and risk-classification permissions inside the Gateway,
and cryptographically binds user approvals to the exact tool, operation,
arguments, and target resource.
"""

from dataclasses import dataclass
from typing import Dict, Optional
import uuid

from .tool_models import (
    ToolDefinition,
    ToolOperation,
    ToolRequest,
    ToolRiskLevel,
    ToolStatus,
)


@dataclass
class ApprovalRecord:
    approval_reference: str
    fingerprint: str
    status: ToolStatus  # AWAITING_PERMISSION | APPROVED | REJECTED | CANCELLED
    decided_by: str = "pending"
    reason: str = ""


@dataclass
class PermissionCheckResult:
    status: ToolStatus  # APPROVED | AWAITING_PERMISSION | REJECTED | CANCELLED
    reason: str
    approval_reference: Optional[str] = None


class GatewayPermissionPolicy:
    """
    Gateway-enforced permission engine.

    Rules:
    - CHAT:  No tool execution allowed.
    - THINK: READ_ONLY + non-modifying operations allowed automatically;
             LOW_RISK modifications, SENSITIVE, and RESTRICTED are rejected.
    - AGENT: RESTRICTED is rejected; modifying/sensitive/destructive actions require
             valid approval bound to the exact request fingerprint.
    """

    def __init__(self):
        self._approvals: Dict[str, ApprovalRecord] = {}

    def create_approval_request(self, request: ToolRequest) -> ApprovalRecord:
        ref = request.approval_reference or uuid.uuid4().hex[:10]
        record = ApprovalRecord(
            approval_reference=ref,
            fingerprint=request.fingerprint(),
            status=ToolStatus.AWAITING_PERMISSION,
            reason="Explicit user approval required before execution",
        )
        self._approvals[ref] = record
        return record

    def approve(self, approval_reference: str, decided_by: str = "user") -> ApprovalRecord:
        record = self._approvals.get(approval_reference)
        if record is None:
            raise KeyError(f"Unknown approval reference: '{approval_reference}'")
        if record.status in (ToolStatus.REJECTED, ToolStatus.CANCELLED):
            raise ValueError(
                f"Cannot approve request '{approval_reference}' in terminal status {record.status.value}"
            )
        record.status = ToolStatus.APPROVED
        record.decided_by = decided_by
        record.reason = f"Approved by {decided_by}"
        return record

    def reject(self, approval_reference: str, reason: str = "Rejected by user", decided_by: str = "user") -> ApprovalRecord:
        record = self._approvals.get(approval_reference)
        if record is None:
            raise KeyError(f"Unknown approval reference: '{approval_reference}'")
        record.status = ToolStatus.REJECTED
        record.decided_by = decided_by
        record.reason = reason
        return record

    def cancel(self, approval_reference: str, reason: str = "Cancelled by user", decided_by: str = "user") -> ApprovalRecord:
        record = self._approvals.get(approval_reference)
        if record is None:
            raise KeyError(f"Unknown approval reference: '{approval_reference}'")
        record.status = ToolStatus.CANCELLED
        record.decided_by = decided_by
        record.reason = reason
        return record

    def get_record(self, approval_reference: str) -> Optional[ApprovalRecord]:
        return self._approvals.get(approval_reference)

    def authorize(self, request: ToolRequest, tool: ToolDefinition) -> PermissionCheckResult:
        """Evaluate whether a ToolRequest is allowed to execute right now."""
        mode = (request.operating_mode or "").strip().lower()
        effective_risk = request.risk_level or tool.risk_level
        operation = request.operation or tool.operation

        # Always reject RESTRICTED tools/requests unconditionally
        if effective_risk == ToolRiskLevel.RESTRICTED or tool.risk_level == ToolRiskLevel.RESTRICTED:
            return PermissionCheckResult(ToolStatus.REJECTED, "Restricted operations are permanently blocked")

        # CHAT mode never executes system tools
        if mode == "chat":
            return PermissionCheckResult(ToolStatus.REJECTED, "System tool execution is disabled in CHAT mode")

        # Verify tool permits active mode
        allowed_modes = {m.strip().lower() for m in tool.allowed_modes}
        if mode not in allowed_modes:
            return PermissionCheckResult(
                ToolStatus.REJECTED,
                f"Tool '{tool.name}' is not permitted in {mode.upper()} mode",
            )

        is_modifying_or_destructive = operation in (
            ToolOperation.WRITE,
            ToolOperation.DELETE,
            ToolOperation.EXECUTE,
        )

        # THINK mode: allow READ_ONLY non-modifying tools automatically; reject everything else
        if mode == "think":
            if effective_risk != ToolRiskLevel.READ_ONLY or is_modifying_or_destructive:
                return PermissionCheckResult(
                    ToolStatus.REJECTED,
                    f"THINK mode allows READ_ONLY inspection tools only (blocked {effective_risk.value}/{operation.value})",
                )
            return PermissionCheckResult(ToolStatus.APPROVED, "Auto-approved READ_ONLY tool in THINK mode")

        if mode != "agent":
            return PermissionCheckResult(ToolStatus.REJECTED, f"Unsupported operating mode: '{mode}'")

        # AGENT mode rules:
        # Read-only tools with requires_approval=False are permitted immediately;
        # modifying/sensitive/destructive or approval-gated operations require valid fingerprint-bound approval.
        needs_approval = (
            tool.requires_approval
            or effective_risk in (ToolRiskLevel.LOW_RISK, ToolRiskLevel.SENSITIVE)
            or is_modifying_or_destructive
        )

        if not needs_approval and effective_risk == ToolRiskLevel.READ_ONLY:
            return PermissionCheckResult(ToolStatus.APPROVED, "Approved read-only AGENT tool")

        ref = request.approval_reference
        if not ref or ref not in self._approvals:
            record = self.create_approval_request(request)
            return PermissionCheckResult(
                ToolStatus.AWAITING_PERMISSION,
                record.reason,
                approval_reference=record.approval_reference,
            )

        record = self._approvals[ref]
        if record.status == ToolStatus.REJECTED:
            return PermissionCheckResult(ToolStatus.REJECTED, record.reason, approval_reference=ref)
        if record.status == ToolStatus.CANCELLED:
            return PermissionCheckResult(ToolStatus.CANCELLED, record.reason, approval_reference=ref)
        if record.status == ToolStatus.AWAITING_PERMISSION:
            return PermissionCheckResult(ToolStatus.AWAITING_PERMISSION, record.reason, approval_reference=ref)

        # Crucial security check: changing tool, operation, arguments, or target invalidates prior approval!
        if record.fingerprint != request.fingerprint():
            return PermissionCheckResult(
                ToolStatus.REJECTED,
                "Previous approval invalidated: request operation, arguments, or target resource changed",
                approval_reference=ref,
            )

        if record.status == ToolStatus.APPROVED:
            return PermissionCheckResult(ToolStatus.APPROVED, record.reason, approval_reference=ref)

        return PermissionCheckResult(ToolStatus.REJECTED, "Invalid approval state", approval_reference=ref)
