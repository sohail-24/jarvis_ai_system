#!/usr/bin/env python3
"""
JARVIS 2.0 — Stage 16.2 Tests: Research Intelligence & Independent Adaptive Performance
=========================================================================================
Covers all 16 Stage 16.2 requirements deterministically without hitting external endpoints.
"""

import json
import re
from unittest.mock import MagicMock

import requests

from ai_chat_module import AIChatModule
from ai_core import (
    AIChatClient,
    CentralIntelligenceOrchestrator,
    ConflictAnalysis,
    EvidenceReport,
    InternetIntelligence,
    ModeManager,
    OperatingMode,
    ReasoningEffort,
    TavilySearchProvider,
    detect_source_conflicts,
    register_system_intelligence_tools,
)
from ai_core.history_manager import select_bounded_history, strip_transient_context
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


def _make_ndjson_resp(chunks):
    resp = MagicMock()
    resp.status_code = 200
    resp.headers = {}
    lines = [json.dumps(c).encode("utf-8") for c in chunks]
    resp.iter_lines = MagicMock(return_value=iter(lines))
    resp.close = MagicMock()
    return resp


def _build_env(tavily_session=None, tavily_key="tvly-test-stage16-2", ollama_side_effect=None):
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
    ai_chat.last_retry_telemetry = {
        "retry_count": 0,
        "retry_reason": None,
        "retry_duration_s": 0.0,
        "exhausted_in_reasoning": False,
    }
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
                    "message": {"role": "assistant", "content": "Kubernetes v1.32 is the latest stable release."},
                    "done": True,
                    "load_duration": 150_000_000,
                    "prompt_eval_duration": 200_000_000,
                    "eval_duration": 650_000_000,
                    "prompt_eval_count": 64,
                    "eval_count": 42,
                },
            )
        ]
    )

    gw = LocalToolGateway()
    register_default_foundation_tools(gw)
    register_terminal_tools(gw)
    register_system_intelligence_tools(gw)

    provider = TavilySearchProvider(api_key=tavily_key, session=tavily_session or MagicMock())
    net_intel = InternetIntelligence(provider=provider, cache_ttl_seconds=0.0)

    pipeline = AgentPipeline(tool_gateway=gw)
    orch = CentralIntelligenceOrchestrator(
        ai_chat=ai_chat,
        agent_pipeline=pipeline,
        internet_intelligence=net_intel,
    )
    orch.attach_backends(ai_chat=ai_chat, tool_gateway=gw)
    mm = ModeManager(
        ai_chat=ai_chat,
        agent_pipeline=pipeline,
        tool_gateway=gw,
        orchestrator=orch,
    )
    mm.set_mode(OperatingMode.THINK)
    return ai_chat, gw, orch, mm, provider


