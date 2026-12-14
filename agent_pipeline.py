#!/usr/bin/env python3
"""
JARVIS 2.0 — Independent Agent Pipeline Architecture
====================================================
Separate autonomous task planning and controlled execution pipeline:
1. Objective understanding
2. Task planning
3. Task decomposition
4. Tool selection
5. Permission management
6. Controlled execution
7. Result verification
8. Final response generation

Security invariants:
- No unrestricted terminal access.
- No unrestricted filesystem modifications.
- Explicit user permission required before important/sensitive actions.
- All tool arguments validated prior to execution.
- All executed operations logged cleanly.
- Never report task completion without verifying results.
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
import logging
import os
import re
from typing import Any, Callable, Dict, List, Optional
import uuid


class ActionRiskLevel(str, Enum):
    READ_ONLY = "read_only"
    SENSITIVE = "sensitive"
    RESTRICTED = "restricted"


class ExecutionStatus(str, Enum):
    PLANNED = "planned"
    AWAITING_PERMISSION = "awaiting_permission"
    APPROVED = "approved"
    DENIED = "denied"
    EXECUTED = "executed"
    VERIFIED = "verified"
    FAILED = "failed"
    UNAVAILABLE = "unavailable"


@dataclass
class AgentObjective:
    raw_input: str
    intent: str
    constraints: List[str] = field(default_factory=list)


@dataclass
class TaskStep:
    step_id: str
    description: str
    tool_name: Optional[str]
    arguments: Dict[str, Any] = field(default_factory=dict)
    risk_level: ActionRiskLevel = ActionRiskLevel.SENSITIVE
    requires_approval: bool = True
    status: ExecutionStatus = ExecutionStatus.PLANNED
    output: Optional[str] = None
    error: Optional[str] = None


@dataclass
class ExecutionPlan:
    plan_id: str
    objective: AgentObjective
    steps: List[TaskStep]
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    approved: bool = False


@dataclass
class PermissionDecision:
    approved: bool
    reason: str
    decided_by: str = "policy"


@dataclass
class VerificationResult:
    verified: bool
    checks: List[str] = field(default_factory=list)
    details: str = ""


@dataclass
class AgentResult:
    status: ExecutionStatus
    response_text: str
    plan: Optional[ExecutionPlan] = None
    verification: Optional[VerificationResult] = None
    requires_approval: bool = False
    pending_plan_id: Optional[str] = None


@dataclass
class ToolSpec:
    name: str
    description: str
    risk_level: ActionRiskLevel
    requires_approval: bool
    validator: Callable[[Dict[str, Any]], None]
    handler: Optional[Callable[[Dict[str, Any]], str]] = None


class AgentToolRegistry:
    """Allowlisted registry of bounded tools with strict argument validation."""

    FORBIDDEN_SHELL_PATTERNS = re.compile(r"(;|&&|\|\||\$\(|`|\brm\b|\bsudo\b)")

    def __init__(self):
        self._tools: Dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if spec.risk_level == ActionRiskLevel.RESTRICTED:
            raise ValueError(f"Refusing to register restricted tool '{spec.name}'")
        self._tools[spec.name] = spec

    def get(self, tool_name: Optional[str]) -> Optional[ToolSpec]:
        if not tool_name:
            return None
        return self._tools.get(tool_name)

    def list_tools(self) -> List[str]:
        return sorted(self._tools.keys())

    def validate_arguments(self, tool_name: str, arguments: Dict[str, Any]) -> None:
        spec = self._tools.get(tool_name)
        if spec is None:
            raise ValueError(f"Tool '{tool_name}' is not in the allowlisted registry")
        if not isinstance(arguments, dict):
            raise ValueError(f"Arguments for '{tool_name}' must be a dict")
        spec.validator(arguments)


class PermissionManager:
    """Tracks pending execution plans and enforces user approval before important actions."""

    def __init__(self, logger: Optional[logging.Logger] = None):
        self.logger = logger or logging.getLogger("JARVISAgent.Permissions")
        self._pending_plans: Dict[str, ExecutionPlan] = {}
        self._decisions: Dict[str, PermissionDecision] = {}

    @property
    def pending_plans(self) -> Dict[str, ExecutionPlan]:
        return dict(self._pending_plans)

    def latest_pending_plan_id(self) -> Optional[str]:
        if not self._pending_plans:
            return None
        return list(self._pending_plans.keys())[-1]

    def requires_user_approval(self, plan: ExecutionPlan) -> bool:
        return any(step.requires_approval for step in plan.steps)

    def register_pending(self, plan: ExecutionPlan) -> ExecutionPlan:
        self._pending_plans[plan.plan_id] = plan
        self.logger.info(
            f"Agent plan awaiting user permission [plan_id={plan.plan_id}, steps={len(plan.steps)}]"
        )
        return plan

    def approve_plan(self, plan_id: str, decided_by: str = "user") -> PermissionDecision:
        plan = self._pending_plans.get(plan_id)
        if plan is None:
            return PermissionDecision(False, f"No pending plan found with id '{plan_id}'", decided_by)
        plan.approved = True
        decision = PermissionDecision(True, f"Plan '{plan_id}' approved by {decided_by}", decided_by)
        self._decisions[plan_id] = decision
        self.logger.info(f"Agent plan approved [plan_id={plan_id}, by={decided_by}]")
        return decision

    def deny_plan(self, plan_id: str, reason: str = "Denied by user", decided_by: str = "user") -> PermissionDecision:
        plan = self._pending_plans.pop(plan_id, None)
        if plan is not None:
            for step in plan.steps:
                step.status = ExecutionStatus.DENIED
        decision = PermissionDecision(False, reason, decided_by)
        self._decisions[plan_id] = decision
        self.logger.info(f"Agent plan denied [plan_id={plan_id}, reason={reason}]")
        return decision

    def can_execute_step(self, plan: ExecutionPlan, step: TaskStep) -> PermissionDecision:
        if step.risk_level == ActionRiskLevel.RESTRICTED:
            return PermissionDecision(False, "Restricted operations are permanently blocked")
        if step.requires_approval and not plan.approved:
            return PermissionDecision(
                False,
                f"Step '{step.step_id}' requires explicit user permission before execution",
            )
        return PermissionDecision(True, "Approved")


class ObjectiveAnalyzer:
    """Stage 1: Parse raw user request into a bounded AgentObjective."""

    def understand(self, raw_input: str) -> AgentObjective:
        cleaned = (raw_input or "").strip()
        lowered = cleaned.lower()
        constraints = [
            "No unrestricted terminal commands",
            "No unrestricted filesystem writes",
            "Explicit approval required for sensitive actions",
        ]
        if any(k in lowered for k in ("delete", "remove", "write", "create", "modify", "run", "execute", "open")):
            intent = "action_request"
        elif any(k in lowered for k in ("status", "check", "inspect", "list", "files", "logs")):
            intent = "inspection_request"
        else:
            intent = "task_planning_request"
        return AgentObjective(raw_input=cleaned, intent=intent, constraints=constraints)


class TaskPlanner:
    """Stages 2–4: Task planning, decomposition, and safe tool selection."""

    def __init__(self, registry: AgentToolRegistry):
        self._registry = registry

    def build_plan(self, objective: AgentObjective) -> ExecutionPlan:
        plan_id = uuid.uuid4().hex[:8]
        lowered = objective.raw_input.lower()
        steps: List[TaskStep] = []

        if objective.intent == "inspection_request" and ("workspace" in lowered or "logs" in lowered):
            selected_tool = "inspect_workspace" if self._registry.get("inspect_workspace") else None
            steps.append(
                TaskStep(
                    step_id="step-1",
                    description="Inspect JARVIS workspace status safely (read-only)",
                    tool_name=selected_tool,
                    arguments={"scope": "workspace"},
                    risk_level=ActionRiskLevel.READ_ONLY,
                    requires_approval=True,
                )
            )
        else:
            steps.append(
                TaskStep(
                    step_id="step-1",
                    description=f"Analyze task scope and constraints for: {objective.raw_input}",
                    tool_name=None,
                    arguments={},
                    risk_level=ActionRiskLevel.SENSITIVE,
                    requires_approval=True,
                )
            )
            steps.append(
                TaskStep(
                    step_id="step-2",
                    description="Execute bounded tool step only after explicit approval and tool availability check",
                    tool_name=None,
                    arguments={},
                    risk_level=ActionRiskLevel.SENSITIVE,
                    requires_approval=True,
                )
            )

        return ExecutionPlan(plan_id=plan_id, objective=objective, steps=steps, approved=False)


class ControlledExecutor:
    """Stage 6: Validates arguments, enforces permissions, logs operations, executes safely."""

    def __init__(
        self,
        registry: AgentToolRegistry,
        permissions: PermissionManager,
        logger: Optional[logging.Logger] = None,
    ):
        self._registry = registry
        self._permissions = permissions
        self.logger = logger or logging.getLogger("JARVISAgent.Executor")
        self.audit_log: List[Dict[str, Any]] = []

    def execute_plan(self, plan: ExecutionPlan) -> List[TaskStep]:
        executed: List[TaskStep] = []
        for step in plan.steps:
            decision = self._permissions.can_execute_step(plan, step)
            if not decision.approved:
                step.status = ExecutionStatus.AWAITING_PERMISSION
                step.error = decision.reason
                self.audit_log.append({
                    "plan_id": plan.plan_id,
                    "step_id": step.step_id,
                    "status": step.status.value,
                    "reason": decision.reason,
                })
                return executed

            if not step.tool_name:
                step.status = ExecutionStatus.UNAVAILABLE
                step.error = "No executable autonomous runtime tool is wired for this step."
                self.audit_log.append({
                    "plan_id": plan.plan_id,
                    "step_id": step.step_id,
                    "status": step.status.value,
                    "reason": step.error,
                })
                return executed

            spec = self._registry.get(step.tool_name)
            if spec is None or spec.handler is None:
                step.status = ExecutionStatus.UNAVAILABLE
                step.error = f"Tool '{step.tool_name}' has no executable handler."
                self.audit_log.append({
                    "plan_id": plan.plan_id,
                    "step_id": step.step_id,
                    "tool": step.tool_name,
                    "status": step.status.value,
                })
                return executed

            try:
                self._registry.validate_arguments(step.tool_name, step.arguments)
                self.logger.info(
                    f"Agent executing step [plan={plan.plan_id}, step={step.step_id}, tool={step.tool_name}]"
                )
                step.output = spec.handler(step.arguments)
                step.status = ExecutionStatus.EXECUTED
                executed.append(step)
                self.audit_log.append({
                    "plan_id": plan.plan_id,
                    "step_id": step.step_id,
                    "tool": step.tool_name,
                    "status": step.status.value,
                })
            except Exception as e:
                step.status = ExecutionStatus.FAILED
                step.error = str(e)
                self.logger.error(f"Agent step failed [step={step.step_id}]: {e}")
                self.audit_log.append({
                    "plan_id": plan.plan_id,
                    "step_id": step.step_id,
                    "tool": step.tool_name,
                    "status": step.status.value,
                    "error": str(e),
                })
                return executed

        return executed


class ResultVerifier:
    """Stage 7: Never report completion unless execution outputs are verified."""

    def verify(self, plan: ExecutionPlan) -> VerificationResult:
        if not plan.steps:
            return VerificationResult(verified=False, checks=["non_empty_plan:failed"], details="Plan has no steps.")

        checks: List[str] = []
        for step in plan.steps:
            if step.status != ExecutionStatus.EXECUTED or not (step.output and step.output.strip()):
                checks.append(f"{step.step_id}:{step.status.value}")
                return VerificationResult(
                    verified=False,
                    checks=checks,
                    details=step.error or f"Step {step.step_id} is not executed/verified.",
                )
            step.status = ExecutionStatus.VERIFIED
            checks.append(f"{step.step_id}:verified")

        return VerificationResult(verified=True, checks=checks, details="All planned steps executed and verified.")


def _build_default_registry() -> AgentToolRegistry:
    registry = AgentToolRegistry()

    def _validate_scope(args: Dict[str, Any]) -> None:
        scope = args.get("scope", "workspace")
        if scope not in ("workspace",):
            raise ValueError(f"Unsupported inspection scope: {scope}")

    def _inspect_workspace(_args: Dict[str, Any]) -> str:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        logs_dir = os.path.join(base_dir, "logs")
        log_files = len(os.listdir(logs_dir)) if os.path.isdir(logs_dir) else 0
        return f"Workspace inspected safely (read-only): log_files={log_files}"

    registry.register(
        ToolSpec(
            name="inspect_workspace",
            description="Read-only inspection of JARVIS workspace diagnostic counts",
            risk_level=ActionRiskLevel.READ_ONLY,
            requires_approval=True,
            validator=_validate_scope,
            handler=_inspect_workspace,
        )
    )
    return registry


class AgentPipeline:
    """
    Independent Agent Mode pipeline.

    Operates strictly separately from Chat and Think modes with plan-before-execute,
    permission gating, argument validation, audit logging, and verification.
    """

    def __init__(
        self,
        registry: Optional[AgentToolRegistry] = None,
        logger: Optional[logging.Logger] = None,
        tool_gateway: Optional[Any] = None,
    ):
        self.logger = logger or logging.getLogger("JARVISAgent")
        self.registry = registry or _build_default_registry()
        self.tool_gateway = tool_gateway
        self.permissions = PermissionManager(logger=self.logger)
        self.analyzer = ObjectiveAnalyzer()
        self.planner = TaskPlanner(self.registry)
        self.executor = ControlledExecutor(self.registry, self.permissions, logger=self.logger)
        self.verifier = ResultVerifier()

    def handle_request(
        self,
        user_input: str,
        source: str = "text",
        history: Optional[List[Dict[str, str]]] = None,
        approved_plan_id: Optional[str] = None,
    ) -> AgentResult:
        """Process an Agent-mode request through planning, permission gating, execution, and verification."""
        cleaned = (user_input or "").strip()
        if not cleaned:
            return AgentResult(
                status=ExecutionStatus.FAILED,
                response_text="Agent Mode: please provide an objective or task to plan.",
            )

        lowered = cleaned.lower()

        # Explicit approval / denial commands for a pending plan
        if approved_plan_id or lowered.startswith("approve"):
            target_id = approved_plan_id
            if not target_id:
                parts = cleaned.split()
                target_id = parts[1] if len(parts) > 1 else self.permissions.latest_pending_plan_id()
            if not target_id:
                return AgentResult(
                    status=ExecutionStatus.FAILED,
                    response_text="Agent Mode: there is no pending plan awaiting approval.",
                )
            decision = self.permissions.approve_plan(target_id, decided_by=source)
            if not decision.approved:
                return AgentResult(status=ExecutionStatus.FAILED, response_text=f"Agent Mode: {decision.reason}")
            plan = self.permissions.pending_plans.get(target_id)
            return self._execute_and_verify(plan)

        if lowered in ("deny", "cancel", "reject") or lowered.startswith(("deny ", "cancel ")):
            target_id = self.permissions.latest_pending_plan_id()
            if not target_id:
                return AgentResult(
                    status=ExecutionStatus.DENIED,
                    response_text="Agent Mode: no pending plan to cancel.",
                )
            decision = self.permissions.deny_plan(target_id, decided_by=source)
            return AgentResult(
                status=ExecutionStatus.DENIED,
                response_text=f"Agent Mode: plan {target_id} cancelled ({decision.reason}).",
            )

        # Stages 1–4: Understand, plan, decompose, select tools
        objective = self.analyzer.understand(cleaned)
        plan = self.planner.build_plan(objective)
        self.logger.info(
            f"Agent planned task [plan_id={plan.plan_id}, intent={objective.intent}, "
            f"steps={len(plan.steps)}, source={source}]"
        )

        # Stage 5: Enforce permission gate before any execution
        if self.permissions.requires_user_approval(plan):
            self.permissions.register_pending(plan)
            steps_summary = "\n".join(
                f"  {i}. [{s.risk_level.value}] {s.description}"
                for i, s in enumerate(plan.steps, 1)
            )
            executable = all(
                bool(s.tool_name and self.registry.get(s.tool_name) and self.registry.get(s.tool_name).handler)
                for s in plan.steps
            )
            availability_note = (
                f"Say or type 'approve {plan.plan_id}' to execute, or 'cancel' to abort."
                if executable
                else (
                    "Autonomous OS execution runtime is currently in safe foundation mode "
                    "(unrestricted shell/filesystem actions remain disabled). "
                    f"You may 'approve {plan.plan_id}' to inspect readiness or 'cancel'."
                )
            )
            return AgentResult(
                status=ExecutionStatus.AWAITING_PERMISSION,
                plan=plan,
                requires_approval=True,
                pending_plan_id=plan.plan_id,
                response_text=(
                    f"Agent Mode [Plan {plan.plan_id} — Permission Required]\n"
                    f"Objective: {objective.raw_input}\n"
                    f"Planned Steps:\n{steps_summary}\n"
                    f"Status: AWAITING PERMISSION — no action executed.\n"
                    f"{availability_note}"
                ),
            )

        return self._execute_and_verify(plan)

    def _execute_and_verify(self, plan: ExecutionPlan) -> AgentResult:
        # Stage 6: Controlled execution
        self.executor.execute_plan(plan)
        # Stage 7: Explicit result verification
        verification = self.verifier.verify(plan)
        # Clean up pending queue once handled
        self.permissions._pending_plans.pop(plan.plan_id, None)

        if verification.verified:
            outputs = "\n".join(f"• {s.step_id}: {s.output}" for s in plan.steps if s.output)
            return AgentResult(
                status=ExecutionStatus.VERIFIED,
                plan=plan,
                verification=verification,
                response_text=(
                    f"Agent Mode [Plan {plan.plan_id} — Verified]\n"
                    f"{outputs}"
                ),
            )

        return AgentResult(
            status=ExecutionStatus.UNAVAILABLE if any(
                s.status == ExecutionStatus.UNAVAILABLE for s in plan.steps
            ) else ExecutionStatus.FAILED,
            plan=plan,
            verification=verification,
            response_text=(
                f"Agent Mode [Plan {plan.plan_id} — Not Executed]\n"
                f"Verification: {verification.details}\n"
                "No task completion was claimed because executable tools are not enabled for this request."
            ),
        )
