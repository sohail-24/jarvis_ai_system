#!/usr/bin/env python3
"""
JARVIS 2.0 — Stage 15.3 Live Ollama & Gateway Verification
===========================================================
Verifies against real local Ollama (`qwen3.5:latest`) and LocalToolGateway:
1. Deterministic read-only system commands execute without LLM calls (< 1s where practical).
2. Protected Downloads backup remains denied.
3. CHAT concise path works cleanly.
4. THINK QUICK executes via fast direct path without CoT overhead.
5. THINK BALANCED streams final chunks cleanly with status progress and zero CoT leakage.
6. THINK DEEP preserves genuine deep reasoning (`effort=deep`, `num_predict=3584`).
7. Hybrid project architecture query inspects local files with compact findings.
"""

import json
import time

from ai_chat_module import AIChatModule
from ai_core import ModeManager, OperatingMode, register_system_intelligence_tools
from system_tools import LocalToolGateway, ToolRequest, ToolStatus, register_default_foundation_tools, register_terminal_tools


def main() -> int:
    ai_chat = AIChatModule()
    gateway = LocalToolGateway()
    register_default_foundation_tools(gateway)
    register_terminal_tools(gateway)
    register_system_intelligence_tools(gateway)
    mm = ModeManager(ai_chat=ai_chat, agent_pipeline=None, tool_gateway=gateway, default_mode=OperatingMode.THINK)
    orch = mm.orchestrator
    router = ai_chat.ai_client.router

    report = {"system_checks": [], "security": {}, "live_llm": []}

    # 1. Deterministic read-only system tools
    for prompt in (
        "Show current working directory.",
        "List project files.",
        "Check Docker status.",
        "Show CPU and RAM usage.",
    ):
        ai_chat.clear_history()
        router.last_metrics = None
        t0 = time.monotonic()
        reply = mm.process_request(prompt)
        wall_s = round(time.monotonic() - t0, 4)
        trace = orch.last_trace
        assert trace.capabilities_selected == ["system"], f"Expected system-only for {prompt!r}, got {trace.capabilities_selected}"
        assert router.last_metrics is None, f"Unexpected LLM invocation for {prompt!r}"
        assert reply and len(reply.strip()) > 0
        report["system_checks"].append({"prompt": prompt, "wall_s": wall_s, "reply_preview": reply.replace("\n", " ")[:120]})

    # 2. Protected backup denial & CHAT restriction
    denied_backup = gateway.execute(
        ToolRequest(
            tool_name="workspace_find",
            arguments={"path": "/Users/sohal/Downloads/jarvis_ai_system", "pattern": ""},
            operating_mode="think",
            requested_resource="/Users/sohal/Downloads/jarvis_ai_system",
        )
    )
    assert denied_backup.status in (ToolStatus.REJECTED, ToolStatus.FAILED)
    mm.set_mode(OperatingMode.CHAT)
    chat_sys = mm.process_request("Show current working directory.")
    assert "restricted in CHAT mode" in chat_sys
    report["security"] = {"backup_denied": True, "chat_system_blocked": True}

    # 3. CHAT concise check
    ai_chat.clear_history()
    t0 = time.monotonic()
    chat_reply = mm.process_request("Explain Docker.")
    m = dict(router.last_metrics or {})
    assert len(chat_reply.strip()) > 20
    report["live_llm"].append({
        "name": "CHAT Docker",
        "wall_s": round(time.monotonic() - t0, 3),
        "ttft_s": m.get("ttft_s"),
        "generated_tokens": m.get("generated_tokens"),
        "answer_chars": len(chat_reply),
    })

    # 4. THINK QUICK check
    mm.set_mode(OperatingMode.THINK)
    ai_chat.clear_history()
    t0 = time.monotonic()
    quick_reply = mm.process_request("Give me five Docker commands.")
    m = dict(router.last_metrics or {})
    assert orch.last_trace.effort == "quick"
    assert m.get("think") is False
    report["live_llm"].append({
        "name": "THINK QUICK",
        "wall_s": round(time.monotonic() - t0, 3),
        "ttft_s": m.get("ttft_s"),
        "generated_tokens": m.get("generated_tokens"),
        "thinking_chars": m.get("thinking_chars"),
        "answer_chars": len(quick_reply),
    })

    # 5. THINK BALANCED streaming & CoT isolation check
    ai_chat.clear_history()
    statuses = []
    chunks = []
    t0 = time.monotonic()
    bal_reply = mm.process_request("Explain Kubernetes architecture.", stream_callback=chunks.append, status_callback=statuses.append)
    m = dict(router.last_metrics or {})
    assert orch.last_trace.effort == "balanced"
    assert m.get("think") is True
    assert m.get("num_predict") == 2048
    assert any(s.startswith("REASONING IN PROGRESS") for s in statuses)
    assert "GENERATING FINAL ANSWER" in statuses
    assert "".join(chunks).strip() == bal_reply.strip()
    report["live_llm"].append({
        "name": "THINK BALANCED Kubernetes",
        "wall_s": round(time.monotonic() - t0, 3),
        "ttft_s": m.get("ttft_s"),
        "generated_tokens": m.get("generated_tokens"),
        "thinking_chars": m.get("thinking_chars"),
        "answer_chars": len(bal_reply),
        "statuses": statuses,
    })

    # 6. Hybrid grounded project architecture check
    ai_chat.clear_history()
    t0 = time.monotonic()
    arch_reply = mm.process_request("Explain my JARVIS project architecture.")
    m = dict(router.last_metrics or {})
    assert "No local files or system tools returned output" not in arch_reply
    assert orch.last_trace.tool_execution_duration_s >= 0.0
    assert len(orch.last_trace.capabilities_selected) == 2
    report["live_llm"].append({
        "name": "THINK Hybrid JARVIS architecture",
        "wall_s": round(time.monotonic() - t0, 3),
        "ttft_s": m.get("ttft_s"),
        "prompt_tokens": m.get("prompt_tokens"),
        "generated_tokens": m.get("generated_tokens"),
        "thinking_chars": m.get("thinking_chars"),
        "answer_chars": len(arch_reply),
        "preview": arch_reply.replace("\n", " ")[:150],
    })

    # 7. THINK DEEP preservation check
    ai_chat.clear_history()
    t0 = time.monotonic()
    deep_reply = mm.process_request("Debug a complex Kubernetes networking failure where CoreDNS times out across nodes.")
    m = dict(router.last_metrics or {})
    assert orch.last_trace.effort == "deep"
    assert m.get("think") is True
    assert m.get("num_predict") == 3584
    assert len(deep_reply.strip()) > 40
    report["live_llm"].append({
        "name": "THINK DEEP preservation",
        "wall_s": round(time.monotonic() - t0, 3),
        "ttft_s": m.get("ttft_s"),
        "generated_tokens": m.get("generated_tokens"),
        "thinking_chars": m.get("thinking_chars"),
        "answer_chars": len(deep_reply),
    })

    print(json.dumps(report, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
