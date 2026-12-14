#!/usr/bin/env python3
"""
AI Provider Router - JARVIS AI Brain
====================================
Routes AI chat requests to local Ollama (PRIMARY) with explicit fallback
to OmniRoute ONLY when Ollama is unavailable.
"""

import json
import logging
import os
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import requests


class OllamaUnavailableError(Exception):
    """Raised strictly when the local Ollama service cannot be reached."""


def _parse_bool_env(value: Optional[str], default: bool) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in ("1", "true", "yes", "on"):
        return True
    if normalized in ("0", "false", "no", "off"):
        return False
    return default


def _parse_int_env(value: Optional[str], default: int) -> int:
    if value is None:
        return default
    try:
        parsed = int(value.strip())
        return parsed if parsed > 0 else default
    except (ValueError, TypeError):
        return default


class AIProviderRouter:
    """
    Routes chat requests between local Ollama (primary) and OmniRoute (fallback).

    Fallback happens ONLY when Ollama cannot be reached / is unavailable, never
    silently on slow responses (ReadTimeout) or model/API payload errors.
    """

    DEFAULT_OLLAMA_URL = "http://localhost:11434"
    DEFAULT_OLLAMA_MODEL = "qwen3.5:latest"
    DEFAULT_DEVOPS_MODEL = "devops-qwen:v1"
    DEFAULT_OLLAMA_THINK = False
    DEFAULT_NUM_PREDICT = 512
    DEFAULT_THINK_NUM_PREDICT = 2048
    DEFAULT_THINK_QUICK_NUM_PREDICT = 1536
    DEFAULT_THINK_BALANCED_NUM_PREDICT = 2048
    DEFAULT_THINK_DEEP_NUM_PREDICT = 3584
    DEFAULT_THINK_TIMEOUT = 150
    DEFAULT_THINK_DEEP_TIMEOUT = 180
    DEFAULT_KEEP_ALIVE = "5m"
    EFFORT_LEVELS = ("quick", "balanced", "deep")

    _DEEP_EFFORT_CUES = (
        "architecture",
        "architect",
        "migration strategy",
        "zero-downtime",
        "zero downtime",
        "sharded",
        "distributed",
        "trade-off",
        "tradeoff",
        "comprehensive",
        "end-to-end",
        "step by step",
        "step-by-step",
        "design a ",
        "design an ",
        "compare ",
        "root cause",
        "prove ",
        "formal proof",
        "multi-region",
        "failure modes",
        "rollback",
    )
    _QUICK_EFFORT_CUES = (
        "quick ",
        "briefly",
        "in short",
        "tl;dr",
        "tldr",
        "one sentence",
        "one line",
        "short answer",
        "concise",
    )

    def __init__(
        self,
        ollama_base_url: Optional[str] = None,
        ollama_model: Optional[str] = None,
        model_config: Optional[Dict[str, str]] = None,
        ollama_think: Optional[bool] = None,
        num_predict: Optional[int] = None,
        think_num_predict: Optional[int] = None,
        think_timeout: Optional[int] = None,
        think_quick_num_predict: Optional[int] = None,
        think_deep_num_predict: Optional[int] = None,
        think_deep_timeout: Optional[int] = None,
        keep_alive: Optional[Any] = None,
        timeout: int = 30,
        connect_timeout: float = 3.0,
        logger: Optional[logging.Logger] = None,
    ):
        self.ollama_base_url = (
            ollama_base_url
            or os.getenv("OLLAMA_BASE_URL")
            or self.DEFAULT_OLLAMA_URL
        ).rstrip("/")
        self.ollama_model = (
            ollama_model
            or os.getenv("OLLAMA_MODEL")
            or self.DEFAULT_OLLAMA_MODEL
        )
        devops_model = os.getenv("OLLAMA_DEVOPS_MODEL") or self.DEFAULT_DEVOPS_MODEL

        self.model_config: Dict[str, str] = {
            "default": self.ollama_model,
            "general": self.ollama_model,
            "devops": devops_model,
        }
        if model_config:
            self.model_config.update({k: v for k, v in model_config.items() if v})

        if ollama_think is not None:
            self.default_think = bool(ollama_think)
        else:
            self.default_think = _parse_bool_env(
                os.getenv("OLLAMA_THINK"),
                self.DEFAULT_OLLAMA_THINK,
            )

        if num_predict is not None and num_predict > 0:
            self.default_num_predict = int(num_predict)
        else:
            self.default_num_predict = _parse_int_env(
                os.getenv("OLLAMA_NUM_PREDICT"),
                self.DEFAULT_NUM_PREDICT,
            )

        if think_num_predict is not None and think_num_predict > 0:
            self.default_think_num_predict = int(think_num_predict)
        else:
            self.default_think_num_predict = _parse_int_env(
                os.getenv("OLLAMA_THINK_NUM_PREDICT"),
                self.DEFAULT_THINK_NUM_PREDICT,
            )

        if think_timeout is not None and think_timeout > 0:
            self.default_think_timeout = int(think_timeout)
        else:
            self.default_think_timeout = _parse_int_env(
                os.getenv("OLLAMA_THINK_TIMEOUT"),
                self.DEFAULT_THINK_TIMEOUT,
            )

        if think_quick_num_predict is not None and think_quick_num_predict > 0:
            self.default_think_quick_num_predict = int(think_quick_num_predict)
        else:
            self.default_think_quick_num_predict = _parse_int_env(
                os.getenv("OLLAMA_THINK_QUICK_NUM_PREDICT"),
                self.DEFAULT_THINK_QUICK_NUM_PREDICT,
            )

        if think_deep_num_predict is not None and think_deep_num_predict > 0:
            self.default_think_deep_num_predict = int(think_deep_num_predict)
        else:
            self.default_think_deep_num_predict = _parse_int_env(
                os.getenv("OLLAMA_THINK_DEEP_NUM_PREDICT"),
                self.DEFAULT_THINK_DEEP_NUM_PREDICT,
            )

        if think_deep_timeout is not None and think_deep_timeout > 0:
            self.default_think_deep_timeout = int(think_deep_timeout)
        else:
            self.default_think_deep_timeout = _parse_int_env(
                os.getenv("OLLAMA_THINK_DEEP_TIMEOUT"),
                max(self.default_think_timeout, self.DEFAULT_THINK_DEEP_TIMEOUT),
            )

        env_keep_alive = os.getenv("OLLAMA_KEEP_ALIVE")
        if keep_alive is not None:
            self.default_keep_alive = keep_alive
        elif env_keep_alive is not None and env_keep_alive.strip() != "":
            self.default_keep_alive = env_keep_alive.strip()
        else:
            self.default_keep_alive = self.DEFAULT_KEEP_ALIVE

        self.timeout = timeout
        self.connect_timeout = connect_timeout
        self.logger = logger or logging.getLogger("AIProviderRouter")

        # Separate session for local Ollama so external API Bearer tokens are never sent here.
        self.ollama_session = requests.Session()
        self.ollama_session.headers.update({"Content-Type": "application/json"})

        self.model_capabilities: Dict[str, List[str]] = {}
        self._supports_thinking_cache: Dict[str, bool] = {}

        self.last_provider: Optional[str] = None
        self.last_model: Optional[str] = None
        self.last_fallback_reason: Optional[str] = None
        self.last_metrics: Optional[Dict[str, Any]] = None

    def resolve_model(
        self,
        model: Optional[str] = None,
        category: Optional[str] = None,
    ) -> str:
        """Select concrete model ID from explicit model, category mapping, or default."""
        if model:
            return model
        if category and category in self.model_config:
            return self.model_config[category]
        return self.model_config.get("default", self.ollama_model)

    def resolve_thinking(
        self,
        think: Optional[bool] = None,
        model_id: Optional[str] = None,
        require_thinking: bool = False,
    ) -> Optional[bool]:
        """Resolve whether 'think' should be sent for the target model."""
        from .ai_client import APIError

        target_model = model_id or self.ollama_model
        if self._supports_thinking_cache.get(target_model) is False:
            if require_thinking:
                raise APIError(
                    f"Think mode error: model '{target_model}' does not support reasoning/thinking."
                )
            return None
        if require_thinking:
            return True
        if think is not None:
            return bool(think)
        return bool(self.default_think)

    def resolve_num_predict(
        self,
        max_tokens: Optional[int] = None,
        require_thinking: bool = False,
    ) -> Optional[int]:
        """Resolve generation token cap (Think mode uses dedicated larger cap by default)."""
        if max_tokens is not None:
            return int(max_tokens) if int(max_tokens) > 0 else None
        if require_thinking:
            return self.default_think_num_predict if self.default_think_num_predict > 0 else None
        return self.default_num_predict if self.default_num_predict > 0 else None

    @classmethod
    def classify_think_effort(cls, query: str) -> str:
        """
        Deterministically classify reasoning effort ('quick', 'balanced', 'deep')
        using local lexical/structural cues with zero extra model calls.
        """
        text = (query or "").strip()
        lowered = text.lower()
        words = text.split()
        word_count = len(words)

        if any(cue in lowered for cue in cls._DEEP_EFFORT_CUES):
            return "deep"
        if word_count >= 24 or text.count("\n") >= 2 or text.count("?") >= 2:
            return "deep"
        if any(cue in lowered for cue in cls._QUICK_EFFORT_CUES) or (word_count <= 7 and len(text) <= 48):
            return "quick"
        return "balanced"

    def resolve_think_budget(
        self,
        query: str = "",
        effort: Optional[str] = None,
        max_tokens: Optional[int] = None,
        timeout: Optional[int] = None,
    ) -> Tuple[str, int, int]:
        """
        Select `(effort_tier, num_predict, timeout_s)` for THINK queries.

        Explicit `effort` ('quick' | 'balanced' | 'deep') is honored directly for Stage 15+.
        With `effort='auto'`, classifies across all 3 tiers. With `effort=None` (default),
        escalates complex queries to 'deep' while keeping standard queries on 'balanced' (2048).
        """
        normalized = (effort or "").strip().lower()
        if normalized in self.EFFORT_LEVELS:
            tier = normalized
        elif normalized == "auto":
            tier = self.classify_think_effort(query)
        else:
            classified = self.classify_think_effort(query)
            tier = "deep" if classified == "deep" else "balanced"

        budget_map = {
            "quick": self.default_think_quick_num_predict,
            "balanced": self.default_think_num_predict,
            "deep": max(self.default_think_num_predict, self.default_think_deep_num_predict),
        }
        timeout_map = {
            "quick": self.default_think_timeout,
            "balanced": self.default_think_timeout,
            "deep": max(self.default_think_timeout, self.default_think_deep_timeout),
        }

        effective_tokens = int(max_tokens) if (max_tokens is not None and int(max_tokens) > 0) else budget_map[tier]
        effective_timeout = int(timeout) if (timeout is not None and int(timeout) > 0) else timeout_map[tier]
        return tier, effective_tokens, effective_timeout

    def _request_timeout(self, timeout_override: Optional[int] = None):
        effective = timeout_override if (timeout_override is not None and timeout_override > 0) else self.timeout
        if isinstance(effective, tuple):
            return effective
        read_timeout = max(1.0, float(effective))
        return (min(float(self.connect_timeout), read_timeout), read_timeout)

    def is_ollama_available(self, timeout: float = 1.5) -> bool:
        """Probe whether local Ollama responds on /api/tags."""
        try:
            resp = self.ollama_session.get(
                f"{self.ollama_base_url}/api/tags",
                timeout=timeout,
            )
            return resp.status_code == 200
        except requests.exceptions.RequestException:
            return False

    def probe_model_capabilities(
        self,
        model_id: Optional[str] = None,
        timeout: float = 1.5,
    ) -> List[str]:
        """Query Ollama /api/show to discover actual model capabilities (e.g. 'thinking')."""
        target = model_id or self.ollama_model
        try:
            resp = self.ollama_session.post(
                f"{self.ollama_base_url}/api/show",
                json={"model": target},
                timeout=timeout,
            )
            if resp.status_code == 200:
                data = resp.json()
                caps = data.get("capabilities", []) if isinstance(data, dict) else []
                if isinstance(caps, list):
                    self.model_capabilities[target] = list(caps)
                    self._supports_thinking_cache[target] = "thinking" in caps
                    return list(caps)
        except requests.exceptions.RequestException:
            pass
        return self.model_capabilities.get(target, [])

    @staticmethod
    def _ns_to_seconds(ns_value: Any) -> Optional[float]:
        if isinstance(ns_value, (int, float)) and ns_value >= 0:
            return round(float(ns_value) / 1e9, 3)
        return None

    def _post_ollama(
        self,
        endpoint: str,
        payload: Dict[str, Any],
        timeout_override: Optional[int] = None,
        stream: bool = False,
    ):
        from .ai_client import APIError

        req_timeout = self._request_timeout(timeout_override=timeout_override)
        try:
            if stream:
                return self.ollama_session.post(
                    endpoint,
                    json=payload,
                    timeout=req_timeout,
                    stream=True,
                )
            return self.ollama_session.post(
                endpoint,
                json=payload,
                timeout=req_timeout,
            )
        except (requests.exceptions.ConnectTimeout, requests.exceptions.ConnectionError) as e:
            raise OllamaUnavailableError(f"Cannot reach Ollama at {endpoint}: {e}") from e
        except requests.exceptions.Timeout as e:
            # Slow generation after connecting is NOT unavailability; never silently fail over.
            effective_s = req_timeout[1] if isinstance(req_timeout, tuple) else req_timeout
            raise APIError(f"Ollama request timed out after {effective_s}s: {e}") from e
        except requests.exceptions.RequestException as e:
            raise APIError(f"Ollama transport error: {e}") from e

    def _consume_ollama_stream(
        self,
        response: Any,
        wall_start: float,
        stream_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[str], None]] = None,
    ) -> Tuple[Optional[Dict[str, Any]], str, str, Dict[str, Optional[float]]]:
        """Parse Ollama NDJSON stream, strictly isolating thinking from user-visible content."""
        from .ai_client import APIError

        first_chunk_t: Optional[float] = None
        first_thinking_t: Optional[float] = None
        last_thinking_t: Optional[float] = None
        first_answer_t: Optional[float] = None
        thinking_parts: List[str] = []
        answer_parts: List[str] = []
        thinking_steps = 0
        last_progress_t = 0.0
        sent_answer_progress = False
        role = "assistant"
        final_data: Optional[Dict[str, Any]] = None
        saw_lines = False

        try:
            iter_lines = getattr(response, "iter_lines", None)
            if callable(iter_lines):
                for raw_line in iter_lines(decode_unicode=True):
                    if not raw_line:
                        continue
                    if isinstance(raw_line, bytes):
                        raw_line = raw_line.decode("utf-8", errors="replace")
                    if not isinstance(raw_line, str):
                        continue
                    line = raw_line.strip()
                    if not line:
                        continue
                    saw_lines = True
                    try:
                        chunk = json.loads(line)
                    except ValueError as e:
                        raise APIError(f"Invalid NDJSON stream chunk from Ollama: {e}") from e
                    if not isinstance(chunk, dict):
                        continue
                    if chunk.get("error"):
                        raise APIError(
                            f"Ollama error: {chunk['error']}",
                            response_text=str(chunk["error"]),
                        )

                    now = time.monotonic()
                    if first_chunk_t is None:
                        first_chunk_t = now

                    msg = chunk.get("message") or {}
                    if isinstance(msg, dict):
                        if msg.get("role"):
                            role = msg["role"]
                        t_delta = msg.get("thinking") or ""
                        c_delta = msg.get("content") or ""
                        if t_delta:
                            if first_thinking_t is None:
                                first_thinking_t = now
                            last_thinking_t = now
                            thinking_steps += 1
                            thinking_parts.append(str(t_delta))
                            if progress_callback is not None and (
                                thinking_steps == 1 or (now - last_progress_t) >= 1.5
                            ):
                                last_progress_t = now
                                try:
                                    progress_callback(f"REASONING IN PROGRESS ({thinking_steps} steps)")
                                except Exception:
                                    pass
                        if c_delta:
                            if first_answer_t is None:
                                first_answer_t = now
                            if progress_callback is not None and not sent_answer_progress:
                                sent_answer_progress = True
                                try:
                                    progress_callback("GENERATING FINAL ANSWER")
                                except Exception:
                                    pass
                            c_str = str(c_delta)
                            answer_parts.append(c_str)
                            if stream_callback is not None:
                                try:
                                    stream_callback(c_str)
                                except Exception as cb_err:
                                    self.logger.debug(f"Stream callback error ignored: {cb_err}")

                    if chunk.get("done"):
                        final_data = chunk
                        break
        finally:
            close_fn = getattr(response, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass

        if not saw_lines:
            return None, "", "", {}

        wall_end = time.monotonic()
        data = final_data or {}
        if "message" not in data or not isinstance(data.get("message"), dict):
            data = dict(data)
            data["message"] = {"role": role, "content": "".join(answer_parts)}
        else:
            data = dict(data)
            data["message"] = dict(data["message"])
            if not data["message"].get("content") and answer_parts:
                data["message"]["content"] = "".join(answer_parts)

        timing = {
            "first_chunk_s": round(first_chunk_t - wall_start, 3) if first_chunk_t is not None else None,
            "ttft_s": round(first_answer_t - wall_start, 3) if first_answer_t is not None else None,
            "thinking_duration_s": (
                round(((first_answer_t or last_thinking_t) - first_thinking_t), 3)
                if first_thinking_t is not None
                else 0.0
            ),
            "answer_duration_s": (
                round(wall_end - first_answer_t, 3)
                if first_answer_t is not None
                else 0.0
            ),
        }
        return data, "".join(thinking_parts), "".join(answer_parts), timing

    def _call_ollama(
        self,
        messages: List[Dict[str, str]],
        model_id: str,
        max_tokens: Optional[int] = None,
        temperature: float = 0.7,
        stream: bool = False,
        think: Optional[bool] = None,
        timeout_override: Optional[int] = None,
        require_thinking: bool = False,
        stream_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[str], None]] = None,
        keep_alive: Optional[Any] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """Send chat request to Ollama /api/chat and normalize to choices schema."""
        from .ai_client import APIError

        endpoint = f"{self.ollama_base_url}/api/chat"
        options: Dict[str, Any] = {"temperature": temperature}
        effective_num_predict = self.resolve_num_predict(
            max_tokens=max_tokens,
            require_thinking=require_thinking,
        )
        if effective_num_predict is not None:
            options["num_predict"] = effective_num_predict

        effective_think = self.resolve_thinking(
            think=think,
            model_id=model_id,
            require_thinking=require_thinking,
        )
        effective_timeout = timeout_override or (
            self.default_think_timeout if require_thinking else self.timeout
        )
        effective_stream = bool(stream or stream_callback is not None or progress_callback is not None)
        effective_keep_alive = kwargs.pop("keep_alive", None)
        if effective_keep_alive is None:
            effective_keep_alive = keep_alive if keep_alive is not None else self.default_keep_alive

        payload: Dict[str, Any] = {
            "model": model_id,
            "messages": messages,
            "stream": effective_stream,
            "options": options,
        }
        if effective_keep_alive is not None and str(effective_keep_alive).strip() != "":
            payload["keep_alive"] = effective_keep_alive
        if effective_think is not None:
            payload["think"] = effective_think
        payload.update(kwargs)

        wall_start = time.monotonic()
        response = self._post_ollama(
            endpoint,
            payload,
            timeout_override=effective_timeout,
            stream=effective_stream,
        )

        # If model does not support 'think': fail explicitly in Think mode, retry cleanly in Chat mode.
        if response.status_code == 400 and "think" in payload:
            err_lower = (response.text or "").lower()
            try:
                err_lower = str(response.json().get("error", err_lower)).lower()
            except Exception:
                pass
            if "think" in err_lower or "not support" in err_lower:
                self._supports_thinking_cache[model_id] = False
                if require_thinking:
                    raise APIError(
                        f"Think mode error: model '{model_id}' rejected thinking mode ({err_lower}).",
                        status_code=400,
                        response_text=err_lower,
                    )
                self.logger.warning(
                    f"Model {model_id} does not support 'think' parameter; caching capability and retrying without it"
                )
                effective_think = None
                payload = dict(payload)
                payload.pop("think", None)
                response = self._post_ollama(
                    endpoint,
                    payload,
                    timeout_override=effective_timeout,
                    stream=effective_stream,
                )

        if response.status_code == 503:
            raise OllamaUnavailableError(
                f"Ollama service unavailable (HTTP 503): {response.text or 'Service Unavailable'}"
            )

        if response.status_code != 200:
            err_msg = response.text or f"HTTP {response.status_code}"
            try:
                err_json = response.json()
                err_msg = err_json.get("error", err_msg)
            except Exception:
                pass
            raise APIError(
                f"Ollama API error ({response.status_code}): {err_msg}",
                status_code=response.status_code,
                response_text=err_msg,
            )

        stream_timing: Dict[str, Optional[float]] = {}
        thinking_text = ""
        content = ""
        data: Optional[Dict[str, Any]] = None

        if effective_stream:
            data, thinking_text, content, stream_timing = self._consume_ollama_stream(
                response=response,
                wall_start=wall_start,
                stream_callback=stream_callback,
                progress_callback=progress_callback,
            )

        if data is None:
            try:
                data = response.json()
            except Exception as e:
                raise APIError(f"Invalid JSON response from Ollama: {e}") from e

            if isinstance(data, dict) and data.get("error"):
                raise APIError(f"Ollama error: {data['error']}", response_text=str(data["error"]))

            message = data.get("message") if isinstance(data, dict) else None
            if not isinstance(message, dict) or "content" not in message:
                raise APIError(f"Unexpected Ollama response format: {data}")

            thinking_text = message.get("thinking") or ""
            content = message.get("content", "")
            if effective_stream and stream_callback is not None and str(content):
                try:
                    stream_callback(str(content))
                except Exception as cb_err:
                    self.logger.debug(f"Fallback stream callback error ignored: {cb_err}")
        else:
            message = data.get("message") or {"role": "assistant", "content": content}

        wall_seconds = round(time.monotonic() - wall_start, 3)
        total_s = self._ns_to_seconds(data.get("total_duration"))
        load_s = self._ns_to_seconds(data.get("load_duration"))
        prompt_eval_s = self._ns_to_seconds(data.get("prompt_eval_duration"))
        eval_s = self._ns_to_seconds(data.get("eval_duration"))
        prompt_tokens = data.get("prompt_eval_count")
        generated_tokens = data.get("eval_count")
        done_reason = data.get("done_reason", "stop" if data.get("done", True) else "length")

        stripped_content = str(content or "").strip()
        is_truncated_stub = (
            done_reason == "length"
            and len(thinking_text) > 0
            and len(stripped_content) < 30
        )
        if require_thinking and (not stripped_content or is_truncated_stub):
            reason_val = data.get("done_reason", "unknown")
            if reason_val == "length":
                raise APIError(
                    "Think mode exhausted token budget inside reasoning before producing a complete final answer "
                    f"(done_reason=length, eval_count={generated_tokens}, thinking_chars={len(thinking_text)}, "
                    f"num_predict={effective_num_predict})."
                )
            raise APIError(
                f"Think mode returned empty final answer content (done_reason={reason_val})."
            )

        metrics = {
            "provider": "ollama",
            "model": data.get("model", model_id),
            "think": effective_think,
            "num_predict": effective_num_predict,
            "keep_alive": payload.get("keep_alive"),
            "streamed": effective_stream,
            "wall_duration_s": wall_seconds,
            "total_duration_s": total_s if total_s is not None else wall_seconds,
            "load_duration_s": load_s,
            "prompt_eval_duration_s": prompt_eval_s,
            "eval_duration_s": eval_s,
            "ttft_s": stream_timing.get("ttft_s") if stream_timing else (
                round((load_s or 0.0) + (prompt_eval_s or 0.0), 3)
                if (load_s is not None or prompt_eval_s is not None)
                else None
            ),
            "first_chunk_s": stream_timing.get("first_chunk_s") if stream_timing else None,
            "thinking_duration_s": stream_timing.get("thinking_duration_s") if stream_timing else None,
            "answer_duration_s": stream_timing.get("answer_duration_s") if stream_timing else None,
            "answer_generation_duration_s": (
                stream_timing.get("answer_duration_s")
                if stream_timing and stream_timing.get("answer_duration_s") is not None
                else eval_s
            ),
            "prompt_tokens": prompt_tokens,
            "generated_tokens": generated_tokens,
            "done_reason": done_reason,
            "thinking_chars": len(thinking_text),
            "answer_chars": len(str(content)),
        }

        return {
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": message.get("role", "assistant"),
                        "content": content,
                    },
                    "finish_reason": "stop" if data.get("done", True) else "length",
                }
            ],
            "model": data.get("model", model_id),
            "provider": "ollama",
            "metrics": metrics,
        }

    def route_chat(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        category: Optional[str] = None,
        max_tokens: Optional[int] = None,
        temperature: float = 0.7,
        stream: bool = False,
        think: Optional[bool] = None,
        timeout_override: Optional[int] = None,
        require_thinking: bool = False,
        omniroute_caller: Optional[Callable[..., Dict[str, Any]]] = None,
        stream_callback: Optional[Callable[[str], None]] = None,
        progress_callback: Optional[Callable[[str], None]] = None,
        keep_alive: Optional[Any] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """Try primary Ollama first; fall back to OmniRoute only on Ollama unavailability."""
        from .ai_client import APIError

        self.last_request_metrics = {}
        target_model = self.resolve_model(model=model, category=category)
        resolved_think = self.resolve_thinking(
            think=think,
            model_id=target_model,
            require_thinking=require_thinking,
        )
        resolved_num_predict = self.resolve_num_predict(
            max_tokens=max_tokens,
            require_thinking=require_thinking,
        )
        effective_stream = bool(stream or stream_callback is not None or progress_callback is not None)
        self.logger.info(
            f"Provider selected: ollama (model={target_model}, think={resolved_think}, "
            f"num_predict={resolved_num_predict}, stream={effective_stream}, endpoint={self.ollama_base_url})"
        )

        try:
            result = self._call_ollama(
                messages=messages,
                model_id=target_model,
                max_tokens=max_tokens,
                temperature=temperature,
                stream=effective_stream,
                think=think,
                timeout_override=timeout_override,
                require_thinking=require_thinking,
                stream_callback=stream_callback,
                progress_callback=progress_callback,
                keep_alive=keep_alive,
                **kwargs,
            )
            self.last_provider = "ollama"
            self.last_model = result.get("model", target_model)
            self.last_fallback_reason = None
            metrics = result.get("metrics") or {}
            self.last_metrics = metrics
            self.logger.info(
                f"AI completion [provider=ollama | model={metrics.get('model', target_model)} | "
                f"think={metrics.get('think')} | num_predict={metrics.get('num_predict')} | "
                f"ttft={metrics.get('ttft_s')}s | load={metrics.get('load_duration_s')}s | "
                f"prompt_eval={metrics.get('prompt_eval_duration_s')}s | total={metrics.get('total_duration_s')}s | "
                f"eval={metrics.get('eval_duration_s')}s | prompt_tokens={metrics.get('prompt_tokens')} | "
                f"generated_tokens={metrics.get('generated_tokens')} | thinking_chars={metrics.get('thinking_chars')} | "
                f"answer_chars={metrics.get('answer_chars')}]"
            )
            return result

        except OllamaUnavailableError as unavailable_err:
            reason = str(unavailable_err)
            self.last_fallback_reason = reason
            self.logger.warning(
                f"Ollama unavailable ({reason}); falling back to OmniRoute"
            )
            if omniroute_caller is None:
                raise APIError(f"Ollama unavailable and no fallback configured: {reason}") from unavailable_err

            fallback_start = time.monotonic()
            omni_kwargs = dict(kwargs)
            if stream_callback is not None:
                omni_kwargs["stream_callback"] = stream_callback
            fallback_result = omniroute_caller(
                messages=messages,
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                stream=effective_stream,
                **omni_kwargs,
            )
            fallback_duration = round(time.monotonic() - fallback_start, 3)
            self.last_provider = "omniroute"
            if isinstance(fallback_result, dict):
                fallback_result.setdefault("provider", "omniroute")
                self.last_model = fallback_result.get("model")
                usage = fallback_result.get("usage") or {}
                self.last_metrics = {
                    "provider": "omniroute",
                    "model": self.last_model,
                    "think": None,
                    "total_duration_s": fallback_duration,
                    "prompt_tokens": usage.get("prompt_tokens"),
                    "generated_tokens": usage.get("completion_tokens"),
                }
                self.logger.info(
                    f"AI completion [provider=omniroute | model={self.last_model} | think=n/a | "
                    f"total={fallback_duration}s | prompt_tokens={usage.get('prompt_tokens')} | "
                    f"generated_tokens={usage.get('completion_tokens')}]"
                )
            return fallback_result

        except APIError as ollama_err:
            self.last_provider = "ollama"
            self.last_fallback_reason = None
            self.logger.error(
                f"Ollama request failed without fallback (provider remains ollama): {ollama_err}"
            )
            raise

    def close(self) -> None:
        """Close Ollama HTTP session."""
        self.ollama_session.close()
