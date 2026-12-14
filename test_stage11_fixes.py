"""
Stage 11 Tests: AI Speed Optimization (Voice/Typed Chat Budgets), Think Budget/Completeness,
and Agent Logger Compatibility Fix.
"""

import logging
import os
import sys
from unittest.mock import MagicMock

import pytest

sys.path.insert(0, os.path.dirname(__file__))

from agent_pipeline import ActionRiskLevel, AgentPipeline, AgentToolRegistry, ExecutionStatus, ToolSpec
from ai_chat_module import AIChatModule
from ai_core import ModeManager, OperatingMode
from utils import Config, Logger


def _make_response(status_code=200, json_data=None, text=""):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


def _make_chat_module():
    cfg = Config()
    ai_chat = AIChatModule.__new__(AIChatModule)
    ai_chat.logger = Logger("Stage11TestAIChat")
    ai_chat.conversation_history = []
    ai_chat.max_history = 20
    ai_chat.knowledge_base = AIChatModule._init_knowledge_base(ai_chat)
    ai_chat.jokes = []
    ai_chat.fun_facts = []
    ai_chat.external_ai = None
    ai_chat.model_config = {
        "default": cfg.ollama_model,
        "general": cfg.ollama_model,
        "devops": cfg.ollama_devops_model,
    }
    ai_chat.selected_model_category = "default"
    ai_chat.voice_num_predict = cfg.ollama_voice_num_predict
    ai_chat.typed_num_predict = cfg.ollama_typed_num_predict
    ai_chat.detailed_num_predict = cfg.ollama_detailed_num_predict
    ai_chat.think_num_predict = cfg.ollama_think_num_predict
    ai_chat.think_timeout = cfg.ollama_think_timeout
    ai_chat.last_think_error = None
    from ai_core import AIChatClient
    ai_chat.ai_client = AIChatClient(
        ollama_base_url=cfg.ollama_base_url,
        ollama_model=cfg.ollama_model,
        model_config=ai_chat.model_config,
        ollama_think=cfg.ollama_think,
        ollama_num_predict=cfg.ollama_num_predict,
        ollama_think_num_predict=cfg.ollama_think_num_predict,
        ollama_think_timeout=cfg.ollama_think_timeout,
    )
    ai_chat.ai_client_available = True
    return ai_chat


