"""
Stage 12 Tests: Local Tool Gateway, Registry, Workspace Security, Permissions,
Audit Redaction, Command Executor Foundation, and ModeManager Integration.
"""

import os
from pathlib import Path
import sys
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from agent_pipeline import AgentPipeline
from ai_core import ModeManager, OperatingMode
from system_tools import (
    CommandExecutionResult,
    CommandExecutor,
    CommandRequest,
    CommandValidationError,
    GatewayPermissionPolicy,
    LocalToolGateway,
    ToolAuditLogger,
    ToolDefinition,
    ToolOperation,
    ToolRegistry,
    ToolRequest,
    ToolRiskLevel,
    ToolStatus,
    WorkspacePolicy,
    register_default_foundation_tools,
)
from utils import Logger


# ---------------------------------------------------------------------------
# 1. TOOL REGISTRY TESTS
# ---------------------------------------------------------------------------
def test_tool_registry_registration_duplicates_unknown_and_schema_validation():
    registry = ToolRegistry()

    valid_tool = ToolDefinition(
        name="read_config",
        description="Read config metadata",
        allowed_modes=frozenset({"think", "agent"}),
        risk_level=ToolRiskLevel.READ_ONLY,
        operation=ToolOperation.READ,
        requires_approval=False,
        argument_schema={
            "target": {"type": str, "required": True, "non_empty": True},
            "lines": {"type": int, "required": False, "min": 1, "max": 200},
            "format": {"type": str, "required": False, "choices": ("text", "json")},
        },
    )
    registry.register(valid_tool)
    assert registry.has_tool("read_config")
    assert registry.list_tools() == ["read_config"]

    # Reject duplicate registration
    with pytest.raises(ValueError, match="Duplicate"):
        registry.register(valid_tool)

    # Reject RESTRICTED tools and CHAT-allowed tools
    with pytest.raises(ValueError, match="RESTRICTED"):
        registry.register(
            ToolDefinition(
                name="danger",
                description="Restricted",
                allowed_modes=frozenset({"agent"}),
                risk_level=ToolRiskLevel.RESTRICTED,
            )
        )
    with pytest.raises(ValueError, match="CHAT"):
        registry.register(
            ToolDefinition(
                name="chat_tool",
                description="No tools in chat",
                allowed_modes=frozenset({"chat"}),
                risk_level=ToolRiskLevel.READ_ONLY,
            )
        )

    # Reject unknown tools
    with pytest.raises(ValueError, match="Unknown tool"):
        registry.validate_arguments("nonexistent_tool", {})

    # Valid arguments pass
    registry.validate_arguments("read_config", {"target": "utils.py", "lines": 50, "format": "text"})

    # Missing required / wrong type / extra key / out-of-range / bad choice fail
    with pytest.raises(ValueError, match="Missing required"):
        registry.validate_arguments("read_config", {})
    with pytest.raises(ValueError, match="Invalid type"):
        registry.validate_arguments("read_config", {"target": 123})
    with pytest.raises(ValueError, match="Unexpected argument"):
        registry.validate_arguments("read_config", {"target": "a", "shell": "rm -rf /"})
    with pytest.raises(ValueError, match="must be <= 200"):
        registry.validate_arguments("read_config", {"target": "a", "lines": 999})
    with pytest.raises(ValueError, match="must be one of"):
        registry.validate_arguments("read_config", {"target": "a", "format": "yaml"})