# ---------------------------------------------------------------------------
# 1-5. ADAPTIVE EFFORT SELECTION, OPTION A INDEPENDENCE & EXPLICIT OVERRIDES
# ---------------------------------------------------------------------------
def test_adaptive_effort_quick_balanced_deep_and_dashboard_independence():
    tavily_session = MagicMock()
    tavily_session.post.return_value = _make_http_resp(
        200,
        {
            "results": [
                {
                    "title": "Releases | Kubernetes",
                    "url": "https://kubernetes.io/releases/",
                    "content": "Kubernetes v1.32 is the latest stable release.",
                    "published_date": "2026-01-10",
                    "score": 0.96,
                }
            ]
        },
    )
    ai_chat, _, orch, mm, _ = _build_env(
        tavily_session=tavily_session,
        ollama_side_effect=[
            _make_http_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "content": "Kubernetes v1.32 is the latest stable release."},
                    "done": True,
                    "eval_count": 30,
                },
            ),
            _make_http_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "thinking": "Comparing", "content": "Comparison complete."},
                    "done": True,
                    "eval_count": 40,
                },
            ),
            _make_http_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "thinking": "Deep pillars", "content": "Production architecture."},
                    "done": True,
                    "eval_count": 50,
                },
            ),
        ],
    )
    mm.set_mode(OperatingMode.THINK)

    # 1 & 4: Simple official version lookup uses QUICK internally while dashboard stays THINK
    reply = mm.process_request("What is the latest stable Kubernetes version? Verify using official sources.")
    assert mm.current_mode == OperatingMode.THINK
    assert orch.last_trace.dashboard_mode == "think"
    assert orch.last_trace.adaptive_effort == "quick"
    assert orch.last_trace.effort == "quick"
    payload0 = ai_chat.ai_client.router.ollama_session.post.call_args_list[0].kwargs["json"]
    assert payload0["think"] is False
    assert payload0["options"]["num_predict"] == 256
    assert "VERIFIED OFFICIAL" in reply

    # 2: Moderate comparison selects BALANCED
    mm.process_request("Compare Docker Swarm and Kubernetes for small production deployments.")
    assert mm.current_mode == OperatingMode.THINK
    assert orch.last_trace.adaptive_effort == "balanced"
    payload1 = ai_chat.ai_client.router.ollama_session.post.call_args_list[1].kwargs["json"]
    assert payload1["think"] is True
    assert payload1["options"]["num_predict"] == 2048

    # 3: Complex multi-pillar architecture selects DEEP
    mm.process_request(
        "Research a production Kubernetes architecture covering security, networking, observability and scalability."
    )
    assert mm.current_mode == OperatingMode.THINK
    assert orch.last_trace.adaptive_effort == "deep"
    payload2 = ai_chat.ai_client.router.ollama_session.post.call_args_list[2].kwargs["json"]
    assert payload2["think"] is True
    assert payload2["options"]["num_predict"] == 3584


def test_explicit_reasoning_instructions_override_simple_heuristics():
    _, _, orch, _, _ = _build_env()
    p_deep = orch.understand_request("Think deeply about Docker networking.", operating_mode="think")
    assert p_deep.effort == ReasoningEffort.DEEP

    p_override = orch.understand_request("What is Docker?", operating_mode="think", think_effort_override="deep")
    assert p_override.effort == ReasoningEffort.DEEP

    p_quick = orch.understand_request("Compare Docker and Podman concisely in one sentence.", operating_mode="think")
    assert p_quick.effort == ReasoningEffort.QUICK


# ---------------------------------------------------------------------------
# 6. AGENT APPROVAL BEHAVIOR PRESERVED
# ---------------------------------------------------------------------------
def test_agent_approval_gate_preserved_under_adaptive_engine():
    ai_chat, gw, orch, mm, _ = _build_env()
    gw.execute = MagicMock(side_effect=AssertionError("Tool must not execute without approval"))
    mm.set_mode(OperatingMode.AGENT)
    res = mm.process_request("Create a new directory /Users/sohal/jarvis/jarvis_ai_system/tmp_stage16_2")
    assert "approval" in res.lower() or "permission" in res.lower()
    assert orch.last_trace.operating_mode == "agent"
    assert orch.last_trace.dashboard_mode == "agent"
    assert gw.execute.call_count == 0


# ---------------------------------------------------------------------------
# 7 & 8. OFFICIAL SOURCE CONFLICT DETECTION & MISSING PUBLICATION DATES
# ---------------------------------------------------------------------------
def test_official_source_conflict_detection_escalates_and_preserves_urls():
    tavily_session = MagicMock()
    tavily_session.post.return_value = _make_http_resp(
        200,
        {
            "results": [
                {
                    "title": "Kubernetes Releases",
                    "url": "https://kubernetes.io/releases/",
                    "content": "Kubernetes v1.32 is the latest stable release, released December 11, 2025.",
                    "published_date": None,
                    "score": 0.95,
                },
                {
                    "title": "Kubernetes Blog Release Announcement",
                    "url": "https://kubernetes.io/blog/2025/10/15/kubernetes-v1-31-release/",
                    "content": "Kubernetes v1.31.4 latest stable release, released October 15, 2025.",
                    "published_date": None,
                    "score": 0.92,
                },
            ]
        },
    )
    ai_chat, _, orch, mm, _ = _build_env(
        tavily_session=tavily_session,
        ollama_side_effect=[
            _make_http_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {
                        "role": "assistant",
                        "thinking": "Analyzed both official URLs.",
                        "content": "Official pages show differing versions across minor branches.",
                    },
                    "done": True,
                    "eval_count": 70,
                },
            )
        ],
    )
    mm.set_mode(OperatingMode.THINK)
    reply = mm.process_request("What is the latest stable Kubernetes release? Check official sources.")

    # Conflict dynamically escalates QUICK -> BALANCED and sets CONFLICTING classification
    assert orch.last_trace.adaptive_effort == "balanced"
    assert orch.last_trace.evidence_classification == "CONFLICTING"
    assert isinstance(orch.last_evidence_report, EvidenceReport)
    assert orch.last_evidence_report.classification == "CONFLICTING"
    assert "https://kubernetes.io/releases/" in reply
    assert "https://kubernetes.io/blog/2025/10/15/kubernetes-v1-31-release/" in reply
    # 8: Missing publication dates noted honestly rather than fabricated
    assert any("publication" in m.lower() for m in orch.last_evidence_report.missing_evidence)
    assert "%" not in orch.last_evidence_report.confidence_basis


