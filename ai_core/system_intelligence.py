#!/usr/bin/env python3
"""
JARVIS 2.0 — System Intelligence Capability (Stage 15)
======================================================
Integrates LocalToolGateway, registered foundation/terminal/workspace/monitoring
tools, WorkspacePolicy, and GatewayPermissionPolicy under Central Intelligence.

Security invariants:
- NEVER bypasses LocalToolGateway.
- NEVER executes shell=True or arbitrary terminal commands.
- NEVER accesses or modifies /Users/sohal/Downloads/jarvis_ai_system.
- Preserves CHAT (no tools), THINK (READ_ONLY automatic), and AGENT (approval gated).
"""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from system_monitor.metrics_collector import MetricsCollector
from system_tools import (
    LocalToolGateway,
    ToolDefinition,
    ToolOperation,
    ToolRequest,
    ToolResponse,
    ToolRiskLevel,
    ToolStatus,
    register_default_foundation_tools,
)


PROJECT_WORKSPACE_DIR = "/Users/sohal/jarvis/jarvis_ai_system"


def _is_under_protected_backup(gateway: LocalToolGateway, path: Path) -> bool:
    try:
        resolved = Path(os.path.realpath(path))
    except Exception:
        return True
    for p_root in gateway.workspace_policy.protected_roots:
        if resolved == p_root or resolved.is_relative_to(p_root):
            return True
    return False