# ---------------------------------------------------------------------------
# 2. WORKSPACE SECURITY POLICY TESTS
# ---------------------------------------------------------------------------
def test_workspace_policy_zones_traversal_prefix_spoof_and_backup_protection():
    policy = WorkspacePolicy()

    # Authorized workspace allows read & write
    assert policy.validate_path("/Users/sohal/jarvis/jarvis_ai_system/main.py", ToolOperation.READ).allowed is True
    assert policy.validate_path("/Users/sohal/jarvis/jarvis_ai_system/notes.txt", ToolOperation.WRITE).allowed is True

    # Downloads workspace is read-only
    assert policy.validate_path("/Users/sohal/Downloads/sample.txt", ToolOperation.READ).allowed is True
    for op in (ToolOperation.WRITE, ToolOperation.DELETE, ToolOperation.EXECUTE):
        res = policy.validate_path("/Users/sohal/Downloads/sample.txt", op)
        assert res.allowed is False
        assert "read-only Downloads" in res.reason

    # Protected backup /Users/sohal/Downloads/jarvis_ai_system cannot be modified/deleted/executed
    for op in (ToolOperation.WRITE, ToolOperation.DELETE, ToolOperation.EXECUTE):
        res = policy.validate_path("/Users/sohal/Downloads/jarvis_ai_system/main.py", op)
        assert res.allowed is False
        assert "Protected backup" in res.reason

    # Path traversal rejected
    assert policy.validate_path("/Users/sohal/jarvis/jarvis_ai_system/../../etc/passwd", ToolOperation.READ).allowed is False
    assert policy.validate_path("/Users/sohal/jarvis/../Downloads/secret", ToolOperation.WRITE).allowed is False

    # Prefix spoofing and unrelated directories rejected
    assert policy.validate_path("/Users/sohal/jarvis_evil/file.py", ToolOperation.READ).allowed is False
    assert policy.validate_path("/Users/sohal/Documents/private.txt", ToolOperation.READ).allowed is False
    assert policy.validate_path("/etc/passwd", ToolOperation.READ).allowed is False


def test_workspace_policy_rejects_symlink_escapes(tmp_path):
    auth_dir = tmp_path / "jarvis"
    ro_dir = tmp_path / "Downloads"
    backup_dir = ro_dir / "jarvis_ai_system"
    outside_dir = tmp_path / "outside"
    for d in (auth_dir, ro_dir, backup_dir, outside_dir):
        d.mkdir(parents=True, exist_ok=True)

    secret_file = outside_dir / "secret.txt"
    secret_file.write_text("sensitive")
    escape_link = auth_dir / "escape_link"
    escape_link.symlink_to(secret_file)

    backup_link = auth_dir / "backup_link"
    backup_link.symlink_to(backup_dir)

    policy = WorkspacePolicy(
        authorized_workspaces=[str(auth_dir)],
        read_only_workspaces=[str(ro_dir)],
        protected_paths=[str(backup_dir)],
    )

    # Normal authorized path allowed
    assert policy.validate_path(str(auth_dir / "ok.txt"), ToolOperation.WRITE).allowed is True

    # Symlink escaping authorized root -> rejected
    esc_res = policy.validate_path(str(escape_link), ToolOperation.READ)
    assert esc_res.allowed is False
    assert "Symlink escape" in esc_res.reason

    # Symlink from authorized pointing into protected backup -> rejected
    bak_res = policy.validate_path(str(backup_link / "main.py"), ToolOperation.WRITE)
    assert bak_res.allowed is False


# ---------------------------------------------------------------------------
# 3. MODE SECURITY & PERMISSION TESTS
# ---------------------------------------------------------------------------
def _make_gateway(tmp_path):
    auth_dir = tmp_path / "jarvis"
    ro_dir = tmp_path / "Downloads"
    backup_dir = ro_dir / "jarvis_ai_system"
    auth_dir.mkdir(parents=True, exist_ok=True)
    ro_dir.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(parents=True, exist_ok=True)

    policy = WorkspacePolicy(
        authorized_workspaces=[str(auth_dir)],
        read_only_workspaces=[str(ro_dir)],
        protected_paths=[str(backup_dir)],
    )
    audit = ToolAuditLogger(logger=Logger("Stage12GatewayTest"))
    gateway = LocalToolGateway(workspace_policy=policy, audit_logger=audit)

    gateway.registry.register(
        ToolDefinition(
            name="inspect_file",
            description="Read-only inspection",
            allowed_modes=frozenset({"think", "agent"}),
            risk_level=ToolRiskLevel.READ_ONLY,
            operation=ToolOperation.READ,
            requires_approval=False,
            argument_schema={"path": {"type": str, "required": True, "non_empty": True}},
            handler=lambda req: f"inspected:{req.arguments['path']}",
        )
    )
    gateway.registry.register(
        ToolDefinition(
            name="write_note",
            description="Sensitive modifying tool",
            allowed_modes=frozenset({"agent"}),
            risk_level=ToolRiskLevel.SENSITIVE,
            operation=ToolOperation.WRITE,
            requires_approval=True,
            argument_schema={
                "path": {"type": str, "required": True, "non_empty": True},
                "content": {"type": str, "required": True},
            },
            handler=lambda req: f"wrote:{req.arguments['path']}",
        )
    )
    return gateway, auth_dir, backup_dir