def test_direct_conflict_detector_distinguishes_patch_and_date_conflicts():
    from ai_core import SearchResult

    r1 = SearchResult(
        title="Kubernetes Releases",
        url="https://kubernetes.io/releases/",
        snippet="Latest stable Kubernetes release v1.32.2 released on March 10, 2026.",
        source="tavily",
        domain="kubernetes.io",
        classification="OFFICIAL",
        published_at=None,
    )
    r2 = SearchResult(
        title="Kubernetes GitHub Releases",
        url="https://github.com/kubernetes/kubernetes/releases",
        snippet="Kubernetes release v1.31.1 released on January 5, 2026.",
        source="tavily",
        domain="github.com",
        classification="OFFICIAL",
        published_at=None,
    )
    analysis = detect_source_conflicts([r1, r2], "latest kubernetes version")
    assert isinstance(analysis, ConflictAnalysis)
    assert analysis.has_conflicts is True
    assert len(analysis.conflicts) >= 1
    assert r1.url in (analysis.conflicts[0].url_a, analysis.conflicts[0].url_b)


# ---------------------------------------------------------------------------
# 9 & 10. RESEARCH HISTORY ISOLATION VS GENUINE FOLLOW-UPS & CHAT ISOLATION
# ---------------------------------------------------------------------------
def test_research_context_isolation_strips_transient_blobs_and_isolates_chat():
    ai_chat, _, orch, mm, _ = _build_env(
        tavily_session=MagicMock(
            post=MagicMock(
                return_value=_make_http_resp(
                    200,
                    {
                        "results": [
                            {
                                "title": "Kubernetes Docs",
                                "url": "https://kubernetes.io/docs/home/",
                                "content": "Kubernetes v1.32 docs.",
                                "published_date": "2026-01-15",
                            }
                        ]
                    },
                )
            )
        ),
        ollama_side_effect=[
            _make_http_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "content": "Kubernetes v1.32 is latest."},
                    "done": True,
                },
            ),
            _make_http_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "content": "Python lists are mutable sequences."},
                    "done": True,
                },
            ),
        ],
    )

    # Turn 1: Research query in THINK mode
    mm.set_mode(OperatingMode.THINK)
    mm.process_request("What is the latest Kubernetes version?")
    # Persisted history must stay clean (no [INTERNET INTELLIGENCE FINDINGS], no raw URLs/Sources)
    assert len(ai_chat.conversation_history) == 2
    assert ai_chat.conversation_history[0]["context_type"] == "research"
    assert "[INTERNET INTELLIGENCE FINDINGS]" not in ai_chat.conversation_history[0]["content"]
    assert "**Sources:**" not in ai_chat.conversation_history[1]["content"]

    # Turn 2: Unrelated ordinary CHAT query must NOT include prior Kubernetes research turns
    mm.set_mode(OperatingMode.CHAT)
    mm.process_request("What is a Python list?")
    chat_payload = ai_chat.ai_client.router.ollama_session.post.call_args_list[1].kwargs["json"]
    sent_messages_text = "\n".join(m["content"] for m in chat_payload["messages"])
    assert "Kubernetes" not in sent_messages_text

    # Genuine follow-up STILL retains relevant research turn
    kept = select_bounded_history(
        ai_chat.conversation_history,
        max_turns=6,
        max_chars=2400,
        current_query="Why does it deprecate older APIs?",
        isolate_unrelated_research=True,
    )
    assert any("Kubernetes" in m["content"] for m in kept)

    # strip_transient_context utility strips both evidence blocks and Sources walls
    raw = "User question\n\n[INTERNET INTELLIGENCE FINDINGS]\nsecret blob\n\n**Sources:**\n- link"
    assert strip_transient_context(raw) == "User question"


