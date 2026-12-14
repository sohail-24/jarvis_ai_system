#!/usr/bin/env python3
"""
AI Client - JARVIS AI Brain
===========================
OmniRoute API client for AI chat functionality.
"""

import json
import logging
import os
import time
from typing import Optional, Dict, List, Any, Callable
from dataclasses import dataclass
from pathlib import Path

import requests
from dotenv import load_dotenv

from .provider_router import AIProviderRouter, OllamaUnavailableError


# Load environment variables from project root .env
_project_root_env = Path(__file__).resolve().parent.parent / ".env"
if _project_root_env.exists():
    load_dotenv(_project_root_env)
else:
    load_dotenv()  # Fallback to default search behavior


class AIClientError(Exception):
    """Base exception for AI client errors."""
    pass


class AuthenticationError(AIClientError):
    """Raised when authentication fails."""
    pass


class ConfigurationError(AIClientError):
    """Raised when configuration is missing or invalid."""
    pass


class APIError(AIClientError):
    """Raised when API requests fail."""
    def __init__(self, message: str, status_code: Optional[int] = None, response_text: Optional[str] = None):
        super().__init__(message)
        self.status_code = status_code
        self.response_text = response_text


@dataclass
class ModelInfo:
    """Information about an AI model."""
    id: str
    name: Optional[str] = None
    description: Optional[str] = None
    context_length: Optional[int] = None
    supports_chat: bool = False