def test_mode_security_chat_blocked_think_read_only_agent_controlled(tmp_path):
    gateway, auth_dir, _ = _make_gateway(tmp_path)
    target = str(auth_dir / "file.txt")

    # CHAT cannot execute even READ_ONLY tools
    chat_res = gateway.execute(
        ToolRequest(tool_name="inspect_file", arguments={"path": target}, operating_mode="chat")
    )
    assert chat_res.status == ToolStatus.REJECTED
    assert chat_res.verified is False

    # THINK executes READ_ONLY tools automatically
    think_read = gateway.execute(
        ToolRequest(tool_name="inspect_file", arguments={"path": target}, operating_mode="think")
    )
    assert think_read.status == ToolStatus.COMPLETED
    assert think_read.verified is True

    # THINK cannot modify files
    think_write = gateway.execute(
        ToolRequest(
            tool_name="write_note",
            arguments={"path": target, "content": "hi"},
            operating_mode="think",
            operation=ToolOperation.WRITE,
        )
    )
    assert think_write.status == ToolStatus.REJECTED
    assert think_write.verified is False


def test_permissions_binding_argument_mutation_invalidation_reject_cancel_and_restricted(tmp_path):
    gateway, auth_dir, _ = _make_gateway(tmp_path)
    target_a = str(auth_dir / "a.txt")
    target_b = str(auth_dir / "b.txt")

    req = ToolRequest(
        tool_name="write_note",
        arguments={"path": target_a, "content": "hello"},
        operating_mode="agent",
        operation=ToolOperation.WRITE,
        requested_resource=target_a,
    )

    # Without approval -> AWAITING_PERMISSION (handler never runs)
    pending_res = gateway.execute(req)
    assert pending_res.status == ToolStatus.AWAITING_PERMISSION
    ref = pending_res.approval_reference
    assert ref is not None

    # Re-running while still awaiting approval stays AWAITING_PERMISSION
    req.approval_reference = ref
    assert gateway.execute(req).status == ToolStatus.AWAITING_PERMISSION

    # Approve bound to exact operation + args + target
    gateway.permissions.approve(ref, decided_by="sohal")

    # Tampering with arguments invalidates prior approval!
    tampered_args = ToolRequest(
        tool_name="write_note",
        arguments={"path": target_a, "content": "MALICIOUS"},
        operating_mode="agent",
        operation=ToolOperation.WRITE,
        requested_resource=target_a,
        approval_reference=ref,
    )
    tampered_res = gateway.execute(tampered_args)
    assert tampered_res.status == ToolStatus.REJECTED
    assert "invalidated" in (tampered_res.error or "").lower()

    # Tampering with target resource invalidates prior approval!
    tampered_target = ToolRequest(
        tool_name="write_note",
        arguments={"path": target_a, "content": "hello"},
        operating_mode="agent",
        operation=ToolOperation.WRITE,
        requested_resource=target_b,
        approval_reference=ref,
    )
    assert gateway.execute(tampered_target).status == ToolStatus.REJECTED

    # Original unmodified request succeeds and verifies
    ok_res = gateway.execute(req)
    assert ok_res.status == ToolStatus.COMPLETED
    assert ok_res.verified is True
    assert ok_res.result == f"wrote:{target_a}"

    # Rejected requests cannot execute
    req_rej = ToolRequest(
        tool_name="write_note",
        arguments={"path": target_b, "content": "x"},
        operating_mode="agent",
        operation=ToolOperation.WRITE,
    )
    r1 = gateway.execute(req_rej)
    gateway.permissions.reject(r1.approval_reference, reason="User denied")
    req_rej.approval_reference = r1.approval_reference
    assert gateway.execute(req_rej).status == ToolStatus.REJECTED

    # Cancelled requests cannot execute
    req_can = ToolRequest(
        tool_name="write_note",
        arguments={"path": target_b, "content": "y"},
        operating_mode="agent",
        operation=ToolOperation.WRITE,
    )
    c1 = gateway.execute(req_can)
    gateway.permissions.cancel(c1.approval_reference)
    req_can.approval_reference = c1.approval_reference
    assert gateway.execute(req_can).status == ToolStatus.CANCELLED

    # Requesting RESTRICTED risk override is blocked
    req_rest = ToolRequest(
        tool_name="write_note",
        arguments={"path": target_a, "content": "z"},
        operating_mode="agent",
        operation=ToolOperation.WRITE,
        risk_level=ToolRiskLevel.RESTRICTED,
    )
    assert gateway.execute(req_rest).status == ToolStatus.REJECTED


