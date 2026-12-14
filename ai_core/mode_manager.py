#!/usr/bin/env python3
"""
JARVIS 2.0 — Centralized Operating Mode Manager
===============================================
Manages the three mutually exclusive operating modes:
- CHAT:  Normal conversational AI (think=False, num_predict=512)
- THINK: Dedicated reasoning processing (think=True, dedicated timeout/tokens, no Chat fallback)
- AGENT: Dedicated autonomous planning & permission-gated workflow pipeline
"""

from enum import Enum
import logging
import threading
from typing import Any, Callable, Dict, List, Optional


class OperatingMode(str, Enum):
    CHAT = "chat"
    THINK = "think"
    AGENT = "agent"

    @classmethod
    def parse(cls, value) -> "OperatingMode":
        if isinstance(value, cls):
            return value
        if isinstance(value, str):
            normalized = value.strip().lower()
            for member in cls:
                if member.value == normalized:
                    return member
        raise ValueError(f"Unsupported JARVIS mode: {value!r}")


class ModeManager:
    """
    Single source of truth for JARVIS operating mode across Voice and Dashboard UI.

    Switching modes never clears conversation history and never creates extra AI clients.
    """

    def __init__(
        self,
        ai_chat=None,
        agent_pipeline=None,
        tool_gateway: Optional[Any] = None,
        default_mode: OperatingMode = OperatingMode.CHAT,
        logger: Optional[logging.Logger] = None,
        orchestrator: Optional[Any] = None,
    ):
        from .central_intelligence import CentralIntelligenceOrchestrator
        from .system_intelligence import SystemIntelligence

        self._lock = threading.RLock()
        self._mode: OperatingMode = OperatingMode.parse(default_mode)
        self._ai_chat = ai_chat
        self._agent_pipeline = agent_pipeline
        self._tool_gateway = tool_gateway
        self._listeners: List[Callable[[OperatingMode], None]] = []
        self.logger = logger or logging.getLogger("JARVISModeManager")
        sys_intel = SystemIntelligence(gateway=tool_gateway) if tool_gateway is not None else SystemIntelligence()
        self._orchestrator = orchestrator or CentralIntelligenceOrchestrator(
            ai_chat=ai_chat,
            agent_pipeline=agent_pipeline,
            system_intelligence=sys_intel,
            logger=self.logger,
        )

    @property
    def orchestrator(self):
        """Return the shared CentralIntelligenceOrchestrator (Master Brain)."""
        return self._orchestrator

    @property
    def current_mode(self) -> OperatingMode:
        with self._lock:
            return self._mode

    @property
    def current_mode_name(self) -> str:
        return self.current_mode.value.upper()

    def attach_backends(self, ai_chat=None, agent_pipeline=None, tool_gateway: Optional[Any] = None) -> None:
        with self._lock:
            if ai_chat is not None:
                self._ai_chat = ai_chat
            if agent_pipeline is not None:
                self._agent_pipeline = agent_pipeline
            if tool_gateway is not None:
                self._tool_gateway = tool_gateway
            if self._orchestrator is not None:
                self._orchestrator.attach_backends(
                    ai_chat=self._ai_chat,
                    agent_pipeline=self._agent_pipeline,
                    tool_gateway=self._tool_gateway,
                )

    def execute_gateway_tool(
        self,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        requested_resource: Optional[str] = None,
        operation: Optional[Any] = None,
        approval_reference: Optional[str] = None,
    ):
        """Route a system-tool invocation through LocalToolGateway under the active mode."""
        from system_tools import LocalToolGateway, ToolOperation, ToolRequest, register_default_foundation_tools

        with self._lock:
            if self._tool_gateway is None:
                self._tool_gateway = register_default_foundation_tools(LocalToolGateway())
            gateway = self._tool_gateway
            mode_val = self._mode.value

        req_op = operation if operation is not None else ToolOperation.READ
        req = ToolRequest(
            tool_name=tool_name,
            arguments=arguments or {},
            operating_mode=mode_val,
            requested_resource=requested_resource,
            operation=req_op,
            approval_reference=approval_reference,
        )
        return gateway.execute(req)

    def add_listener(self, callback: Callable[[OperatingMode], None]) -> None:
        with self._lock:
            if callback not in self._listeners:
                self._listeners.append(callback)

    def remove_listener(self, callback: Callable[[OperatingMode], None]) -> None:
        with self._lock:
            if callback in self._listeners:
                self._listeners.remove(callback)

    def set_mode(self, mode) -> OperatingMode:
        target = OperatingMode.parse(mode)
        listeners: List[Callable[[OperatingMode], None]] = []
        changed = False
        with self._lock:
            if self._mode != target:
                self._mode = target
                changed = True
                listeners = list(self._listeners)
                self.logger.info(f"Operating mode switched -> {target.value.upper()}")
        if changed:
            for cb in listeners:
                try:
                    cb(target)
                except Exception as e:
                    self.logger.warning(f"Mode listener notification failed: {e}")
        return target

    def process_request(
        self,
        query: str,
        source: str = "text",
        history: Optional[List[Dict[str, str]]] = None,
        approved_plan_id: Optional[str] = None,
        stream_callback: Optional[Callable[[str], None]] = None,
        think_effort: Optional[str] = None,
        status_callback: Optional[Callable[[str], None]] = None,
    ) -> str:
        """Route every user request through JARVIS Central Intelligence under the active mode."""
        mode = self.current_mode
        self.logger.info(f"Dispatching {source} request via active mode: {mode.value.upper()}")

        with self._lock:
            self._orchestrator.attach_backends(
                ai_chat=self._ai_chat,
                agent_pipeline=self._agent_pipeline,
                tool_gateway=self._tool_gateway,
            )

        return self._orchestrator.handle_request(
            query=query,
            operating_mode=mode.value,
            source=source,
            history=history,
            approved_plan_id=approved_plan_id,
            stream_callback=stream_callback,
            think_effort=think_effort,
            status_callback=status_callback,
        )
