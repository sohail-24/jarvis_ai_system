#!/usr/bin/env python3
"""
JARVIS 2.0 — Safe Command Executor Foundation (Stage 12)
========================================================
Structured, dry-run/mockable command execution interface enforcing:
- Structured executable + argv list (never shell strings / shell=True)
- Injection / privilege-escalation rejection
- WorkspacePolicy verification of working_dir
- Configurable timeout and bounded output size
- Allowlisted sanitized environment variables (zero API keys/secrets leaked)
- Process cleanup interface (terminate -> kill)
"""

from dataclasses import dataclass, field
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from typing import Callable, Dict, FrozenSet, List, Optional, Tuple

from .tool_models import ToolOperation
from .workspace_policy import WorkspacePolicy, WorkspaceSecurityError


FORBIDDEN_EXECUTABLES = frozenset({
    "sudo", "su", "doas", "pkexec",
    "sh", "bash", "zsh", "dash", "fish", "csh", "tcsh", "ksh",
    "osascript", "python", "python3", "python3.11",
})
SHELL_METACHARACTERS = re.compile(r"(;|&&|\|\||\$\(|`|\r|\n|>|<|\|)")
DEFAULT_ENV_ALLOWLIST = ("PATH", "LANG", "LC_ALL", "TERM", "HOME")


class CommandValidationError(ValueError):
    """Raised when a structured command violates validation rules."""


@dataclass
class CommandRequest:
    executable: str
    args: List[str] = field(default_factory=list)
    working_dir: str = "/Users/sohal/jarvis/jarvis_ai_system"
    timeout_seconds: float = 10.0
    max_output_bytes: int = 16384
    env_allowlist: Tuple[str, ...] = DEFAULT_ENV_ALLOWLIST
    dry_run: bool = True


@dataclass
class CommandExecutionResult:
    success: bool
    returncode: int
    stdout: str
    stderr: str
    truncated: bool = False
    timed_out: bool = False
    cancelled: bool = False
    dry_run: bool = True
    duration_seconds: float = 0.0
    error: Optional[str] = None


