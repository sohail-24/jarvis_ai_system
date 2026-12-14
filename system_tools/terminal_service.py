#!/usr/bin/env python3
"""
JARVIS 2.0 — Secure Gateway-Backed Terminal Service (Stage 13B)
=================================================================
Routes all embedded terminal commands exclusively through LocalToolGateway,
WorkspacePolicy, GatewayPermissionPolicy, CommandExecutor, and ToolAuditLogger.

No shell=True, no os.system(), no unrestricted shells or interpreters.
"""

from dataclasses import dataclass, field
import os
from pathlib import Path, PurePath
import shlex
import threading
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple

from .command_executor import (
    CommandExecutionResult,
    CommandExecutor,
    CommandRequest,
    SHELL_METACHARACTERS,
)
from .tool_models import ToolDefinition, ToolOperation, ToolRequest, ToolRiskLevel, ToolStatus
from .tool_gateway import LocalToolGateway
from .workspace_policy import WorkspacePolicy


DEFAULT_TERMINAL_CWD = "/Users/sohal/jarvis/jarvis_ai_system"

READ_ONLY_TERMINAL_EXECUTABLES: FrozenSet[str] = frozenset({
    "pwd",
    "ls",
    "whoami",
    "date",
    "uname",
    "hostname",
    "df",
    "du",
    "ps",
    "top",
    "cat",
    "head",
    "tail",
    "grep",
    "find",
})

SENSITIVE_TERMINAL_EXECUTABLES: FrozenSet[str] = frozenset({
    "mkdir",
    "touch",
    "git",
})

ALL_ALLOWLISTED_TERMINAL_EXECUTABLES: FrozenSet[str] = (
    READ_ONLY_TERMINAL_EXECUTABLES | SENSITIVE_TERMINAL_EXECUTABLES
)

# Flags prohibited across read-only tools for bounded, non-interactive safety
_FORBIDDEN_FIND_FLAGS = frozenset({"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprintf", "-fls"})
_SAFE_GIT_SUBCOMMANDS = frozenset({"status", "log", "diff", "branch", "show"})
_FILE_READ_COMMANDS = frozenset({"ls", "cat", "head", "tail", "du", "find", "grep"})


@dataclass
class ParsedTerminalCommand:
    raw_command: str
    executable: str
    args: List[str] = field(default_factory=list)
    tool_name: str = "terminal_read"
    operation: ToolOperation = ToolOperation.READ


@dataclass
class TerminalRunResult:
    request_id: str
    status: ToolStatus
    command: str
    cwd: str
    stdout: str = ""
    stderr: str = ""
    returncode: int = 0
    duration_seconds: float = 0.0
    timed_out: bool = False
    cancelled: bool = False
    truncated: bool = False
    approval_reference: Optional[str] = None
    pending_tool_request: Optional[ToolRequest] = None
    pending_summary: Optional[Dict[str, Any]] = None
    error: Optional[str] = None


def parse_terminal_command(raw_command: str) -> ParsedTerminalCommand:
    """
    Parse a terminal command line into a strictly validated structured command.

    Rejects shell syntax, command chaining, pipes, redirections, substitutions,
    and unallowlisted executables.
    """
    if not raw_command or not isinstance(raw_command, str) or not raw_command.strip():
        raise ValueError("Empty command")

    stripped = raw_command.strip()
    if "\x00" in stripped:
        raise ValueError("Null byte rejected in command")
    if SHELL_METACHARACTERS.search(stripped) or "${" in stripped:
        raise ValueError("Shell metacharacters, chaining, pipes, or redirections are prohibited")

    try:
        tokens = shlex.split(stripped)
    except ValueError as exc:
        raise ValueError(f"Malformed command syntax: {exc}") from exc

    if not tokens:
        raise ValueError("Empty command")

    exe = tokens[0]
    exe_base = os.path.basename(exe)
    # Require explicit command names (no arbitrary /bin/sh or relative executable paths)
    if exe != exe_base or "/" in exe:
        raise ValueError(f"Explicit command path rejected; use allowlisted command name instead of '{exe}'")

    args = tokens[1:]
    if exe_base == "cd":
        return ParsedTerminalCommand(
            raw_command=stripped,
            executable="cd",
            args=args,
            tool_name="terminal_cd",
            operation=ToolOperation.READ,
        )

    if exe_base in READ_ONLY_TERMINAL_EXECUTABLES:
        return ParsedTerminalCommand(
            raw_command=stripped,
            executable=exe_base,
            args=args,
            tool_name="terminal_read",
            operation=ToolOperation.READ,
        )

    if exe_base in SENSITIVE_TERMINAL_EXECUTABLES:
        return ParsedTerminalCommand(
            raw_command=stripped,
            executable=exe_base,
            args=args,
            tool_name="terminal_exec",
            operation=ToolOperation.EXECUTE,
        )

    raise ValueError(f"Executable '{exe_base}' is not in the JARVIS terminal allowlist")


