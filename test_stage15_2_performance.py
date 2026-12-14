#!/usr/bin/env python3
"""
JARVIS 2.0 — Stage 15.2 Tests: Think Performance, Routing, Docker & Privacy Refinements
Covers all Stage 15.2 requirements cleanly using mocked providers + offscreen Qt.
"""

import json
import logging
import os
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtWidgets import QApplication

from agent_pipeline import AgentPipeline
from ai_chat_module import AIChatModule
from ai_core import (
    AIChatClient,
    BraveSearchProvider,
    CentralIntelligenceOrchestrator,
    CustomEndpointSearchProvider,
    IntelligenceCapability,
    InternetIntelligence,
    InternetSearchResponse,
    ModeManager,
    OperatingMode,
    ReasoningEffort,
    SearchResult,
    SerperSearchProvider,
    SystemIntelligence,
    TavilySearchProvider,
    register_system_intelligence_tools,
    sanitize_search_query,
)
from gui.chat_widget import ChatPanel
from main import JARVISAISystem, JARVISSignals
from system_monitor.metrics_collector import MetricsCollector
from system_tools import (
    LocalToolGateway,
    ToolStatus,
    register_default_foundation_tools,
    register_terminal_tools,
)
from utils import Config


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def wait_until(qapp, predicate, timeout=2.5):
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
    ai_chat.logger = logging.getLogger("test_stage15_2_aichat")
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


def _make_metrics_collector():
    mock_ps = MagicMock()
    mock_ps.cpu_percent.return_value = 18.0
    mock_ps.cpu_count.return_value = 11
    mock_ps.virtual_memory.return_value = SimpleNamespace(
        total=18 * (1024 ** 3),
        used=9 * (1024 ** 3),
        available=9 * (1024 ** 3),
        percent=50.0,
    )
    mock_ps.disk_usage.return_value = SimpleNamespace(
        total=500 * (1024 ** 3),
        used=150 * (1024 ** 3),
        free=350 * (1024 ** 3),
        percent=30.0,
    )
    mock_ps.net_io_counters.return_value = SimpleNamespace(bytes_sent=500, bytes_recv=1200)
    mock_ps.net_if_stats.return_value = {"en0": SimpleNamespace(isup=True)}
    return MetricsCollector(psutil_module=mock_ps)


def _make_env(docker_cmd_runner=None, internet_provider=None, register_terminal=True):
    ai_chat = _make_ai_chat()
    gw = LocalToolGateway()
    register_default_foundation_tools(gw)
    if register_terminal:
        register_terminal_tools(gw)
    register_system_intelligence_tools(
        gw,
        metrics_collector=_make_metrics_collector(),
        docker_cmd_runner=docker_cmd_runner,
    )
    sys_intel = SystemIntelligence(gateway=gw, metrics_collector=_make_metrics_collector())
    net_intel = InternetIntelligence(provider=internet_provider) if internet_provider else InternetIntelligence()
    pipeline = AgentPipeline(tool_gateway=gw)
    orch = CentralIntelligenceOrchestrator(
        ai_chat=ai_chat,
        agent_pipeline=pipeline,
        system_intelligence=sys_intel,
        internet_intelligence=net_intel,
    )
    mm = ModeManager(
        ai_chat=ai_chat,
        agent_pipeline=pipeline,
        tool_gateway=gw,
        orchestrator=orch,
    )
    return ai_chat, gw, orch, mm


class _RecordingSearchProvider:
    name = "recording_stub"

    def __init__(self, delay: float = 0.02):
        self.delay = delay
        self.seen_queries = []

    def is_configured(self) -> bool:
        return True

    def search(self, query: str, max_results: int = 5, timeout: float = 8.0) -> InternetSearchResponse:
        if self.delay:
            time.sleep(self.delay)
        self.seen_queries.append(query)
        return InternetSearchResponse(
            query=query,
            provider=self.name,
            configured=True,
            success=True,
            duration_seconds=0.03,
            results=[
                SearchResult(
                    title="AI Orchestration Best Practices",
                    url="https://example.com/orchestration",
                    snippet="Separate planner/router from bounded tool execution with strict schemas.",
                    source=self.name,
                )
            ],
        )