class CommandExecutor:
    """
    Bounded command executor supporting dry-run, injected test runners, and
    strictly controlled non-shell live subprocess execution (shell=False).
    """

    MAX_TIMEOUT_SECONDS = 30.0
    MAX_OUTPUT_BYTES = 65536

    def __init__(
        self,
        workspace_policy: Optional[WorkspacePolicy] = None,
        allow_live_execution: bool = False,
        allowed_executables: Optional[FrozenSet[str]] = None,
        runner: Optional[Callable[[CommandRequest, Dict[str, str]], CommandExecutionResult]] = None,
    ):
        self.workspace_policy = workspace_policy or WorkspacePolicy()
        self.allow_live_execution = allow_live_execution
        self.allowed_executables = frozenset(allowed_executables) if allowed_executables is not None else None
        self._runner = runner

    def validate_request(self, request: CommandRequest) -> str:
        """Validate executable, arguments, timeout, output cap, and working_dir."""
        if not request.executable or not isinstance(request.executable, str):
            raise CommandValidationError("Executable must be a non-empty string")

        exe_name = os.path.basename(request.executable.strip())
        if not exe_name or exe_name in FORBIDDEN_EXECUTABLES or exe_name.startswith("python"):
            raise CommandValidationError(f"Executable '{request.executable}' is prohibited")
        if self.allowed_executables is not None and exe_name not in self.allowed_executables:
            raise CommandValidationError(f"Executable '{exe_name}' is not in the explicit allowlist")
        if SHELL_METACHARACTERS.search(request.executable):
            raise CommandValidationError("Shell metacharacters rejected in executable")

        if not isinstance(request.args, list) or not all(isinstance(a, str) for a in request.args):
            raise CommandValidationError("Command args must be a list of strings")
        for arg in request.args:
            if "\x00" in arg or SHELL_METACHARACTERS.search(arg):
                raise CommandValidationError(f"Unsafe argument rejected: {arg!r}")

        if request.timeout_seconds <= 0 or request.timeout_seconds > self.MAX_TIMEOUT_SECONDS:
            raise CommandValidationError(
                f"timeout_seconds must be within (0, {self.MAX_TIMEOUT_SECONDS}]"
            )
        if request.max_output_bytes <= 0 or request.max_output_bytes > self.MAX_OUTPUT_BYTES:
            raise CommandValidationError(
                f"max_output_bytes must be within (0, {self.MAX_OUTPUT_BYTES}]"
            )

        # Enforce authorized working directory (Downloads and backup are forbidden for EXECUTE)
        resolved_cwd = self.workspace_policy.require_allowed(
            request.working_dir,
            operation=ToolOperation.EXECUTE,
        )
        return str(resolved_cwd)

    def build_sanitized_env(self, allowlist: Tuple[str, ...] = DEFAULT_ENV_ALLOWLIST) -> Dict[str, str]:
        """Expose only safe environment keys; never pass API keys or auth tokens."""
        clean_env: Dict[str, str] = {}
        for key in allowlist:
            upper = key.upper()
            if any(term in upper for term in ("KEY", "TOKEN", "SECRET", "PASS", "AUTH")):
                continue
            val = os.environ.get(key)
            if val is not None:
                clean_env[key] = val
        return clean_env

    @staticmethod
    def _truncate_output(text: str, max_bytes: int) -> Tuple[str, bool]:
        encoded = (text or "").encode("utf-8", errors="replace")
        if len(encoded) <= max_bytes:
            return text or "", False
        clipped = encoded[:max_bytes].decode("utf-8", errors="ignore")
        return clipped + "\n[OUTPUT TRUNCATED]", True

    @staticmethod
    def cleanup_process(proc: Optional[subprocess.Popen]) -> None:
        """Terminate and reap a child process and its process group safely."""
        if proc is None:
            return
        if proc.poll() is None:
            pgid = None
            try:
                pgid = os.getpgid(proc.pid)
            except Exception:
                pgid = None
            try:
                if pgid is not None and hasattr(os, "killpg"):
                    os.killpg(pgid, signal.SIGTERM)
                else:
                    proc.terminate()
                proc.wait(timeout=0.5)
            except Exception:
                try:
                    if pgid is not None and hasattr(os, "killpg"):
                        os.killpg(pgid, signal.SIGKILL)
                    else:
                        proc.kill()
                    proc.wait(timeout=0.5)
                except Exception:
                    pass

    def _run_live_subprocess(
        self,
        request: CommandRequest,
        validated_cwd: str,
        sanitized_env: Dict[str, str],
        cancel_event: Optional[threading.Event] = None,
    ) -> CommandExecutionResult:
        """Execute validated argv array safely without shell=True and with bounded timeout/output."""
        t0 = time.monotonic()
        exe_input = request.executable.strip()
        resolved_exe = exe_input if os.path.isabs(exe_input) else (shutil.which(exe_input, path=sanitized_env.get("PATH")) or shutil.which(exe_input))
        if not resolved_exe or not os.path.isfile(resolved_exe):
            return CommandExecutionResult(
                success=False,
                returncode=-1,
                stdout="",
                stderr=f"Executable not found: {request.executable}",
                dry_run=False,
                duration_seconds=round(time.monotonic() - t0, 4),
                error=f"Executable not found: {request.executable}",
            )

        proc = subprocess.Popen(
            [resolved_exe] + list(request.args),
            cwd=validated_cwd,
            env=sanitized_env,
            shell=False,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )

        deadline = time.monotonic() + float(request.timeout_seconds)
        try:
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    self.cleanup_process(proc)
                    try:
                        out, err = proc.communicate(timeout=0.2)
                    except Exception:
                        out, err = "", ""
                    out_t, t1 = self._truncate_output(out, request.max_output_bytes)
                    err_t, t2 = self._truncate_output(err, request.max_output_bytes)
                    return CommandExecutionResult(
                        success=False,
                        returncode=-1,
                        stdout=out_t,
                        stderr=err_t or "Command cancelled by user",
                        truncated=t1 or t2,
                        cancelled=True,
                        dry_run=False,
                        duration_seconds=round(time.monotonic() - t0, 4),
                        error="Command cancelled by user",
                    )

                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(cmd=resolved_exe, timeout=request.timeout_seconds)

                try:
                    out, err = proc.communicate(timeout=min(0.1, remaining))
                    out_t, t1 = self._truncate_output(out, request.max_output_bytes)
                    err_t, t2 = self._truncate_output(err, request.max_output_bytes)
                    rc = int(proc.returncode or 0)
                    return CommandExecutionResult(
                        success=(rc == 0),
                        returncode=rc,
                        stdout=out_t,
                        stderr=err_t,
                        truncated=t1 or t2,
                        dry_run=False,
                        duration_seconds=round(time.monotonic() - t0, 4),
                        error=(err_t.strip() or f"Exited with status {rc}") if rc != 0 else None,
                    )
                except subprocess.TimeoutExpired:
                    # Loop to poll cancel_event until full timeout deadline elapses
                    if time.monotonic() >= deadline:
                        raise
        except subprocess.TimeoutExpired:
            self.cleanup_process(proc)
            try:
                out, err = proc.communicate(timeout=0.2)
            except Exception:
                out, err = "", ""
            out_t, t1 = self._truncate_output(out, request.max_output_bytes)
            err_t, t2 = self._truncate_output(err, request.max_output_bytes)
            return CommandExecutionResult(
                success=False,
                returncode=-1,
                stdout=out_t,
                stderr=err_t,
                truncated=t1 or t2,
                timed_out=True,
                dry_run=False,
                duration_seconds=round(time.monotonic() - t0, 4),
                error=f"Command timed out after {request.timeout_seconds}s",
            )
        except Exception as exc:
            self.cleanup_process(proc)
            return CommandExecutionResult(
                success=False,
                returncode=-1,
                stdout="",
                stderr=str(exc),
                dry_run=False,
                duration_seconds=round(time.monotonic() - t0, 4),
                error=str(exc),
            )

    def execute(
        self,
        request: CommandRequest,
        cancel_event: Optional[threading.Event] = None,
    ) -> CommandExecutionResult:
        """Validate and execute via dry-run, injected runner, or bounded live subprocess."""
        t0 = time.monotonic()
        try:
            validated_cwd = self.validate_request(request)
        except (CommandValidationError, WorkspaceSecurityError) as e:
            return CommandExecutionResult(
                success=False,
                returncode=-1,
                stdout="",
                stderr=str(e),
                dry_run=request.dry_run,
                duration_seconds=round(time.monotonic() - t0, 4),
                error=str(e),
            )

        sanitized_env = self.build_sanitized_env(request.env_allowlist)

        if request.dry_run or (self._runner is None and not self.allow_live_execution):
            cmd_preview = " ".join([request.executable] + list(request.args))
            stdout, truncated = self._truncate_output(
                f"[DRY-RUN] Validated command='{cmd_preview}' cwd='{validated_cwd}'",
                request.max_output_bytes,
            )
            return CommandExecutionResult(
                success=True,
                returncode=0,
                stdout=stdout,
                stderr="",
                truncated=truncated,
                dry_run=True,
                duration_seconds=round(time.monotonic() - t0, 4),
            )

        if self._runner is not None:
            try:
                raw_res = self._runner(request, sanitized_env)
                out, out_trunc = self._truncate_output(raw_res.stdout, request.max_output_bytes)
                err, err_trunc = self._truncate_output(raw_res.stderr, request.max_output_bytes)
                return CommandExecutionResult(
                    success=raw_res.success and not raw_res.timed_out and not raw_res.cancelled,
                    returncode=raw_res.returncode,
                    stdout=out,
                    stderr=err,
                    truncated=raw_res.truncated or out_trunc or err_trunc,
                    timed_out=raw_res.timed_out,
                    cancelled=getattr(raw_res, "cancelled", False),
                    dry_run=False,
                    duration_seconds=round(time.monotonic() - t0, 4),
                    error=raw_res.error,
                )
            except TimeoutError as e:
                return CommandExecutionResult(
                    success=False,
                    returncode=-1,
                    stdout="",
                    stderr=str(e),
                    timed_out=True,
                    dry_run=False,
                    duration_seconds=round(time.monotonic() - t0, 4),
                    error=f"Command timed out after {request.timeout_seconds}s: {e}",
                )
            except Exception as e:
                return CommandExecutionResult(
                    success=False,
                    returncode=-1,
                    stdout="",
                    stderr=str(e),
                    dry_run=False,
                    duration_seconds=round(time.monotonic() - t0, 4),
                    error=str(e),
                )

        if self.allow_live_execution:
            return self._run_live_subprocess(request, validated_cwd, sanitized_env, cancel_event=cancel_event)

        return CommandExecutionResult(
            success=False,
            returncode=-1,
            stdout="",
            stderr="Live shell execution is disabled.",
            dry_run=False,
            duration_seconds=round(time.monotonic() - t0, 4),
            error="Live shell execution is disabled.",
        )