def _resolve_candidate(raw_arg: str, working_dir: str) -> str:
    expanded = os.path.expanduser(raw_arg.strip())
    if ".." in PurePath(expanded).parts:
        raise ValueError("Path traversal segment '..' rejected")
    if os.path.isabs(expanded):
        return expanded
    return os.path.join(working_dir, expanded)


def _assert_not_backup(policy: WorkspacePolicy, resolved_path: Path) -> None:
    if any(resolved_path == root or resolved_path.is_relative_to(root) for root in policy.protected_roots):
        raise ValueError(f"Access to protected backup is blocked: {resolved_path}")


def _validate_authorized_cwd(policy: WorkspacePolicy, working_dir: str) -> Path:
    res = policy.validate_path(working_dir, operation=ToolOperation.EXECUTE)
    if not res.allowed or res.resolved_path is None or res.access_zone != "authorized":
        raise ValueError(res.reason or f"Unauthorized working directory: {working_dir}")
    _assert_not_backup(policy, res.resolved_path)
    if not res.resolved_path.is_dir():
        raise ValueError(f"Working directory does not exist: {res.resolved_path}")
    return res.resolved_path


def _extract_command_path_args(executable: str, args: List[str]) -> List[str]:
    """Identify argument tokens that represent filesystem paths for validation."""
    if executable == "grep":
        # Non-flag args after the pattern (index >= 1 of positionals) are path targets
        positionals: List[str] = []
        skip_next = False
        for tok in args:
            if skip_next:
                skip_next = False
                continue
            if tok in ("-e", "-f", "-m", "-A", "-B", "-C", "--include", "--exclude"):
                skip_next = True
                continue
            if tok.startswith("-"):
                continue
            positionals.append(tok)
        return positionals[1:] if len(positionals) > 1 else []

    if executable == "find":
        paths: List[str] = []
        for tok in args:
            if tok.startswith("-") or tok in ("(", ")", "!", "-and", "-or"):
                break
            paths.append(tok)
        return paths

    path_tokens: List[str] = []
    skip_next = False
    for tok in args:
        if skip_next:
            skip_next = False
            continue
        if executable in ("head", "tail", "du") and tok in ("-n", "-c", "-d"):
            skip_next = True
            continue
        if tok.startswith("-"):
            continue
        path_tokens.append(tok)
    return path_tokens