def register_system_intelligence_tools(
    gateway: LocalToolGateway,
    metrics_collector: Optional[MetricsCollector] = None,
    docker_runner: Optional[Callable[..., Any]] = None,
    docker_cmd_runner: Optional[Callable[[List[str]], Any]] = None,
) -> LocalToolGateway:
    """
    Safely register additive READ_ONLY Stage 15 inspection tools onto `gateway`.
    Does not alter existing Stage 12/13B tool definitions or permissions.
    """
    register_default_foundation_tools(gateway) if not gateway.registry.has_tool("workspace_inspect") else None
    collector = metrics_collector or MetricsCollector()

    # 1. system_metrics: READ_ONLY macOS CPU, RAM, Disk, Network telemetry
    if not gateway.registry.has_tool("system_metrics"):
        def _handle_system_metrics(_req: ToolRequest) -> Dict[str, Any]:
            snap = collector.collect_snapshot()
            return {
                "cpu": {
                    "available": snap.cpu.available,
                    "percent": snap.cpu.percent,
                    "cores": snap.cpu.core_count,
                    "logical_cores": snap.cpu.logical_cores,
                    "status": snap.cpu.status,
                },
                "ram": {
                    "available": snap.ram.available,
                    "percent": snap.ram.percent,
                    "used_gb": snap.ram.used_gb,
                    "total_gb": snap.ram.total_gb,
                    "available_gb": snap.ram.available_gb,
                    "status": snap.ram.status,
                },
                "disk": {
                    "available": snap.disk.available,
                    "mount_point": snap.disk.mount_point,
                    "percent": snap.disk.percent,
                    "used_gb": snap.disk.used_gb,
                    "total_gb": snap.disk.total_gb,
                    "free_gb": snap.disk.free_gb,
                    "status": snap.disk.status,
                },
                "network": {
                    "available": snap.network.available,
                    "upload_bytes_per_sec": snap.network.upload_bytes_per_sec,
                    "download_bytes_per_sec": snap.network.download_bytes_per_sec,
                    "interface_count": snap.network.interface_count,
                    "status": snap.network.status,
                },
            }

        gateway.registry.register(
            ToolDefinition(
                name="system_metrics",
                description="Read live macOS CPU, RAM, disk, and network utilization via MetricsCollector.",
                allowed_modes=frozenset({"think", "agent"}),
                risk_level=ToolRiskLevel.READ_ONLY,
                operation=ToolOperation.READ,
                requires_approval=False,
                argument_schema={
                    "include": {"type": str, "required": False},
                },
                handler=_handle_system_metrics,
            )
        )

    # 2. workspace_find: safe read-only search inside authorized / read-only roots (excluding protected backup)
    if not gateway.registry.has_tool("workspace_find"):
        def _handle_workspace_find(req: ToolRequest) -> Dict[str, Any]:
            pattern = (req.arguments.get("pattern") or "").strip().lower()
            root_arg = req.arguments.get("path") or req.requested_resource or PROJECT_WORKSPACE_DIR
            max_results = int(req.arguments.get("max_results", 25))
            max_depth = int(req.arguments.get("max_depth", 4))

            resolved_root = gateway.workspace_policy.require_allowed(root_arg, operation=ToolOperation.READ)
            if _is_under_protected_backup(gateway, resolved_root):
                raise PermissionError("Access to protected backup directory is prohibited.")

            matches: List[Dict[str, str]] = []
            root_depth = len(resolved_root.parts)

            for dirpath, dirnames, filenames in os.walk(resolved_root, followlinks=False):
                current = Path(dirpath)
                # Skip protected backup, virtualenvs, and git internals deterministically
                pruned = []
                for d in sorted(dirnames):
                    if d in (".git", "__pycache__", "venv311_jarvis", "venv_new", "node_modules", ".pytest_cache"):
                        continue
                    cand_dir = current / d
                    if cand_dir.is_symlink() or _is_under_protected_backup(gateway, cand_dir):
                        continue
                    check = gateway.workspace_policy.validate_path(str(cand_dir), operation=ToolOperation.READ)
                    if check.allowed and not _is_under_protected_backup(gateway, check.resolved_path):
                        pruned.append(d)
                if len(current.parts) - root_depth >= max_depth:
                    dirnames[:] = []
                else:
                    dirnames[:] = pruned

                for d in pruned:
                    if not pattern or pattern in d.lower():
                        matches.append({"type": "dir", "path": str(current / d)})
                        if len(matches) >= max_results:
                            break
                if len(matches) >= max_results:
                    break

                for fname in sorted(filenames):
                    cand_file = current / fname
                    if cand_file.is_symlink() or _is_under_protected_backup(gateway, cand_file):
                        continue
                    if not pattern or pattern in fname.lower():
                        matches.append({"type": "file", "path": str(cand_file)})
                        if len(matches) >= max_results:
                            break
                if len(matches) >= max_results:
                    break

            return {
                "root": str(resolved_root),
                "pattern": pattern,
                "match_count": len(matches),
                "matches": matches,
            }

        gateway.registry.register(
            ToolDefinition(
                name="workspace_find",
                description="Safely locate files or folders inside authorized workspaces while protecting backup paths.",
                allowed_modes=frozenset({"think", "agent"}),
                risk_level=ToolRiskLevel.READ_ONLY,
                operation=ToolOperation.READ,
                requires_approval=False,
                argument_schema={
                    "pattern": {"type": str, "required": False},
                    "path": {"type": str, "required": False, "non_empty": True},
                    "max_results": {"type": int, "required": False, "min": 1, "max": 100},
                    "max_depth": {"type": int, "required": False, "min": 1, "max": 8},
                },
                handler=_handle_workspace_find,
            )
        )

    # 3. docker_status: bounded fixed-argument read-only Docker Desktop / daemon / container / image check
    if not gateway.registry.has_tool("docker_status"):
        def _run_docker_cli(cmd_args: List[str]):
            if docker_cmd_runner is not None:
                return docker_cmd_runner(cmd_args)
            return subprocess.run(
                cmd_args,
                capture_output=True,
                text=True,
                timeout=5.0,
                shell=False,
            )

        def _parse_json_lines(stdout_text: str) -> List[Dict[str, Any]]:
            parsed: List[Dict[str, Any]] = []
            for raw_line in (stdout_text or "").splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                    parsed.append(obj if isinstance(obj, dict) else {"raw": str(obj)})
                except ValueError:
                    parsed.append({"raw": line})
            return parsed

        def _is_daemon_down_error(err_lower: str) -> bool:
            markers = (
                "cannot connect to the docker daemon",
                "is the docker daemon running",
                "daemon is not running",
                "connection refused",
                "error during connect",
                "docker daemon",
                "no such file or directory",
                "permission denied while trying to connect",
            )
            return any(m in err_lower for m in markers)

        def _handle_docker_status(_req: ToolRequest) -> Dict[str, Any]:
            if docker_runner is not None:
                custom = dict(docker_runner() or {})
                daemon_up = bool(custom.get("daemon_running", custom.get("running", False)))
                containers = custom.get("containers") or []
                images = custom.get("images") or []
                total_cnt = int(custom.get("container_count", len(containers)))
                running_cnt = int(custom.get("running_container_count", len(containers) if daemon_up else 0))
                image_cnt = int(custom.get("image_count", len(images)))
                custom.setdefault("available", True)
                custom["daemon_running"] = daemon_up
                custom["running"] = daemon_up
                custom["container_count"] = total_cnt
                custom["running_container_count"] = running_cnt
                custom["no_running_containers"] = daemon_up and running_cnt == 0
                custom["image_count"] = image_cnt
                custom["no_local_images"] = daemon_up and image_cnt == 0
                custom.setdefault("execution_failed", False)
                return custom

            docker_bin = shutil.which("docker") if docker_cmd_runner is None else "docker"
            if not docker_bin:
                return {
                    "available": False,
                    "daemon_running": False,
                    "running": False,
                    "server_version": None,
                    "container_count": 0,
                    "running_container_count": 0,
                    "no_running_containers": True,
                    "containers": [],
                    "image_count": 0,
                    "no_local_images": True,
                    "images": [],
                    "execution_failed": False,
                    "state": "cli_unavailable",
                    "message": "Docker CLI is not installed or not on PATH.",
                    "status_summary": "Docker Desktop / CLI unavailable (docker binary not found).",
                }

            try:
                info_proc = _run_docker_cli([docker_bin, "info", "--format", "{{.ServerVersion}}"])
            except subprocess.TimeoutExpired as exc:
                return {
                    "available": True,
                    "daemon_running": False,
                    "running": False,
                    "container_count": 0,
                    "running_container_count": 0,
                    "no_running_containers": True,
                    "containers": [],
                    "image_count": 0,
                    "no_local_images": True,
                    "images": [],
                    "execution_failed": True,
                    "state": "execution_failed",
                    "error": f"Docker command timed out: {exc}",
                    "message": f"Docker execution timed out: {exc}",
                    "status_summary": f"Docker execution failure (timeout: {exc}).",
                }
            except Exception as exc:
                return {
                    "available": True,
                    "daemon_running": False,
                    "running": False,
                    "container_count": 0,
                    "running_container_count": 0,
                    "no_running_containers": True,
                    "containers": [],
                    "image_count": 0,
                    "no_local_images": True,
                    "images": [],
                    "execution_failed": True,
                    "state": "execution_failed",
                    "error": str(exc),
                    "message": f"Docker execution failure: {exc}",
                    "status_summary": f"Docker execution failure: {exc}",
                }

            if info_proc.returncode != 0:
                err_txt = (info_proc.stderr or info_proc.stdout or "").strip()
                err_lower = err_txt.lower()
                if _is_daemon_down_error(err_lower):
                    return {
                        "available": True,
                        "daemon_running": False,
                        "running": False,
                        "server_version": None,
                        "container_count": 0,
                        "running_container_count": 0,
                        "no_running_containers": True,
                        "containers": [],
                        "image_count": 0,
                        "no_local_images": True,
                        "images": [],
                        "execution_failed": False,
                        "state": "daemon_unavailable",
                        "message": err_txt or "Docker daemon is not running.",
                        "status_summary": "Docker CLI installed, but Docker daemon is unavailable / not running.",
                    }
                return {
                    "available": True,
                    "daemon_running": False,
                    "running": False,
                    "container_count": 0,
                    "running_container_count": 0,
                    "no_running_containers": True,
                    "containers": [],
                    "image_count": 0,
                    "no_local_images": True,
                    "images": [],
                    "execution_failed": True,
                    "state": "execution_failed",
                    "error": err_txt or f"Docker info failed with exit code {info_proc.returncode}.",
                    "message": err_txt or f"Docker execution failed (exit code {info_proc.returncode}).",
                    "status_summary": f"Docker execution failure (exit {info_proc.returncode}): {err_txt}",
                }

            server_version = (info_proc.stdout or "").strip() or None
            try:
                ps_proc = _run_docker_cli([docker_bin, "ps", "-a", "--format", "{{json .}}"])
                img_proc = _run_docker_cli([docker_bin, "images", "--format", "{{json .}}"])
            except Exception as exc:
                return {
                    "available": True,
                    "daemon_running": True,
                    "running": True,
                    "server_version": server_version,
                    "container_count": 0,
                    "running_container_count": 0,
                    "no_running_containers": True,
                    "containers": [],
                    "image_count": 0,
                    "no_local_images": True,
                    "images": [],
                    "execution_failed": True,
                    "state": "execution_failed",
                    "error": f"Docker query failed after daemon check: {exc}",
                    "message": f"Docker query failed: {exc}",
                    "status_summary": f"Docker daemon v{server_version or '?'} reachable, but listing failed: {exc}",
                }

            if ps_proc.returncode != 0 or img_proc.returncode != 0:
                err_txt = ((ps_proc.stderr or ps_proc.stdout or "") + " " + (img_proc.stderr or img_proc.stdout or "")).strip()
                return {
                    "available": True,
                    "daemon_running": not _is_daemon_down_error(err_txt.lower()),
                    "running": not _is_daemon_down_error(err_txt.lower()),
                    "server_version": server_version,
                    "container_count": 0,
                    "running_container_count": 0,
                    "no_running_containers": True,
                    "containers": [],
                    "image_count": 0,
                    "no_local_images": True,
                    "images": [],
                    "execution_failed": True,
                    "state": "execution_failed",
                    "error": err_txt or "Docker inspection command returned non-zero status.",
                    "message": err_txt or "Docker inspection execution failed.",
                    "status_summary": f"Docker execution failure: {err_txt}",
                }

            containers = _parse_json_lines(ps_proc.stdout)
            images = _parse_json_lines(img_proc.stdout)
            running_containers = [
                c for c in containers
                if str(c.get("State", "")).strip().lower() == "running"
                or str(c.get("Status", "")).strip().lower().startswith("up")
            ]
            total_cnt = len(containers)
            running_cnt = len(running_containers)
            image_cnt = len(images)

            if running_cnt == 0 and total_cnt == 0 and image_cnt == 0:
                state = "running_empty"
            elif running_cnt == 0:
                state = "running_no_containers"
            else:
                state = "running_active"

            ver_part = f" (v{server_version})" if server_version else ""
            c_part = (
                f"{running_cnt} running container(s) ({total_cnt} total)"
                if running_cnt > 0
                else f"No running containers ({total_cnt} total)"
            )
            i_part = f"{image_cnt} local image(s)" if image_cnt > 0 else "No local images"
            summary = f"Docker daemon running{ver_part}. {c_part}. {i_part}."

            return {
                "available": True,
                "daemon_running": True,
                "running": True,
                "server_version": server_version,
                "container_count": total_cnt,
                "running_container_count": running_cnt,
                "no_running_containers": running_cnt == 0,
                "containers": containers[:25],
                "image_count": image_cnt,
                "no_local_images": image_cnt == 0,
                "images": images[:25],
                "execution_failed": False,
                "state": state,
                "status_summary": summary,
            }

        gateway.registry.register(
            ToolDefinition(
                name="docker_status",
                description="Inspect local Docker containers using fixed read-only flags.",
                allowed_modes=frozenset({"think", "agent"}),
                risk_level=ToolRiskLevel.READ_ONLY,
                operation=ToolOperation.READ,
                requires_approval=False,
                argument_schema={
                    "all": {"type": bool, "required": False},
                },
                handler=_handle_docker_status,
            )
        )

    return gateway


