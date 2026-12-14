#!/usr/bin/env python3
"""
JARVIS 2.0 — System Tools Security Gateway Package
==================================================
Central security boundary for future local macOS, terminal, Docker, Ollama,
and workspace integrations.
"""

from .command_executor import (
    CommandExecutionResult,
    CommandExecutor,
    CommandRequest,
    CommandValidationError,
)
from .terminal_service import (
    ALL_ALLOWLISTED_TERMINAL_EXECUTABLES,
    DEFAULT_TERMINAL_CWD,
    ParsedTerminalCommand,
    READ_ONLY_TERMINAL_EXECUTABLES,
    SENSITIVE_TERMINAL_EXECUTABLES,
    TerminalRunResult,
    TerminalSessionService,
    parse_terminal_command,
    register_terminal_tools,
)
from .tool_audit_logger import ToolAuditLogger, redact_value
from .tool_gateway import LocalToolGateway, register_default_foundation_tools
from .tool_models import (
    AuditEvent,
    ToolDefinition,
    ToolOperation,
    ToolRequest,
    ToolResponse,
    ToolRiskLevel,
    ToolStatus,
)
from .tool_permissions import ApprovalRecord, GatewayPermissionPolicy, PermissionCheckResult
from .tool_registry import ToolRegistry
from .workspace_policy import PathValidationResult, WorkspacePolicy, WorkspaceSecurityError

__all__ = [
    "LocalToolGateway",
    "register_default_foundation_tools",
    "ToolRegistry",
    "GatewayPermissionPolicy",
    "ApprovalRecord",
    "PermissionCheckResult",
    "WorkspacePolicy",
    "WorkspaceSecurityError",
    "PathValidationResult",
    "ToolAuditLogger",
    "redact_value",
    "CommandExecutor",
    "CommandRequest",
    "CommandExecutionResult",
    "CommandValidationError",
    "ToolRiskLevel",
    "ToolOperation",
    "ToolStatus",
    "ToolDefinition",
    "ToolRequest",
    "ToolResponse",
    "AuditEvent",
    "TerminalSessionService",
    "TerminalRunResult",
    "ParsedTerminalCommand",
    "register_terminal_tools",
    "parse_terminal_command",
    "DEFAULT_TERMINAL_CWD",
    "READ_ONLY_TERMINAL_EXECUTABLES",
    "SENSITIVE_TERMINAL_EXECUTABLES",
    "ALL_ALLOWLISTED_TERMINAL_EXECUTABLES",
]
