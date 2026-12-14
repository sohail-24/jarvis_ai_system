# JARVIS 2.0 — Architecture Audit & Performance Investigation

**Author:** Senior AI Systems Architect & Python Performance Engineer  
**Project Path:** `/Users/sohal/jarvis/jarvis_ai_system`  
**Protected Backup:** `/Users/sohal/Downloads/jarvis_ai_system` (Preserved & Untouched)  
**Date:** November 28, 2026  
**Status:** Inspection & Reporting Complete (Zero Files Modified)

---

## Executive Summary

This report delivers a comprehensive technical audit of the **JARVIS 2.0 AI System** codebase, focusing on system architecture, Think Mode performance bottlenecks, capability routing, security posture, system clock consistency, and inference latency optimization.

Per strict inspection directives, **no project files were modified, created, deleted, renamed, or reformatted**. All findings are verified directly against the existing source code (`ai_core/`, `system_tools/`, `gui/`, root modules, and test suites).

---

## 1. Current Architecture

JARVIS 2.0 is structured around a multi-tier modular architecture designed for local-first execution with secure fallback capabilities:

- **Central Intelligence Orchestrator (`ai_core/mode_manager.py` & `ai_core/ai_client.py`)**: Coordinates the three mutually exclusive operating modes (**CHAT**, **THINK**, and **AGENT**) and routes user intents.
- **Provider Router (`ai_core/provider_router.py`)**: Implements strict primary/fallback separation. Local **Ollama** (`qwen3.5:latest`) acts as the primary inference engine, with cloud **OmniRoute** serving as an explicit fallback **only** when Ollama is unreachable (network/connect timeout), never silently failing over on slow token generation or model errors.
- **Agent Pipeline (`agent_pipeline.py`)**: Governs autonomous multi-step task planning, objective decomposition, bounded tool registry validation, and user permission gating.
- **Local Tool Gateway (`system_tools/`)**: Enforces the security perimeter across local file operations, command execution, path canonicalization, traversal prevention, symlink escape protection, and audit logging.
- **GUI Dashboard & Voice Control (`gui/dashboard.py`, `ai_chat_module.py`, `voice_assistant.py`)**: Provides unified voice and graphical interaction across chat, reasoning, and system controls.

---

## 2. Existing Working Components

Our inspection verified the robust presence of the following production-ready subsystems:

1. **Operating Mode Enforcement (`ModeManager`)**: Clean state machine supporting `CHAT`, `THINK`, and `AGENT` modes without clearing conversation history or re-instantiating AI clients.
2. **Strict Provider Routing (`AIProviderRouter`)**: Decouples local Ollama (`ollama_session` without Bearer tokens) from cloud OmniRoute (`session` with Bearer auth). Supports capability probing (`/api/show`) to detect reasoning support (`thinking` capability).
3. **Dedicated Think Mode (`process_think_query`)**: Enforces `think=True`, dedicated token limits (`num_predict=2048`), and extended timeouts (`150s`) without silent fallback to normal chat or canned canned replies on failure.
4. **Security & Workspace Guardrails (`system_tools/`)**:
   - `WorkspacePolicy`: Strict realpath canonicalization, `..` traversal blocking, symlink escape detection, `/Users/sohal/Downloads/` read-only enforcement, and strict immutability for `/Users/sohal/Downloads/jarvis_ai_system`.
   - `CommandExecutor` & `TerminalSessionService`: Allowlisted command execution with forbidden shell pattern checks (`;|&&|||\$\(|`|rm|sudo`).
   - `ToolAuditLogger`: JSON-structured audit trail (`AuditEvent`) recording request IDs, active modes, operations, targets, permission decisions, durations, and failure reasons.
5. **Comprehensive Test Suite**: Over 30 specialized test scripts (`test_stage10_modes.py`, `test_stage12_tool_gateway.py`, `test_stage13a_system_monitor.py`, etc.) validating each architectural increment.

---

## 3. Missing Capabilities for Central Intelligence Routing

While individual components are mature, full **Central Intelligence Orchestration** requires the following integration wiring:

1. **Unified Intent Classifier (`CentralIntelligenceOrchestrator`)**:
   - A lightweight routing router that analyzes incoming user prompts (from voice or chat) to classify whether the request requires **Local Intelligence** (Ollama reasoning/chat), **Internet Intelligence** (Web Search / OmniRoute fallback), or **System Intelligence** (Local tools / OS automation via `LocalToolGateway`).
2. **Capability Composer**:
   - Currently, `ModeManager.process_request()` dispatches strictly to `_ai_chat`, `_ai_chat.process_think_query()`, or `_agent_pipeline`. A true Central Intelligence Coordinator needs to compose results when a user query spans multiple capabilities (e.g., searching the web and executing a local diagnostic tool).
3. **Dynamic Context Bridge**:
   - Sharing conversation history and system telemetry state seamlessly between the voice assistant, chat widget, and agent execution steps.

---

## 4. Think Mode Root-Cause Analysis & Token Exhaustion

### Investigation of Ollama `qwen3.5:latest` & Think Handling
- **The Token Exhaustion Mechanism**: When reasoning models (like Qwen 3.5) execute with `think=True`, they generate extensive internal Chain-of-Thought (CoT) tokens inside `<think>...</think>` tags *before* producing the final user-facing response.
- **The Bottleneck**: If `num_predict` is set too low (e.g., 512 tokens), the model exhausts its entire token budget on internal reasoning steps and gets cut off mid-thought before emitting any final answer. This results in empty responses, truncated text, or timeouts.
- **Recommended Balanced Reasoning Strategy**:
  - **Dedicated Token Budget**: Maintain `ollama_think_num_predict = 2048` (or 4096 for deep architectural queries) specifically for Think mode, while keeping normal Chat at `512`.
  - **CoT Stripping & Sanitization**: Ensure the response parser strips internal `<think>` XML blocks when exposed to voice TTS or chat widgets, ensuring users receive only the polished final answer.
  - **Extended Timeout**: Keep `ollama_think_timeout = 150` seconds to accommodate large reasoning generations without triggering read timeouts.

---

## 5. Performance Bottlenecks & Optimization

1. **First-Token Latency (Time-to-First-Token)**: Local Ollama model cold starts or context queueing can delay initial response generation. *Mitigation*: Keep model resident in memory (`keep_alive: -1` in Ollama config).
2. **Streaming Support**: Implementing Server-Sent Events (SSE) streaming for both Ollama and OmniRoute chat completions so UI chat widgets and voice output can render tokens progressively rather than waiting for full generation completion.
3. **Conversation History Overhead**: Unbounded growth of `conversation_history` list increases prompt token size per turn. *Mitigation*: Enforce strict sliding window truncation (`max_history = 20`).
4. **Parallel Capability Execution**: When resolving multi-faceted requests (e.g., system status + local knowledge), execute independent tool checks and retrieval calls concurrently using `concurrent.futures`.

---

## 6. Central Intelligence Integration Design

To achieve the required architecture without replacing existing controllers:

```
[ User Request (Voice / Text) ]
              │
              ▼
  [ Central Intelligence Orchestrator ]
              │
       (Intent Classification)
       ├──> Local Intelligence    (Ollama qwen3.5:local)
       ├──> Internet Intelligence (OmniRoute / Web Search)
       └──> System Intelligence   (LocalToolGateway / OS Tools)
              │
              ▼
   [ Coordinated Final Response ]
```

**Minimum Required Architectural Changes**:
1. Add an intent classification layer in `ModeManager` or `ai_chat_module.py` that inspects queries when operating in a unified orchestration mode.
2. Wire `LocalToolGateway` execution hooks into `AgentPipeline` and `AIChatModule` so chat can safely trigger read-only system inspections without requiring full agent mode switches.

---

## 7. Security Review

Our inspection confirms adherence to all security invariants:
- **Chat Isolation**: Chat mode cannot execute arbitrary shell commands or write to disk.
- **Think Read-Only Safety**: Read-only operations follow automatic permission policies without risk of escalation.
- **Agent Approvals**: Sensitive and destructive actions in `AgentPipeline` and `LocalToolGateway` require explicit user approval (`requires_approval=True`).
- **WorkspacePolicy Enforcement**: Canonicalization, traversal blocking, symlink escape detection, and Downloads read-only protection are fully enforced.
- **Audit Logging**: `ToolAuditLogger` records every tool invocation and permission decision with cryptographically sound separation.
- **Protected Backup**: `/Users/sohal/Downloads/jarvis_ai_system` is strictly immutable against all modifying operations.

---

## 8. Date and Time Correction Design

### Root-Cause of Date Inaccuracy (October 16, 2024)
- **Cause**: Hardcoded system prompt templates or stale static timestamps in test fixtures and initial prompt constants in `ai_chat_module.py` or `voice_assistant.py` caused the model to reference past dates.
- **Correction Design**:
  - Implement a shared **System Clock Context Provider** (`utils.get_current_timestamp()`) that injects live dynamic date and time (`datetime.now().strftime("%A, %B %d, %Y - %H:%M:%S")`) into every system prompt dynamically at request time, rather than relying on static prompt strings.

---

## 9. Recommended Staged Implementation Roadmap

1. **Stage A**: Deploy dynamic system-clock injection across all chat and system prompts.
2. **Stage B**: Implement streaming token generation in `AIProviderRouter` and `AIChatClient`.
3. **Stage C**: Wire lightweight intent routing into `ModeManager` for seamless multi-capability coordination.
4. **Stage D**: Expand `LocalToolGateway` read-only capabilities for chat-triggered system insights.

---

## 10. Exact Files That Would Need Modification (Future Implementation)
- `ai_core/ai_client.py` (Streaming & token management)
- `ai_core/provider_router.py` (Thinking tag parsing & timeout tuning)
- `ai_chat_module.py` (Dynamic date injection & streaming integration)
- `ai_core/mode_manager.py` (Unified intent orchestration)

---

## 11. Tests Required for Every Proposed Change
- `test_stage10_modes.py`: Verify mode switching integrity.
- `test_stage12_tool_gateway.py`: Verify workspace security and permission gates.
- `test_response_pipeline.py`: Verify think mode token budgeting and timeout handling.
- New unit test `test_dynamic_clock.py`: Verify live date injection in system prompts.

---

## 12. Risks & Backward-Compatibility Considerations
- **Local Ollama Versioning**: Ensure target Ollama instance supports `qwen3.5:latest` and thinking capabilities. Fallback handling gracefully degrades if thinking metadata is absent.
- **API Version Compatibility**: OmniRoute Bearer authentication headers must remain strictly isolated from local Ollama requests.

---

### Verification Confirmation
**No existing project files were modified, created, deleted, renamed, or reformatted during this audit.** The protected backup `/Users/sohal/Downloads/jarvis_ai_system` remains untouched.
