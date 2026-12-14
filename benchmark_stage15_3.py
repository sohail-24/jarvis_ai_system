#!/usr/bin/env python3
"""
JARVIS 2.0 — Stage 15.3 Live Ollama Benchmark Harness
======================================================
Benchmarks the five core Stage 15.2/15.3 requests plus deterministic read-only
system-intelligence checks against live local Ollama (`qwen3.5:latest`).

Usage:
  venv311_jarvis/bin/python benchmark_stage15_3.py --phase before
  venv311_jarvis/bin/python benchmark_stage15_3.py --phase after --compare logs/benchmark_stage15_3_before.json
"""

import argparse
import json
from pathlib import Path
import time
from typing import Any, Dict, List, Optional

from ai_chat_module import AIChatModule
from ai_core import ModeManager, OperatingMode, register_system_intelligence_tools
from system_tools import LocalToolGateway, register_default_foundation_tools, register_terminal_tools


PROJECT_ROOT = Path(__file__).resolve().parent


def build_live_runtime():
    ai_chat = AIChatModule()
    gateway = LocalToolGateway()
    register_default_foundation_tools(gateway)
    register_terminal_tools(gateway)
    register_system_intelligence_tools(gateway)
    mode_manager = ModeManager(
        ai_chat=ai_chat,
        agent_pipeline=None,
        tool_gateway=gateway,
        default_mode=OperatingMode.CHAT,
    )
    return ai_chat, gateway, mode_manager


def measure_case(
    ai_chat: AIChatModule,
    mode_manager: ModeManager,
    label: str,
    mode: str,
    prompt: str,
) -> Dict[str, Any]:
    ai_chat.clear_history()
    if hasattr(ai_chat, "ai_client") and hasattr(ai_chat.ai_client, "router"):
        ai_chat.ai_client.router.last_metrics = None

    mode_manager.set_mode(OperatingMode.parse(mode))
    t0 = time.monotonic()
    reply = mode_manager.process_request(prompt)
    wall_s = round(time.monotonic() - t0, 3)

    router = getattr(getattr(ai_chat, "ai_client", None), "router", None)
    metrics = dict(getattr(router, "last_metrics", None) or {})
    trace = getattr(mode_manager.orchestrator, "last_trace", None)
    plan = getattr(mode_manager.orchestrator, "last_plan", None)

    return {
        "label": label,
        "mode": mode,
        "prompt": prompt,
        "wall_s": wall_s,
        "intent": getattr(trace, "intent", None),
        "capabilities": list(getattr(trace, "capabilities_selected", []) or []),
        "effort": getattr(trace, "effort", None),
        "reasoning_path": getattr(plan, "reasoning_path", None),
        "tool_s": getattr(trace, "tool_execution_duration_s", None),
        "model": metrics.get("model") or getattr(trace, "model", None),
        "think": metrics.get("think"),
        "num_predict": metrics.get("num_predict"),
        "load_s": metrics.get("load_duration_s"),
        "ttft_s": metrics.get("ttft_s"),
        "prompt_eval_s": metrics.get("prompt_eval_duration_s"),
        "generation_s": metrics.get("eval_duration_s"),
        "prompt_tokens": metrics.get("prompt_tokens"),
        "generated_tokens": metrics.get("generated_tokens"),
        "thinking_chars": metrics.get("thinking_chars", 0),
        "answer_chars": len(reply or ""),
        "answer_preview": (reply or "").strip().replace("\n", " ")[:140],
    }


CORE_CASES = [
    ("CHAT Docker", "chat", "Explain Docker."),
    ("THINK QUICK Docker commands", "think", "Give me five Docker commands."),
    ("THINK BALANCED Kubernetes", "think", "Explain Kubernetes architecture."),
    ("THINK BALANCED workspace inspection", "think", "Show current working directory and list project files."),
    ("THINK BALANCED project architecture", "think", "Explain my JARVIS project architecture."),
]

SYSTEM_CASES = [
    ("SYS cwd", "think", "Show current working directory."),
    ("SYS list files", "think", "List project files."),
    ("SYS docker status", "think", "Check Docker status."),
    ("SYS cpu ram", "think", "Show CPU and RAM usage."),
]


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 15.3 Live Ollama Benchmark")
    parser.add_argument("--phase", choices=["before", "after"], default="before")
    parser.add_argument("--include-deep", action="store_true", help="Also run a live THINK DEEP test")
    parser.add_argument("--compare", type=str, default="", help="Optional baseline JSON to compare against")
    parser.add_argument("--out", type=str, default="", help="Output JSON path")
    args = parser.parse_args()

    ai_chat, _gw, mode_manager = build_live_runtime()
    results: List[Dict[str, Any]] = []

    print(f"=== JARVIS 2.0 Stage 15.3 Live Benchmark (phase={args.phase}) ===", flush=True)
    for label, mode, prompt in CORE_CASES + SYSTEM_CASES:
        res = measure_case(ai_chat, mode_manager, label, mode, prompt)
        results.append(res)
        print(json.dumps(res), flush=True)

    if args.include_deep:
        res = measure_case(
            ai_chat,
            mode_manager,
            "THINK DEEP Kubernetes networking",
            "think",
            "Debug a complex Kubernetes networking failure where CoreDNS times out across nodes.",
        )
        results.append(res)
        print(json.dumps(res), flush=True)

    out_path = Path(args.out) if args.out else (PROJECT_ROOT / "logs" / f"benchmark_stage15_3_{args.phase}.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps({"phase": args.phase, "results": results}, indent=2), encoding="utf-8")
    print(f"Saved benchmark results to {out_path}", flush=True)

    if args.compare and Path(args.compare).exists():
        baseline_data = json.loads(Path(args.compare).read_text(encoding="utf-8"))
        base_map = {item["label"]: item for item in baseline_data.get("results", [])}
        print("\n=== BEFORE vs AFTER COMPARISON ===", flush=True)
        for cur in results:
            prev = base_map.get(cur["label"])
            if not prev:
                continue
            delta = round(cur["wall_s"] - prev["wall_s"], 3)
            pct = round((1.0 - (cur["wall_s"] / prev["wall_s"])) * 100.0, 1) if prev["wall_s"] > 0 else 0.0
            print(
                f"{cur['label']:36s} | before={prev['wall_s']:7.3f}s | after={cur['wall_s']:7.3f}s | delta={delta:+7.3f}s ({pct:+.1f}%)",
                flush=True,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
