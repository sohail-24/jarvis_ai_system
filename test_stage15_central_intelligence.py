#!/usr/bin/env python3
"""
JARVIS 2.0 — Stage 15 Tests: Central Intelligence Orchestrator (Master)
Covers all 19 Stage 15 verification areas cleanly using mocks + offscreen Qt.
"""

from datetime import datetime
import json
import logging
import os
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock
from zoneinfo import ZoneInfo

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtWidgets import QApplication

from agent_pipeline import (
    ActionRiskLevel,
    AgentPipeline,
    AgentToolRegistry,
    ExecutionStatus,
    ToolSpec,
)
from ai_chat_module import AIChatModule
from ai_core import (
    AIChatClient,
    CentralIntelligenceOrchestrator,
    IntelligenceCapability,
    InternetIntelligence,
    InternetSearchResponse,
    ModeManager,
    OperatingMode,
    ReasoningEffort,
    SearchResult,
    SystemIntelligence,
)
from gui.chat_widget import ChatPanel
from main import JARVISAISystem, JARVISSignals
from system_monitor.metrics_collector import MetricsCollector
from system_tools import LocalToolGateway, ToolStatus
from utils import Config


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def wait_until(qapp, predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        qapp.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return predicate()


def _make_json_resp(status_code=200, json_data=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = json.dumps(json_data or {})
    resp.json.return_value = json_data if json_data is not None else {}
    return resp


def _make_ndjson_resp(chunks, status_code=200):
    lines = [json.dumps(c) for c in chunks]
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = "\n".join(lines)
    resp.iter_lines.return_value = iter(lines)
    return resp


def _make_ai_chat():
    cfg = Config()
    ai_chat = AIChatModule.__new__(AIChatModule)
    ai_chat.logger = logging.getLogger("test_stage15_aichat")
    ai_chat.conversation_history = []
    ai_chat.max_history = 20
    ai_chat.max_history_turns = cfg.ollama_history_max_turns
    ai_chat.max_history_chars = cfg.ollama_history_max_chars
    ai_chat.timezone = cfg.timezone
    ai_chat.knowledge_base = AIChatModule._init_knowledge_base(ai_chat)
    ai_chat.jokes = AIChatModule._init_jokes(ai_chat)
    ai_chat.fun_facts = AIChatModule._init_fun_facts(ai_chat)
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
    ai_chat.think_quick_num_predict = cfg.ollama_think_quick_num_predict
    ai_chat.think_deep_num_predict = cfg.ollama_think_deep_num_predict
    ai_chat.think_timeout = cfg.ollama_think_timeout
    ai_chat.keep_alive = cfg.ollama_keep_alive
    ai_chat.last_think_error = None
    ai_chat.ai_client = AIChatClient(
        ollama_base_url=cfg.ollama_base_url,
        ollama_model=cfg.ollama_model,
        model_config=ai_chat.model_config,
        ollama_think=cfg.ollama_think,
        ollama_num_predict=cfg.ollama_num_predict,
        ollama_think_num_predict=cfg.ollama_think_num_predict,
        ollama_think_timeout=cfg.ollama_think_timeout,
        ollama_think_quick_num_predict=cfg.ollama_think_quick_num_predict,
        ollama_think_deep_num_predict=cfg.ollama_think_deep_num_predict,
        ollama_keep_alive=cfg.ollama_keep_alive,
    )
    ai_chat.ai_client_available = True
    return ai_chat


def _make_mock_metrics_collector():
    mock_ps = MagicMock()
    mock_ps.cpu_percent.return_value = 24.5
    mock_ps.cpu_count.return_value = 12
    mock_ps.virtual_memory.return_value = SimpleNamespace(
        total=18 * (1024 ** 3),
        used=9 * (1024 ** 3),
        available=9 * (1024 ** 3),
        percent=50.0,
    )
    mock_ps.disk_usage.return_value = SimpleNamespace(
        total=500 * (1024 ** 3),
        used=200 * (1024 ** 3),
        free=300 * (1024 ** 3),
        percent=40.0,
    )
    mock_ps.net_io_counters.return_value = SimpleNamespace(bytes_sent=1000, bytes_recv=2000)
    mock_ps.net_if_stats.return_value = {"en0": SimpleNamespace(isup=True)}
    return MetricsCollector(psutil_module=mock_ps)


class _StubInternetProvider:
    name = "stub_search"

    def __init__(self, fail: bool = False, delay: float = 0.0):
        self.fail = fail
        self.delay = delay
        self.queries = []

    def is_configured(self) -> bool:
        return True

    def search(self, query: str, max_results: int = 5, timeout: float = 8.0) -> InternetSearchResponse:
        if self.delay:
            time.sleep(self.delay)
        self.queries.append(query)
        if self.fail:
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=True,
                success=False,
                duration_seconds=0.02,
                error="Simulated search outage",
            )
        return InternetSearchResponse(
            query=query,
            provider=self.name,
            configured=True,
            success=True,
            duration_seconds=0.05,
            results=[
                SearchResult(
                    title="Docker Engine v28 Release Notes",
                    url="https://docs.docker.com/engine/release-notes/",
                    snippet="Includes improved buildkit caching and security defaults.",
                    source=self.name,
                )
            ],
        )


def _make_master_env(internet_provider=None, docker_runner=None):
    ai_chat = _make_ai_chat()
    gw = LocalToolGateway()
    from ai_core.system_intelligence import register_system_intelligence_tools

    register_system_intelligence_tools(
        gw,
        metrics_collector=_make_mock_metrics_collector(),
        docker_runner=docker_runner or (lambda: {"available": True, "running": True, "container_count": 1, "containers": [{"Names": "api-1"}]}),
    )
    sys_intel = SystemIntelligence(gateway=gw, metrics_collector=_make_mock_metrics_collector())
    net_intel = InternetIntelligence(provider=internet_provider) if internet_provider is not None else InternetIntelligence()
    orch = CentralIntelligenceOrchestrator(
        ai_chat=ai_chat,
        agent_pipeline=AgentPipeline(),
        system_intelligence=sys_intel,
        internet_intelligence=net_intel,
    )
    mm = ModeManager(
        ai_chat=ai_chat,
        agent_pipeline=AgentPipeline(),
        tool_gateway=gw,
        orchestrator=orch,
    )
    return ai_chat, gw, orch, mm


# ---------------------------------------------------------------------------
# 1–8. ORCHESTRATOR RECEPTION, INTENT, CAPABILITIES, ADAPTIVE EFFORT & CONFIDENCE
# ---------------------------------------------------------------------------
def test_master_intent_capability_and_adaptive_effort_routing():
    _, _, orch, _ = _make_master_env(internet_provider=_StubInternetProvider())

    p_quick = orch.understand_request("What is Docker?", operating_mode="think")
    assert p_quick.capabilities == [IntelligenceCapability.LOCAL]
    assert p_quick.effort == ReasoningEffort.QUICK
    assert p_quick.reasoning_path == "think_fast_direct"
    assert p_quick.confidence >= 0.85

    p_cmds = orch.understand_request("Give me five Docker commands.", operating_mode="think")
    assert p_cmds.capabilities == [IntelligenceCapability.LOCAL]
    assert p_cmds.effort == ReasoningEffort.QUICK

    p_bal = orch.understand_request("Explain Kubernetes architecture.", operating_mode="think")
    assert p_bal.capabilities == [IntelligenceCapability.LOCAL]
    assert p_bal.effort == ReasoningEffort.BALANCED
    assert p_bal.reasoning_path == "think_reasoning"

    p_deep = orch.understand_request("Debug a complex Kubernetes networking failure.", operating_mode="think")
    assert p_deep.capabilities == [IntelligenceCapability.LOCAL]
    assert p_deep.effort == ReasoningEffort.DEEP

    # Internet examples: "What is AWS?" -> Local; "What changed in AWS this week?" -> Internet
    p_aws_local = orch.understand_request("What is AWS?", operating_mode="chat")
    assert p_aws_local.capabilities == [IntelligenceCapability.LOCAL]

    p_aws_week = orch.understand_request("What changed in AWS this week?", operating_mode="chat")
    assert IntelligenceCapability.INTERNET in p_aws_week.capabilities

    p_ollama_docs = orch.understand_request("Find the latest Ollama documentation.", operating_mode="chat")
    assert IntelligenceCapability.INTERNET in p_ollama_docs.capabilities

    p_pricing = orch.understand_request("Compare the latest AWS and Azure pricing.", operating_mode="think")
    assert set(p_pricing.capabilities) == {IntelligenceCapability.INTERNET, IntelligenceCapability.LOCAL}

    # Confidence tracking: ambiguous request marks uncertain=True
    p_ambig = orch.understand_request("Consider how all those miscellaneous things might affect deployments later today", operating_mode="chat")
    assert p_ambig.uncertain is True
    assert p_ambig.effort == ReasoningEffort.BALANCED


# ---------------------------------------------------------------------------
# 2 & 14 & 15 & 8. THINK FAST PATH VS GENUINE REASONING WITHOUT CHAT DOWNGRADE
# ---------------------------------------------------------------------------
def test_think_mode_uses_fast_path_for_quick_and_deep_reasoning_for_complex():
    ai_chat, _, orch, mm = _make_master_env()
    mm.set_mode(OperatingMode.THINK)

    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        side_effect=[
            _make_json_resp(200, {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Docker is a container runtime."}, "done": True}),
            _make_json_resp(200, {"model": "qwen3.5:latest", "message": {"role": "assistant", "thinking": "deep K8s net debug...", "content": "Check CNI routes and CoreDNS."}, "done": True, "eval_count": 900}),
        ]
    )

    # QUICK task inside THINK -> stays THINK mode cleanly, uses fast direct path (think=False)
    r1 = mm.process_request("What is Docker?")
    assert r1 == "Docker is a container runtime."
    assert mm.current_mode == OperatingMode.THINK
    p1 = ai_chat.ai_client.router.ollama_session.post.call_args_list[0].kwargs["json"]
    assert p1["think"] is False
    assert orch.last_trace.effort == "quick"

    # DEEP task inside THINK -> uses genuine reasoning (think=True, budget=3584) without CoT leak
    r2 = mm.process_request("Debug a complex Kubernetes networking failure.")
    assert r2 == "Check CNI routes and CoreDNS."
    assert "deep K8s net debug" not in r2
    p2 = ai_chat.ai_client.router.ollama_session.post.call_args_list[1].kwargs["json"]
    assert p2["think"] is True
    assert p2["options"]["num_predict"] == 3584
    assert orch.last_trace.effort == "deep"


# ---------------------------------------------------------------------------
# 5, 9, 10, 12. SYSTEM CAPABILITY, PERMISSIONS, BACKUP ISOLATION & DEDUP
# ---------------------------------------------------------------------------
def test_system_intelligence_permissions_backup_isolation_and_dedup():
    _, gw, orch, mm = _make_master_env()

    # In CHAT mode, GatewayPermissionPolicy blocks system tool execution cleanly
    mm.set_mode(OperatingMode.CHAT)
    chat_cpu = mm.process_request("Check my CPU and RAM.")
    assert "CHAT mode" in chat_cpu
    assert "THINK mode" in chat_cpu

    # Action request outside AGENT never bypasses approval or runs arbitrary shell
    open_proj = mm.process_request("Open my project.")
    assert "Permission Required" in open_proj
    assert "AGENT mode" in open_proj

    # In THINK mode, READ_ONLY tools execute automatically through LocalToolGateway
    mm.set_mode(OperatingMode.THINK)
    cpu_reply = mm.process_request("Check my CPU and RAM.")
    assert "CPU: 24.5%" in cpu_reply
    assert "RAM:" in cpu_reply

    files_reply = mm.process_request("List the files in my JARVIS project.")
    assert "Workspace" in files_reply
    assert "ai_chat_module.py" in files_reply

    docker_reply = mm.process_request("Check my Docker containers.")
    assert "Docker running (1 containers)" in docker_reply

    # Protected backup MUST NEVER be accessed or modified even in THINK or AGENT
    backup_reply = mm.process_request("List files in /Users/sohal/Downloads/jarvis_ai_system")
    assert "Protected backup" in backup_reply

    # Duplicate tool calls inside a single request batch are deduplicated
    calls = orch.system_intelligence.plan_tool_calls("Check my CPU and RAM.")
    assert len(calls) == 1
    dup_report = orch.system_intelligence.execute_calls(calls + calls, operating_mode="think")
    assert len(dup_report.responses) == 1
    assert dup_report.deduplicated_count == 1
    assert any(ev.tool_name == "system_metrics" for ev in gw.audit_logger.events)


# ---------------------------------------------------------------------------
# 4, 6, 11, 19. INTERNET UNAVAILABLE, MULTI-CAPABILITY CONCURRENCY & TELEMETRY
# ---------------------------------------------------------------------------
def test_multi_capability_concurrent_read_only_and_internet_unconfigured_honesty(monkeypatch):
    # 1. Unconfigured InternetIntelligence refuses to fabricate current live news
    for env_var in (
        "TAVILY_API_KEY",
        "SERPER_API_KEY",
        "BRAVE_SEARCH_API_KEY",
        "JARVIS_SEARCH_ENDPOINT",
        "JARVIS_SEARCH_PROVIDER",
    ):
        monkeypatch.delenv(env_var, raising=False)
    _, _, orch_noconf, mm_noconf = _make_master_env()
    mm_noconf.set_mode(OperatingMode.CHAT)
    ans_noconf = mm_noconf.process_request("What changed in AWS this week?")
    assert "not configured" in ans_noconf.lower()
    assert "TAVILY_API_KEY" in ans_noconf

    # 2. Multi-capability concurrent execution: System + Internet -> Local Synthesis
    stub = _StubInternetProvider(delay=0.05)
    ai_chat, _, orch, mm = _make_master_env(internet_provider=stub)
    mm.set_mode(OperatingMode.THINK)

    captured_messages = []

    def fake_post(url, json=None, timeout=None, **kwargs):
        captured_messages.append(json["messages"])
        return _make_json_resp(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {"role": "assistant", "thinking": "Synthesizing local + docs", "content": "Local config matches BuildKit defaults."},
                "done": True,
                "eval_count": 210,
            },
        )

    ai_chat.ai_client.router.ollama_session.post = MagicMock(side_effect=fake_post)
    statuses = []
    hybrid_reply = mm.process_request(
        "Compare my local Docker configuration with current best practices.",
        status_callback=statuses.append,
    )
    assert hybrid_reply == "Local config matches BuildKit defaults."
    assert orch.last_trace.concurrent_read_only is True
    assert orch.last_trace.classification_duration_s >= 0.0
    assert orch.last_trace.tool_execution_duration_s >= 0.0
    assert orch.last_trace.internet_search_duration_s >= 0.0
    assert orch.last_trace.synthesis_duration_s >= 0.0
    assert orch.last_trace.total_duration_s >= 0.0
    assert "MASTER UNDERSTANDING REQUEST" in statuses
    assert "SYNTHESIZING RESPONSE" in statuses
    user_payload = captured_messages[0][-1]["content"]
    assert "[SYSTEM INTELLIGENCE FINDINGS]" in user_payload
    assert "[INTERNET INTELLIGENCE FINDINGS]" in user_payload
    assert "Docker Engine v28 Release Notes" in user_payload

    # 3. Multi-capability degradation when Internet search fails: reports gap honestly
    failing_stub = _StubInternetProvider(fail=True)
    ai_chat2, _, _, mm2 = _make_master_env(internet_provider=failing_stub)
    mm2.set_mode(OperatingMode.CHAT)
    err_net = mm2.process_request("Find the latest Ollama documentation.")
    assert "Simulated search outage" in err_net


# ---------------------------------------------------------------------------
# 13, 14, 16, 17, 18. STREAMING, AGENT, VOICE PARITY & ASIA/KOLKATA CLOCK
# ---------------------------------------------------------------------------
def test_streaming_agent_voice_parity_and_clock_context(qapp):
    ai_chat, gw, orch, mm = _make_master_env()

    # Dynamic Asia/Kolkata clock works even with poisoned 2024 history
    now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
    ai_chat._add_to_history("user", "Assume date is Wednesday, October 16, 2024.")
    clock_ans = mm.process_request("what is today's date?", source="voice")
    assert now_ist.strftime("%A") in clock_ans
    assert now_ist.strftime("%B %d, %Y") in clock_ans
    assert "2024" not in clock_ans

    # Streaming via Dashboard ChatPanel shows Master status + single final bubble
    panel = ChatPanel()
    panel.set_ai_backend(ai_chat=ai_chat, ai_lock=threading.Lock(), mode_manager=mm)
    panel.show()
    qapp.processEvents()

    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        return_value=_make_ndjson_resp(
            [
                {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Streamed "}},
                {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Master Reply."}},
                {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": ""}, "done": True},
            ]
        )
    )
    panel._input_edit.setPlainText("What is TCP?")
    panel.submit_message()
    assert wait_until(qapp, lambda: (not panel.is_loading) and len(panel.messages) == 2)
    assert panel.messages[1]["content"] == "Streamed Master Reply."

    # Voice pipeline parity uses the same ModeManager -> Master orchestrator & speaks final answer only
    jarvis = JARVISAISystem.__new__(JARVISAISystem)
    jarvis.logger = logging.getLogger("test_stage15_voice")
    jarvis.running = True
    jarvis.signals = JARVISSignals()
    jarvis._voice_lock = threading.RLock()
    jarvis._voice_enabled = True
    jarvis._voice_generation = 0
    jarvis._ai_chat_lock = threading.RLock()
    jarvis.chat_mode_active = False
    jarvis.ai_chat = ai_chat
    jarvis.mode_manager = mm
    jarvis._speak_and_wait = MagicMock(return_value=True)

    mm.set_mode(OperatingMode.THINK)
    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        return_value=_make_json_resp(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {"role": "assistant", "thinking": "PRIVATE VOICE THOUGHTS", "content": "Voice Master Think Reply"},
                "done": True,
            },
        )
    )
    jarvis._process_voice_command("jarvis explain virtual memory")
    jarvis._speak_and_wait.assert_called_once()
    spoken = jarvis._speak_and_wait.call_args.args[0]
    assert spoken == "Voice Master Think Reply"
    assert "PRIVATE VOICE THOUGHTS" not in spoken

    # AGENT mode preserves approval-gated plan-before-execute cleanly through Master
    mm.set_mode(OperatingMode.AGENT)
    plan_text = mm.process_request("Check workspace logs")
    assert "Permission Required" in plan_text
    pending_id = orch._agent_pipeline.permissions.latest_pending_plan_id()
    assert pending_id is not None

    panel.stop()
    panel.close()
