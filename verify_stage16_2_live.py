#!/usr/bin/env python3
"""
JARVIS 2.0 — Stage 16.2 Live Verification Harness
=================================================
Runs all 6 Stage 16.2 Section 11 live tests against real Ollama (`qwen3.5:latest`)
and live Tavily (except Test D which uses live Ollama synthesis on mocked conflicting
official search responses), printing structured latency and telemetry JSON.

Never reads, prints, or logs API credentials or .env secrets.
"""

import json
import re
from dataclasses import asdict
from unittest.mock import MagicMock

from ai_chat_module import AIChatModule
from ai_core import (
    CentralIntelligenceOrchestrator,
    InternetIntelligence,
    ModeManager,
    OperatingMode,
    TavilySearchProvider,
    register_system_intelligence_tools,
)
from system_tools import LocalToolGateway, register_default_foundation_tools, register_terminal_tools


def _check_no_secrets(text: str) -> None:
    if re.search(r"tvly-[A-Za-z0-9_-]{6,}", text or ""):
        raise AssertionError("Credential leak detected in live verification output!")


def _trace_summary(orch: CentralIntelligenceOrchestrator) -> dict:
    t = orch.last_trace
    return {
        "dashboard_mode": t.dashboard_mode,
        "adaptive_effort": t.adaptive_effort,
        "effort": t.effort,
        "classification_duration_s": t.classification_duration_s,
        "internet_search_duration_s": t.internet_search_duration_s,
        "search_request_count": t.search_request_count,
        "retrieved_source_count": t.retrieved_source_count,
        "official_source_count": t.official_source_count,
        "model_load_duration_s": t.model_load_duration_s,
        "ttft_s": t.ttft_s,
        "prompt_eval_duration_s": t.prompt_eval_duration_s,
        "reasoning_duration_s": t.reasoning_duration_s,
        "answer_generation_duration_s": t.answer_generation_duration_s,
        "prompt_tokens": t.prompt_tokens,
        "generated_tokens": t.generated_tokens,
        "retry_count": t.retry_count,
        "retry_reason": t.retry_reason,
        "retry_duration_s": t.retry_duration_s,
        "total_duration_s": t.total_duration_s,
        "evidence_classification": t.evidence_classification,
        "provider": t.provider,
        "model": t.model,
    }