def _normalize_read_only_command(
    executable: str,
    args: List[str],
    working_dir: str,
    policy: WorkspacePolicy,
) -> List[str]:
    """Validate flags/bounds/paths for READ_ONLY terminal commands."""
    cwd_path = _validate_authorized_cwd(policy, working_dir)

    if executable in ("pwd", "whoami"):
        if args:
            raise ValueError(f"'{executable}' does not accept arguments in read-only mode")
        return []

    if executable == "date":
        # Allow display formats like '+%Y-%m-%d' or '-u', block setter flags
        for tok in args:
            if not (tok.startswith("+") or tok in ("-u", "-R")):
                raise ValueError(f"Unsupported argument '{tok}' for date")
        return list(args)

    if executable == "hostname":
        for tok in args:
            if tok not in ("-s", "-f"):
                raise ValueError(f"Unsupported argument '{tok}' for hostname")
        return list(args)

    if executable == "uname":
        allowed = {"-a", "-s", "-n", "-r", "-v", "-m", "-p"}
        for tok in args:
            if tok not in allowed:
                raise ValueError(f"Unsupported argument '{tok}' for uname")
        return list(args) or ["-a"]

    if executable == "df":
        allowed_flags = {"-h", "-k", "-m", "-g"}
        flags = [t for t in args if t.startswith("-")]
        paths = [t for t in args if not t.startswith("-")]
        for f in flags:
            if f not in allowed_flags:
                raise ValueError(f"Unsupported df flag: {f}")
        if not paths:
            return (flags or ["-h"]) + [str(cwd_path)]
        validated_paths = []
        for p in paths:
            candidate = _resolve_candidate(p, str(cwd_path))
            res = policy.validate_path(candidate, operation=ToolOperation.READ)
            if not res.allowed or res.resolved_path is None:
                raise ValueError(res.reason)
            _assert_not_backup(policy, res.resolved_path)
            validated_paths.append(str(res.resolved_path))
        return (flags or ["-h"]) + validated_paths

    if executable == "ps":
        allowed_ps = {"aux", "-ef", "-e", "-f", "-o", "pid,ppid,pcpu,pmem,comm", "pid,pcpu,pmem,comm"}
        for tok in args:
            if tok not in allowed_ps:
                raise ValueError(f"Restricted ps accepts only bounded status flags, rejected: '{tok}'")
        return list(args) or ["-e", "-o", "pid,ppid,pcpu,pmem,comm"]

    if executable == "top":
        # Non-interactive single snapshot only
        if not args:
            return ["-l", "1", "-n", "15"]
        if args == ["-l", "1"] or args == ["-l", "1", "-n", "15"] or args == ["-l", "1", "-n", "10"]:
            return list(args)
        raise ValueError("top is restricted to non-interactive bounded snapshot ('top' or 'top -l 1')")

    if executable in _FILE_READ_COMMANDS:
        if executable == "tail" and any(t == "-f" or t == "-F" or t.startswith("--follow") for t in args):
            raise ValueError("Interactive tail -f is disabled")
        if executable == "find" and any(t in _FORBIDDEN_FIND_FLAGS for t in args):
            raise ValueError("Dangerous find action flag rejected")
        if executable == "grep":
            non_flags = [t for t in args if not t.startswith("-")]
            if len(non_flags) < 2:
                raise ValueError("grep requires both a pattern and an explicit authorized file/directory path")

        path_args = _extract_command_path_args(executable, args)
        if executable in ("cat", "head", "tail") and not path_args:
            raise ValueError(f"'{executable}' requires at least one readable file path inside workspace")

        if executable in ("du", "find") and not path_args:
            # Default strictly to current authorized working directory
            args = list(args) + [str(cwd_path)]
            path_args = [str(cwd_path)]

        for raw_p in path_args:
            candidate = _resolve_candidate(raw_p, str(cwd_path))
            res = policy.validate_path(candidate, operation=ToolOperation.READ)
            if not res.allowed or res.resolved_path is None:
                raise ValueError(res.reason)
            _assert_not_backup(policy, res.resolved_path)

        return list(args)

    raise ValueError(f"Unsupported read-only command: {executable}")


def _validate_sensitive_command(
    executable: str,
    args: List[str],
    working_dir: str,
    policy: WorkspacePolicy,
) -> List[str]:
    """Validate AGENT-gated sensitive commands strictly inside authorized /Users/sohal/jarvis/."""
    cwd_path = _validate_authorized_cwd(policy, working_dir)

    if executable in ("mkdir", "touch"):
        allowed_flags = {"-p"} if executable == "mkdir" else set()
        targets: List[str] = []
        for tok in args:
            if tok.startswith("-"):
                if tok not in allowed_flags:
                    raise ValueError(f"Unsupported flag '{tok}' for {executable}")
            else:
                targets.append(tok)
        if not targets:
            raise ValueError(f"'{executable}' requires at least one target path inside authorized workspace")
        for raw_t in targets:
            candidate = _resolve_candidate(raw_t, str(cwd_path))
            res = policy.validate_path(candidate, operation=ToolOperation.WRITE)
            if not res.allowed or res.resolved_path is None or res.access_zone != "authorized":
                raise ValueError(res.reason or f"Modifying path rejected: {raw_t}")
            _assert_not_backup(policy, res.resolved_path)
        return list(args)

    if executable == "git":
        if not args or args[0] not in _SAFE_GIT_SUBCOMMANDS:
            raise ValueError(
                f"git is restricted to {sorted(_SAFE_GIT_SUBCOMMANDS)} inside authorized workspace"
            )
        for tok in args[1:]:
            if tok.startswith("--upload-pack") or tok.startswith("-c") or tok.startswith("--exec"):
                raise ValueError(f"Unsafe git option rejected: {tok}")
            if "/" in tok or ".." in PurePath(tok).parts:
                candidate = _resolve_candidate(tok, str(cwd_path))
                res = policy.validate_path(candidate, operation=ToolOperation.READ)
                if not res.allowed or res.resolved_path is None:
                    raise ValueError(res.reason)
                _assert_not_backup(policy, res.resolved_path)
        return list(args)

    raise ValueError(f"Unsupported sensitive command: {executable}")


