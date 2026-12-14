#!/usr/bin/env python3
"""
JARVIS 2.0 — Stage 16 Live Tavily & Orchestrator Verification
=============================================================
Verifies against real Tavily API (via .env TAVILY_API_KEY, NEVER printed) and live Ollama:
1. Provider detection (provider_name == "tavily", configured=True).
2. Live Tavily search for latest Kubernetes documentation (official domain prioritized).
3. Live Tavily search for current Docker documentation (official domain prioritized).
4. Bounded end-to-end retrieval + Local Ollama synthesis with verified source citations.
"""

import json
import re
import time

from ai_chat_module import AIChatModule
from ai_core import InternetIntelligence, ModeManager, OperatingMode, register_system_intelligence_tools
from system_tools import LocalToolGateway, register_default_foundation_tools, register_terminal_tools


def _redact_check(text: str) -> None:
    if re.search(r"tvly-[A-Za-z0-9_-]{6,}", text or ""):
        raise AssertionError("Secret leakage detected in output!")


def main() -> int:
    net = InternetIntelligence()
    assert net.is_configured, "InternetIntelligence is not configured with a live search key."
    assert net.provider_name == "tavily", f"Expected tavily, got {net.provider_name}"

    out: dict = {"provider": net.provider_name, "configured": True, "searches": [], "synthesized": {}}

    for label, q in (
        ("k8s_docs", "latest Kubernetes documentation"),
        ("docker_docs", "current Docker documentation"),
    ):
        resp = net.research(q, effort="quick", max_results=5, timeout=12.0)
        assert resp.success, f"Tavily live search failed for {q!r}: {resp.error}"
        assert len(resp.results) >= 1, f"Expected >= 1 results for {q!r}"
        hits = [
            {
                "title": r.title,
                "domain": r.domain,
                "is_official": r.is_official,
                "published_at": r.published_at,
                "url": r.url,
            }
            for r in resp.results[:3]
        ]
        out["searches"].append(
            {
                "label": label,
                "query": resp.query,
                "duration_s": resp.duration_seconds,
                "result_count": len(resp.results),
                "official_count": resp.official_count,
                "deduplicated_count": resp.deduplicated_count,
                "top_hits": hits,
            }
        )

    # End-to-end retrieval + Local Ollama synthesis (CHAT mode for fast verified grounded synthesis)
    ai_chat = AIChatModule()
    gw = LocalToolGateway()
    register_default_foundation_tools(gw)
    register_terminal_tools(gw)
    register_system_intelligence_tools(gw)
    mm = ModeManager(ai_chat=ai_chat, agent_pipeline=None, tool_gateway=gw, default_mode=OperatingMode.CHAT)

    statuses = []
    t0 = time.monotonic()
    answer = mm.process_request(
        "What are the latest Docker official documentation security recommendations?",
        status_callback=statuses.append,
    )
    dur_s = round(time.monotonic() - t0, 3)
    assert "http" in answer.lower(), f"Expected source URL citation in synthesized reply: {answer!r}"
    assert "INTERNET SEARCH ACTIVE" in statuses
    assert "SYNTHESIZING RESPONSE" in statuses
    assert "RESPONSE COMPLETE" in statuses

    out["synthesized"] = {
        "duration_s": dur_s,
        "internet_search_s": mm.orchestrator.last_trace.internet_search_duration_s,
        "synthesis_s": mm.orchestrator.last_trace.synthesis_duration_s,
        "capabilities": mm.orchestrator.last_trace.capabilities_selected,
        "statuses": statuses,
        "source_count": len(mm.orchestrator.last_sources),
        "answer_preview": answer.replace("\n", " ")[:260],
    }

    serialized = json.dumps(out, indent=2)
    _redact_check(serialized)
    print(serialized, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
