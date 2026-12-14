#!/usr/bin/env python3
"""
JARVIS AI - AI Chat Module
===========================
AI assistant chat functionality.

Features:
- Natural language query processing
- Weather information (placeholder)
- Joke telling
- Knowledge queries
- Extensible for AI API integration
"""

import random
import re
import time
from typing import Any, Callable, Optional, Dict, List
from datetime import datetime

from utils import Config, Logger
from ai_core import (
    AIChatClient,
    AIClientError,
    DEFAULT_TIMEZONE,
    build_clock_context_instruction,
    format_datetime_answer,
    get_system_clock_snapshot,
    select_bounded_history,
    trim_history_store,
)
from ai_core.history_manager import (
    DEFAULT_CHAT_HISTORY_MAX_CHARS,
    DEFAULT_CHAT_HISTORY_MAX_TURNS,
    DEFAULT_THINK_HISTORY_MAX_CHARS,
    DEFAULT_THINK_HISTORY_MAX_TURNS,
    strip_transient_context,
)


class AIChatModule:
    """
    AI Chat Module for JARVIS AI.
    
    Provides conversational AI capabilities:
    - Question answering
    - Weather information
    - Jokes and fun facts
    - Extensible for external AI APIs
    """
    
    def __init__(self):
        """Initialize the AI Chat Module."""
        self.logger = Logger("AIChat")
        
        # Conversation history
        self.conversation_history: List[Dict] = []
        self.max_history = 20
        
        # Knowledge base
        self.knowledge_base = self._init_knowledge_base()
        
        # Jokes collection
        self.jokes = self._init_jokes()
        
        # Fun facts
        self.fun_facts = self._init_fun_facts()
        
        # External AI API (placeholder)
        self.external_ai = None

        # Model selection configuration (primary Ollama + OmniRoute fallback)
        config = Config()
        self.model_config: Dict[str, str] = {
            'default': config.ollama_model,
            'general': config.ollama_model,
            'devops': config.ollama_devops_model,
        }
        self.selected_model_category: str = 'default'
        self.voice_num_predict: int = getattr(config, 'ollama_voice_num_predict', 128)
        self.typed_num_predict: int = getattr(config, 'ollama_typed_num_predict', 256)
        self.detailed_num_predict: int = getattr(config, 'ollama_detailed_num_predict', 512)
        self.think_num_predict: int = getattr(config, 'ollama_think_num_predict', 2048)
        self.think_quick_num_predict: int = getattr(config, 'ollama_think_quick_num_predict', 1536)
        self.think_deep_num_predict: int = getattr(config, 'ollama_think_deep_num_predict', 3584)
        self.think_timeout: int = getattr(config, 'ollama_think_timeout', 150)
        self.keep_alive = getattr(config, 'ollama_keep_alive', '5m')
        self.max_history_turns: int = getattr(config, 'ollama_history_max_turns', DEFAULT_CHAT_HISTORY_MAX_TURNS)
        self.max_history_chars: int = getattr(config, 'ollama_history_max_chars', DEFAULT_CHAT_HISTORY_MAX_CHARS)
        self.timezone: str = getattr(config, 'timezone', DEFAULT_TIMEZONE)
        self.last_think_error: Optional[str] = None
        self.last_retry_telemetry: Dict[str, Any] = {
            "retry_count": 0,
            "retry_reason": None,
            "retry_duration_s": 0.0,
            "exhausted_in_reasoning": False,
        }

        # Initialize AI Client (Ollama primary -> OmniRoute fallback)
        try:
            self.ai_client = AIChatClient(
                ollama_base_url=config.ollama_base_url,
                ollama_model=config.ollama_model,
                model_config=self.model_config,
                ollama_think=config.ollama_think,
                ollama_num_predict=config.ollama_num_predict,
                ollama_think_num_predict=self.think_num_predict,
                ollama_think_timeout=self.think_timeout,
                ollama_think_quick_num_predict=self.think_quick_num_predict,
                ollama_think_deep_num_predict=self.think_deep_num_predict,
                ollama_keep_alive=self.keep_alive,
            )
            self.ai_client_available = True
            self.logger.info(
                f"AI Client initialized (primary=ollama:{self.ai_client.default_model}, "
                f"think={self.ai_client.router.default_think}, "
                f"num_predict={self.ai_client.router.default_num_predict}, "
                f"fallback=omniroute:{'configured' if self.ai_client.omniroute_available else 'unconfigured'})"
            )
        except Exception as e:
            self.ai_client = None
            self.ai_client_available = False
            self.logger.warning(f"AI Client initialization failed ({e}). Running in local-only mode.")

        self.logger.info("AI Chat Module initialized")
        
    def _init_knowledge_base(self) -> Dict:
        """Initialize knowledge base with common topics."""
        return {
            'python': """
                Python is a high-level, interpreted programming language known for its 
                readability and versatility. It was created by Guido van Rossum in 1991.
                Python is widely used in web development, data science, AI, automation, 
                and scientific computing.
            """,
            'kubernetes': """
                Kubernetes is an open-source container orchestration platform developed by Google.
                It automates the deployment, scaling, and management of containerized applications.
                Kubernetes groups containers into logical units called pods for easy management.
            """,
            'docker': """
                Docker is a platform for developing, shipping, and running applications in containers.
                Containers are lightweight, portable, and ensure consistency across environments.
                Docker revolutionized application deployment and microservices architecture.
            """,
            'artificial intelligence': """
                Artificial Intelligence (AI) is the simulation of human intelligence by machines.
                It includes machine learning, natural language processing, computer vision, and robotics.
                AI powers applications like virtual assistants, recommendation systems, and autonomous vehicles.
            """,
            'machine learning': """
                Machine Learning is a subset of AI that enables systems to learn from data.
                It includes supervised learning, unsupervised learning, and reinforcement learning.
                Common algorithms include neural networks, decision trees, and support vector machines.
            """,
            'neural network': """
                Neural networks are computing systems inspired by biological neural networks.
                They consist of interconnected nodes (neurons) organized in layers.
                Deep learning uses neural networks with many layers to solve complex problems.
            """,
            'blockchain': """
                Blockchain is a distributed ledger technology that records transactions across many computers.
                It ensures transparency, security, and immutability of data.
                Blockchain is the foundation of cryptocurrencies like Bitcoin and Ethereum.
            """,
            'cloud computing': """
                Cloud computing delivers computing services over the internet.
                It includes Infrastructure as a Service (IaaS), Platform as a Service (PaaS), 
                and Software as a Service (SaaS). Major providers include AWS, Azure, and Google Cloud.
            """,
            'linux': """
                Linux is a family of open-source Unix-like operating systems.
                It was created by Linus Torvalds in 1991. Linux powers servers, embedded systems, 
                and Android smartphones. Popular distributions include Ubuntu, Fedora, and CentOS.
            """,
            'git': """
                Git is a distributed version control system for tracking code changes.
                It was created by Linus Torvalds in 2005. Git enables collaboration, 
                branching, and merging in software development. GitHub is a popular Git hosting service.
            """
        }
        
    def _init_jokes(self) -> List[str]:
        """Initialize jokes collection."""
        return [
            "Why do programmers prefer dark mode? Because light attracts bugs!",
            "Why did the developer go broke? Because he used up all his cache!",
            "How many programmers does it take to change a light bulb? None, that's a hardware problem!",
            "Why do Java developers wear glasses? Because they don't C#!",
            "What's a computer's favorite snack? Microchips!",
            "Why was the function sad? It didn't get any calls!",
            "What do you call a computer that sings? A Dell!",
            "Why did the programmer quit his job? Because he didn't get arrays!",
            "What's the object-oriented way to become wealthy? Inheritance!",
            "Why do Python programmers prefer snakes? Because they don't have to worry about brackets!",
            "What did the router say to the doctor? It hurts when IP!",
            "Why was the computer cold? It left its Windows open!",
            "What do you call a bug that won't go away? A feature!",
            "Why did the database administrator leave his wife? She had too many one-to-many relationships!",
            "What's a programmer's favorite place? The Foo Bar!"
        ]
        
    def _init_fun_facts(self) -> List[str]:
        """Initialize fun facts collection."""
        return [
            "The first computer bug was an actual moth found in a Harvard Mark II computer in 1947.",
            "The term 'computer' originally referred to people who performed calculations.",
            "The first computer mouse was made of wood in 1964 by Doug Engelbart.",
            "The QWERTY keyboard layout was designed to slow down typing to prevent jamming.",
            "The first 1GB hard drive, announced in 1980, weighed over 500 pounds.",
            "There are over 700 programming languages in existence.",
            "The first computer virus was created in 1983 and was called the 'Elk Cloner'.",
            "JavaScript was created in just 10 days by Brendan Eich in 1995.",
            "The Python programming language is named after Monty Python, not the snake.",
            "The first domain ever registered was symbolics.com in 1985.",
            "About 90% of the world's currency exists only on computers.",
            "The average computer user blinks 7 times a minute, less than half the normal rate.",
            "Email was invented before the World Wide Web.",
            "The first Apple computer was priced at $666.66.",
            "More than 90% of the world's data was created in the last two years."
        ]
        
    def ask(self, query: str) -> str:
        """
        Process a user query and return a response.

        Args:
            query: User's question or statement

        Returns:
            AI response
        """
        query = query.lower().strip()

        self.logger.info(f"Query: {query}")

        # Add to conversation history
        self._add_to_history('user', query)

        # Process query
        response = self._process_query(query)

        # Add response to history
        self._add_to_history('assistant', response)

        return response

    def ask_with_history(self, query: str, history: List[Dict[str, str]]) -> str:
        """
        Process a user query with conversation history context.

        This method sends the full conversation history to the AI model,
        allowing for context-aware follow-up questions.

        Args:
            query: User's current question or statement
            history: List of dicts with 'role' and 'content' keys (without current query)

        Returns:
            AI response
        """
        query = query.lower().strip()

        self.logger.info(f"Query with history: {query} (history length: {len(history)})")

        tz_name = getattr(self, 'timezone', DEFAULT_TIMEZONE)
        direct_clock = format_datetime_answer(query, timezone_name=tz_name)
        if direct_clock:
            return direct_clock

        # Build messages array with authoritative system clock + bounded history
        clock_instruction = build_clock_context_instruction(timezone_name=tz_name)
        messages = [
            {'role': 'system', 'content': f"You are Jarvis, a helpful personal AI assistant. {clock_instruction}"}
        ]

        bounded_history = select_bounded_history(
            history,
            max_turns=getattr(self, 'max_history_turns', DEFAULT_CHAT_HISTORY_MAX_TURNS),
            max_chars=getattr(self, 'max_history_chars', DEFAULT_CHAT_HISTORY_MAX_CHARS),
        )
        messages.extend(bounded_history)

        # Add current query
        messages.append({'role': 'user', 'content': query})

        # Check if we should use AI context (available client and history present)
        if self.ai_client_available and len(history) > 0:
            try:
                # Get AI response with full context
                response = self.ai_client.chat(messages=messages)

                # Extract the assistant's reply
                if 'choices' in response and len(response['choices']) > 0:
                    choice = response['choices'][0]
                    if 'message' in choice:
                        ai_response = choice['message'].get('content', '')
                    elif 'text' in choice:
                        ai_response = choice['text']
                    else:
                        ai_response = None

                    if ai_response and ai_response.strip():
                        self.logger.info(f"Context-aware AI response received ({len(ai_response)} chars)")
                        return ai_response.strip()
                    else:
                        self.logger.warning("AI response empty, using local fallback")

            except Exception as e:
                error_str = str(e).lower()
                # Handle rate limiting gracefully
                if "429" in str(e) or "rate" in error_str or "cooldown" in error_str:
                    self.logger.warning(f"AI API rate limited in context mode: {e}")
                    return "I apologize, but I've reached my rate limit for now. Please wait a moment and try again."
                else:
                    self.logger.warning(f"Context-aware AI request failed, using local fallback: {e}")

        # Local processing fallback
        local_response = self._process_query(query)
        self.logger.info(f"Local response used (length: {len(local_response)} chars)")
        return local_response

    def _resolve_think_execution_params(
        self,
        query: str,
        effort: Optional[str] = None,
        max_tokens: Optional[int] = None,
        timeout: Optional[int] = None,
    ):
        """Resolve adaptive THINK tier, token cap, and timeout safely even for mocked clients."""
        router = getattr(self.ai_client, 'router', None) if self.ai_client is not None else None
        resolver = getattr(router, 'resolve_think_budget', None) if router is not None else None
        if callable(resolver):
            resolved = resolver(query=query, effort=effort, max_tokens=max_tokens, timeout=timeout)
            if isinstance(resolved, (tuple, list)) and len(resolved) == 3:
                return resolved[0], int(resolved[1]), int(resolved[2])

        fallback_tier = (effort or 'balanced').strip().lower()
        if fallback_tier not in ('quick', 'balanced', 'deep'):
            fallback_tier = 'balanced'
        default_tokens = {
            'quick': getattr(self, 'think_quick_num_predict', 1536),
            'balanced': getattr(self, 'think_num_predict', 2048),
            'deep': getattr(self, 'think_deep_num_predict', 3584),
        }[fallback_tier]
        effective_tokens = int(max_tokens) if (max_tokens is not None and int(max_tokens) > 0) else default_tokens
        effective_timeout = int(timeout) if (timeout is not None and int(timeout) > 0) else getattr(self, 'think_timeout', 150)
        return fallback_tier, effective_tokens, effective_timeout

    def process_think_query(
        self,
        query: str,
        history: Optional[List[Dict[str, str]]] = None,
        max_tokens: Optional[int] = None,
        timeout: Optional[int] = None,
        effort: Optional[str] = None,
        stream_callback: Optional[Callable[[str], None]] = None,
        fast_direct: bool = False,
        progress_callback: Optional[Callable[[str], None]] = None,
        history_user_query: Optional[str] = None,
        is_research: bool = False,
    ) -> str:
        """
        Dedicated Think-mode reasoning pipeline.

        Enforces reasoning-enabled processing (`think=True`, adaptive effort token cap & timeout),
        or a fast direct execution path inside THINK mode when Master classifies a simple
        QUICK task, preserves isolated shared conversation history, never leaks internal CoT,
        and enforces bounded retry without blind BALANCED->3584 escalation.
        """
        cleaned_query = (query or "").strip()
        self.last_think_error = None
        self.last_retry_telemetry = {
            "retry_count": 0,
            "retry_reason": None,
            "retry_duration_s": 0.0,
            "exhausted_in_reasoning": False,
        }
        if not cleaned_query:
            err = "Think mode error: empty prompt."
            self.last_think_error = err
            return err

        use_internal_history = history is None
        active_history = self.conversation_history if history is None else history
        clean_user_turn = strip_transient_context(history_user_query or cleaned_query) or cleaned_query
        tz_name = getattr(self, 'timezone', DEFAULT_TIMEZONE)
        clock_instruction = build_clock_context_instruction(timezone_name=tz_name)

        if not self.ai_client_available or self.ai_client is None:
            err = "Think mode error: AI client is currently unavailable."
            self.last_think_error = err
            self.logger.error(err)
            return err

        effort_tier, effective_tokens, effective_timeout = self._resolve_think_execution_params(
            query=clean_user_turn,
            effort=effort,
            max_tokens=max_tokens,
            timeout=timeout,
        )
        use_fast_direct = bool(fast_direct and max_tokens is None and effort_tier == "quick")
        actual_think_flag = False if use_fast_direct else True
        actual_require_thinking = False if use_fast_direct else True
        if use_fast_direct:
            effective_tokens = min(effective_tokens, 256)
            sys_content = (
                "You are Jarvis. Provide a direct, concise answer (brief bullet points or 2 to 4 short sentences) "
                f"with no unnecessary preamble or filler. {clock_instruction}"
            )
            hist_turns = min(4, DEFAULT_THINK_HISTORY_MAX_TURNS)
            hist_chars = min(1200, DEFAULT_THINK_HISTORY_MAX_CHARS)
            hist_single_chars = 500
            think_temp = 0.3
        elif effort_tier == "balanced":
            sys_content = (
                "You are Jarvis in balanced Think mode. Keep internal thinking concise (under 60 words), "
                "then output a clear, focused bulleted answer covering key mechanisms and trade-offs. "
                f"Never expose internal notes. {clock_instruction}"
            )
            hist_turns = min(6, DEFAULT_THINK_HISTORY_MAX_TURNS)
            hist_chars = min(1800, DEFAULT_THINK_HISTORY_MAX_CHARS)
            hist_single_chars = 700
            think_temp = 0.25
        else:
            sys_content = (
                "You are Jarvis in deep Think mode. Analyze complex architecture, root causes, and engineering "
                "trade-offs concisely and return a clear, well-structured final answer. Keep internal reasoning "
                "focused so full budget remains to finish the answer, and never expose internal scratchpad notes. "
                f"{clock_instruction}"
            )
            hist_turns = min(8, DEFAULT_THINK_HISTORY_MAX_TURNS)
            hist_chars = min(2400, DEFAULT_THINK_HISTORY_MAX_CHARS)
            hist_single_chars = 1000
            think_temp = 0.3

        messages = [{'role': 'system', 'content': sys_content}]
        bounded_history = select_bounded_history(
            active_history,
            max_turns=hist_turns,
            max_chars=hist_chars,
            max_single_chars=hist_single_chars,
            current_query=clean_user_turn,
            isolate_unrelated_research=True,
        )
        messages.extend(bounded_history)
        messages.append({'role': 'user', 'content': cleaned_query})

        router_deep_cap = getattr(
            getattr(self.ai_client, 'router', None),
            'default_think_deep_num_predict',
            None,
        )
        deep_cap = (
            int(router_deep_cap)
            if isinstance(router_deep_cap, (int, float))
            else getattr(self, 'think_deep_num_predict', 3584)
        )
        self.logger.info(
            f"Processing Think query (effort={effort_tier}, fast_direct={use_fast_direct}, "
            f"tokens={effective_tokens}, timeout={effective_timeout}s): {clean_user_turn}"
        )

        def _invoke_think(req_messages, req_tokens: int, req_timeout: int):
            chat_kwargs = {
                'messages': req_messages,
                'think': actual_think_flag,
                'max_tokens': req_tokens,
                'timeout': req_timeout,
                'temperature': think_temp,
                'require_thinking': actual_require_thinking,
            }
            if stream_callback is not None:
                chat_kwargs['stream_callback'] = stream_callback
            if progress_callback is not None:
                chat_kwargs['progress_callback'] = progress_callback
            return self.ai_client.chat(**chat_kwargs)

        try:
            try:
                response = _invoke_think(messages, effective_tokens, effective_timeout)
            except Exception as first_err:
                if "exhausted token budget" in str(first_err).lower():
                    self.last_retry_telemetry["exhausted_in_reasoning"] = True
                    # Bounded retry policy:
                    # 1. Explicit 'quick' (1536, non-fast_direct) retains single escalation up to deep_cap (Stage 14 contract).
                    # 2. 'balanced' (2048) NEVER blindly escalates to 3584; only drops stale history once if history was injected.
                    # 3. 'deep' (3584) never repeats identically.
                    if effort_tier == "quick" and max_tokens is None and effective_tokens < deep_cap:
                        retry_tokens = max(deep_cap, effective_tokens + 1024)
                        retry_timeout = max(effective_timeout, 180)
                        retry_reason = "quick_budget_exhaustion"
                        retry_messages = [dict(m) for m in messages]
                        retry_messages[0] = {
                            'role': 'system',
                            'content': (
                                retry_messages[0]['content']
                                + ' Keep internal thoughts brief and prioritize completing the final answer clearly.'
                            ),
                        }
                        self.logger.warning(
                            f"Think effort='{effort_tier}' exhausted {effective_tokens} tokens in reasoning; "
                            f"retrying once in THINK mode with budget={retry_tokens} (reason={retry_reason})"
                        )
                        t_retry = time.monotonic()
                        response = _invoke_think(retry_messages, retry_tokens, retry_timeout)
                        self.last_retry_telemetry.update(
                            {
                                "retry_count": 1,
                                "retry_reason": retry_reason,
                                "retry_duration_s": round(time.monotonic() - t_retry, 3),
                            }
                        )
                    elif effort_tier == "balanced" and max_tokens is None and len(bounded_history) > 0:
                        retry_tokens = min(effective_tokens, 1536)
                        retry_reason = "context_trim_bounded_retry"
                        retry_messages = [
                            {'role': 'system', 'content': sys_content},
                            {'role': 'user', 'content': cleaned_query},
                        ]
                        self.logger.warning(
                            f"Think effort='balanced' exhausted {effective_tokens} tokens with history; "
                            f"retrying once without history at bounded cap={retry_tokens} (no 3584 escalation)"
                        )
                        t_retry = time.monotonic()
                        response = _invoke_think(retry_messages, retry_tokens, effective_timeout)
                        self.last_retry_telemetry.update(
                            {
                                "retry_count": 1,
                                "retry_reason": retry_reason,
                                "retry_duration_s": round(time.monotonic() - t_retry, 3),
                            }
                        )
                    else:
                        self.last_retry_telemetry["retry_reason"] = (
                            "skipped_blind_deep_escalation"
                            if effort_tier == "balanced"
                            else "at_deep_cap"
                        )
                        raise
                else:
                    raise

            if isinstance(response, dict) and response.get('choices'):
                choice = response['choices'][0]
                msg = choice.get('message', {}) if isinstance(choice, dict) else {}
                content = msg.get('content', '') if isinstance(msg, dict) else choice.get('text', '')
                if content and str(content).strip():
                    final_answer = str(content).strip()
                    if use_internal_history:
                        ctx_type = "research" if is_research else "think"
                        self._add_to_history('user', clean_user_turn, context_type=ctx_type)
                        self._add_to_history('assistant', final_answer, context_type=ctx_type)
                    return final_answer

            err = "Think mode error: model returned an empty final answer."
            self.last_think_error = err
            self.logger.error(err)
            return err

        except Exception as e:
            err = f"Think mode error: {e}"
            self.last_think_error = err
            self.logger.error(f"Think mode failed without silent Chat fallback: {e}")
            return err

    _DETAIL_KEYWORDS = (
        "in detail",
        "detailed",
        "comprehensive",
        "step by step",
        "thorough",
        "long answer",
        "deep dive",
        "elaborate",
    )

    def _resolve_chat_max_tokens(
        self,
        query: str,
        source: str = "text",
        explicit_max_tokens: Optional[int] = None,
    ) -> int:
        """Select generation token budget by input source and explicit detail cues."""
        if explicit_max_tokens is not None:
            return int(explicit_max_tokens)
        lowered = (query or "").lower()
        if any(cue in lowered for cue in self._DETAIL_KEYWORDS):
            return getattr(self, "detailed_num_predict", 512)
        if source == "voice":
            return getattr(self, "voice_num_predict", 128)
        return getattr(self, "typed_num_predict", 256)

    @staticmethod
    def _build_chat_system_prompt(source: str = "text", timezone_name: Optional[str] = None) -> str:
        """Build CHAT system prompt preserving explicit user formatting while keeping voice concise."""
        clock_instruction = build_clock_context_instruction(timezone_name=timezone_name or DEFAULT_TIMEZONE)
        base = (
            "You are Jarvis, a helpful personal AI assistant. "
            "Follow any explicit user instruction on length, line count, or formatting strictly. "
            f"{clock_instruction}"
        )
        if source == "voice":
            return (
                base
                + " This is a spoken voice request: keep your answer concise, natural, and "
                "clear in 2 to 3 short sentences unless the user explicitly asks for more detail or another format."
            )
        return (
            base
            + " Keep answers clear, direct, and concise (3 to 5 short sentences or brief bullet points) "
            "unless the user explicitly asks for more detail or another format."
        )

    def process_query(self, query: str, history: List[Dict[str, str]] = None,
                      model_category: Optional[str] = None,
                      think: Optional[bool] = None,
                      max_tokens: Optional[int] = None,
                      source: str = "text",
                      stream_callback: Optional[Callable[[str], None]] = None,
                      effort: Optional[str] = None,
                      history_user_query: Optional[str] = None,
                      is_research: bool = False) -> str:
        """
        Process a query with optional conversation history context.

        This is the primary method for processing queries in Chat Mode,
        ensuring clean relevant context is passed to the AI while isolating
        unrelated prior research dumps from contaminating ordinary queries.
        """
        query = query.lower().strip()
        clean_user_turn = strip_transient_context((history_user_query or query).lower().strip()) or query

        self.logger.info(f"Processing query: {clean_user_turn}")

        use_internal_history = history is None  # Only use internal if not provided at all
        use_provided_history = history is not None  # True when history is passed (even if empty)

        self.logger.info(f"Processing query: {clean_user_turn} (use_internal_history: {use_internal_history}, use_provided_history: {use_provided_history})")

        tz_name = getattr(self, 'timezone', DEFAULT_TIMEZONE)
        direct_clock = format_datetime_answer(query, timezone_name=tz_name)
        if direct_clock is not None:
            if stream_callback is not None:
                try:
                    stream_callback(direct_clock)
                except Exception:
                    pass
            if use_internal_history:
                self._add_to_history('user', clean_user_turn, context_type='chat')
                self._add_to_history('assistant', direct_clock, context_type='chat')
            return direct_clock

        # Use provided history or fall back to internal history
        if history is None:
            history = self.conversation_history

        # Build messages array with system prompt for Chat Mode + authoritative live clock
        messages = [
            {'role': 'system', 'content': self._build_chat_system_prompt(source=source, timezone_name=tz_name)}
        ]

        # Add bounded, isolated conversation history (never leaking unrelated research dumps)
        bounded_history = select_bounded_history(
            history,
            max_turns=getattr(self, 'max_history_turns', DEFAULT_CHAT_HISTORY_MAX_TURNS),
            max_chars=getattr(self, 'max_history_chars', DEFAULT_CHAT_HISTORY_MAX_CHARS),
            current_query=clean_user_turn,
            isolate_unrelated_research=True,
        )
        messages.extend(bounded_history)

        # Add current query
        messages.append({'role': 'user', 'content': query})

        # Check if we should use AI context (available client)
        if self.ai_client_available:
            try:
                effective_max_tokens = self._resolve_chat_max_tokens(
                    query=query,
                    source=source,
                    explicit_max_tokens=max_tokens,
                )
                if max_tokens is None and source != "voice" and (effort or "").strip().lower() == "deep":
                    effective_max_tokens = max(effective_max_tokens, 384)
                chat_kwargs = {
                    'messages': messages,
                    'max_tokens': effective_max_tokens,
                }
                if model_category is not None:
                    chat_kwargs['category'] = model_category
                if think is not None:
                    chat_kwargs['think'] = think
                if stream_callback is not None:
                    chat_kwargs['stream_callback'] = stream_callback
                # Get AI response with full context via provider router
                response = self.ai_client.chat(**chat_kwargs)

                # Extract the assistant's reply
                if 'choices' in response and len(response['choices']) > 0:
                    choice = response['choices'][0]
                    if 'message' in choice:
                        ai_response = choice['message'].get('content', '')
                    elif 'text' in choice:
                        ai_response = choice['text']
                    else:
                        ai_response = None

                    if ai_response and ai_response.strip():
                        self.logger.info(f"AI context response received ({len(ai_response)} chars)")
                        # Add clean user turn + summary to internal history (without raw web/system dumps)
                        if use_internal_history:
                            ctx_type = 'research' if is_research else 'chat'
                            self._add_to_history('user', clean_user_turn, context_type=ctx_type)
                            self._add_to_history('assistant', ai_response.strip(), context_type=ctx_type)
                        return ai_response.strip()
                    else:
                        self.logger.warning("AI response empty, using local fallback")

            except Exception as e:
                error_str = str(e).lower()
                # Handle rate limiting gracefully - do NOT permanently disable client
                if "429" in str(e) or "rate" in error_str or "cooldown" in error_str:
                    self.logger.warning(f"AI API rate limited - will retry on next request: {e}")
                    return "I apologize, but I've reached my rate limit for now. Please wait a moment and try again."
                else:
                    self.logger.error(f"AI Brain request failed: {e}")
                    # Only disable client for fatal errors (auth, config), not rate limits
                    if "401" in str(e) or "403" in str(e) or "auth" in error_str:
                        self.ai_client_available = False
                        self.logger.warning("Marking AI client as unavailable due to authentication error")
                        return "I'm experiencing authentication issues with my AI connection. Please check configuration."
                    else:
                        return "I'm having trouble connecting to my AI services right now. Please try again shortly."

        # Fallback to internal processing if no AI client available
        self.logger.info("Using local processing (no AI client or empty history)")
        local_response = self._process_query(query)
        # Add to history only when history param not provided (None), not when explicitly passed
        if use_internal_history:
            self._add_to_history('user', query)
            self._add_to_history('assistant', local_response)
        return local_response
        
    def _process_query(self, query: str) -> str:
        """
        Process and respond to a query.
        
        Args:
            query: User query
            
        Returns:
            Response string
        """
        # Greetings
        if any(word in query for word in ['hello', 'hi', 'hey', 'greetings']):
            return random.choice([
                "Hello, Sir! How may I assist you today?",
                "Greetings! JARVIS at your service.",
                "Hello! Ready to assist you.",
                "Good day! What can I do for you?"
            ])
            
        # Farewell
        if any(word in query for word in ['bye', 'goodbye', 'see you', 'exit']):
            return random.choice([
                "Goodbye, Sir! Have a great day.",
                "Until next time, Sir.",
                "Shutting down conversation mode. Goodbye!"
            ])
            
        # Thanks
        if any(word in query for word in ['thank', 'thanks']):
            return random.choice([
                "You're welcome, Sir!",
                "At your service, always.",
                "My pleasure, Sir!"
            ])
            
        # Identity
        if any(word in query for word in ['who are you', 'your name', 'what are you']):
            return "I am JARVIS, your AI assistant. I can help you with voice commands, gesture control, and answering questions."
            
        # Local offline clock (date/time in Asia/Kolkata timezone)
        tz_name = getattr(self, 'timezone', DEFAULT_TIMEZONE)
        clock_reply = format_datetime_answer(query, timezone_name=tz_name)
        if clock_reply:
            return clock_reply

        # Time
        if 'time' in query:
            snap = get_system_clock_snapshot(timezone_name=tz_name)
            return f"The current time is {snap['time_12h']} {snap['tz_abbr']}."

        # Date
        if 'date' in query:
            snap = get_system_clock_snapshot(timezone_name=tz_name)
            return f"Today is {snap['weekday']}, {snap['date_long']}."
            
        # Joke
        if 'joke' in query or 'funny' in query:
            return self.tell_joke()
            
        # Fun fact
        if 'fact' in query:
            return self.tell_fun_fact()
            
        # Weather (placeholder)
        if 'weather' in query:
            return self.get_weather()
            
        # Help
        if 'help' in query:
            return """
                I can help you with:
                - Answering questions about technology
                - Telling jokes and fun facts
                - Providing the time and date
                - Weather information (when configured)
                Just ask me anything!
            """
            
        # Knowledge base queries
        for topic, info in self.knowledge_base.items():
            if topic in query:
                return info.strip()
                
        # Capabilities
        if any(word in query for word in ['can you do', 'capabilities', 'features']):
            return """
                I can:
                - Control your computer with voice commands
                - Track hand gestures for cursor control
                - Open applications and websites
                - Control volume and media playback
                - Take screenshots
                - Answer questions and tell jokes
                - And much more!
            """
            
        # Default response / AI Brain fallback
        if self.ai_client_available:
            try:
                response = self.ai_client.get_completion(
                    message=query,
                    system_prompt="You are Jarvis, a helpful personal AI assistant."
                )
                if response and response.strip():
                    self.logger.info(f"AI response received ({len(response)} chars)")
                    return response.strip()
            except Exception as e:
                error_str = str(e).lower()
                # Handle rate limiting gracefully - do NOT permanently disable client
                if "429" in str(e) or "rate" in error_str or "cooldown" in error_str:
                    self.logger.warning(f"AI API rate limited (429/cooldown) - will retry on next request: {e}")
                    return "I apologize, but I've reached my rate limit for now. Please wait a moment and try again."
                else:
                    self.logger.error(f"AI Brain request failed: {e}")
                    # Only disable client for fatal errors (auth, config), not rate limits
                    if "401" in str(e) or "403" in str(e) or "auth" in error_str:
                        self.ai_client_available = False
                        self.logger.warning("Marking AI client as unavailable due to authentication error")
                        return "I'm experiencing authentication issues with my AI connection. Please check configuration."
                    else:
                        return "I'm having trouble connecting to my AI services right now. Please try again shortly."

        return random.choice([
            "I'm not sure I understand. Could you rephrase that?",
            "I don't have information about that yet. Try asking about technology topics.",
            "Interesting question! I'm still learning about that topic.",
            "I can help you with voice commands, gestures, and general questions. What would you like to know?"
        ])
        
    def tell_joke(self) -> str:
        """
        Tell a random joke.
        
        Returns:
            Joke string
        """
        return random.choice(self.jokes)
        
    def tell_fun_fact(self) -> str:
        """
        Tell a random fun fact.
        
        Returns:
            Fun fact string
        """
        return random.choice(self.fun_facts)
        
    def get_weather(self, location: Optional[str] = None) -> str:
        """
        Get weather information (placeholder).
        
        Args:
            location: Optional location for weather
            
        Returns:
            Weather information string
        """
        # This is a placeholder - in a real implementation,
        # you would integrate with a weather API like OpenWeatherMap
        
        return "Weather information requires API integration. Please configure a weather API key to use this feature."
        
    def search_knowledge(self, topic: str) -> str:
        """
        Search knowledge base for a topic.
        
        Args:
            topic: Topic to search for
            
        Returns:
            Information about the topic
        """
        topic = topic.lower()
        
        for key, info in self.knowledge_base.items():
            if topic in key or key in topic:
                return info.strip()
                
        return f"I don't have information about '{topic}' in my knowledge base."
        
    def add_knowledge(self, topic: str, information: str):
        """
        Add new knowledge to the base.
        
        Args:
            topic: Topic name
            information: Topic information
        """
        self.knowledge_base[topic.lower()] = information
        self.logger.info(f"Added knowledge: {topic}")
        
    def _add_to_history(self, role: str, content: str, context_type: str = "chat"):
        """
        Add entry to conversation history while stripping transient web/system blocks.

        Args:
            role: 'user' or 'assistant'
            content: Message content
            context_type: Semantic history partition ('chat', 'think', 'research', 'system')
        """
        clean_content = strip_transient_context(content) or str(content or "").strip()
        self.conversation_history.append({
            'role': role,
            'content': clean_content,
            'context_type': context_type,
            'timestamp': datetime.now().isoformat(),
        })

        # Trim history if too long or too large - preserve chronological order & bounded token budget
        trim_history_store(
            self.conversation_history,
            max_entries=getattr(self, 'max_history', 20),
            max_total_chars=getattr(self, 'max_history_chars', 24000),
        )
            
    def get_conversation_history(self) -> List[Dict]:
        """
        Get conversation history.
        
        Returns:
            List of conversation entries
        """
        return self.conversation_history.copy()
        
    def clear_history(self):
        """Clear conversation history."""
        self.conversation_history.clear()
        self.logger.info("Conversation history cleared")
        
    def cleanup(self):
        """
        Clean up resources used by the AI Chat Module.

        This should be called during system shutdown to properly close
        the AI client session and free resources.
        """
        self.logger.info("Cleaning up AI Chat Module...")

        if self.ai_client and self.ai_client_available:
            try:
                self.ai_client.close()
                self.logger.info("OmniRoute AI Client closed successfully")
            except Exception as e:
                self.logger.warning(f"Error closing AI client: {e}")
            finally:
                self.ai_client = None
                self.ai_client_available = False

        self.logger.info("AI Chat Module cleanup complete")

    def set_external_ai(self, api_key: str, provider: str = 'openai'):
        """
        Set up external AI API integration.

        Args:
            api_key: API key for the service
            provider: AI provider name ('openai', 'google', etc.)
        """
        # Placeholder for external AI integration
        self.logger.info(f"External AI integration with {provider} configured")
        # Implementation would initialize the appropriate API client


# Test the module if run directly
if __name__ == "__main__":
    print("Testing AI Chat Module...")
    print("=" * 50)
    
    ai = AIChatModule()
    
    print("\nAsk me anything! Type 'exit' to quit.\n")
    
    while True:
        try:
            query = input("You: ").strip()
            
            if query.lower() in ['exit', 'quit', 'bye']:
                print("AI: Goodbye!")
                break
                
            if query:
                response = ai.ask(query)
                print(f"AI: {response}\n")
                
        except KeyboardInterrupt:
            print("\nAI: Goodbye!")
            break
        except Exception as e:
            print(f"Error: {e}")
