#!/usr/bin/env python3
"""
JARVIS 2.0 — Local Tool Gateway
===============================
Single authorized entry point for all local system tools.
Coordinates Registry -> Mode check -> Argument validation -> Workspace Policy ->
Permission Manager -> Controlled Execution -> Verification -> Audit Logging.
"""

import os
import time
from typing import Any, Dict, Optional

from .command_executor import CommandExecutor, CommandRequest
from .tool_audit_logger import ToolAuditLogger
from .tool_models import (
    AuditEvent,
    ToolDefinition,
    ToolOperation,
    ToolRequest,
    ToolResponse,
    ToolRiskLevel,
    ToolStatus,
)
from .tool_permissions import GatewayPermissionPolicy
from .tool_registry import ToolRegistry
from .workspace_policy import WorkspacePolicy


class LocalToolGateway:
    """Central security gateway governing all JARVIS local system tool invocations."""

    PATH_ARGUMENT_KEYS = ("path", "target_path", "working_dir", "file_path", "directory")

    def __init__(
        self,
        registry: Optional[ToolRegistry] = None,
        permissions: Optional[GatewayPermissionPolicy] = None,
        workspace_policy: Optional[WorkspacePolicy] = None,
        audit_logger: Optional[ToolAuditLogger] = None,
        command_executor: Optional[CommandExecutor] = None,
    ):
        self.workspace_policy = workspace_policy or WorkspacePolicy()
        self.registry = registry or ToolRegistry()
        self.permissions = permissions or GatewayPermissionPolicy()
        self.audit_logger = audit_logger or ToolAuditLogger()
        self.command_executor = command_executor or CommandExecutor(
            workspace_policy=self.workspace_policy,
            allow_live_execution=False,
        )

    def _audit(
        self,
        request: ToolRequest,
        operation: str,
        target_resource: Optional[str],
        permission_decision: str,
        approval_ref: Optional[str],
        execution_result: str,
        duration: float,
        failure_reason: Optional[str] = None,
    ) -> None:
        self.audit_logger.record(
            AuditEvent(
                request_id=request.request_id,
                active_mode=(request.operating_mode or "unknown").lower(),
                tool_name=request.tool_name,
                operation=operation,
                target_resource=target_resource,
                permission_decision=permission_decision,
                approval_reference=approval_ref,
                execution_result=execution_result,
                duration_seconds=duration,
                failure_reason=failure_reason,
            )
        )

    def _resolve_target_resource(self, request: ToolRequest) -> Optional[str]:
        if request.requested_resource:
            return request.requested_resource
        for key in self.PATH_ARGUMENT_KEYS:
            val = (request.arguments or {}).get(key)
            if isinstance(val, str) and val.strip():
                return val
        return None

    def execute(self, request: ToolRequest) -> ToolResponse:
        """Validate, authorize, execute, verify, and audit a single ToolRequest."""
        start = time.monotonic()
        mode = (request.operating_mode or "").strip().lower()
        target_resource = self._resolve_target_resource(request)
        op_name = request.operation.value if isinstance(request.operation, ToolOperation) else str(request.operation)

        # 1. Explicit tool registration check
        tool = self.registry.get(request.tool_name)
        if tool is None:
            reason = f"Unknown tool '{request.tool_name}' rejected"
            dur = time.monotonic() - start
            self._audit(request, op_name, target_resource, "REJECTED", request.approval_reference, ToolStatus.REJECTED.value, dur, reason)
            return ToolResponse(request_id=request.request_id, status=ToolStatus.REJECTED, error=reason, duration_seconds=dur, tool_name=request.tool_name)

        effective_op = request.operation or tool.operation
        op_name = effective_op.value

        # 2. Strict schema & argument validation (untrusted input protection)
        try:
            self.registry.validate_arguments(request.tool_name, request.arguments)
        except Exception as e:
            reason = f"Invalid arguments: {e}"
            dur = time.monotonic() - start
            self._audit(request, op_name, target_resource, "REJECTED", request.approval_reference, ToolStatus.REJECTED.value, dur, reason)
            return ToolResponse(request_id=request.request_id, status=ToolStatus.REJECTED, error=reason, duration_seconds=dur, tool_name=request.tool_name)

        # 3. Workspace path security check before permissions or execution
        for candidate_path in self._collect_candidate_paths(request):
            path_check = self.workspace_policy.validate_path(candidate_path, operation=effective_op)
            if not path_check.allowed:
                dur = time.monotonic() - start
                self._audit(request, op_name, candidate_path, "REJECTED", request.approval_reference, ToolStatus.REJECTED.value, dur, path_check.reason)
                return ToolResponse(request_id=request.request_id, status=ToolStatus.REJECTED, error=path_check.reason, duration_seconds=dur, tool_name=request.tool_name)

        # 4. Centralized mode + risk + fingerprint-bound permission check
        perm = self.permissions.authorize(request, tool)
        if perm.status != ToolStatus.APPROVED:
            dur = time.monotonic() - start
            self._audit(request, op_name, target_resource, perm.status.value, perm.approval_reference, perm.status.value, dur, perm.reason)
            return ToolResponse(
                request_id=request.request_id,
                status=perm.status,
                error=perm.reason if perm.status != ToolStatus.AWAITING_PERMISSION else None,
                result=perm.reason if perm.status == ToolStatus.AWAITING_PERMISSION else None,
                duration_seconds=dur,
                verified=False,
                approval_reference=perm.approval_reference,
                tool_name=request.tool_name,
            )

        # 5. Controlled execution + verification
        if tool.handler is None:
            reason = f"Tool '{tool.name}' has no handler attached"
            dur = time.monotonic() - start
            self._audit(request, op_name, target_resource, "APPROVED", perm.approval_reference, ToolStatus.NOT_EXECUTED.value, dur, reason)
            return ToolResponse(
                request_id=request.request_id,
                status=ToolStatus.NOT_EXECUTED,
                error=reason,
                duration_seconds=dur,
                verified=False,
                approval_reference=perm.approval_reference,
                tool_name=request.tool_name,
            )

        try:
            output = tool.handler(request)
            dur = time.monotonic() - start
            self._audit(request, op_name, target_resource, "APPROVED", perm.approval_reference, ToolStatus.COMPLETED.value, dur)
            return ToolResponse(
                request_id=request.request_id,
                status=ToolStatus.COMPLETED,
                result=output,
                duration_seconds=dur,
                verified=True,
                approval_reference=perm.approval_reference,
                tool_name=request.tool_name,
            )
        except Exception as e:
            dur = time.monotonic() - start
            self._audit(request, op_name, target_resource, "APPROVED", perm.approval_reference, ToolStatus.FAILED.value, dur, str(e))
            return ToolResponse(
                request_id=request.request_id,
                status=ToolStatus.FAILED,
                error=str(e),
                duration_seconds=dur,
                verified=False,
                approval_reference=perm.approval_reference,
                tool_name=request.tool_name,
            )

    def _collect_candidate_paths(self, request: ToolRequest):
        paths = []
        if request.requested_resource:
            paths.append(request.requested_resource)
        for key in self.PATH_ARGUMENT_KEYS:
            val = (request.arguments or {}).get(key)
            if isinstance(val, str) and val.strip() and val not in paths:
                paths.append(val)
        return paths