def register_terminal_tools(
    gateway: LocalToolGateway,
    command_executor: Optional[CommandExecutor] = None,
    cancel_event_provider: Optional[Callable[[], Optional[threading.Event]]] = None,
) -> LocalToolGateway:
    """Register controlled Stage 13B terminal tools onto an existing LocalToolGateway."""
    exec_engine = command_executor or CommandExecutor(
        workspace_policy=gateway.workspace_policy,
        allow_live_execution=True,
        allowed_executables=ALL_ALLOWLISTED_TERMINAL_EXECUTABLES,
    )
    gateway.command_executor = exec_engine

    # 1. terminal_cd (READ_ONLY navigation within authorized /Users/sohal/jarvis/)
    if not gateway.registry.has_tool("terminal_cd"):
        def _validate_cd(args: Dict[str, Any]) -> None:
            cwd = args.get("working_dir", DEFAULT_TERMINAL_CWD)
            target = args.get("target_dir", "")
            cwd_path = _validate_authorized_cwd(gateway.workspace_policy, cwd)
            candidate = _resolve_candidate(target, str(cwd_path))
            res = gateway.workspace_policy.validate_path(candidate, operation=ToolOperation.EXECUTE)
            if not res.allowed or res.resolved_path is None or res.access_zone != "authorized":
                raise ValueError(res.reason or f"Directory navigation restricted to /Users/sohal/jarvis/: {target}")
            _assert_not_backup(gateway.workspace_policy, res.resolved_path)
            if not res.resolved_path.is_dir():
                raise ValueError(f"Not a directory: {res.resolved_path}")

        def _handle_cd(req: ToolRequest) -> Dict[str, Any]:
            cwd = req.arguments.get("working_dir", DEFAULT_TERMINAL_CWD)
            target = req.arguments["target_dir"]
            cwd_path = _validate_authorized_cwd(gateway.workspace_policy, cwd)
            candidate = _resolve_candidate(target, str(cwd_path))
            resolved = gateway.workspace_policy.require_allowed(candidate, operation=ToolOperation.EXECUTE)
            return {"cwd": str(resolved), "stdout": f"Changed directory to {resolved}", "stderr": "", "returncode": 0}

        gateway.registry.register(
            ToolDefinition(
                name="terminal_cd",
                description="Controlled working directory navigation inside authorized /Users/sohal/jarvis/ workspace.",
                allowed_modes=frozenset({"think", "agent"}),
                risk_level=ToolRiskLevel.READ_ONLY,
                operation=ToolOperation.READ,
                requires_approval=False,
                argument_schema={
                    "target_dir": {"type": str, "required": True, "non_empty": True},
                    "working_dir": {"type": str, "required": True, "non_empty": True},
                },
                validator=_validate_cd,
                handler=_handle_cd,
            )
        )

    # 2. terminal_read (READ_ONLY allowlisted inspection commands)
    if not gateway.registry.has_tool("terminal_read"):
        def _validate_read(args: Dict[str, Any]) -> None:
            exe = args["executable"]
            if exe not in READ_ONLY_TERMINAL_EXECUTABLES:
                raise ValueError(f"'{exe}' is not a permitted read-only terminal command")
            cmd_args = args.get("args", [])
            if not isinstance(cmd_args, list) or not all(isinstance(a, str) for a in cmd_args):
                raise ValueError("args must be a list of strings")
            _normalize_read_only_command(exe, cmd_args, args["working_dir"], gateway.workspace_policy)

        def _handle_read(req: ToolRequest) -> Dict[str, Any]:
            exe = req.arguments["executable"]
            cwd = req.arguments["working_dir"]
            norm_args = _normalize_read_only_command(exe, req.arguments.get("args", []), cwd, gateway.workspace_policy)
            cmd_req = CommandRequest(
                executable=exe,
                args=norm_args,
                working_dir=cwd,
                timeout_seconds=float(req.arguments.get("timeout_seconds", 10.0)),
                max_output_bytes=int(req.arguments.get("max_output_bytes", 16384)),
                dry_run=False,
            )
            cancel_ev = cancel_event_provider() if cancel_event_provider is not None else None
            res: CommandExecutionResult = exec_engine.execute(cmd_req, cancel_event=cancel_ev)
            return {
                "success": res.success,
                "returncode": res.returncode,
                "stdout": res.stdout,
                "stderr": res.stderr,
                "truncated": res.truncated,
                "timed_out": res.timed_out,
                "cancelled": res.cancelled,
                "error": res.error,
                "cwd": cwd,
            }

        gateway.registry.register(
            ToolDefinition(
                name="terminal_read",
                description="Execute allowlisted READ_ONLY system and workspace inspection commands via CommandExecutor.",
                allowed_modes=frozenset({"think", "agent"}),
                risk_level=ToolRiskLevel.READ_ONLY,
                operation=ToolOperation.READ,
                requires_approval=False,
                argument_schema={
                    "executable": {"type": str, "required": True, "non_empty": True},
                    "args": {"type": list, "required": False},
                    "working_dir": {"type": str, "required": True, "non_empty": True},
                    "timeout_seconds": {"type": (int, float), "required": False, "min": 0.1, "max": 30.0},
                    "max_output_bytes": {"type": int, "required": False, "min": 64, "max": 65536},
                },
                validator=_validate_read,
                handler=_handle_read,
            )
        )

    # 3. terminal_exec (SENSITIVE workspace commands gated by AGENT fingerprint-bound approval)
    if not gateway.registry.has_tool("terminal_exec"):
        def _validate_exec(args: Dict[str, Any]) -> None:
            exe = args["executable"]
            if exe not in SENSITIVE_TERMINAL_EXECUTABLES:
                raise ValueError(f"'{exe}' is not permitted in terminal_exec")
            cmd_args = args.get("args", [])
            if not isinstance(cmd_args, list) or not all(isinstance(a, str) for a in cmd_args):
                raise ValueError("args must be a list of strings")
            _validate_sensitive_command(exe, cmd_args, args["working_dir"], gateway.workspace_policy)

        def _handle_exec(req: ToolRequest) -> Dict[str, Any]:
            exe = req.arguments["executable"]
            cwd = req.arguments["working_dir"]
            norm_args = _validate_sensitive_command(exe, req.arguments.get("args", []), cwd, gateway.workspace_policy)
            cmd_req = CommandRequest(
                executable=exe,
                args=norm_args,
                working_dir=cwd,
                timeout_seconds=float(req.arguments.get("timeout_seconds", 10.0)),
                max_output_bytes=int(req.arguments.get("max_output_bytes", 16384)),
                dry_run=False,
            )
            cancel_ev = cancel_event_provider() if cancel_event_provider is not None else None
            res: CommandExecutionResult = exec_engine.execute(cmd_req, cancel_event=cancel_ev)
            return {
                "success": res.success,
                "returncode": res.returncode,
                "stdout": res.stdout,
                "stderr": res.stderr,
                "truncated": res.truncated,
                "timed_out": res.timed_out,
                "cancelled": res.cancelled,
                "error": res.error,
                "cwd": cwd,
            }

        gateway.registry.register(
            ToolDefinition(
                name="terminal_exec",
                description="Execute allowlisted SENSITIVE workspace commands in AGENT mode after explicit fingerprint-bound approval.",
                allowed_modes=frozenset({"agent"}),
                risk_level=ToolRiskLevel.SENSITIVE,
                operation=ToolOperation.EXECUTE,
                requires_approval=True,
                argument_schema={
                    "executable": {"type": str, "required": True, "non_empty": True},
                    "args": {"type": list, "required": False},
                    "working_dir": {"type": str, "required": True, "non_empty": True},
                    "timeout_seconds": {"type": (int, float), "required": False, "min": 0.1, "max": 30.0},
                    "max_output_bytes": {"type": int, "required": False, "min": 64, "max": 65536},
                },
                validator=_validate_exec,
                handler=_handle_exec,
            )
        )

    return gateway


