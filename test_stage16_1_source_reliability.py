#!/usr/bin/env python3
"""
JARVIS 2.0 — Stage 16.1 Tests: Official Source Reliability, Domain Prioritization & Verification
==================================================================================================
Covers all 16 Stage 16.1 test requirements deterministically with mocked HTTP responses.
"""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import requests

from ai_chat_module import AIChatModule
from ai_core import (
    AIChatClient,
    CentralIntelligenceOrchestrator,
    IntelligenceCapability,
    InternetIntelligence,
    ModeManager,
    OperatingMode,
    TavilySearchProvider,
    classify_source_domain,
    extract_domain,
    is_official_domain,
    rank_and_deduplicate_results,
    register_system_intelligence_tools,
)
from agent_pipeline import AgentPipeline
from system_tools import LocalToolGateway, register_default_foundation_tools, register_terminal_tools
from utils import Config


def _make_http_resp(status_code: int, json_data=None, text: str = "", headers=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    if json_data is not None:
        resp.json.return_value = json_data
        resp.text = text or json.dumps(json_data)
    else:
        resp.json.side_effect = ValueError("No JSON")
        resp.text = text
    resp.close = MagicMock()
    return resp


def _build_env(tavily_session=None, tavily_key="tvly-test-stage16-1", ollama_side_effect=None):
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
        side_effect=ollama_side_effect
        or [
            _make_http_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "thinking": "checked", "content": "Grounded answer."},
                    "done": True,
                    "eval_count": 80,
                },
            )
        ]
    )

    gw = LocalToolGateway()
    register_default_foundation_tools(gw)
    register_terminal_tools(gw)
    register_system_intelligence_tools(gw)

    provider = TavilySearchProvider(api_key=tavily_key, session=tavily_session)
    net = InternetIntelligence(provider=provider, cache_ttl_seconds=0.0)
    pipeline = AgentPipeline(tool_gateway=gw)
    orch = CentralIntelligenceOrchestrator(ai_chat=ai_chat, agent_pipeline=pipeline, internet_intelligence=net)
    orch.attach_backends(ai_chat=ai_chat, tool_gateway=gw)
    mm = ModeManager(ai_chat=ai_chat, agent_pipeline=pipeline, tool_gateway=gw, orchestrator=orch)
    mm.set_mode(OperatingMode.THINK)
    return ai_chat, gw, orch, mm, net


# 1, 2, 3, 4, 5, 6. Official domain recognition, lookalike rejection, Community vs Unknown
def test_stage16_1_domain_recognition_lookalike_rejection_and_classification():
    # Official domains (Kubernetes, Docker, AWS, Python, Terraform, Ansible, Linux)
    for host in (
        "kubernetes.io",
        "www.kubernetes.io",
        "v1-33.docs.kubernetes.io",
        "docs.docker.com",
        "docs.aws.amazon.com",
        "docs.python.org",
        "developer.hashicorp.com",
        "docs.ansible.com",
        "kernel.org",
        "linux.org",
    ):
        assert is_official_domain(host) is True
        assert classify_source_domain(host) == "OFFICIAL"

    # Spoofed/lookalike & userinfo attacks MUST be rejected
    for bad_url in (
        "https://fake-kubernetes.io.example.com/releases",
        "https://kubernetes.io.malicious.example/docs",
        "https://kubernetes.io@evil.com/fake",
        "javascript:alert(1)",
        "",
    ):
        dom = extract_domain(bad_url)
        assert is_official_domain(dom) is False
        assert classify_source_domain(dom) != "OFFICIAL"

    assert classify_source_domain("fake-kubernetes.io.example.com") == "UNKNOWN"
    assert classify_source_domain("kubernetes.io.malicious.example") == "UNKNOWN"

    # Community domains vs unknown domains from Stage 16.1 Section 2 failure example
    for comm in ("en.wikipedia.org", "stackoverflow.com", "github.com", "medium.com"):
        assert classify_source_domain(comm) == "COMMUNITY"
    for unk in ("patchletter.com", "firmwarely.com", "kubernetesinterviewquestions.com"):
        assert classify_source_domain(unk) == "UNKNOWN"


