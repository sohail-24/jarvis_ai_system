# JARVIS 2.0 — Stage 14 Implementation Report
## Think Engine & Performance Upgrade

**Project:** JARVIS 2.0 — Local AI Operating Assistant  
**Workspace:** `/Users/sohal/jarvis/jarvis_ai_system`  
**Environment:** `venv311_jarvis` (Python 3.11.15, macOS, Apple Silicon M3 Pro, Ollama 0.30.10)  
**Timezone Anchor:** `Asia/Kolkata` (IST, offline host clock)  
**Regression Test Result:** **182 passed, 0 failed** (`QT_QPA_PLATFORM=offscreen venv311_jarvis/bin/python -m pytest -v`)

---

## 1. Executive Summary

Stage 14 upgrades JARVIS 2.0's inference reliability, latency visibility, reasoning-budget management, real-time streaming responsiveness, offline clock accuracy, and bounded conversation context while preserving:
- `qwen3.5:latest` as primary model and OmniRoute as strict availability-only fallback
- Independent `CHAT`, `THINK`, and `AGENT` operating modes via `ModeManager`
- Stage 12 `LocalToolGateway` security policies and Stage 13D Qt dashboard layout

### Root Causes Identified & Resolved
1. **Think Token Budget Exhaustion in `qwen3.5:latest`**: Live benchmarking showed Ollama applies `num_predict` across `thinking` + `content` combined. At `512` and `1024` tokens, even a simple reasoning prompt spent 100% of tokens inside internal `thinking` (`0` final `content` characters, `done_reason="length"`). Complex multi-step architectural prompts exhausted even `2048` tokens (`9151` thinking chars, `0` answer chars).
2. **Stale Training-Cutoff Dates & Time Hallucinations**: `AIChatModule` (`process_query`, `process_think_query`, `ask_with_history`) omitted live system clock context from system prompts, allowing the LLM or stale conversation history to output outdated dates (such as October 2024).
3. **Lack of End-to-End Incremental Streaming Telemetry**: `AIProviderRouter._call_ollama()`, `AIChatClient._chat_omniroute()`, and `ChatPanel` waited for blocking full JSON responses without separating `thinking` vs `content` phase durations or TTFT.
4. **Unbounded Prompt History Characters**: `conversation_history` checked only message count (`max_history = 20`), risking prompt-evaluation bloat from large multi-turn outputs.

---

## 2. Live Benchmark Measurements (Apple Silicon M3 Pro + Ollama)

All timings below were directly measured against local Ollama (`http://localhost:11434`).

### 2.1 `keep_alive` Cold Load vs. Warm Residency (`qwen3.5:latest`, `think=False`, `num_predict=128`)

| State | `keep_alive` | Load Duration | Prompt Eval | TTFT (Answer) | Eval Duration | Total Wall Time | Tokens |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Cold (unloaded) | `"5m"` | `4.650s` | `0.285s` | `4.957s` | `6.024s` | `10.974s` | 128 |
| Warm (resident) | `"5m"` | `0.192s` | `0.271s` | `0.509s` | `5.983s` | `6.491s` | 128 |

Keeping `qwen3.5:latest` warm with `keep_alive="5m"` eliminated **4.458s** of model reload latency and improved time-to-first-token by **9.74x** (`4.957s` -> `0.509s`) without permanently pinning memory when idle (`5.65 GB` active VRAM footprint, releasing automatically after 5 minutes of inactivity).

### 2.2 `qwen3.5:latest` Think Token Budget Sweep (`think=True`)

| Case | `num_predict` | Load | TTFT (Answer) | Thinking Phase | Answer Phase | Total Time | Eval Tokens | Thinking Chars | Answer Chars | `done_reason` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| `simple_think` (pre-upgrade) | 512 | 0.186s | N/A | 23.962s | 0.0s | 24.563s | 512 | 2269 | **0** | `length` (exhausted) |
| `simple_think` (pre-upgrade) | 1024 | 0.186s | N/A | 47.705s | 0.0s | 48.052s | 1024 | 4852 | **0** | `length` (exhausted) |
| `simple_think` (pre-upgrade) | 1536 | 0.184s | 70.734s | 70.385s | 1.396s | 72.130s | 1536 | 6993 | 160 | `length` (partial) |
| `simple_think` (pre-upgrade) | 2048 | 0.190s | 46.165s | 45.823s | 4.204s | 50.369s | 1069 | 4658 | **533** | `stop` (complete) |
| `complex_think` (pre-upgrade) | 512 | 0.188s | N/A | 23.870s | 0.0s | 24.595s | 512 | 2323 | **0** | `length` (exhausted) |
| `complex_think` (pre-upgrade) | 1024 | 0.194s | N/A | 48.261s | 0.0s | 48.607s | 1024 | 4506 | **0** | `length` (exhausted) |
| `complex_think` (pre-upgrade) | 1536 | 0.208s | N/A | 72.472s | 0.0s | 72.832s | 1536 | 6829 | **0** | `length` (exhausted) |
| `complex_think` (pre-upgrade) | 2048 | 0.192s | N/A | 96.823s | 0.0s | 97.181s | 2048 | 9151 | **0** | `length` (exhausted) |
| **Post-upgrade `deep` Raft vs Paxos (`stream=True`)** | **3584** | **0.187s** | **84.702s** | **83.337s** | **3.313s** | **88.015s** | **1831** | **8891** | **452** | **`stop` (complete)** |