# ---------------------------------------------------------------------------
# 4. AUDIT LOGGER REDACTION & RECORDING TESTS
# ---------------------------------------------------------------------------
def test_audit_logger_records_outcomes_and_never_exposes_secrets(tmp_path):
    gateway, auth_dir, _ = _make_gateway(tmp_path)
    secret_path = str(auth_dir / "token.txt")

    gateway.registry.register(
        ToolDefinition(
            name="echo_secret_test",
            description="Returns output containing token pattern to test audit redaction",
            allowed_modes=frozenset({"think"}),
            risk_level=ToolRiskLevel.READ_ONLY,
            operation=ToolOperation.READ,
            requires_approval=False,
            argument_schema={"api_key": {"type": str, "required": True}},
            handler=lambda req: "Authorization: Bearer sk-secret-12345",
        )
    )

    res = gateway.execute(
        ToolRequest(
            tool_name="echo_secret_test",
            arguments={"api_key": "sk-topsecret-999"},
            operating_mode="think",
            requested_resource=secret_path,
        )
    )
    assert res.status == ToolStatus.COMPLETED

    # Trigger a failure event too
    gateway.execute(ToolRequest(tool_name="unknown_x", operating_mode="agent"))

    events = gateway.audit_logger.events
    assert len(events) >= 2
    assert any(ev.permission_decision == "APPROVED" and ev.execution_result == "COMPLETED" for ev in events)
    assert any(ev.permission_decision == "REJECTED" and ev.failure_reason for ev in events)
    for ev in events:
        combined = f"{ev.execution_result} {ev.failure_reason} {ev.target_resource}"
        assert "sk-topsecret-999" not in combined
        assert "sk-secret-12345" not in combined


# ---------------------------------------------------------------------------
# 5. COMMAND EXECUTOR FOUNDATION TESTS
# ---------------------------------------------------------------------------
def test_command_executor_validation_env_timeout_truncation_and_dry_run(tmp_path, monkeypatch):
    auth_dir = tmp_path / "jarvis"
    ro_dir = tmp_path / "Downloads"
    backup_dir = ro_dir / "jarvis_ai_system"
    for d in (auth_dir, ro_dir, backup_dir):
        d.mkdir(parents=True, exist_ok=True)

    monkeypatch.setenv("JARVIS_LOCAL_API_KEY", "super-secret-omniroute-key")
    policy = WorkspacePolicy(
        authorized_workspaces=[str(auth_dir)],
        read_only_workspaces=[str(ro_dir)],
        protected_paths=[str(backup_dir)],
    )
    executor = CommandExecutor(workspace_policy=policy, allow_live_execution=False)

    # Dry-run execution succeeds on valid structured request
    dry = executor.execute(CommandRequest(executable="git", args=["status"], working_dir=str(auth_dir), dry_run=True))
    assert dry.success is True
    assert dry.dry_run is True
    assert "[DRY-RUN]" in dry.stdout

    # Forbidden shell/sudo/metacharacters & Downloads working_dir fail cleanly
    for bad in (
        CommandRequest(executable="sudo", args=["ls"], working_dir=str(auth_dir)),
        CommandRequest(executable="bash", args=["-c", "echo hi"], working_dir=str(auth_dir)),
        CommandRequest(executable="git", args=["status; rm -rf /"], working_dir=str(auth_dir)),
        CommandRequest(executable="ls", args=[], working_dir=str(ro_dir)),
        CommandRequest(executable="ls", args=[], working_dir=str(auth_dir), timeout_seconds=999.0),
    ):
        r = executor.execute(bad)
        assert r.success is False
        assert r.error

    # Environment sanitization strips secrets even if requested
    sanitized = executor.build_sanitized_env(("PATH", "JARVIS_LOCAL_API_KEY", "API_TOKEN"))
    assert "JARVIS_LOCAL_API_KEY" not in sanitized
    assert "API_TOKEN" not in sanitized

    # Timeout & output truncation via mocked runner
    long_runner = lambda req, env: CommandExecutionResult(
        success=True, returncode=0, stdout="A" * 500, stderr="", dry_run=False
    )
    exec_trunc = CommandExecutor(workspace_policy=policy, allow_live_execution=True, runner=long_runner)
    res_trunc = exec_trunc.execute(
        CommandRequest(executable="echo", args=["hi"], working_dir=str(auth_dir), max_output_bytes=50, dry_run=False)
    )
    assert res_trunc.success is True
    assert res_trunc.truncated is True
    assert "[OUTPUT TRUNCATED]" in res_trunc.stdout

    timeout_runner = lambda req, env: (_ for _ in ()).throw(TimeoutError("deadline exceeded"))
    exec_to = CommandExecutor(workspace_policy=policy, allow_live_execution=True, runner=timeout_runner)
    res_to = exec_to.execute(
        CommandRequest(executable="sleep", args=["20"], working_dir=str(auth_dir), timeout_seconds=1.0, dry_run=False)
    )
    assert res_to.success is False
    assert res_to.timed_out is True