# 7 & 13. Official-source ranking & URL deduplication
def test_stage16_1_official_ranking_and_url_deduplication():
    sess = MagicMock()
    sess.post.return_value = _make_http_resp(
        200,
        {
            "results": [
                {
                    "title": "Random Patch Blog",
                    "url": "https://patchletter.com/k8s-latest?utm_source=feed",
                    "content": "Unknown blog summary.",
                    "score": 0.99,
                },
                {
                    "title": "Kubernetes Wikipedia",
                    "url": "https://en.wikipedia.org/wiki/Kubernetes",
                    "content": "Community encyclopedia summary.",
                    "score": 0.95,
                },
                {
                    "title": "Releases | Kubernetes",
                    "url": "https://kubernetes.io/releases/",
                    "content": "Official Kubernetes v1.32 stable release cycle and patch releases.",
                    "score": 0.65,
                    "published_date": "2026-10-10",
                },
                {
                    # Duplicate normalized URL
                    "title": "Releases | Kubernetes",
                    "url": "http://www.kubernetes.io/releases?utm_campaign=docs",
                    "content": "Duplicate official link.",
                    "score": 0.60,
                },
            ]
        },
    )
    resp = TavilySearchProvider(api_key="tvly-ok", session=sess).search("latest stable Kubernetes version")
    assert resp.success is True
    assert resp.deduplicated_count == 1
    assert [r.classification for r in resp.results] == ["OFFICIAL", "COMMUNITY", "UNKNOWN"]
    assert resp.results[0].url == "https://kubernetes.io/releases/"
    assert resp.official_count == 1
    assert resp.community_count == 1
    assert resp.unknown_count == 1


# 8, 9, 10, 14. Domain-filtered search, bounded fallback, incomplete verification disclosure & citations
def test_stage16_1_domain_filtered_search_fallback_and_no_fake_verification():
    # Case A: Official Kubernetes website query uses include_domains=['kubernetes.io'] & advanced depth
    sess_ok = MagicMock()
    sess_ok.post.return_value = _make_http_resp(
        200,
        {
            "results": [
                {
                    "title": "Kubernetes Releases",
                    "url": "https://kubernetes.io/releases/",
                    "content": "Latest stable minor release: v1.32 (latest patch release: v1.32.2).",
                    "score": 0.88,
                    "published_date": "2026-10-01",
                }
            ]
        },
    )
    ai_chat, _gw, orch, mm, _ = _build_env(
        tavily_session=sess_ok,
        ollama_side_effect=[
            _make_http_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "thinking": "verify", "content": "Stable minor release is v1.32 (patch v1.32.2)."},
                    "done": True,
                    "eval_count": 70,
                },
            ),
            _make_http_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "thinking": "voice", "content": "Kubernetes stable release is v1.32 per [Kubernetes Docs](https://kubernetes.io/releases/)."},
                    "done": True,
                    "eval_count": 40,
                },
            ),
        ],
    )
    # Ordinary conceptual query still remains local-only
    assert orch.understand_request("What is Docker?", "think").capabilities == [IntelligenceCapability.LOCAL]

    statuses_ok = []
    ans_ok = mm.process_request(
        "What is the latest stable Kubernetes version? Search the official Kubernetes website, verify the release information and provide source links.",
        status_callback=statuses_ok.append,
    )
    sent_payload = sess_ok.post.call_args.kwargs["json"]
    assert sent_payload["include_domains"] == ["kubernetes.io"]
    assert sent_payload["search_depth"] == "advanced"
    assert "OFFICIAL SOURCE SEARCH" in statuses_ok
    assert "VERIFYING SOURCE DOMAINS" in statuses_ok
    assert "OFFICIAL SOURCES FOUND" in statuses_ok
    assert "SYNTHESIZING VERIFIED INFORMATION" in statuses_ok
    assert "https://kubernetes.io/releases/" in ans_ok
    assert "[Official Docs]" in ans_ok

    # Voice parity stays concise while retaining citation in last_display_response
    voice_ok = mm.process_request("What is the latest stable Kubernetes version?", source="voice")
    assert "https://" not in voice_ok
    assert "https://kubernetes.io/releases/" in (orch.last_display_response or "")

    # Case B: Official domain filter returns 0 hits -> 1 bounded fallback -> incomplete notice, NO fake verification
    sess_fb = MagicMock()
    sess_fb.post.side_effect = [
        _make_http_resp(200, {"results": []}),
        _make_http_resp(
            200,
            {
                "results": [
                    {"title": "patchletter k8s", "url": "https://patchletter.com/k8s", "content": "Unverified claim.", "score": 0.9},
                    {"title": "Kubernetes Wiki", "url": "https://en.wikipedia.org/wiki/Kubernetes", "content": "Community summary.", "score": 0.8},
                ]
            },
        ),
    ]
    _, _, orch_fb, mm_fb, _ = _build_env(
        tavily_session=sess_fb,
        ollama_side_effect=[
            _make_http_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "thinking": "fb", "content": "Community sites mention recent Kubernetes updates."},
                    "done": True,
                    "eval_count": 60,
                },
            )
        ],
    )
    statuses_fb = []
    ans_fb = mm_fb.process_request(
        "What is the latest stable Kubernetes version? Verify using official Kubernetes sources.",
        status_callback=statuses_fb.append,
    )
    assert sess_fb.post.call_count == 2
    assert sess_fb.post.call_args_list[0].kwargs["json"]["include_domains"] == ["kubernetes.io"]
    assert "include_domains" not in sess_fb.post.call_args_list[1].kwargs["json"]
    assert "SOURCE VERIFICATION INCOMPLETE" in statuses_fb
    assert "COMMUNITY SOURCES FOUND" in statuses_fb
    assert "Verification Notice" in ans_fb
    assert "incomplete" in ans_fb.lower()
    assert "[Unverified / Unknown]" in ans_fb
    assert "[Official Docs]" not in ans_fb
    assert orch_fb.last_trace.verification_status == "incomplete"