Note: In Category 4 (`"Compare Raft and Paxos leader election safety guarantees concisely."`), pre-upgrade `qwen3.5:latest` at `1536` tokens exhausted its budget (`7472` thinking chars, `0` answer chars, `72.912s`), whereas Stage 14 dynamically selected `effort="deep"` (`3584` tokens, `180s` timeout), streamed `70` content chunks cleanly after thinking completed, and produced a `452`-character answer with `done_reason="stop"`.

### 2.3 Installed Model Comparison Across 4 Task Categories

| Model | VRAM Size | `1_simple` (`num_predict=150`) | `2_technical` (`num_predict=300`) | `3_devops` (`num_predict=300`) | `4_complex_reasoning` (`think=True`, `1536` / `400` no-think) | Clean `think=False` CoT Separation |
| :--- | ---: | :--- | :--- | :--- | :--- | :--- |
| `qwen3.5:latest` (Primary) | 5.65 GB | 3.100s (TTFT 0.483s, `stop`) | 14.540s (TTFT 0.488s) | 14.712s (TTFT 0.597s) | `1536` exhausted -> **88.015s (`stop` at `deep=3584`)** | **Yes** (clean direct answers) |
| `qwen3:4b` | 3.17 GB | 3.553s (TTFT 0.194s) | 6.887s (TTFT 0.199s) | 7.015s (TTFT 0.248s) | 15.342s (`stop`, 663 tok) | No (leaks reasoning text in `content` even with `think=False`) |
| `devops-qwen:v1` | 3.86 GB | 3.505s (TTFT 0.195s) | 7.026s (TTFT 0.202s) | 7.065s (TTFT 0.249s) | 16.283s (`stop`, 707 tok) | No (leaks `"Step 1: Recall..."` prose when `think=False`) |
| `llama3.2:latest` | 2.55 GB | 1.853s (TTFT 0.183s, `stop`) | 5.615s (TTFT 0.189s) | 5.604s (TTFT 0.192s) | 4.175s (`think=False`, no `thinking` capability) | No `thinking` capability (`['completion', 'tools']`) |

**Model Selection Decision:** Keep `qwen3.5:latest` as JARVIS primary model (`DEFAULT_OLLAMA_MODEL`), keep `devops-qwen:v1` as specialized DevOps category option, and keep `OmniRoute` as availability-only fallback. Unlike `qwen3:4b` and `devops-qwen:v1`, `qwen3.5:latest` respects `think=False` cleanly in CHAT mode without exposing raw chain-of-thought prose to TTS or users.

---

## 3. Implemented Architecture Upgrades

### A. Think Engine & Exhaustion Recovery (`ai_core/provider_router.py`, `ai_chat_module.py`)
- Strictly isolates `message.thinking` from `message.content` across both NDJSON streaming and non-streaming responses (`thinking` is never sent to UI stream callbacks, chat history, or TTS).
- Prompts THINK mode with concise internal-reasoning guidance so token budget remains for the final answer.
- When `require_thinking=True` encounters `done_reason == "length"` with empty `content` at a sub-ceiling effort (`quick` or `balanced`), `AIChatModule.process_think_query()` performs **one bounded THINK-mode recovery attempt** (`think=True`, escalated token cap, concise answer hint). If exhaustion persists at the ceiling, it sets `last_think_error` and returns an explicit `Think mode error:` — never falling back silently to CHAT mode and never leaking internal thoughts.

### B. Adaptive Think Effort (`ai_core/provider_router.py`, `ai_core/mode_manager.py`, `utils.py`)
- Added deterministic zero-extra-LLM classification (`AIProviderRouter.classify_think_effort()`) and budget resolution (`AIProviderRouter.resolve_think_budget()`):
  - `quick`: `1536` tokens, `150s` timeout (for explicit `effort="quick"` / Stage 15 sub-tasks)
  - `balanced`: `2048` tokens, `150s` timeout (default baseline for standard Think prompts)
  - `deep`: `3584` tokens, `180s` timeout (for architectural/comparative/multi-step prompts or explicit `effort="deep"`)
- Added `think_effort` optional parameter to `ModeManager.process_request()` and `effort` to `AIChatModule.process_think_query()`, keeping the dashboard `THINK` button and active `ModeManager` mode unchanged.