@dataclass
class SystemToolCall:
    tool_name: str
    arguments: Dict[str, Any]
    requested_resource: Optional[str] = None
    operation: ToolOperation = ToolOperation.READ
    risk_level: Optional[ToolRiskLevel] = None
    approval_reference: Optional[str] = None


@dataclass
class SystemExecutionReport:
    operating_mode: str
    responses: List[ToolResponse] = field(default_factory=list)
    requires_approval: bool = False
    pending_approval_references: List[str] = field(default_factory=list)
    permission_blocked: bool = False
    blocked_reasons: List[str] = field(default_factory=list)
    duration_seconds: float = 0.0
    deduplicated_count: int = 0


class SystemIntelligence:
    """
    Gateway-backed System Intelligence module managed by Central Intelligence.

    Translates system requests into allowlisted ToolRequests and executes them
    exclusively through LocalToolGateway with per-request deduplication.
    """

    _PATH_EXTRACT_RE = re.compile(r"(/[^\s\"'`,;]+)")
    _STOP_FIND_WORDS = frozenset({
        "a", "an", "the", "any", "some", "my", "folder", "directory", "dir", "file", "files", "on", "in", "mac", "computer", "system"
    })
    _READ_COMMAND_RE = re.compile(r"^(ls|pwd|whoami|uname|df|ps)(?:\s+([-\w./\s]+))?$", re.IGNORECASE)

    def __init__(
        self,
        gateway: Optional[LocalToolGateway] = None,
        metrics_collector: Optional[MetricsCollector] = None,
        workspace_root: str = PROJECT_WORKSPACE_DIR,
    ):
        self.gateway = gateway or LocalToolGateway()
        register_system_intelligence_tools(self.gateway, metrics_collector=metrics_collector)
        self.workspace_root = workspace_root

    def _plan_read_command_call(self, exe: str, args: List[str]) -> SystemToolCall:
        if self.gateway.registry.has_tool("terminal_read"):
            return SystemToolCall(
                tool_name="terminal_read",
                arguments={"executable": exe, "args": args, "working_dir": self.workspace_root},
                requested_resource=self.workspace_root,
                operation=ToolOperation.READ,
            )
        return SystemToolCall(
            tool_name="workspace_inspect",
            arguments={"path": self.workspace_root},
            requested_resource=self.workspace_root,
            operation=ToolOperation.READ,
        )

    def plan_tool_calls(self, query: str) -> List[SystemToolCall]:
        """Determine minimal allowlisted read-only gateway calls for a system request."""
        q = (query or "").strip()
        lowered = q.lower()
        calls: List[SystemToolCall] = []

        # Direct safe read-only commands ("ls", "ls -la", "pwd", "df -h", "whoami")
        cmd_match = self._READ_COMMAND_RE.match(q)
        if cmd_match:
            exe = cmd_match.group(1).lower()
            raw_args = (cmd_match.group(2) or "").split()
            calls.append(self._plan_read_command_call(exe, raw_args))
            return calls

        wants_cwd = bool(re.search(r"\b(?:current\s+working\s+directory|working\s+directory)\b", lowered))
        if wants_cwd:
            calls.append(self._plan_read_command_call("pwd", []))

        # Explicit filesystem path mentioned in query
        path_match = self._PATH_EXTRACT_RE.search(q)
        explicit_path = path_match.group(1).rstrip("?.!,:") if path_match else None

        # Protected backup detection (block unconditionally without reading disk)
        if explicit_path and "downloads/jarvis_ai_system" in explicit_path.lower():
            calls.append(
                SystemToolCall(
                    tool_name="workspace_find",
                    arguments={"path": explicit_path, "pattern": ""},
                    requested_resource=explicit_path,
                    operation=ToolOperation.READ,
                )
            )
            return calls

        has_metrics_noun = bool(
            re.search(r"\b(cpu|ram|memory usage|disk usage|network usage|system health|system stats|my memory|my disk|my network)\b", lowered)
        )
        has_metrics_verb = any(v in lowered for v in ("check", "show", "get", "monitor", "inspect", "usage", "status", "my "))
        if ("cpu and ram" in lowered) or ("system health" in lowered) or ("system stats" in lowered) or (has_metrics_noun and has_metrics_verb):
            calls.append(SystemToolCall(tool_name="system_metrics", arguments={}))

        if "docker" in lowered and bool(
            re.search(
                r"\b(my\s+docker|check\s+(?:my\s+)?docker|running\s+(?:docker\s+)?containers?|local\s+docker|"
                r"list\s+.*containers?|check\s+.*containers?|docker\s+(?:ps|status|images?|daemon|desktop|configuration|compose))\b",
                lowered,
            )
        ):
            calls.append(SystemToolCall(tool_name="docker_status", arguments={"all": True}))
            if any(k in lowered for k in ("config", "configuration", "dockerfile", "compose", "project")):
                calls.append(
                    SystemToolCall(
                        tool_name="workspace_find",
                        arguments={"pattern": "docker", "path": self.workspace_root, "max_results": 20},
                        requested_resource=self.workspace_root,
                    )
                )

        is_internet_research = bool(
            re.search(
                r"\b(latest|recent|newest|online|documentation|docs|pricing|release|releases|best practices?|news)\b",
                lowered,
            )
        )
        if any(k in lowered for k in ("where is", "find ", "locate ")) and not is_internet_research and "where is the error" not in lowered:
            # Extract meaningful target token (skip articles like 'a folder on my Mac')
            after_verb = re.sub(r"^(?:.*?\b(?:where is|find|locate)\s+)", "", lowered).strip()
            candidate_tokens = [
                re.sub(r"[^a-z0-9_.-]", "", tok).strip(".-_")
                for tok in after_verb.split()
            ]
            named_tokens = [t for t in candidate_tokens if t and t not in self._STOP_FIND_WORDS]
            pattern = named_tokens[0] if named_tokens else ""
            search_root = explicit_path or self.workspace_root
            if "downloads" in lowered and not explicit_path:
                search_root = "/Users/sohal/Downloads"
            calls.append(
                SystemToolCall(
                    tool_name="workspace_find",
                    arguments={"pattern": pattern, "path": search_root, "max_results": 20, "max_depth": 2 if not pattern else 4},
                    requested_resource=search_root,
                )
            )

        is_jarvis_inspect = bool(
            re.search(
                r"\b(inspect|check|show|analyze|explain|summarize|describe)\b.*\b(?:jarvis|my\s+project|this\s+project)\b",
                lowered,
            )
        )
        if (
            is_jarvis_inspect
            or any(k in lowered for k in ("list the files", "list files", "project files", "workspace"))
            or ("directory" in lowered and not wants_cwd)
            or (explicit_path and not calls)
        ):
            target = explicit_path or self.workspace_root
            calls.append(
                SystemToolCall(
                    tool_name="workspace_inspect",
                    arguments={"path": target},
                    requested_resource=target,
                )
            )
            if is_jarvis_inspect or "architecture" in lowered:
                calls.append(
                    SystemToolCall(
                        tool_name="workspace_find",
                        arguments={"pattern": "", "path": target, "max_results": 30, "max_depth": 2},
                        requested_resource=target,
                    )
                )

        if any(k in lowered for k in ("log", "logs", "error", "kubernetes", "k8s")) and any(
            k in lowered for k in ("my ", "project", "local", "workspace", "logs")
        ):
            logs_dir = os.path.join(self.workspace_root, "logs")
            target = logs_dir if os.path.isdir(logs_dir) else self.workspace_root
            calls.append(
                SystemToolCall(
                    tool_name="workspace_inspect",
                    arguments={"path": target},
                    requested_resource=target,
                )
            )

        if "git status" in lowered or ("git" in lowered and any(k in lowered for k in ("repo", "workspace", "branch", "status"))):
            calls.append(
                SystemToolCall(
                    tool_name="terminal_exec",
                    arguments={"executable": "git", "args": ["status", "--short"], "working_dir": self.workspace_root},
                    requested_resource=self.workspace_root,
                    operation=ToolOperation.EXECUTE,
                    risk_level=ToolRiskLevel.SENSITIVE,
                )
            )

        return calls

    def execute_calls(
        self,
        calls: List[SystemToolCall],
        operating_mode: str,
        approval_reference: Optional[str] = None,
    ) -> SystemExecutionReport:
        t0 = time.monotonic()
        mode = (operating_mode or "chat").strip().lower()
        report = SystemExecutionReport(operating_mode=mode)
        seen: set[Tuple[str, str, Optional[str]]] = set()

        for call in calls:
            dedup_key = (
                call.tool_name,
                json.dumps(call.arguments or {}, sort_keys=True, default=str),
                call.requested_resource,
            )
            if dedup_key in seen:
                report.deduplicated_count += 1
                continue
            seen.add(dedup_key)

            # Never touch protected backup even for read inspection
            candidate_targets = [call.requested_resource] + [
                v for k, v in (call.arguments or {}).items()
                if k in ("path", "target_path", "working_dir", "file_path", "directory") and isinstance(v, str)
            ]
            backup_blocked = False
            for target in candidate_targets:
                if target and _is_under_protected_backup(self.gateway, Path(os.path.expanduser(target.strip()))):
                    reason = "Protected backup /Users/sohal/Downloads/jarvis_ai_system cannot be accessed or modified."
                    report.permission_blocked = True
                    report.blocked_reasons.append(reason)
                    report.responses.append(
                        ToolResponse(
                            request_id=f"blocked-{len(report.responses)+1}",
                            status=ToolStatus.REJECTED,
                            error=reason,
                            tool_name=call.tool_name,
                        )
                    )
                    backup_blocked = True
                    break
            if backup_blocked:
                continue

            req = ToolRequest(
                tool_name=call.tool_name,
                arguments=dict(call.arguments or {}),
                operating_mode=mode,
                requested_resource=call.requested_resource,
                operation=call.operation,
                risk_level=call.risk_level,
                approval_reference=call.approval_reference or approval_reference,
            )
            resp = self.gateway.execute(req)
            report.responses.append(resp)

            if resp.status == ToolStatus.AWAITING_PERMISSION:
                report.requires_approval = True
                if resp.approval_reference:
                    report.pending_approval_references.append(resp.approval_reference)
            elif resp.status == ToolStatus.REJECTED:
                report.permission_blocked = True
                if resp.error:
                    report.blocked_reasons.append(resp.error)

        report.duration_seconds = round(time.monotonic() - t0, 4)
        return report

    def inspect(
        self,
        query: str,
        operating_mode: str = "think",
        approval_reference: Optional[str] = None,
    ) -> SystemExecutionReport:
        calls = self.plan_tool_calls(query)
        return self.execute_calls(calls, operating_mode=operating_mode, approval_reference=approval_reference)
