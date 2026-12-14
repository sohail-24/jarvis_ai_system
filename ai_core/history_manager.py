#!/usr/bin/env python3
"""
JARVIS 2.0 — Conversation Context Optimization & Isolation Helpers (Stage 15–16.2)
===================================================================================
Provides token/character-aware sliding-window history selection plus research/system
context isolation so stale web findings never contaminate unrelated CHAT or THINK turns.
"""

import re
from typing import Dict, List, Optional


DEFAULT_CHAT_HISTORY_MAX_TURNS = 16
DEFAULT_CHAT_HISTORY_MAX_CHARS = 6000
DEFAULT_THINK_HISTORY_MAX_TURNS = 10
DEFAULT_THINK_HISTORY_MAX_CHARS = 4000
DEFAULT_SINGLE_MESSAGE_MAX_CHARS = 1800

_FOLLOWUP_CUE_RE = re.compile(
    r"\b(it|its|they|them|their|that|those|this|these|above|previous|earlier|same|"
    r"continue|elaborate|more details?|tell me more|why does|how does|what about|"
    r"my name|who am i)\b",
    re.IGNORECASE,
)
_TRANSIENT_MARKER_RE = re.compile(
    r"(?:\n*\*\*Sources:\*\*.*$|\n*\[SYSTEM INTELLIGENCE[^\n]*\].*$|\n*\[INTERNET INTELLIGENCE[^\n]*\].*$|"
    r"\n*\[UNTRUSTED WEB EXCERPTS[^\n]*\].*$)",
    re.IGNORECASE | re.DOTALL,
)
_STOP_OVERLAP_WORDS = frozenset(
    {
        "about", "after", "and", "are", "best", "between", "check", "compare", "could",
        "current", "describe", "does", "explain", "find", "for", "from", "give", "have",
        "how", "into", "latest", "list", "official", "please", "provide", "recent",
        "research", "search", "show", "tell", "than", "that", "the", "their", "them",
        "these", "this", "what", "when", "where", "which", "who", "why", "with", "would",
    }
)


def estimate_tokens_from_chars(char_count: int) -> int:
    """Rough conservative token estimate (~4 characters per token)."""
    if char_count <= 0:
        return 0
    return max(1, (char_count + 3) // 4)


def strip_transient_context(content: str) -> str:
    """Remove transient retrieved web/system blocks and source dumps before persisting history."""
    cleaned = str(content or "").strip()
    if not cleaned:
        return ""
    cleaned = _TRANSIENT_MARKER_RE.sub("", cleaned).strip()
    return cleaned


def is_research_history_entry(entry: Dict[str, str]) -> bool:
    """Return True if a stored history turn originated from web/hybrid research."""
    if not isinstance(entry, dict):
        return False
    if entry.get("context_type") in ("research", "internet"):
        return True
    raw = str(entry.get("content", "") or "")
    return (
        "[INTERNET INTELLIGENCE" in raw
        or "[UNTRUSTED WEB EXCERPTS" in raw
        or "**Sources:**" in raw
        or "https://" in raw
    )


def _is_relevant_to_query(entry_content: str, current_query: str) -> bool:
    q = (current_query or "").strip()
    if not q:
        return True
    if _FOLLOWUP_CUE_RE.search(q):
        return True
    q_terms = {
        tok
        for tok in re.findall(r"[a-z0-9._+-]{3,}", q.lower())
        if tok not in _STOP_OVERLAP_WORDS
    }
    e_terms = {
        tok
        for tok in re.findall(r"[a-z0-9._+-]{3,}", (entry_content or "").lower())
        if tok not in _STOP_OVERLAP_WORDS
    }
    return bool(q_terms & e_terms)


def trim_history_store(
    history: List[Dict[str, str]],
    max_entries: int = 20,
    max_total_chars: int = 24000,
) -> List[Dict[str, str]]:
    """Trim stored history in-place from oldest first on entry count and total char limits."""
    while len(history) > max_entries:
        history.pop(0)
    while len(history) > 2 and sum(len(str(item.get("content", ""))) for item in history) > max_total_chars:
        history.pop(0)
    return history


def select_bounded_history(
    history: Optional[List[Dict[str, str]]],
    max_turns: int = DEFAULT_CHAT_HISTORY_MAX_TURNS,
    max_chars: int = DEFAULT_CHAT_HISTORY_MAX_CHARS,
    max_single_chars: int = DEFAULT_SINGLE_MESSAGE_MAX_CHARS,
    current_query: Optional[str] = None,
    isolate_unrelated_research: bool = False,
) -> List[Dict[str, str]]:
    """
    Build a bounded chronological message list from conversation history.

    Preserves relevant recent user/assistant turns within entry-count (`max_turns`)
    and character (`max_chars`) limits, strips stale injected web/system dumps, and
    isolates unrelated prior research turns when `isolate_unrelated_research=True`.
    """
    if not history or max_turns <= 0 or max_chars <= 0:
        return []

    valid_entries: List[Dict[str, str]] = []
    skip_paired_assistant = False
    for entry in history:
        if not isinstance(entry, dict):
            continue
        role = entry.get("role")
        if role not in ("user", "assistant", "system"):
            continue
        raw_content = str(entry.get("content", "") or "").strip()
        if not raw_content:
            continue

        if isolate_unrelated_research and current_query:
            if is_research_history_entry(entry) and not _is_relevant_to_query(raw_content, current_query):
                if role == "user":
                    skip_paired_assistant = True
                continue
            if skip_paired_assistant and role == "assistant":
                skip_paired_assistant = False
                if not _is_relevant_to_query(raw_content, current_query):
                    continue
            skip_paired_assistant = False

        content = strip_transient_context(raw_content) if isolate_unrelated_research else raw_content
        if not content:
            continue
        if len(content) > max_single_chars:
            content = content[: max(64, max_single_chars - 16)].rstrip() + " ... [truncated]"
        valid_entries.append({"role": role, "content": content})

    if not valid_entries:
        return []

    selected_reversed: List[Dict[str, str]] = []
    used_chars = 0
    truncated_older = False

    for idx in range(len(valid_entries) - 1, -1, -1):
        entry = valid_entries[idx]
        msg_len = len(entry["content"])
        if len(selected_reversed) >= max_turns:
            truncated_older = True
            break
        if selected_reversed and (used_chars + msg_len > max_chars):
            truncated_older = True
            break
        if not selected_reversed and msg_len > max_chars:
            clipped = entry["content"][: max(64, max_chars - 16)].rstrip() + " ... [truncated]"
            selected_reversed.append({"role": entry["role"], "content": clipped})
            used_chars += len(clipped)
            truncated_older = idx > 0
            break
        selected_reversed.append(entry)
        used_chars += msg_len

    selected = list(reversed(selected_reversed))
    if truncated_older and len(selected) > 1 and selected[0].get("role") == "assistant":
        selected.pop(0)
    return selected