# ---------------------------------------------------------------------------
# 1 & 2. QUICK / BALANCED / DEEP + PROGRESS CALLBACK + LATENCY TELEMETRY
# ---------------------------------------------------------------------------
def test_quick_balanced_deep_think_budgets_progress_and_latency_metrics():
    ai_chat, _, orch, mm = _make_env()
    mm.set_mode(OperatingMode.THINK)

    ndjson_balanced = [
        {"model": "qwen3.5:latest", "message": {"role": "assistant", "thinking": "Step 1: Control Plane vs Worker Nodes "}},
        {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Kubernetes splits Control Plane and Worker Nodes."}},
        {
            "model": "qwen3.5:latest",
            "message": {"role": "assistant", "content": ""},
            "done": True,
            "done_reason": "stop",
            "load_duration": 190_000_000,
            "prompt_eval_duration": 220_000_000,
            "eval_duration": 1_800_000_000,
            "prompt_eval_count": 48,
            "eval_count": 110,
        },
    ]

    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        side_effect=[
            _make_json_resp(200, {"model": "qwen3.5:latest", "message": {"role": "assistant", "content": "Docker packages apps into containers."}, "done": True}),
            _make_ndjson_resp(ndjson_balanced),
            _make_json_resp(200, {"model": "qwen3.5:latest", "message": {"role": "assistant", "thinking": "Inspect CNI pods and DNS...", "content": "Verify CNI pods and CoreDNS resolution."}, "done": True, "eval_count": 820}),
        ]
    )

    # QUICK ("Explain Docker.") -> fast direct path inside THINK, compact 256 token cap
    r_quick = mm.process_request("Explain Docker.")
    assert r_quick == "Docker packages apps into containers."
    assert mm.current_mode == OperatingMode.THINK
    p_quick = ai_chat.ai_client.router.ollama_session.post.call_args_list[0].kwargs["json"]
    assert p_quick["think"] is False
    assert p_quick["options"]["num_predict"] == 256
    assert orch.last_trace.effort == "quick"

    # BALANCED ("Explain Kubernetes architecture.") -> genuine reasoning + live progress feedback
    statuses = []
    r_bal = mm.process_request("Explain Kubernetes architecture.", status_callback=statuses.append)
    assert r_bal == "Kubernetes splits Control Plane and Worker Nodes."
    assert "Control Plane vs Worker Nodes" not in r_bal
    assert any(s.startswith("REASONING IN PROGRESS") for s in statuses)
    assert "GENERATING FINAL ANSWER" in statuses
    p_bal = ai_chat.ai_client.router.ollama_session.post.call_args_list[1].kwargs["json"]
    assert p_bal["think"] is True
    assert p_bal["options"]["num_predict"] == 2048
    assert orch.last_trace.effort == "balanced"
    assert orch.last_trace.reasoning_duration_s is not None
    assert orch.last_trace.ttft_s is not None

    # DEEP ("Debug a complex Kubernetes networking failure.") -> 3584 tokens, 180s timeout
    r_deep = mm.process_request("Debug a complex Kubernetes networking failure.")
    assert r_deep == "Verify CNI pods and CoreDNS resolution."
    assert "Inspect CNI pods" not in r_deep
    p_deep = ai_chat.ai_client.router.ollama_session.post.call_args_list[2].kwargs["json"]
    assert p_deep["think"] is True
    assert p_deep["options"]["num_predict"] == 3584
    assert orch.last_trace.effort == "deep"


# ---------------------------------------------------------------------------
# 3 & 4. ROUTING IMPROVEMENTS: LOCAL, SYSTEM (ls/pwd/find/inspect), INTERNET, HYBRID
# ---------------------------------------------------------------------------
def test_stage15_2_routing_classifications_and_local_project_inspection():
    stub_net = _RecordingSearchProvider()
    _, gw, orch, mm = _make_env(internet_provider=stub_net)

    # Local
    assert orch.understand_request("Explain Docker.", "think").capabilities == [IntelligenceCapability.LOCAL]
    assert orch.understand_request("Explain Kubernetes architecture.", "think").capabilities == [IntelligenceCapability.LOCAL]

    # System
    p_ls = orch.understand_request("ls", "think")
    assert p_ls.capabilities == [IntelligenceCapability.SYSTEM]
    p_pwd = orch.understand_request("pwd", "think")
    assert p_pwd.capabilities == [IntelligenceCapability.SYSTEM]
    p_find = orch.understand_request("Find a folder on my Mac.", "think")
    assert IntelligenceCapability.SYSTEM in p_find.capabilities
    p_insp = orch.understand_request("Inspect my JARVIS project.", "think")
    assert p_insp.capabilities == [IntelligenceCapability.SYSTEM]

    # "Find a folder on my Mac." must NOT capture 'a' as folder pattern
    find_calls = orch.system_intelligence.plan_tool_calls("Find a folder on my Mac.")
    assert len(find_calls) == 1
    assert find_calls[0].tool_name == "workspace_find"
    assert find_calls[0].arguments["pattern"] == ""

    # Internet
    p_k8s_rel = orch.understand_request("Search for current Kubernetes releases.", "chat")
    assert IntelligenceCapability.INTERNET in p_k8s_rel.capabilities
    p_devops = orch.understand_request("Find current DevOps best practices.", "chat")
    assert IntelligenceCapability.INTERNET in p_devops.capabilities
    assert IntelligenceCapability.SYSTEM not in p_devops.capabilities

    # Hybrid (System + Internet + Local)
    p_hybrid = orch.understand_request(
        "Inspect my JARVIS architecture and compare it with current AI orchestration best practices.",
        "think",
    )
    assert set(p_hybrid.capabilities) == {
        IntelligenceCapability.SYSTEM,
        IntelligenceCapability.INTERNET,
        IntelligenceCapability.LOCAL,
    }
    assert p_hybrid.effort == ReasoningEffort.DEEP

    # Execute actual read-only "Inspect my JARVIS project." and "ls" / "pwd" in THINK mode via gateway
    mm.set_mode(OperatingMode.THINK)
    ls_out = mm.process_request("ls")
    assert "ai_chat_module.py" in ls_out or "Workspace" in ls_out
    pwd_out = mm.process_request("pwd")
    assert "/Users/sohal/jarvis/jarvis_ai_system" in pwd_out
    insp_out = mm.process_request("Inspect my JARVIS project.")
    assert "ai_core" in insp_out
    assert any(ev.tool_name in ("terminal_read", "workspace_inspect") for ev in gw.audit_logger.events)