class TerminalSessionService:
    """
    Stateful embedded terminal session coordinator bound strictly to LocalToolGateway.

    Tracks current working directory and cooperative cancel event while routing
    every command and permission decision through LocalToolGateway + ModeManager.
    """

    def __init__(
        self,
        gateway: Optional[LocalToolGateway] = None,
        mode_manager: Optional[Any] = None,
        initial_cwd: str = DEFAULT_TERMINAL_CWD,
        command_executor: Optional[CommandExecutor] = None,
    ):
        self._lock = threading.RLock()
        self._gateway = gateway or LocalToolGateway()
        self._mode_manager = mode_manager
        self._cancel_event = threading.Event()
        self._executor = register_terminal_tools(
            self._gateway,
            command_executor=command_executor,
            cancel_event_provider=lambda: self._cancel_event,
        ).command_executor

        fallback_cwd = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        candidate = initial_cwd if os.path.isdir(initial_cwd) else fallback_cwd
        res = self._gateway.workspace_policy.validate_path(candidate, operation=ToolOperation.EXECUTE)
        if res.allowed and res.resolved_path is not None:
            self._cwd = str(res.resolved_path)
        else:
            self._cwd = str(self._gateway.workspace_policy.authorized_roots[0])

    @property
    def gateway(self) -> LocalToolGateway:
        return self._gateway

    @property
    def cwd(self) -> str:
        with self._lock:
            return self._cwd

    @property
    def active_mode(self) -> str:
        mgr = self._mode_manager
        if mgr is not None and hasattr(mgr, "current_mode"):
            curr = mgr.current_mode
            return getattr(curr, "value", str(curr)).lower()
        return "chat"

    def attach_backends(self, gateway: Optional[LocalToolGateway] = None, mode_manager: Optional[Any] = None) -> None:
        with self._lock:
            if (
                gateway is not None
                and hasattr(gateway, "registry")
                and hasattr(gateway.registry, "has_tool")
                and hasattr(gateway, "execute")
            ):
                self._gateway = register_terminal_tools(
                    gateway,
                    command_executor=self._executor if getattr(gateway, "command_executor", None) is None else None,
                    cancel_event_provider=lambda: self._cancel_event,
                )
            if mode_manager is not None:
                self._mode_manager = mode_manager

    def cancel_active(self) -> None:
        """Signal cooperative cancellation to any running live command."""
        self._cancel_event.set()

    def build_request(
        self,
        raw_command: str,
        approval_reference: Optional[str] = None,
    ) -> ToolRequest:
        """Parse command and construct an auditable ToolRequest without executing yet."""
        parsed = parse_terminal_command(raw_command)
        cwd = self.cwd
        mode = self.active_mode

        if parsed.executable == "cd":
            target = parsed.args[0] if parsed.args else str(self._gateway.workspace_policy.authorized_roots[0])
            if len(parsed.args) > 1:
                raise ValueError("cd accepts at most one directory argument")
            resource = _resolve_candidate(target, cwd)
            return ToolRequest(
                tool_name="terminal_cd",
                arguments={"target_dir": target, "working_dir": cwd},
                operating_mode=mode,
                requested_resource=resource,
                operation=ToolOperation.READ,
                approval_reference=approval_reference,
            )

        path_targets = _extract_command_path_args(parsed.executable, parsed.args)
        resource = _resolve_candidate(path_targets[0], cwd) if path_targets else cwd
        return ToolRequest(
            tool_name=parsed.tool_name,
            arguments={
                "executable": parsed.executable,
                "args": parsed.args,
                "working_dir": cwd,
            },
            operating_mode=mode,
            requested_resource=resource,
            operation=parsed.operation,
            approval_reference=approval_reference,
        )

    def run_command(
        self,
        raw_command: str,
        approval_reference: Optional[str] = None,
    ) -> TerminalRunResult:
        """Validate, authorize via LocalToolGateway, and execute a terminal command."""
        self._cancel_event.clear()
        cwd_before = self.cwd
        mode = self.active_mode

        try:
            tool_req = self.build_request(raw_command, approval_reference=approval_reference)
        except Exception as exc:
            # Record rejected malformed/blocked command in audit logger cleanly
            self._gateway.execute(
                ToolRequest(
                    tool_name="unallowlisted_terminal_command",
                    arguments={"raw": (raw_command or "")[:120], "working_dir": cwd_before},
                    operating_mode=mode,
                    requested_resource=cwd_before,
                    operation=ToolOperation.EXECUTE,
                )
            )
            return TerminalRunResult(
                request_id="rejected",
                status=ToolStatus.REJECTED,
                command=raw_command,
                cwd=cwd_before,
                stderr=str(exc),
                returncode=-1,
                error=str(exc),
            )

        return self.execute_tool_request(tool_req, raw_command=raw_command)

    def execute_tool_request(
        self,
        tool_req: ToolRequest,
        raw_command: str = "",
    ) -> TerminalRunResult:
        """Execute a constructed (or user-approved) ToolRequest through LocalToolGateway."""
        self._cancel_event.clear()
        cwd_before = self.cwd
        resp = self._gateway.execute(tool_req)

        if resp.status == ToolStatus.AWAITING_PERMISSION:
            return TerminalRunResult(
                request_id=resp.request_id,
                status=ToolStatus.AWAITING_PERMISSION,
                command=raw_command,
                cwd=cwd_before,
                duration_seconds=resp.duration_seconds,
                approval_reference=resp.approval_reference,
                pending_tool_request=tool_req,
                pending_summary={
                    "command": raw_command or tool_req.arguments.get("executable", tool_req.tool_name),
                    "executable": tool_req.arguments.get("executable", tool_req.tool_name),
                    "args": list(tool_req.arguments.get("args", [])),
                    "working_dir": tool_req.arguments.get("working_dir", cwd_before),
                    "requested_resource": tool_req.requested_resource,
                    "approval_reference": resp.approval_reference,
                    "fingerprint": tool_req.fingerprint(),
                },
            )

        if resp.status != ToolStatus.COMPLETED:
            return TerminalRunResult(
                request_id=resp.request_id,
                status=resp.status,
                command=raw_command,
                cwd=cwd_before,
                stderr=resp.error or f"Execution {resp.status.value}",
                returncode=-1,
                duration_seconds=resp.duration_seconds,
                approval_reference=resp.approval_reference,
                error=resp.error,
            )

        payload = resp.result or {}
        if tool_req.tool_name == "terminal_cd" and "cwd" in payload:
            with self._lock:
                self._cwd = payload["cwd"]
            return TerminalRunResult(
                request_id=resp.request_id,
                status=ToolStatus.COMPLETED,
                command=raw_command,
                cwd=self.cwd,
                stdout=payload.get("stdout", ""),
                stderr="",
                returncode=0,
                duration_seconds=resp.duration_seconds,
                approval_reference=resp.approval_reference,
            )

        timed_out = bool(payload.get("timed_out", False))
        cancelled = bool(payload.get("cancelled", False))
        success = bool(payload.get("success", True))
        final_status = ToolStatus.COMPLETED if success else (
            ToolStatus.CANCELLED if cancelled else ToolStatus.FAILED
        )
        return TerminalRunResult(
            request_id=resp.request_id,
            status=final_status,
            command=raw_command,
            cwd=payload.get("cwd", self.cwd),
            stdout=payload.get("stdout", ""),
            stderr=payload.get("stderr", ""),
            returncode=int(payload.get("returncode", 0 if success else -1)),
            duration_seconds=resp.duration_seconds,
            timed_out=timed_out,
            cancelled=cancelled,
            truncated=bool(payload.get("truncated", False)),
            approval_reference=resp.approval_reference,
            error=payload.get("error"),
        )

    def approve_and_execute(self, pending_request: ToolRequest, approval_reference: str, raw_command: str = "") -> TerminalRunResult:
        """Approve a pending AGENT request via GatewayPermissionPolicy and execute it."""
        self._gateway.permissions.approve(approval_reference, decided_by="user")
        approved_req = ToolRequest(
            tool_name=pending_request.tool_name,
            arguments=dict(pending_request.arguments),
            operating_mode=self.active_mode,
            requested_resource=pending_request.requested_resource,
            operation=pending_request.operation,
            risk_level=pending_request.risk_level,
            approval_reference=approval_reference,
            request_id=pending_request.request_id,
        )
        return self.execute_tool_request(approved_req, raw_command=raw_command)

    def cancel_pending(self, approval_reference: str) -> None:
        """Cancel a pending AGENT approval request via GatewayPermissionPolicy."""
        self._gateway.permissions.cancel(approval_reference, reason="Cancelled by user in terminal", decided_by="user")
