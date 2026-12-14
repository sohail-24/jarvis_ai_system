#!/usr/bin/env python3
"""
AI Core - JARVIS AI Brain
=========================
Core AI client module for OmniRoute API integration.
"""

from .ai_client import (
    AIChatClient,
    AIClientError,
    AuthenticationError,
    ConfigurationError,
    APIError,
    ModelInfo
)
from .provider_router import AIProviderRouter, OllamaUnavailableError
from .mode_manager import ModeManager, OperatingMode
from .clock_context import (
    DEFAULT_TIMEZONE,
    build_clock_context_instruction,
    format_datetime_answer,
    get_system_clock_snapshot,
)
from .history_manager import select_bounded_history, trim_history_store
from .internet_intelligence import (
    COMMUNITY_DOMAINS,
    OFFICIAL_DOC_DOMAINS,
    OFFICIAL_INTENT_RE,
    VERSION_QUERY_RE,
    BraveSearchProvider,
    ConflictAnalysis,
    CustomEndpointSearchProvider,
    InternetIntelligence,
    InternetSearchProvider,
    InternetSearchResponse,
    SearchResult,
    SerperSearchProvider,
    SourceConflict,
    TavilySearchProvider,
    classify_source_domain,
    detect_source_conflicts,
    extract_domain,
    infer_preferred_domains,
    is_community_domain,
    is_official_domain,
    is_valid_hostname,
    normalize_search_result,
    normalize_url_key,
    rank_and_deduplicate_results,
    redact_sensitive_text,
    sanitize_search_query,
    sanitize_untrusted_web_text,
)
from .system_intelligence import (
    SystemExecutionReport,
    SystemIntelligence,
    SystemToolCall,
    register_system_intelligence_tools,
)
from .central_intelligence import (
    CentralIntelligenceOrchestrator,
    EvidenceReport,
    ExecutionTrace,
    IntelligenceCapability,
    ReasoningEffort,
    RequestPlan,
)

__all__ = [
    'AIChatClient',
    'AIProviderRouter',
    'OllamaUnavailableError',
    'ModeManager',
    'OperatingMode',
    'CentralIntelligenceOrchestrator',
    'EvidenceReport',
    'ExecutionTrace',
    'IntelligenceCapability',
    'ReasoningEffort',
    'RequestPlan',
    'InternetIntelligence',
    'InternetSearchProvider',
    'InternetSearchResponse',
    'COMMUNITY_DOMAINS',
    'OFFICIAL_DOC_DOMAINS',
    'OFFICIAL_INTENT_RE',
    'VERSION_QUERY_RE',
    'ConflictAnalysis',
    'SourceConflict',
    'SearchResult',
    'TavilySearchProvider',
    'SerperSearchProvider',
    'BraveSearchProvider',
    'CustomEndpointSearchProvider',
    'classify_source_domain',
    'detect_source_conflicts',
    'extract_domain',
    'infer_preferred_domains',
    'is_community_domain',
    'is_official_domain',
    'is_valid_hostname',
    'normalize_search_result',
    'normalize_url_key',
    'rank_and_deduplicate_results',
    'redact_sensitive_text',
    'sanitize_search_query',
    'sanitize_untrusted_web_text',
    'SystemIntelligence',
    'SystemExecutionReport',
    'SystemToolCall',
    'register_system_intelligence_tools',
    'AIClientError',
    'AuthenticationError',
    'ConfigurationError',
    'APIError',
    'ModelInfo',
    'DEFAULT_TIMEZONE',
    'build_clock_context_instruction',
    'format_datetime_answer',
    'get_system_clock_snapshot',
    'select_bounded_history',
    'trim_history_store',
]
__version__ = '0.1.0'