def main() -> int:
    ai_chat = AIChatModule()
    gw = LocalToolGateway()
    register_default_foundation_tools(gw)
    register_terminal_tools(gw)
    register_system_intelligence_tools(gw)
    mm = ModeManager(
        ai_chat=ai_chat,
        agent_pipeline=None,
        tool_gateway=gw,
        default_mode=OperatingMode.THINK,
    )
    orch = mm.orchestrator

    output = {"checks": {}}

    # Test A & F: Simple Fact Check in THINK mode -> QUICK adaptive effort, dashboard stays THINK
    ai_chat.clear_history()
    mm.set_mode(OperatingMode.THINK)
    reply_a = mm.process_request("What is the latest stable Kubernetes version? Verify using official Kubernetes sources.")
    _check_no_secrets(reply_a)
    assert mm.current_mode == OperatingMode.THINK, "Dashboard mode changed unexpectedly!"
    assert orch.last_trace.dashboard_mode == "think"
    assert orch.last_trace.adaptive_effort == "quick", f"Expected quick, got {orch.last_trace.adaptive_effort}"
    assert orch.last_evidence_report is not None
    assert orch.last_evidence_report.classification in ("VERIFIED OFFICIAL", "CORROBORATED")
    output["checks"]["A_and_F_simple_k8s_version"] = {
        "trace": _trace_summary(orch),
        "evidence_report": asdict(orch.last_evidence_report),
        "mode_after": mm.current_mode.value,
        "reply_preview": reply_a[:320],
    }

    # Test E: Research History Isolation immediately after Test A (live Kubernetes research)
    assert len(ai_chat.conversation_history) == 2
    assert "[INTERNET INTELLIGENCE FINDINGS]" not in ai_chat.conversation_history[0]["content"]
    assert "**Sources:**" not in ai_chat.conversation_history[1]["content"]
    mm.set_mode(OperatingMode.CHAT)
    reply_e = mm.process_request("What is a Python tuple?")
    _check_no_secrets(reply_e)
    output["checks"]["E_history_isolation"] = {
        "trace": _trace_summary(orch),
        "history_len_after_chat": len(ai_chat.conversation_history),
        "research_turns_isolated_small_prompt_tokens": (orch.last_trace.prompt_tokens or 0) < 350,
        "reply_preview": reply_e[:220],
    }

    # Test B: Moderate Comparison in THINK mode -> BALANCED
    ai_chat.clear_history()
    mm.set_mode(OperatingMode.THINK)
    reply_b = mm.process_request("Compare Docker Swarm and Kubernetes for small production deployments.")
    _check_no_secrets(reply_b)
    assert mm.current_mode == OperatingMode.THINK
    assert orch.last_trace.adaptive_effort == "balanced", f"Expected balanced, got {orch.last_trace.adaptive_effort}"
    assert not reply_b.startswith("Think mode error:"), f"Test B exhausted or failed: {reply_b}"
    output["checks"]["B_moderate_comparison"] = {
        "trace": _trace_summary(orch),
        "reply_preview": reply_b[:320],
    }

    # Test C: Complex Multi-Pillar Architecture -> DEEP
    ai_chat.clear_history()
    mm.set_mode(OperatingMode.THINK)
    reply_c = mm.process_request(
        "Research a production Kubernetes architecture covering security, networking, observability and scalability."
    )
    _check_no_secrets(reply_c)
    assert mm.current_mode == OperatingMode.THINK
    assert orch.last_trace.adaptive_effort == "deep", f"Expected deep, got {orch.last_trace.adaptive_effort}"
    output["checks"]["C_complex_architecture"] = {
        "trace": _trace_summary(orch),
        "reply_preview": reply_c[:320],
    }

    # Test D: Conflicting Official Dates Simulation (live Ollama synthesis on simulated conflicting official results)
    ai_chat.clear_history()
    mock_session = MagicMock()
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.headers = {}
    conflict_payload = {
        "results": [
            {
                "title": "Kubernetes Releases",
                "url": "https://kubernetes.io/releases/",
                "content": "Kubernetes v1.32.2 is listed as latest stable release on December 11, 2025.",
                "published_date": None,
                "score": 0.96,
            },
            {
                "title": "Kubernetes Release Blog",
                "url": "https://kubernetes.io/blog/2025/10/15/kubernetes-v1-31-release/",
                "content": "Kubernetes v1.31.4 latest stable release announced October 15, 2025.",
                "published_date": None,
                "score": 0.93,
            },
        ]
    }
    mock_resp.json.return_value = conflict_payload
    mock_resp.text = json.dumps(conflict_payload)
    mock_resp.close = MagicMock()
    mock_session.post.return_value = mock_resp

    conflict_net = InternetIntelligence(
        provider=TavilySearchProvider(api_key="tvly-sim-conflict-check", session=mock_session),
        cache_ttl_seconds=0.0,
    )
    conflict_orch = CentralIntelligenceOrchestrator(
        ai_chat=ai_chat,
        agent_pipeline=None,
        internet_intelligence=conflict_net,
    )
    conflict_orch.attach_backends(ai_chat=ai_chat, tool_gateway=gw)
    conflict_mm = ModeManager(
        ai_chat=ai_chat,
        agent_pipeline=None,
        tool_gateway=gw,
        orchestrator=conflict_orch,
        default_mode=OperatingMode.THINK,
    )
    reply_d = conflict_mm.process_request("What is the latest stable Kubernetes release? Verify official sources.")
    _check_no_secrets(reply_d)
    assert not reply_d.startswith("Think mode error:"), f"Test D exhausted or failed: {reply_d}"
    assert conflict_orch.last_trace.evidence_classification == "CONFLICTING"
    assert conflict_orch.last_trace.adaptive_effort == "balanced"
    assert "https://kubernetes.io/releases/" in reply_d
    assert "https://kubernetes.io/blog/2025/10/15/kubernetes-v1-31-release/" in reply_d
    output["checks"]["D_conflicting_official_sources"] = {
        "trace": _trace_summary(conflict_orch),
        "evidence_report": asdict(conflict_orch.last_evidence_report),
        "reply_preview": reply_d[:360],
    }

    serialized = json.dumps(output, indent=2)
    _check_no_secrets(serialized)
    print(serialized)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