# ---------------------------------------------------------------------------
# 5. DOCKER INTEGRATION: ALL 5 STATES DISTINGUISHED ACCURATELY
# ---------------------------------------------------------------------------
def test_docker_distinguishes_daemon_running_unavailable_empty_images_and_failure():
    def _proc(rc=0, stdout="", stderr=""):
        return SimpleNamespace(returncode=rc, stdout=stdout, stderr=stderr)

    scenarios = [
        # 1. Daemon unavailable (desktop closed)
        (
            lambda cmd: _proc(1, "", "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?"),
            lambda d: (d["daemon_running"] is False and d["execution_failed"] is False and d["state"] == "daemon_unavailable"),
            "unavailable",
        ),
        # 2. Daemon running, NO running containers (only exited) & NO local images
        (
            lambda cmd: (
                _proc(0, "29.7.2\n", "") if cmd[1] == "info"
                else _proc(0, "", "")
            ),
            lambda d: (d["daemon_running"] is True and d["running_container_count"] == 0 and d["no_running_containers"] is True and d["no_local_images"] is True and d["state"] == "running_empty"),
            "no running containers",
        ),
        # 3. Daemon running, 0 running containers, 2 local images present
        (
            lambda cmd: (
                _proc(0, "29.7.2\n", "") if cmd[1] == "info"
                else _proc(0, json.dumps({"Names": "stopped-c", "State": "exited", "Status": "Exited (0)"}), "") if cmd[1] == "ps"
                else _proc(0, json.dumps({"Repository": "qwen", "Tag": "latest"}) + "\n" + json.dumps({"Repository": "alpine", "Tag": "3.19"}), "")
            ),
            lambda d: (d["daemon_running"] is True and d["container_count"] == 1 and d["running_container_count"] == 0 and d["image_count"] == 2 and d["state"] == "running_no_containers"),
            "no running containers",
        ),
        # 4. Daemon running WITH 1 active container & 1 local image
        (
            lambda cmd: (
                _proc(0, "29.7.2\n", "") if cmd[1] == "info"
                else _proc(0, json.dumps({"Names": "api", "State": "running", "Status": "Up 2 hours"}), "") if cmd[1] == "ps"
                else _proc(0, json.dumps({"Repository": "nginx", "Tag": "latest"}), "")
            ),
            lambda d: (d["daemon_running"] is True and d["running_container_count"] == 1 and d["image_count"] == 1 and d["state"] == "running_active"),
            "1 running container",
        ),
        # 5. Actual Docker CLI execution failure
        (
            lambda cmd: _proc(2, "", "unexpected internal registry parse error"),
            lambda d: (d["daemon_running"] is False and d["execution_failed"] is True and d["state"] == "execution_failed"),
            "execution failure",
        ),
    ]

    for runner, checker, expected_substr in scenarios:
        _, _, _, mm = _make_env(docker_cmd_runner=runner)
        mm.set_mode(OperatingMode.THINK)
        reply = mm.process_request("Check my Docker containers.")
        assert expected_substr in reply.lower()
        assert checker(mm.orchestrator.system_intelligence.gateway.execute(
            __import__("system_tools").ToolRequest(tool_name="docker_status", arguments={}, operating_mode="think")
        ).result)


