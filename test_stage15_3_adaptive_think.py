#!/usr/bin/env python3
"""
JARVIS 2.0 — Stage 15.3 Focused Tests: Adaptive Think Performance Optimization
==============================================================================
Verifies adaptive effort classification, QUICK routing, BALANCED efficiency,
DEEP preservation, deterministic read-only system tools, compact system/history
prompts, streaming progress without CoT leak, and CHAT/THINK/AGENT boundaries.
"""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from ai_chat_module import AIChatModule
from ai_core import (
    AIChatClient,
    CentralIntelligenceOrchestrator,
    IntelligenceCapability,
    ModeManager,
    OperatingMode,
    ReasoningEffort,
    register_system_intelligence_tools,
)
from agent_pipeline import AgentPipeline
from system_tools import LocalToolGateway, ToolRequest, ToolStatus, register_default_foundation_tools, register_terminal_tools
from utils import Config


def _make_json_resp(status_code: int, payload: dict):
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = payload
    resp.text = json.dumps(payload)
    resp.close = MagicMock()
    return resp


def _make_ndjson_resp(chunks: list[dict], status_code: int = 200):
    lines = [json.dumps(c) for c in chunks]
    resp = MagicMock()
    resp.status_code = status_code
    resp.iter_lines.return_value = iter(lines)
    resp.text = "\n".join(lines)
    resp.close = MagicMock()
    return resp


def _build_env(mock_post_side_effect=None):
    cfg = Config()
    ai_chat = AIChatModule.__new__(AIChatModule)
    ai_chat.logger = MagicMock()
    ai_chat.conversation_history = []
    ai_chat.max_history = 20
    ai_chat.knowledge_base = {}
    ai_chat.jokes = []
    ai_chat.fun_facts = []
    ai_chat.external_ai = None
    ai_chat.model_config = {"default": "qwen3.5:latest", "general": "qwen3.5:latest", "devops": "devops-qwen:v1"}
    ai_chat.selected_model_category = "default"
    ai_chat.voice_num_predict = cfg.ollama_voice_num_predict
    ai_chat.typed_num_predict = cfg.ollama_typed_num_predict
    ai_chat.detailed_num_predict = cfg.ollama_detailed_num_predict
    ai_chat.think_num_predict = cfg.ollama_think_num_predict
    ai_chat.think_quick_num_predict = cfg.ollama_think_quick_num_predict
    ai_chat.think_deep_num_predict = cfg.ollama_think_deep_num_predict
    ai_chat.think_timeout = cfg.ollama_think_timeout
    ai_chat.keep_alive = cfg.ollama_keep_alive
    ai_chat.max_history_turns = cfg.ollama_history_max_turns
    ai_chat.max_history_chars = cfg.ollama_history_max_chars
    ai_chat.timezone = cfg.timezone
    ai_chat.last_think_error = None
    ai_chat.ai_client = AIChatClient(
        ollama_base_url="http://localhost:11434",
        ollama_model="qwen3.5:latest",
        model_config=ai_chat.model_config,
        ollama_think=False,
        ollama_num_predict=256,
        ollama_think_num_predict=2048,
        ollama_think_timeout=150,
        ollama_keep_alive="5m",
    )
    ai_chat.ai_client_available = True
    ai_chat.ai_client.omniroute_available = False
    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        side_effect=mock_post_side_effect
        or [
            _make_json_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "thinking": "brief plan", "content": "Verified reply."},
                    "done": True,
                    "done_reason": "stop",
                    "eval_count": 120,
                },
            )
        ]
    )

    gateway = LocalToolGateway()
    register_default_foundation_tools(gateway)
    register_terminal_tools(gateway)

    mock_collector = SimpleNamespace(
        collect_snapshot=lambda: SimpleNamespace(
            cpu=SimpleNamespace(available=True, percent=22.5, core_count=11, logical_cores=11, status="NORMAL"),
            ram=SimpleNamespace(available=True, percent=64.0, used_gb=11.5, total_gb=18.0, available_gb=6.5, status="NORMAL"),
            disk=SimpleNamespace(available=True, mount_point="/", percent=10.0, used_gb=46.0, total_gb=460.0, free_gb=414.0, status="NORMAL"),
            network=SimpleNamespace(available=True, upload_bytes_per_sec=100.0, download_bytes_per_sec=200.0, interface_count=5, status="ACTIVE"),
        )
    )
    register_system_intelligence_tools(gateway, metrics_collector=mock_collector)

    orch = CentralIntelligenceOrchestrator(ai_chat=ai_chat, agent_pipeline=AgentPipeline())
    orch.attach_backends(ai_chat=ai_chat, tool_gateway=gateway)
    mm = ModeManager(ai_chat=ai_chat, agent_pipeline=AgentPipeline(), tool_gateway=gateway, orchestrator=orch)
    mm.set_mode(OperatingMode.THINK)
    return ai_chat, gateway, orch, mm