# ---------------------------------------------------------------------------
# 6. MODE MANAGER + GATEWAY INTEGRATION TESTS
# ---------------------------------------------------------------------------
def test_mode_manager_routes_gateway_tools_by_mode_and_preserves_chat_think_agent():
    gateway = register_default_foundation_tools(LocalToolGateway(audit_logger=ToolAuditLogger(Logger("Stage12MM"))))
    agent = AgentPipeline(logger=Logger("Stage12Agent"), tool_gateway=gateway)
    mm = ModeManager(ai_chat=None, agent_pipeline=agent, tool_gateway=gateway, logger=Logger("Stage12MM"))

    # Default mode CHAT -> Gateway rejects tools
    assert mm.current_mode == OperatingMode.CHAT
    assert mm.execute_gateway_tool("workspace_inspect", {"path": "/Users/sohal/jarvis/jarvis_ai_system"}).status == ToolStatus.REJECTED

    # THINK mode -> READ_ONLY workspace_inspect succeeds, command_dry_run (SENSITIVE/EXECUTE) rejected
    mm.set_mode(OperatingMode.THINK)
    inspect_res = mm.execute_gateway_tool("workspace_inspect", {"path": "/Users/sohal/jarvis/jarvis_ai_system"})
    assert inspect_res.status == ToolStatus.COMPLETED
    assert inspect_res.verified is True
    assert inspect_res.result["entry_count"] > 0

    blocked_cmd = mm.execute_gateway_tool(
        "command_dry_run",
        {"executable": "git", "args": ["status"], "working_dir": "/Users/sohal/jarvis/jarvis_ai_system"},
        operation=ToolOperation.EXECUTE,
    )
    assert blocked_cmd.status == ToolStatus.REJECTED

    # AGENT mode -> SENSITIVE command_dry_run requires approval, then verifies on approval
    mm.set_mode(OperatingMode.AGENT)
    awaiting = mm.execute_gateway_tool(
        "command_dry_run",
        {"executable": "git", "args": ["status"], "working_dir": "/Users/sohal/jarvis/jarvis_ai_system"},
        operation=ToolOperation.EXECUTE,
    )
    assert awaiting.status == ToolStatus.AWAITING_PERMISSION
    gateway.permissions.approve(awaiting.approval_reference, decided_by="user")
    completed = mm.execute_gateway_tool(
        "command_dry_run",
        {"executable": "git", "args": ["status"], "working_dir": "/Users/sohal/jarvis/jarvis_ai_system"},
        operation=ToolOperation.EXECUTE,
        approval_reference=awaiting.approval_reference,
    )
    assert completed.status == ToolStatus.COMPLETED
    assert completed.verified is True
    assert completed.result["dry_run"] is True
