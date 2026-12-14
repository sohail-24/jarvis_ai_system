#!/usr/bin/env python3
"""
JARVIS 2.0 — Workspace Path Security Policy
===========================================
Enforces strict path canonicalization, traversal prevention, symlink escape
detection, Downloads read-only enforcement, and protected backup immutability.
"""

from dataclasses import dataclass
import os
from pathlib import Path, PurePath
from typing import Iterable, Optional, Tuple

from .tool_models import ToolOperation


DEFAULT_AUTHORIZED_WORKSPACES: Tuple[str, ...] = ("/Users/sohal/jarvis",)
DEFAULT_READ_ONLY_WORKSPACES: Tuple[str, ...] = ("/Users/sohal/Downloads",)
DEFAULT_PROTECTED_BACKUPS: Tuple[str, ...] = ("/Users/sohal/Downloads/jarvis_ai_system",)


class WorkspaceSecurityError(PermissionError):
    """Raised when a filesystem operation violates JARVIS workspace policy."""


@dataclass(frozen=True)
class PathValidationResult:
    allowed: bool
    resolved_path: Optional[Path]
    reason: str
    access_zone: str  # "authorized" | "read_only" | "denied"


class WorkspacePolicy:
    """
    Validates filesystem paths before any tool reads or writes to disk.

    Security checks:
    - Rejects null bytes and raw '..' traversal segments.
    - Rejects symlink escapes whose resolved target leaves permitted scope or
      crosses into protected/unauthorized locations.
    - Enforces read-only Downloads and strict immutability of the original backup.
    """

    def __init__(
        self,
        authorized_workspaces: Iterable[str] = DEFAULT_AUTHORIZED_WORKSPACES,
        read_only_workspaces: Iterable[str] = DEFAULT_READ_ONLY_WORKSPACES,
        protected_paths: Iterable[str] = DEFAULT_PROTECTED_BACKUPS,
    ):
        self.authorized_roots = [Path(os.path.realpath(p)) for p in authorized_workspaces]
        self.read_only_roots = [Path(os.path.realpath(p)) for p in read_only_workspaces]
        self.protected_roots = [Path(os.path.realpath(p)) for p in protected_paths]

        # Also keep raw normalized roots for detecting symlinks crossing zones
        self._raw_authorized_roots = [Path(os.path.abspath(os.path.expanduser(p))) for p in authorized_workspaces]
        self._raw_read_only_roots = [Path(os.path.abspath(os.path.expanduser(p))) for p in read_only_workspaces]

    @staticmethod
    def _is_within(candidate: Path, roots: Iterable[Path]) -> bool:
        return any(candidate == root or candidate.is_relative_to(root) for root in roots)

    def _find_symlink_component(self, raw_abs: Path) -> Optional[Path]:
        """Inspect target and every existing ancestor for symlinks."""
        current = raw_abs
        while True:
            if os.path.islink(current):
                return current
            parent = current.parent
            if parent == current:
                break
            current = parent
        return None

    def validate_path(
        self,
        raw_path: str,
        operation: ToolOperation = ToolOperation.READ,
    ) -> PathValidationResult:
        """Validate path safety for the requested operation without trusting string prefixes."""
        if not raw_path or not isinstance(raw_path, str):
            return PathValidationResult(False, None, "Empty or invalid path", "denied")

        if "\x00" in raw_path:
            return PathValidationResult(False, None, "Null byte in path rejected", "denied")

        expanded = os.path.expanduser(raw_path.strip())
        if ".." in PurePath(expanded).parts:
            return PathValidationResult(False, None, "Path traversal segment '..' rejected", "denied")

        raw_abs = Path(os.path.abspath(expanded))
        resolved = Path(os.path.realpath(raw_abs))

        # Check symlink escapes: if any path component is a symlink, require both raw
        # location and resolved realpath to be safe and refuse any symlink escaping authorized root.
        symlink_node = self._find_symlink_component(raw_abs)
        if symlink_node is not None:
            raw_in_auth = self._is_within(raw_abs, self._raw_authorized_roots)
            res_in_auth = self._is_within(resolved, self.authorized_roots)
            if raw_in_auth and not res_in_auth:
                return PathValidationResult(
                    False,
                    None,
                    f"Symlink escape rejected: '{symlink_node}' resolves outside authorized workspace",
                    "denied",
                )
            raw_in_ro = self._is_within(raw_abs, self._raw_read_only_roots)
            res_in_ro = self._is_within(resolved, self.read_only_roots)
            if raw_in_ro and not res_in_ro:
                return PathValidationResult(
                    False,
                    None,
                    f"Symlink escape rejected: '{symlink_node}' resolves outside read-only workspace",
                    "denied",
                )
            if not res_in_auth and not res_in_ro:
                return PathValidationResult(
                    False,
                    None,
                    f"Symlink points to unauthorized target: {resolved}",
                    "denied",
                )

        # Protected backup is strictly immutable for any modifying/destructive/exec operation.
        is_modifying = operation in (ToolOperation.WRITE, ToolOperation.DELETE, ToolOperation.EXECUTE)
        if self._is_within(resolved, self.protected_roots):
            if is_modifying:
                return PathValidationResult(
                    False,
                    None,
                    f"Protected backup cannot be modified or deleted: {resolved}",
                    "denied",
                )
            return PathValidationResult(
                True,
                resolved,
                "Read-only access permitted (protected backup remains immutable)",
                "read_only",
            )

        # Read-only workspace (/Users/sohal/Downloads/): allow read/inspect, block write/delete/execute.
        if self._is_within(resolved, self.read_only_roots):
            if is_modifying:
                return PathValidationResult(
                    False,
                    None,
                    f"Write/delete/execute blocked inside read-only Downloads workspace: {resolved}",
                    "denied",
                )
            return PathValidationResult(True, resolved, "Read-only Downloads access allowed", "read_only")

        # Authorized workspace (/Users/sohal/jarvis/): full controlled policy access.
        if self._is_within(resolved, self.authorized_roots):
            return PathValidationResult(True, resolved, "Authorized jarvis workspace access", "authorized")

        return PathValidationResult(
            False,
            None,
            f"Unauthorized path outside permitted workspaces: {resolved}",
            "denied",
        )

    def require_allowed(self, raw_path: str, operation: ToolOperation = ToolOperation.READ) -> Path:
        """Validate path and raise WorkspaceSecurityError if denied."""
        res = self.validate_path(raw_path, operation=operation)
        if not res.allowed or res.resolved_path is None:
            raise WorkspaceSecurityError(res.reason)
        return res.resolved_path