def test_stage15_3_show_substring_does_not_escalate_system_requests():
    _ai, _gw, orch, _mm = _build_env()

    for query in (
        "Show current working directory.",
        "Show current working directory and list project files.",
        "List project files.",
        "Check Docker status.",
        "Show CPU and RAM usage.",
    ):
        plan = orch.understand_request(query, operating_mode="think")
        assert plan.capabilities == [IntelligenceCapability.SYSTEM], f"Expected pure SYSTEM for {query!r}, got {plan.capabilities}"
        assert plan.effort == ReasoningEffort.QUICK
        assert plan.intent == "system_inspection"

    # Real "how" / "why" questions MUST still synthesize with LOCAL intelligence
    how_plan = orch.understand_request("How does my JARVIS workspace organize modules?", operating_mode="think")
    assert IntelligenceCapability.LOCAL in how_plan.capabilities
    assert IntelligenceCapability.SYSTEM in how_plan.capabilities


def test_stage15_3_tool_backed_direct_responses_avoid_llm_and_audit():
    ai_chat, gw, orch, mm = _build_env()
    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        side_effect=AssertionError("LLM should NOT be called for deterministic read-only system requests")
    )

    cwd_reply = mm.process_request("Show current working directory.")
    assert "/Users/sohal/jarvis/jarvis_ai_system" in cwd_reply
    assert orch.last_trace.provider is None

    combo_reply = mm.process_request("Show current working directory and list project files.")
    assert "Current working directory: /Users/sohal/jarvis/jarvis_ai_system" in combo_reply
    assert "Workspace /Users/sohal/jarvis/jarvis_ai_system" in combo_reply
    assert ".DS_Store" not in combo_reply
    assert "__pycache__" not in combo_reply

    metrics_reply = mm.process_request("Show CPU and RAM usage.")
    assert "CPU: 22.5%" in metrics_reply
    assert "RAM: 11.5/18.0 GB (64.0%)" in metrics_reply

    audit_tools = [ev.tool_name for ev in gw.audit_logger.events]
    assert "terminal_read" in audit_tools
    assert "workspace_inspect" in audit_tools
    assert "system_metrics" in audit_tools


def test_stage15_3_adaptive_effort_quick_balanced_and_deep_preserved():
    ai_chat, _gw, orch, mm = _build_env(
        mock_post_side_effect=[
            _make_json_resp(200, {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "5 docker cmds."}, "done": True, "eval_count": 60}),
            _make_json_resp(200, {"model": "qwen3.5:latest", "message": {"role": "assistant", "thinking": "key k8s parts", "content": "Control plane + worker nodes."}, "done": True, "eval_count": 300}),
            _make_json_resp(200, {"model": "qwen3.5:latest", "message": {"role": "assistant", "thinking": "deep root cause check", "content": "Verify CoreDNS and kube-proxy."}, "done": True, "eval_count": 900}),
        ]
    )

    # QUICK
    r_q = mm.process_request("Give me five Docker commands.")
    assert r_q == "5 docker cmds."
    p_q = ai_chat.ai_client.router.ollama_session.post.call_args_list[0].kwargs["json"]
    assert p_q["think"] is False
    assert p_q["options"]["num_predict"] == 256
    assert orch.last_trace.effort == "quick"

    # BALANCED
    r_b = mm.process_request("Explain Kubernetes architecture.")
    assert r_b == "Control plane + worker nodes."
    p_b = ai_chat.ai_client.router.ollama_session.post.call_args_list[1].kwargs["json"]
    assert p_b["think"] is True
    assert p_b["options"]["num_predict"] == 2048
    assert p_b["options"]["temperature"] == 0.25
    assert orch.last_trace.effort == "balanced"

    # DEEP preserved (never silently downgraded)
    r_d = mm.process_request("Debug a complex Kubernetes networking failure where CoreDNS times out across nodes.")
    assert r_d == "Verify CoreDNS and kube-proxy."
    p_d = ai_chat.ai_client.router.ollama_session.post.call_args_list[2].kwargs["json"]
    assert p_d["think"] is True
    assert p_d["options"]["num_predict"] == 3584
    assert orch.last_trace.effort == "deep"


