#!/usr/bin/env python3
"""
JARVIS 2.0 — Offline System Clock Context Provider
==================================================
Provides verified local system date, weekday, time, and timezone (`Asia/Kolkata`)
for prompt injection and direct clock responses without any external network calls.
"""

from datetime import datetime
import re
from typing import Dict, Optional
from zoneinfo import ZoneInfo

DEFAULT_TIMEZONE = "Asia/Kolkata"

# Word-boundary patterns so words like "update", "validate", "real-time", or "timeout"
# do not accidentally trigger direct clock responses.
_DATE_INTENT_RE = re.compile(
    r"\b("
    r"(?:what(?:'s|\s+is)\s+(?:the\s+)?(?:current\s+|today(?:'s)?\s+)?date)"
    r"|(?:what\s+date\s+is\s+(?:it|today))"
    r"|(?:today(?:'s)?\s+date)"
    r"|(?:what\s+day\s+(?:is\s+it|of\s+the\s+week))"
    r"|(?:which\s+(?:day|date|month|year)\s+is\s+(?:it|today))"
    r"|(?:current\s+(?:date|day))"
    r"|(?:date\s+today)"
    r")\b",
    re.IGNORECASE,
)

_TIME_INTENT_RE = re.compile(
    r"\b("
    r"(?:what(?:'s|\s+is)\s+(?:the\s+)?(?:current\s+|local\s+)?time)"
    r"|(?:what\s+time\s+is\s+it)"
    r"|(?:tell\s+me\s+(?:the\s+)?(?:current\s+)?time)"
    r"|(?:current\s+time)"
    r"|(?:time\s+now|time\s+right\s+now)"
    r")\b",
    re.IGNORECASE,
)


def get_system_clock_snapshot(
    timezone_name: str = DEFAULT_TIMEZONE,
    now_override: Optional[datetime] = None,
) -> Dict[str, str]:
    """Return structured local clock fields using the host clock in `timezone_name`."""
    try:
        tz = ZoneInfo(timezone_name)
    except Exception:
        tz = ZoneInfo(DEFAULT_TIMEZONE)
        timezone_name = DEFAULT_TIMEZONE

    if now_override is not None:
        dt = now_override if now_override.tzinfo is not None else now_override.replace(tzinfo=tz)
        dt = dt.astimezone(tz)
    else:
        dt = datetime.now(tz)

    tz_abbr = dt.tzname() or ("IST" if timezone_name == DEFAULT_TIMEZONE else timezone_name)
    return {
        "timezone": timezone_name,
        "tz_abbr": tz_abbr,
        "weekday": dt.strftime("%A"),
        "date_long": dt.strftime("%B %d, %Y"),
        "date_iso": dt.strftime("%Y-%m-%d"),
        "time_12h": dt.strftime("%I:%M %p"),
        "time_24h": dt.strftime("%H:%M"),
        "iso_timestamp": dt.isoformat(timespec="seconds"),
    }


def build_clock_context_instruction(
    timezone_name: str = DEFAULT_TIMEZONE,
    now_override: Optional[datetime] = None,
) -> str:
    """
    Build a compact authoritative system-clock instruction for LLM system prompts.
    Explicitly anchors 'today' and 'now' to prevent stale cutoff or older history dates.
    """
    snap = get_system_clock_snapshot(timezone_name=timezone_name, now_override=now_override)
    return (
        f"Authoritative offline system clock ({snap['timezone']} / {snap['tz_abbr']}): "
        f"Today is {snap['weekday']}, {snap['date_long']} ({snap['date_iso']}), "
        f"and the current local time is {snap['time_12h']} ({snap['time_24h']} {snap['tz_abbr']}). "
        f"Always use this live clock for any question about today's date, day of week, or time, "
        f"overriding training cutoffs or older dates in prior conversation turns."
    )


def format_datetime_answer(
    query: str,
    timezone_name: str = DEFAULT_TIMEZONE,
    now_override: Optional[datetime] = None,
) -> Optional[str]:
    """
    Return an authoritative offline answer if `query` explicitly asks for the current
    date, weekday, or time; otherwise return None so normal AI/tool routing handles it.
    """
    q = (query or "").strip()
    if not q:
        return None

    wants_date = bool(_DATE_INTENT_RE.search(q))
    wants_time = bool(_TIME_INTENT_RE.search(q))
    # Backward-compatible catch for terse queries like "date", "time", "today's day"
    q_lower = q.lower().rstrip("?!. ")
    if q_lower in {"date", "today", "today's date", "day today", "current date"}:
        wants_date = True
    elif q_lower in {"time", "current time", "time now"}:
        wants_time = True
    elif q_lower in {"date and time", "time and date"}:
        wants_date = True
        wants_time = True

    if not wants_date and not wants_time:
        return None

    snap = get_system_clock_snapshot(timezone_name=timezone_name, now_override=now_override)
    if wants_date and wants_time:
        return (
            f"Today is {snap['weekday']}, {snap['date_long']}, and the current time is "
            f"{snap['time_12h']} {snap['tz_abbr']} ({snap['timezone']})."
        )
    if wants_date:
        return f"Today's date is {snap['weekday']}, {snap['date_long']}."
    return f"The current time is {snap['time_12h']} {snap['tz_abbr']} ({snap['timezone']})."