# ---------------------------------------------------------------------------
# ISSUE 1 — Voice vs Typed Chat Budgets & Spoken Conciseness
# ---------------------------------------------------------------------------
def test_chat_separates_voice_typed_and_detailed_budgets_and_prompts():
    ai_chat = _make_chat_module()
    mm = ModeManager(ai_chat=ai_chat, agent_pipeline=AgentPipeline())

    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        side_effect=[
            _make_response(200, {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Short voice answer."}, "done": True}),
            _make_response(200, {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Typed answer."}, "done": True}),
            _make_response(200, {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Detailed answer."}, "done": True}),
        ]
    )

    # 1. Voice Chat -> 128 tokens + concise spoken instruction
    r_voice = mm.process_request("what is docker", source="voice")
    assert r_voice == "Short voice answer."
    voice_payload = ai_chat.ai_client.router.ollama_session.post.call_args_list[0].kwargs["json"]
    assert voice_payload["options"]["num_predict"] == 128
    assert voice_payload["think"] is False
    assert "spoken voice request" in voice_payload["messages"][0]["content"].lower()
    assert "explicit user instruction" in voice_payload["messages"][0]["content"].lower()

    # 2. Typed Chat -> 256 tokens without voice-only conciseness constraint
    r_typed = mm.process_request("what is docker", source="text")
    assert r_typed == "Typed answer."
    typed_payload = ai_chat.ai_client.router.ollama_session.post.call_args_list[1].kwargs["json"]
    assert typed_payload["options"]["num_predict"] == 256
    assert "spoken voice request" not in typed_payload["messages"][0]["content"].lower()

    # 3. Explicit detailed request -> larger 512 limit even over voice
    r_detail = mm.process_request("explain kubernetes in detail", source="voice")
    assert r_detail == "Detailed answer."
    detail_payload = ai_chat.ai_client.router.ollama_session.post.call_args_list[2].kwargs["json"]
    assert detail_payload["options"]["num_predict"] == 512

    # History preserved across all three calls
    assert len(ai_chat.conversation_history) == 6
    ai_chat.cleanup()


# ---------------------------------------------------------------------------
# ISSUE 2 — Think Mode Separate Thinking/Answer Telemetry & Safety
# ---------------------------------------------------------------------------
def test_think_mode_reports_separate_thinking_and_answer_metrics_without_exposing_cot():
    cfg = Config()
    assert cfg.ollama_think_num_predict == 2048
    assert cfg.ollama_think_timeout == 150

    ai_chat = _make_chat_module()
    mm = ModeManager(ai_chat=ai_chat, agent_pipeline=AgentPipeline())
    mm.set_mode(OperatingMode.THINK)

    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        return_value=_make_response(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {
                    "role": "assistant",
                    "thinking": "Internal step-by-step analysis...",
                    "content": "Complete final answer for user.",
                },
                "done": True,
                "done_reason": "stop",
                "prompt_eval_count": 25,
                "eval_count": 190,
                "total_duration": 1500000000,
                "eval_duration": 1200000000,
            },
        )
    )

    reply = mm.process_request("Compare Raft and Paxos", source="text")
    assert reply == "Complete final answer for user."
    assert "Internal step-by-step" not in reply
    metrics = ai_chat.ai_client.router.last_metrics
    assert metrics["thinking_chars"] == len("Internal step-by-step analysis...")
    assert metrics["answer_chars"] == len("Complete final answer for user.")
    assert metrics["generated_tokens"] == 190
    ai_chat.cleanup()


# ---------------------------------------------------------------------------
# ISSUE 3 — Agent Pipeline Custom Utils Logger Regression Fix
# ---------------------------------------------------------------------------
def test_agent_pipeline_works_with_custom_single_arg_utils_logger():
    """
    Reproduce live error: utils.Logger.info(self, message) takes only 2 positional args.
    Verify planning, permission queueing, approval, execution, verification, and failure
    paths all succeed without TypeError when using a real utils.Logger instance.
    """
    custom_logger = Logger("Stage11AgentTest")
    executed = []
    registry = AgentToolRegistry()
    registry.register(
        ToolSpec(
            name="inspect_workspace",
            description="Safe inspection",
            risk_level=ActionRiskLevel.READ_ONLY,
            requires_approval=True,
            validator=lambda args: None if args.get("scope") == "workspace" else (_ for _ in ()).throw(ValueError("bad scope")),
            handler=lambda args: executed.append(args) or "ok: 1 log",
        )
    )
    registry.register(
        ToolSpec(
            name="failing_tool",
            description="Simulates tool error cleanly",
            risk_level=ActionRiskLevel.READ_ONLY,
            requires_approval=True,
            validator=lambda args: None,
            handler=lambda args: (_ for _ in ()).throw(RuntimeError("boom")),
        )
    )

    pipeline = AgentPipeline(registry=registry, logger=custom_logger)
    mm = ModeManager(ai_chat=None, agent_pipeline=pipeline, logger=custom_logger)
    mm.set_mode(OperatingMode.AGENT)

    # 1. Plan step + permission register must not fail on Logger.info
    res1 = mm.process_request("check workspace logs", source="text")
    assert "Permission Required" in res1
    plan_id = pipeline.permissions.latest_pending_plan_id()
    assert plan_id is not None

    # 2. Approval + controlled execution + verification must not fail on Logger.info
    res2 = mm.process_request(f"approve {plan_id}", source="voice")
    assert "Verified" in res2
    assert len(executed) == 1
    assert len(pipeline.executor.audit_log) == 1

    # 3. Denial path must not fail on Logger.info
    mm.process_request("check workspace logs", source="text")
    res3 = mm.process_request("cancel", source="text")
    assert "cancelled" in res3.lower()

    # 4. Execution failure path must not fail on Logger.error
    from agent_pipeline import AgentObjective, ExecutionPlan
    fail_plan = ExecutionPlan(
        plan_id="fail01",
        objective=AgentObjective("run failing tool", "inspection_request"),
        steps=[
            pipeline.planner.build_plan(AgentObjective("check workspace logs", "inspection_request")).steps[0]
        ],
        approved=True,
    )
    fail_plan.steps[0].tool_name = "failing_tool"
    fail_plan.steps[0].arguments = {}
    out = pipeline._execute_and_verify(fail_plan)
    assert out.status == ExecutionStatus.FAILED