def test_stage15_3_compact_system_evidence_and_history_optimization():
    ai_chat, _gw, orch, mm = _build_env(
        mock_post_side_effect=[
            _make_json_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "thinking": "Check modules", "content": "JARVIS uses ai_core and gui."},
                    "done": True,
                    "eval_count": 140,
                },
            ),
            _make_json_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "content": "Docker packages apps cleanly."},
                    "done": True,
                    "eval_count": 60,
                },
            ),
        ]
    )
    # Seed bloated history to verify effort-bounded pruning clips oversized turns cleanly
    for idx in range(10):
        ai_chat.conversation_history.append({"role": "user", "content": f"Question {idx}: " + ("q" * 200)})
        ai_chat.conversation_history.append({"role": "assistant", "content": f"Long answer {idx}: " + ("a" * 1600)})

    arch_reply = mm.process_request("Explain my JARVIS project architecture.")
    assert "ai_core" in arch_reply
    assert orch.last_trace.tool_execution_duration_s >= 0.0

    bal_payload = ai_chat.ai_client.router.ollama_session.post.call_args_list[0].kwargs["json"]
    user_prompt = bal_payload["messages"][-1]["content"]
    assert "[SYSTEM INTELLIGENCE FINDINGS]" in user_prompt
    assert ".DS_Store" not in user_prompt
    assert "__pycache__" not in user_prompt
    assert "{'root':" not in user_prompt  # no raw python dict repr bloat
    # History char cap for BALANCED keeps total history chars compact
    hist_chars = sum(len(m["content"]) for m in bal_payload["messages"][1:-1])
    assert hist_chars <= 1800

    # Verify CHAT concise guidance
    mm.set_mode(OperatingMode.CHAT)
    _ = mm.process_request("Explain Docker.")
    chat_payload = ai_chat.ai_client.router.ollama_session.post.call_args_list[1].kwargs["json"]
    assert "concise" in chat_payload["messages"][0]["content"].lower()
    assert chat_payload["think"] is False


def test_stage15_3_streaming_progress_and_security_boundaries():
    ai_chat, gw, _orch, mm = _build_env(
        mock_post_side_effect=[
            _make_ndjson_resp(
                [
                    {"model": "qwen3.5:latest", "message": {"role": "assistant", "thinking": "HIDDEN_THOUGHTS"}},
                    {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Clean "}},
                    {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "answer."}},
                    {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop", "eval_count": 40},
                ]
            )
        ]
    )

    statuses = []
    chunks = []
    out = mm.process_request("Explain Kubernetes architecture.", stream_callback=chunks.append, status_callback=statuses.append)
    assert out == "Clean answer."
    assert chunks == ["Clean ", "answer."]
    assert "HIDDEN_THOUGHTS" not in out
    assert any(s.startswith("REASONING IN PROGRESS") for s in statuses)
    assert "GENERATING FINAL ANSWER" in statuses

    # Security: CHAT rejects system tool gateway execution; protected Downloads backup rejected
    mm.set_mode(OperatingMode.CHAT)
    chat_sys = mm.process_request("Show current working directory.")
    assert "restricted in CHAT mode" in chat_sys or "terminal_read" not in [e.tool_name for e in gw.audit_logger.events if e.active_mode == "chat"]

    mm.set_mode(OperatingMode.THINK)
    backup_reply = mm.process_request("Find files in /Users/sohal/Downloads/jarvis_ai_system.")
    assert "prohibited" in backup_reply.lower() or "protected" in backup_reply.lower() or "failed" in backup_reply.lower()
    backup_resp = gw.execute(
        ToolRequest(
            tool_name="workspace_find",
            arguments={"path": "/Users/sohal/Downloads/jarvis_ai_system", "pattern": ""},
            operating_mode="think",
            requested_resource="/Users/sohal/Downloads/jarvis_ai_system",
        )
    )
    assert backup_resp.status in (ToolStatus.REJECTED, ToolStatus.FAILED)