# ---------------------------------------------------------------------------
# 6 & 3D. INTERNET PROVIDERS, PRIVACY SANITIZATION & HYBRID CONCURRENT SYNTHESIS
# ---------------------------------------------------------------------------
def test_internet_providers_privacy_sanitization_and_hybrid_grounding():
    # Sanitizer strips file paths, secret keys, and internal system sections
    sanitized = sanitize_search_query(
        "Compare /Users/sohal/jarvis/jarvis_ai_system/ai_core/secret.py Bearer tok_12345 sk-abcdef12345 with Kubernetes releases [SYSTEM INTELLIGENCE FINDINGS] private file"
    )
    assert "/Users/sohal" not in sanitized
    assert "sk-abcdef12345" not in sanitized
    assert "tok_12345" not in sanitized
    assert "SYSTEM INTELLIGENCE" not in sanitized
    assert "Kubernetes releases" in sanitized

    # All 4 search provider classes remain supported without hardcoded keys
    assert TavilySearchProvider(api_key="").is_configured() is False
    assert SerperSearchProvider(api_key="").is_configured() is False
    assert BraveSearchProvider(api_key="").is_configured() is False
    assert CustomEndpointSearchProvider(endpoint="").is_configured() is False

    # Hybrid test: Inspect JARVIS architecture + compare with AI orchestration best practices
    stub_net = _RecordingSearchProvider(delay=0.04)
    ai_chat, _, orch, mm = _make_env(internet_provider=stub_net)
    mm.set_mode(OperatingMode.THINK)

    captured_prompts = []

    def fake_ollama(url, json=None, timeout=None, **kwargs):
        captured_prompts.append(json["messages"][-1]["content"])
        return _make_json_resp(
            200,
            {
                "model": "qwen3.5:latest",
                "message": {"role": "assistant", "thinking": "Checking retrieved files vs best practices.", "content": "JARVIS matches modular router-gateway best practices."},
                "done": True,
                "eval_count": 320,
            },
        )

    ai_chat.ai_client.router.ollama_session.post = MagicMock(side_effect=fake_ollama)
    out = mm.process_request("Inspect my JARVIS architecture and compare it with current AI orchestration best practices.")
    assert out == "JARVIS matches modular router-gateway best practices."
    assert orch.last_trace.concurrent_read_only is True
    # Private project name/paths stripped from external web search query
    assert len(stub_net.seen_queries) == 1
    assert "jarvis" not in stub_net.seen_queries[0].lower()
    assert "/Users/" not in stub_net.seen_queries[0]
    # Synthesis prompt contained REAL retrieved files + Internet snippets
    assert "[SYSTEM INTELLIGENCE FINDINGS]" in captured_prompts[0]
    assert "[INTERNET INTELLIGENCE FINDINGS]" in captured_prompts[0]
    assert "AI Orchestration Best Practices" in captured_prompts[0]


# ---------------------------------------------------------------------------
# 8, 9, 10. VOICE/TYPED PARITY, SECURITY GATEWAY, BACKUP ISOLATION & AGENT
# ---------------------------------------------------------------------------
def test_voice_typed_parity_security_backup_and_agent_preservation(qapp):
    ai_chat, gw, orch, mm = _make_env()

    # CHAT blocks system tools cleanly; Protected backup blocked even in THINK
    mm.set_mode(OperatingMode.CHAT)
    blocked_chat = mm.process_request("Inspect my JARVIS project.")
    assert "CHAT mode" in blocked_chat

    mm.set_mode(OperatingMode.THINK)
    blocked_backup = mm.process_request("Inspect /Users/sohal/Downloads/jarvis_ai_system")
    assert "Protected backup" in blocked_backup

    # Grounding check: if system tool rejected cleanly, synthesis cannot fake retrieved files
    assert orch.last_trace.provider is None

    # Voice + Typed parity through shared ModeManager -> Master
    jarvis = JARVISAISystem.__new__(JARVISAISystem)
    jarvis.logger = logging.getLogger("test_stage15_2_voice")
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

    ai_chat.ai_client.router.ollama_session.post = MagicMock(
        return_value=_make_json_resp(
            200,
            {"model": "qwen3.5:latest", "message": {"role": "assistant", "thinking": "HIDDEN_COT", "content": "Docker helps isolate containers."}, "done": True},
        )
    )
    jarvis._process_voice_command("jarvis explain docker")
    jarvis._speak_and_wait.assert_called_once()
    assert jarvis._speak_and_wait.call_args.args[0] == "Docker helps isolate containers."

    # Agent Mode preserves plan-before-execute & approval workflow
    mm.set_mode(OperatingMode.AGENT)
    plan_reply = mm.process_request("Check workspace logs")
    assert "Permission Required" in plan_reply
    pending_id = orch._agent_pipeline.permissions.latest_pending_plan_id()
    assert pending_id is not None
    verified = mm.process_request(f"approve {pending_id}")
    assert "Verified" in verified