# ---------------------------------------------------------------------------
# 11, 12, 13. BOUNDED REASONING RETRY, STUB DETECTION & RETRY TELEMETRY
# ---------------------------------------------------------------------------
def test_balanced_exhaustion_prevents_3584_escalation_and_detects_stub():
    ai_chat, _, orch, mm, _ = _build_env(
        ollama_side_effect=[
            # Attempt 1: reasoning fills budget and emits only a tiny 10-char truncated stub on done_reason=length
            _make_ndjson_resp(
                [
                    {"model": "qwen3.5:latest", "message": {"role": "assistant", "thinking": "Long internal trace..."}},
                    {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Wait I sh"}},
                    {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "length"},
                ]
            ),
        ]
    )
    mm.set_mode(OperatingMode.THINK)
    # Without bloated history, BALANCED must NOT blindly escalate 2048 -> 3584
    reply = mm.process_request("Compare gRPC and REST for microservices.")
    assert ai_chat.ai_client.router.ollama_session.post.call_count == 1
    assert "3584" not in str(ai_chat.ai_client.router.ollama_session.post.call_args_list[0].kwargs["json"])
    assert "Think mode error" in reply or "reasoning" in reply.lower()
    assert orch.last_trace.retry_count == 0
    assert orch.last_trace.retry_reason == "skipped_blind_deep_escalation"
    assert ai_chat.last_retry_telemetry["exhausted_in_reasoning"] is True


def test_balanced_retries_once_with_trimmed_history_without_exceeding_2048():
    ai_chat, _, orch, mm, _ = _build_env(
        ollama_side_effect=[
            _make_http_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "thinking": "Still reading history...", "content": ""},
                    "done": True,
                    "done_reason": "length",
                },
            ),
            _make_http_resp(
                200,
                {
                    "model": "qwen3.5:latest",
                    "message": {"role": "assistant", "thinking": "Focused", "content": "Use gRPC for internal binary RPCs."},
                    "done": True,
                    "done_reason": "stop",
                    "eval_count": 35,
                },
            ),
        ]
    )
    # Seed non-research bloated history (>1600 chars) so bounded retry triggers trim_history
    for i in range(6):
        ai_chat.conversation_history.append({"role": "user", "content": f"Question {i}: " + ("context " * 45), "context_type": "chat"})
        ai_chat.conversation_history.append({"role": "assistant", "content": f"Answer {i}: " + ("details " * 45), "context_type": "chat"})

    mm.set_mode(OperatingMode.THINK)
    reply = mm.process_request("Compare gRPC and REST for internal services.")
    assert reply == "Use gRPC for internal binary RPCs."
    assert ai_chat.ai_client.router.ollama_session.post.call_count == 2
    retry_payload = ai_chat.ai_client.router.ollama_session.post.call_args_list[1].kwargs["json"]
    assert retry_payload["options"]["num_predict"] <= 2048
    assert retry_payload["options"]["num_predict"] == 1536
    assert orch.last_trace.retry_count == 1
    assert orch.last_trace.retry_reason == "context_trim_bounded_retry"
    assert orch.last_trace.retry_duration_s >= 0.0