# 11, 12, 15, 16. Missing official results, Tavily failures, secret redaction, CHAT/THINK/AGENT preservation
def test_stage16_1_missing_results_tavily_failure_secret_redaction_and_modes():
    # Case C: Official search + fallback both return 0 hits -> refuses to invent version without calling LLM
    sess_empty = MagicMock()
    sess_empty.post.side_effect = [_make_http_resp(200, {"results": []}), _make_http_resp(200, {"results": []})]
    ai_empty, _gw, orch_empty, mm_empty, _ = _build_env(
        tavily_session=sess_empty,
        ollama_side_effect=AssertionError("LLM must not invent official version when 0 search results returned"),
    )
    empty_reply = mm_empty.process_request("What is the latest stable Kubernetes version? Verify using official sources.")
    assert "could not be completed" in empty_reply.lower()
    assert orch_empty.last_trace.verification_status == "no_official_sources"

    # Case D + Secret Redaction: Tavily HTTP 401 containing secret
    secret = "tvly-leakcheck-998877"
    sess_err = MagicMock()
    sess_err.post.return_value = _make_http_resp(401, {"detail": f"Bad API key {secret}"})
    _, _, _, mm_err, _ = _build_env(
        tavily_session=sess_err,
        tavily_key=secret,
        ollama_side_effect=AssertionError("Pure internet outage must not call local LLM to fabricate answer"),
    )
    err_reply = mm_err.process_request("What are the latest official Docker security recommendations?")
    assert secret not in err_reply
    assert "authentication failed" in err_reply.lower()

    # Mode boundaries preserved: CHAT blocks system tools; THINK balanced/deep works; AGENT requires approval
    ai_modes, gw_modes, _orch_m, mm_modes, _ = _build_env()
    mm_modes.set_mode(OperatingMode.CHAT)
    chat_sys = mm_modes.process_request("Show current working directory.")
    assert "restricted in CHAT mode" in chat_sys

    mm_modes.set_mode(OperatingMode.AGENT)
    agent_reply = mm_modes.process_request("Check workspace logs")
    assert "Permission Required" in agent_reply