def register_default_foundation_tools(gateway: LocalToolGateway) -> LocalToolGateway:
    """Register minimal Stage 12 safe read-only and dry-run foundation tools."""

    def _workspace_inspect_handler(req: ToolRequest) -> Dict[str, Any]:
        raw = req.requested_resource or req.arguments.get("path") or "/Users/sohal/jarvis/jarvis_ai_system"
        resolved = gateway.workspace_policy.require_allowed(raw, operation=ToolOperation.READ)
        if resolved.is_dir():
            entries = sorted(os.listdir(resolved))
            return {"path": str(resolved), "entry_count": len(entries), "sample": entries[:15]}
        return {"path": str(resolved), "exists": resolved.exists(), "size_bytes": resolved.stat().st_size if resolved.exists() else 0}

    gateway.registry.register(
        ToolDefinition(
            name="workspace_inspect",
            description="Safely inspect directory or file metadata within authorized or read-only workspaces.",
            allowed_modes=frozenset({"think", "agent"}),
            risk_level=ToolRiskLevel.READ_ONLY,
            operation=ToolOperation.READ,
            requires_approval=False,
            argument_schema={
                "path": {"type": str, "required": False, "non_empty": True},
            },
            handler=_workspace_inspect_handler,
        )
    )

    def _dry_run_command_handler(req: ToolRequest) -> Dict[str, Any]:
        cmd_req = CommandRequest(
            executable=req.arguments["executable"],
            args=req.arguments.get("args", []),
            working_dir=req.arguments.get("working_dir", "/Users/sohal/jarvis/jarvis_ai_system"),
            dry_run=True,
        )
        res = gateway.command_executor.execute(cmd_req)
        if not res.success:
            raise ValueError(res.error or res.stderr)
        return {
            "dry_run": res.dry_run,
            "returncode": res.returncode,
            "stdout": res.stdout,
        }

    gateway.registry.register(
        ToolDefinition(
            name="command_dry_run",
            description="Validate and dry-run a structured command inside the authorized workspace.",
            allowed_modes=frozenset({"agent"}),
            risk_level=ToolRiskLevel.SENSITIVE,
            operation=ToolOperation.EXECUTE,
            requires_approval=True,
            argument_schema={
                "executable": {"type": str, "required": True, "non_empty": True},
                "args": {"type": list, "required": False},
                "working_dir": {"type": str, "required": False, "non_empty": True},
            },
            handler=_dry_run_command_handler,
        )
    )
    return gateway