### C. End-to-End Streaming & Telemetry (`ai_core/provider_router.py`, `ai_core/ai_client.py`, `gui/chat_widget.py`)
- Implemented Ollama NDJSON line streaming (`_consume_ollama_stream`) and OmniRoute SSE line streaming (`_chat_omniroute`) gated cleanly on `stream=True` / `stream_callback`, with transparent JSON fallback for synchronous callers and unit-test response mocks.
- Added fine-grained timing telemetry in `AIProviderRouter.last_metrics`: `ttft_s`, `first_chunk_s`, `thinking_duration_s`, `answer_duration_s`, `load_duration_s`, `prompt_eval_duration_s`, `eval_duration_s`, `wall_duration_s`, `total_duration_s`, `prompt_tokens`, `generated_tokens`, `thinking_chars`, `answer_chars`, `done_reason`, `keep_alive`, and `streamed`.
- Live streaming test (`explain docker layers concisely in 2 sentences.`): delivered `57` chunks (`356` chars) with `think=False` in `7.551s`.
- Live `ChatPanel` streaming (`gui/chat_widget.py`): `_ai_stream_chunk` queued signal updates `ChatMessageBubble.set_text()` on the Qt main thread without creating duplicate bubbles, while voice commands continue receiving only the finalized response string before TTS.

### D. `keep_alive` Strategy (`utils.py`, `ai_core/provider_router.py`, `ai_core/ai_client.py`)
- Configured `Config.ollama_keep_alive = "5m"` (overridable via `OLLAMA_KEEP_ALIVE` or router/client args) and passed `keep_alive` in Ollama payloads cleanly.

### E. Authoritative Offline System Clock (`ai_core/clock_context.py`, `ai_chat_module.py`)
- Added `ai_core/clock_context.py` using `zoneinfo.ZoneInfo("Asia/Kolkata")` and word-boundary intent detection (`format_datetime_answer`, `get_system_clock_snapshot`, `build_clock_context_instruction`).
- Injected live `Asia/Kolkata` date, weekday, time, and stale-history override instructions into `process_query`, `process_think_query`, and `ask_with_history`, and answered explicit clock queries deterministically offline for both voice and typed inputs.
- Live verification with poisoned 2024 history confirmed:
  - Typed (`CHAT`): `"Today's date is Saturday, November 28, 2026."`
  - Voice (`CHAT`): `"The current time is 01:34 PM IST (Asia/Kolkata)."`
  - Poisoned History (`THINK`): `"Today's real date is Saturday, November 28th, 2026 in the Asia/Kolkata timezone (IST)."`

### F. Bounded Conversation History (`ai_core/history_manager.py`, `ai_chat_module.py`)
- Added `select_bounded_history()` and `trim_history_store()` enforcing both entry-count (`max_turns`) and character budget (`max_chars`) limits across Chat (`16` turns / `6000` chars) and Think (`10` turns / `4000` chars), trimming oversized single entries gracefully without dropping the active query or clearing history on mode switches.

---

## 4. Files Added & Updated

- Added `/Users/sohal/jarvis/jarvis_ai_system/ai_core/clock_context.py`
- Added `/Users/sohal/jarvis/jarvis_ai_system/ai_core/history_manager.py`
- Added `/Users/sohal/jarvis/jarvis_ai_system/test_stage14_think_performance.py`
- Added `/Users/sohal/jarvis/jarvis_ai_system/docs/JARVIS_2.0_STAGE14_IMPLEMENTATION_REPORT.md`
- Modified `/Users/sohal/jarvis/jarvis_ai_system/ai_core/__init__.py`
- Modified `/Users/sohal/jarvis/jarvis_ai_system/ai_core/provider_router.py`
- Modified `/Users/sohal/jarvis/jarvis_ai_system/ai_core/ai_client.py`
- Modified `/Users/sohal/jarvis/jarvis_ai_system/ai_core/mode_manager.py`
- Modified `/Users/sohal/jarvis/jarvis_ai_system/ai_chat_module.py`
- Modified `/Users/sohal/jarvis/jarvis_ai_system/gui/chat_widget.py`
- Modified `/Users/sohal/jarvis/jarvis_ai_system/utils.py`

*(Verified `/Users/sohal/Downloads/jarvis_ai_system` untouched.)*

---

## 5. Verification Results

- `QT_QPA_PLATFORM=offscreen venv311_jarvis/bin/python -m pytest test_stage14_think_performance.py -v`: **8 passed in 0.65s**
- `QT_QPA_PLATFORM=offscreen venv311_jarvis/bin/python -m pytest -v`: **182 passed in 28.40s (0 failed)**
- Live Ollama verification (`verify_stage14_live.py` with live `qwen3.5:latest`): offline clock parity, streamed CHAT (`57` chunks), streamed deep THINK (`70` chunks, `done_reason="stop"`, `0` CoT leakage), and THINK live-date accuracy under 2024 poisoned history all succeeded (`exit code 0`).