class AIChatClient:
    """
    Client for interacting with OmniRoute AI API.

    This client provides methods to:
    - List available AI models
    - Send chat completion requests

    All requests are authenticated using Bearer token authentication.
    Credentials are loaded from environment variables and never logged.
    """

    def __init__(self, base_url: Optional[str] = None, api_key: Optional[str] = None,
                 default_model: Optional[str] = None, timeout: int = 30,
                 ollama_base_url: Optional[str] = None, ollama_model: Optional[str] = None,
                 model_config: Optional[Dict[str, str]] = None,
                 ollama_think: Optional[bool] = None,
                 ollama_num_predict: Optional[int] = None,
                 ollama_think_num_predict: Optional[int] = None,
                 ollama_think_timeout: Optional[int] = None,
                 ollama_think_quick_num_predict: Optional[int] = None,
                 ollama_think_deep_num_predict: Optional[int] = None,
                 ollama_keep_alive: Optional[Any] = None):
        """
        Initialize the AI Chat Client with Ollama primary and OmniRoute fallback.

        Args:
            base_url: OmniRoute API base URL (default: from env OMNIROUTE_BASE_URL)
            api_key: API key for OmniRoute fallback (default: from env JARVIS_LOCAL_API_KEY)
            default_model: OmniRoute fallback model ID (default: from env JARVIS_MODEL)
            timeout: Request timeout in seconds (default: 30)
            ollama_base_url: Ollama base URL (default: http://localhost:11434)
            ollama_model: Primary Ollama model ID (default: qwen3.5:latest)
            model_config: Optional category -> model mapping (e.g. devops -> devops-qwen:v1)
            ollama_think: Default thinking mode for Ollama (False disables by default if supported)
            ollama_num_predict: Default generation token limit for Ollama (512 by default)
        """
        try:
            from utils import Logger
            self.logger = Logger("AIClient").logger
        except Exception:
            self.logger = logging.getLogger("AIClient")

        # Load OmniRoute fallback credentials from environment if not provided
        env_omniroute_url = base_url or os.getenv('OMNIROUTE_BASE_URL')
        self._api_key = api_key or os.getenv('JARVIS_LOCAL_API_KEY')
        self.omniroute_model = default_model or os.getenv('JARVIS_MODEL')
        self.timeout = timeout

        self.omniroute_available = bool(env_omniroute_url and self._api_key)
        self.base_url = env_omniroute_url.rstrip('/') if env_omniroute_url else None

        # Create OmniRoute HTTP session only when credentials are configured
        self.session = requests.Session()
        if self._api_key:
            self.session.headers.update({
                'Authorization': f'Bearer {self._api_key}',
                'Content-Type': 'application/json'
            })
        else:
            self.session.headers.update({'Content-Type': 'application/json'})

        # Initialize primary Ollama -> fallback OmniRoute router
        self.router = AIProviderRouter(
            ollama_base_url=ollama_base_url,
            ollama_model=ollama_model,
            model_config=model_config,
            ollama_think=ollama_think,
            num_predict=ollama_num_predict,
            think_num_predict=ollama_think_num_predict,
            think_timeout=ollama_think_timeout,
            think_quick_num_predict=ollama_think_quick_num_predict,
            think_deep_num_predict=ollama_think_deep_num_predict,
            keep_alive=ollama_keep_alive,
            timeout=timeout,
            logger=self.logger,
        )
        self.default_model = self.router.ollama_model
        self.model_config = self.router.model_config

        if not self.omniroute_available:
            self.logger.warning(
                "OmniRoute fallback is not fully configured; running with Ollama primary only."
            )

    @property
    def api_key(self) -> str:
        """
        Get the API key (for internal use only).

        Returns:
            The API key string
        """
        return self._api_key

    def _get_auth_headers(self) -> Dict[str, str]:
        """
        Get authentication headers for API requests.

        Returns:
            Dictionary with Authorization header
        """
        return {
            'Authorization': f'Bearer {self._api_key}',
            'Content-Type': 'application/json'
        }

    def _handle_error(self, response: requests.Response) -> None:
        """
        Handle API error responses.

        Args:
            response: The HTTP response object

        Raises:
            AuthenticationError: If authentication fails (401)
            APIError: For other API errors
        """
        try:
            error_data = response.json()
            error_message = error_data.get('error', error_data.get('message', response.text))
        except Exception:
            error_message = response.text or f"HTTP {response.status_code}"

        if response.status_code == 401:
            raise AuthenticationError(
                f"Authentication failed: {error_message}"
            )
        elif response.status_code == 403:
            raise AuthenticationError(
                f"Access denied: {error_message}"
            )
        elif response.status_code >= 400:
            raise APIError(
                f"API error ({response.status_code}): {error_message}",
                status_code=response.status_code,
                response_text=error_message
            )

    def list_models(self) -> List[ModelInfo]:
        """
        List available AI models from OmniRoute.

        Makes a GET request to /models endpoint.

        Returns:
            List of ModelInfo objects representing available models

        Raises:
            APIError: If the request fails
            AuthenticationError: If authentication fails
        """
        if not self.omniroute_available or not self.base_url:
            raise ConfigurationError(
                "OmniRoute credentials not configured (OMNIROUTE_BASE_URL / JARVIS_LOCAL_API_KEY)."
            )
        endpoint = f"{self.base_url}/models"

        try:
            response = self.session.get(
                endpoint,
                timeout=self.timeout
            )

            if response.status_code != 200:
                self._handle_error(response)

            data = response.json()

            # Handle different response formats
            models_data = data.get('data', data)

            models = []
            for model in models_data:
                model_info = ModelInfo(
                    id=model.get('id', model.get('model', 'unknown')),
                    name=model.get('name'),
                    description=model.get('description'),
                    context_length=model.get('context_length'),
                    supports_chat=model.get('supports_chat',
                                           model.get('supports_tool_use', False))
                )
                models.append(model_info)

            return models

        except requests.exceptions.Timeout:
            raise APIError(f"Request to {endpoint} timed out after {self.timeout}s")
        except requests.exceptions.ConnectionError as e:
            raise APIError(f"Failed to connect to {endpoint}: {str(e)}")
        except requests.exceptions.RequestException as e:
            raise APIError(f"Request failed: {str(e)}")

    def select_model(self, category: Optional[str] = None, model: Optional[str] = None) -> str:
        """Resolve configured model for a category (e.g., 'default' or 'devops')."""
        return self.router.resolve_model(model=model, category=category)

    def _chat_omniroute(self, messages: List[Dict[str, str]],
                        model: Optional[str] = None,
                        max_tokens: Optional[int] = None,
                        temperature: float = 0.7,
                        stream: bool = False,
                        stream_callback: Optional[Callable[[str], None]] = None,
                        **kwargs) -> Dict[str, Any]:
        """Send a chat completion request directly to the configured OmniRoute fallback."""
        if not self.omniroute_available or not self.base_url or not self._api_key:
            raise ConfigurationError(
                "OmniRoute fallback unavailable: set OMNIROUTE_BASE_URL and JARVIS_LOCAL_API_KEY."
            )

        model_id = model or self.omniroute_model
        if not model_id:
            raise ConfigurationError(
                "No OmniRoute model specified. Set JARVIS_MODEL environment variable "
                "or pass model parameter."
            )

        effective_stream = bool(stream or stream_callback is not None)
        payload: Dict[str, Any] = {
            'model': model_id,
            'messages': messages,
            'temperature': temperature,
            'stream': effective_stream
        }
        if max_tokens is not None:
            payload['max_tokens'] = max_tokens
        payload.update(kwargs)

        endpoint = f"{self.base_url}/chat/completions"
        self.logger.info(f"Provider selected: omniroute (model={model_id}, stream={effective_stream}, endpoint={self.base_url})")

        try:
            if effective_stream:
                response = self.session.post(
                    endpoint,
                    json=payload,
                    timeout=self.timeout,
                    stream=True,
                )
            else:
                response = self.session.post(
                    endpoint,
                    json=payload,
                    timeout=self.timeout
                )

            if response.status_code != 200:
                self._handle_error(response)

            if effective_stream:
                iter_lines = getattr(response, "iter_lines", None)
                if callable(iter_lines):
                    content_parts: List[str] = []
                    saw_sse = False
                    resp_model = model_id
                    usage: Dict[str, Any] = {}
                    try:
                        for raw_line in iter_lines(decode_unicode=True):
                            if not raw_line:
                                continue
                            if isinstance(raw_line, bytes):
                                raw_line = raw_line.decode("utf-8", errors="replace")
                            if not isinstance(raw_line, str):
                                continue
                            line = raw_line.strip()
                            if not line.startswith("data:"):
                                continue
                            saw_sse = True
                            data_str = line[5:].strip()
                            if data_str == "[DONE]":
                                break
                            chunk = json.loads(data_str)
                            if chunk.get("model"):
                                resp_model = chunk["model"]
                            if chunk.get("usage"):
                                usage = chunk["usage"]
                            for choice in chunk.get("choices", []) or []:
                                delta = choice.get("delta") or {}
                                c_delta = delta.get("content") or ""
                                if c_delta:
                                    content_parts.append(str(c_delta))
                                    if stream_callback is not None:
                                        try:
                                            stream_callback(str(c_delta))
                                        except Exception:
                                            pass
                    finally:
                        close_fn = getattr(response, "close", None)
                        if callable(close_fn):
                            try:
                                close_fn()
                            except Exception:
                                pass

                    if saw_sse:
                        result: Dict[str, Any] = {
                            "choices": [
                                {
                                    "index": 0,
                                    "message": {
                                        "role": "assistant",
                                        "content": "".join(content_parts),
                                    },
                                    "finish_reason": "stop",
                                }
                            ],
                            "model": resp_model,
                            "provider": "omniroute",
                        }
                        if usage:
                            result["usage"] = usage
                        return result

            data = response.json()
            if effective_stream and stream_callback is not None and isinstance(data, dict):
                try:
                    choices = data.get("choices") or []
                    if choices:
                        msg = choices[0].get("message") or {}
                        text = msg.get("content") or choices[0].get("text") or ""
                        if text:
                            stream_callback(str(text))
                except Exception:
                    pass
            return data

        except requests.exceptions.Timeout:
            raise APIError(f"Request to {endpoint} timed out after {self.timeout}s")
        except requests.exceptions.ConnectionError as e:
            raise APIError(f"Failed to connect to {endpoint}: {str(e)}")
        except requests.exceptions.RequestException as e:
            raise APIError(f"Request failed: {str(e)}")

    def chat(self, messages: List[Dict[str, str]],
             model: Optional[str] = None,
             max_tokens: Optional[int] = None,
             temperature: float = 0.7,
             stream: bool = False,
             category: Optional[str] = None,
             think: Optional[bool] = None,
             timeout: Optional[int] = None,
             require_thinking: bool = False,
             stream_callback: Optional[Callable[[str], None]] = None,
             progress_callback: Optional[Callable[[str], None]] = None,
             keep_alive: Optional[Any] = None,
             **kwargs) -> Dict[str, Any]:
        """
        Send a chat completion request via AIProviderRouter (Ollama primary -> OmniRoute fallback).
        """
        omniroute_fn = self._chat_omniroute if self.omniroute_available else None
        return self.router.route_chat(
            messages=messages,
            model=model,
            category=category,
            max_tokens=max_tokens,
            temperature=temperature,
            stream=stream,
            think=think,
            timeout_override=timeout,
            require_thinking=require_thinking,
            omniroute_caller=omniroute_fn,
            stream_callback=stream_callback,
            progress_callback=progress_callback,
            keep_alive=keep_alive,
            **kwargs,
        )

    def get_completion(self, message: str,
                       system_prompt: Optional[str] = None,
                       model: Optional[str] = None,
                       category: Optional[str] = None,
                       think: Optional[bool] = None,
                       **kwargs) -> str:
        """
        Get a simple completion from the AI.

        A convenience method that wraps the chat method for simple use cases.

        Args:
            message: The user's message
            system_prompt: Optional system prompt to prepend
            model: Model ID to use (default: configured primary model)
            category: Optional model selection category (e.g. 'default', 'devops')
            think: Optional thinking toggle (True enables reasoning, False disables if supported)
            **kwargs: Additional parameters for the chat method

        Returns:
            The AI's response as a string
        """
        messages = []

        if system_prompt:
            messages.append({
                'role': 'system',
                'content': system_prompt
            })

        messages.append({
            'role': 'user',
            'content': message
        })

        response = self.chat(messages, model=model, category=category, think=think, **kwargs)

        # Extract the assistant's reply
        if 'choices' in response and len(response['choices']) > 0:
            choice = response['choices'][0]
            if 'message' in choice:
                return choice['message'].get('content', '')
            elif 'text' in choice:
                return choice['text']

        raise APIError(f"Unexpected response format: {response}")

    def test_connection(self) -> bool:
        """
        Test the connection to OmniRoute API.

        Attempts to list models to verify connectivity and authentication.

        Returns:
            True if connection successful

        Raises:
            APIError: If connection or authentication fails
        """
        try:
            models = self.list_models()
            return True
        except AIClientError:
            raise
        except Exception as e:
            raise APIError(f"Connection test failed: {str(e)}")

    def close(self) -> None:
        """Close client sessions and cleanup resources."""
        self.session.close()
        if hasattr(self, "router") and self.router is not None:
            self.router.close()

    def __enter__(self) -> 'AIChatClient':
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Context manager exit."""
        self.close()


# Convenience function to create a client with default configuration
def create_client() -> AIChatClient:
    """
    Create an AIChatClient with default configuration from environment.

    Returns:
        Configured AIChatClient instance

    Raises:
        ConfigurationError: If required environment variables are missing
    """
    return AIChatClient()