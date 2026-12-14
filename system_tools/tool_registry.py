#!/usr/bin/env python3
"""
JARVIS 2.0 — Tool Registry
==========================
Maintains explicitly registered allowlisted tools and enforces schema
argument validation. Unknown, duplicate, or RESTRICTED tools are rejected.
"""

import re
from typing import Any, Dict, List, Optional

from .tool_models import ToolDefinition, ToolRiskLevel


class ToolRegistry:
    """Central registry of authorized system tools and strict argument schemas."""

    def __init__(self):
        self._tools: Dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        """Register a tool definition; rejects duplicates, CHAT execution, and RESTRICTED tools."""
        if not tool.name or not isinstance(tool.name, str):
            raise ValueError("Tool name must be a non-empty string")
        if tool.name in self._tools:
            raise ValueError(f"Duplicate tool registration rejected: '{tool.name}'")
        if tool.risk_level == ToolRiskLevel.RESTRICTED:
            raise ValueError(f"Refusing to register RESTRICTED tool: '{tool.name}'")
        normalized_modes = {m.strip().lower() for m in tool.allowed_modes}
        if "chat" in normalized_modes:
            raise ValueError(f"Tools cannot allow CHAT mode execution: '{tool.name}'")
        self._tools[tool.name] = tool

    def get(self, tool_name: str) -> Optional[ToolDefinition]:
        return self._tools.get(tool_name)

    def has_tool(self, tool_name: str) -> bool:
        return tool_name in self._tools

    def list_tools(self) -> List[str]:
        return sorted(self._tools.keys())

    def validate_arguments(self, tool_name: str, arguments: Dict[str, Any]) -> None:
        """Validate arguments against the registered tool schema and custom validator."""
        tool = self._tools.get(tool_name)
        if tool is None:
            raise ValueError(f"Unknown tool rejected: '{tool_name}'")
        if not isinstance(arguments, dict):
            raise ValueError(f"Arguments for '{tool_name}' must be a dictionary")

        schema = tool.argument_schema or {}
        if not tool.allow_extra_args:
            unknown_keys = set(arguments.keys()) - set(schema.keys())
            if unknown_keys:
                raise ValueError(
                    f"Unexpected argument(s) for '{tool_name}': {sorted(unknown_keys)}"
                )

        for field_name, rules in schema.items():
            required = bool(rules.get("required", False))
            if field_name not in arguments or arguments[field_name] is None:
                if required:
                    raise ValueError(f"Missing required argument '{field_name}' for '{tool_name}'")
                continue

            value = arguments[field_name]
            expected_type = rules.get("type")
            if expected_type is not None and not isinstance(value, expected_type):
                raise ValueError(
                    f"Invalid type for '{field_name}' in '{tool_name}': "
                    f"expected {expected_type.__name__}, got {type(value).__name__}"
                )

            if isinstance(value, str):
                if rules.get("non_empty") and not value.strip():
                    raise ValueError(f"Argument '{field_name}' for '{tool_name}' cannot be empty")
                pattern = rules.get("pattern")
                if pattern and not re.match(pattern, value):
                    raise ValueError(f"Argument '{field_name}' does not match required format")

            choices = rules.get("choices")
            if choices is not None and value not in choices:
                raise ValueError(
                    f"Invalid value for '{field_name}' in '{tool_name}': must be one of {list(choices)}"
                )

            min_val = rules.get("min")
            if min_val is not None and isinstance(value, (int, float)) and value < min_val:
                raise ValueError(f"Argument '{field_name}' must be >= {min_val}")
            max_val = rules.get("max")
            if max_val is not None and isinstance(value, (int, float)) and value > max_val:
                raise ValueError(f"Argument '{field_name}' must be <= {max_val}")

        if tool.validator is not None:
            tool.validator(arguments)