# ---------------------------------------------------------------------------
# 14, 15, 16. FULL TELEMETRY, API KEY REDACTION & EVIDENCE REPORTING
# ---------------------------------------------------------------------------
def test_execution_trace_telemetry_and_api_key_redaction():
    secret = "tvly-SECRET-DO-NOT-LEAK-9988"
    tavily_session = MagicMock()
    tavily_session.post.side_effect = requests.RequestException(f"HTTP error bearer {secret}")
    ai_chat, _, orch, mm, _ = _build_env(
        tavily_session=tavily_session,
        tavily_key=secret,
    )
    mm.set_mode(OperatingMode.THINK)
    err_reply = mm.process_request("What is the latest official Python release?")
    assert secret not in err_reply
    assert secret not in str(orch.last_trace)

    # Now verify full telemetry on successful Tavily + streamed Ollama call
    ok_session = MagicMock()
    ok_session.post.return_value = _make_http_resp(
        200,
        {
            "results": [
                {
                    "title": "Python Docs",
                    "url": "https://docs.python.org/3/",
                    "content": "Python 3.13 documentation.",
                    "published_date": "2026-01-01",
                }
            ]
        },
    )
    ai_chat2, _, orch2, mm2, _ = _build_env(
        tavily_session=ok_session,
        tavily_key=secret,
        ollama_side_effect=[
            _make_ndjson_resp(
                [
                    {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Python 3.13 is active."}},
                    {
                        "model": "qwen3.5:latest",
                        "message": {"role": "assistant", "content": ""},
                        "done": True,
                        "done_reason": "stop",
                        "load_duration": 100_000_000,
                        "prompt_eval_duration": 250_000_000,
                        "eval_duration": 500_000_000,
                        "prompt_eval_count": 90,
                        "eval_count": 25,
                    },
                ]
            )
        ],
    )
    mm2.set_mode(OperatingMode.THINK)
    ok_reply = mm2.process_request("What is the latest official Python version?")
    trace = orch2.last_trace
    assert trace.classification_duration_s >= 0.0
    assert trace.internet_search_duration_s >= 0.0
    assert trace.search_request_count >= 1
    assert trace.retrieved_source_count == 1
    assert trace.official_source_count == 1
    assert trace.model_load_duration_s == 0.1
    assert trace.prompt_eval_duration_s == 0.25
    assert trace.answer_generation_duration_s is not None
    assert trace.ttft_s is not None
    assert trace.prompt_tokens == 90
    assert trace.generated_tokens == 25
    assert trace.retry_count == 0
    assert trace.total_duration_s >= 0.0
    assert trace.dashboard_mode == "think"
    assert trace.adaptive_effort == "quick"
    assert trace.evidence_classification == "VERIFIED OFFICIAL"
    assert not re.search(r"\b\d{1,3}%", orch2.last_evidence_report.confidence_basis)
    assert secret not in ok_reply
    assert "**Sources:**" in ok_reply


def test_evidence_report_classifications_corroborated_partial_unverified():
    from ai_core import InternetSearchResponse, SearchResult

    corroborated_net = InternetSearchResponse(
        success=True,
        configured=True,
        query="container networking",
        provider="tavily",
        results=[
            SearchResult(
                title="CNCF Networking Overview",
                url="https://cncf.io/blog/networking",
                snippet="CNI overview",
                source="tavily",
                domain="cncf.io",
                classification="COMMUNITY",
            ),
            SearchResult(
                title="StackOverflow CNI Guide",
                url="https://stackoverflow.com/questions/12345/cni",
                snippet="CNI bridge mode",
                source="tavily",
                domain="stackoverflow.com",
                classification="COMMUNITY",
            ),
        ],
        official_count=0,
    )
    rep_corr = CentralIntelligenceOrchestrator._build_evidence_report(corroborated_net, official_requested=False)
    assert rep_corr.classification == "CORROBORATED"

    rep_partial = CentralIntelligenceOrchestrator._build_evidence_report(corroborated_net, official_requested=True)
    assert rep_partial.classification == "PARTIALLY VERIFIED"

    unverified_net = InternetSearchResponse(
        success=True,
        configured=True,
        query="obscure claim",
        provider="tavily",
        results=[
            SearchResult(
                title="Random Blog",
                url="https://randomblog.example/post",
                snippet="claim",
                source="tavily",
                domain="randomblog.example",
                classification="UNKNOWN",
            )
        ],
        official_count=0,
    )
    rep_unv = CentralIntelligenceOrchestrator._build_evidence_report(unverified_net, official_requested=False)
    assert rep_unv.classification == "UNVERIFIED"
