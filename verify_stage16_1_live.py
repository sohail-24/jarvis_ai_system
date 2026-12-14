#!/usr/bin/env python3
"""
JARVIS 2.0 — Stage 16.1 Live Official Source Verification
=========================================================
Executes real Tavily + Ollama verification across:
1. Kubernetes official release verification (`kubernetes.io`)
2. Docker official security recommendations (`docs.docker.com`)
3. AWS official IAM security recommendations (`docs.aws.amazon.com`)
4. Mocked insufficient official evidence (`SOURCE VERIFICATION INCOMPLETE` safeguard)

Never prints or logs TAVILY_API_KEY or .env secrets.
"""

import json
import re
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


def _check_no_secrets(payload: str) -> None:
    if re.search(r"tvly-[A-Za-z0-9_-]{6,}", payload or ""):
        raise AssertionError("Credential leak detected in live verification output!")


def _mock_http_json(status_code: int, data: dict):
    r = MagicMock()
    r.status_code = status_code
    r.headers = {}
    r.json.return_value = data
    r.text = json.dumps(data)
    r.close = MagicMock()
    return r


def main() -> int:
    ai_chat = AIChatModule()
    gw = LocalToolGateway()
    register_default_foundation_tools(gw)
    register_terminal_tools(gw)
    register_system_intelligence_tools(gw)
    mm = ModeManager(ai_chat=ai_chat, agent_pipeline=None, tool_gateway=gw, default_mode=OperatingMode.CHAT)
    orch = mm.orchestrator

    results = {"live_scenarios": [], "insufficient_evidence_check": {}}

    live_tests = [
        (
            "Test 1 - Kubernetes Official",
            "What is the latest stable Kubernetes version? Verify using official Kubernetes sources.",
            "kubernetes.io",
        ),
        (
            "Test 2 - Docker Official Security",
            "What are the latest official Docker security recommendations?",
            "docs.docker.com",
        ),
        (
            "Test 3 - AWS Official IAM Security",
            "What are the latest official AWS recommendations for securing IAM?",
            "docs.aws.amazon.com",
        ),
    ]

    for label, prompt, expected_domain in live_tests:
        ai_chat.clear_history()
        statuses = []
        reply = mm.process_request(prompt, status_callback=statuses.append)
        sources = list(orch.last_sources)
        official_domains = [s["domain"] for s in sources if s.get("classification") == "OFFICIAL"]
        assert "OFFICIAL SOURCE SEARCH" in statuses, f"Missing OFFICIAL SOURCE SEARCH status for {label}"
        assert "OFFICIAL SOURCES FOUND" in statuses, f"Expected OFFICIAL SOURCES FOUND for {label}, got {statuses}"
        assert any(
            d == expected_domain or d.endswith("." + expected_domain) for d in official_domains
        ), f"Expected domain {expected_domain} in {official_domains}"
        assert "[Official Docs]" in reply or "http" in reply

        results["live_scenarios"].append(
            {
                "scenario": label,
                "verification_status": orch.last_trace.verification_status,
                "internet_search_s": orch.last_trace.internet_search_duration_s,
                "synthesis_s": orch.last_trace.synthesis_duration_s,
                "statuses": statuses,
                "official_count": len(official_domains),
                "top_sources": [
                    {"classification": s["classification"], "domain": s["domain"], "url": s["url"]}
                    for s in sources[:3]
                ],
                "answer_preview": reply.replace("\n", " ")[:260],
            }
        )

    # Test 4: Simulated insufficient official evidence (0 official results -> fallback community only)
    ai_chat.clear_history()
    mock_sess = MagicMock()
    mock_sess.post.side_effect = [
        _mock_http_json(200, {"results": []}),
        _mock_http_json(
            200,
            {
                "results": [
                    {"title": "Patchletter Community Blog", "url": "https://patchletter.com/k8s", "content": "Unverified Kubernetes release post.", "score": 0.9},
                    {"title": "Wikipedia Kubernetes", "url": "https://en.wikipedia.org/wiki/Kubernetes", "content": "Overview article.", "score": 0.8},
                ]
            },
        ),
    ]
    net_insufficient = InternetIntelligence(
        provider=TavilySearchProvider(api_key="tvly-mock-no-official", session=mock_sess),
        cache_ttl_seconds=0.0,
    )
    orch_t4 = CentralIntelligenceOrchestrator(
        ai_chat=ai_chat,
        system_intelligence=orch.system_intelligence,
        internet_intelligence=net_insufficient,
    )
    statuses_t4 = []
    reply_t4 = orch_t4.handle_request(
        "What is the latest stable Kubernetes version? Verify using official Kubernetes sources.",
        operating_mode="chat",
        status_callback=statuses_t4.append,
    )
    assert "SOURCE VERIFICATION INCOMPLETE" in statuses_t4
    assert "incomplete" in reply_t4.lower() or "no official" in reply_t4.lower()
    assert orch_t4.last_trace.verification_status == "incomplete"
    results["insufficient_evidence_check"] = {
        "verification_status": orch_t4.last_trace.verification_status,
        "statuses": statuses_t4,
        "disclosed_incomplete": ("incomplete" in reply_t4.lower()),
        "answer_preview": reply_t4.replace("\n", " ")[:240],
    }

    output_json = json.dumps(results, indent=2)
    _check_no_secrets(output_json)
    print(output_json, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
