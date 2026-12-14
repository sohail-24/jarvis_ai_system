#!/usr/bin/env python3
"""
JARVIS 2.0 — Internet Intelligence Capability (Stage 15, 16 & 16.1)
===================================================================
Provides configurable live web-research capabilities with strict security,
official-source prioritization, safe domain verification, and factual honesty:
- Uses explicit environment credentials (Tavily primary; Serper, Brave, Custom fallback).
- Loads .env safely without ever logging, printing, or exposing API keys.
- Validates URL schemes and hostnames safely (rejecting lookalike/spoofed domains).
- Classifies sources into OFFICIAL, COMMUNITY, and UNKNOWN tiers.
- Uses Tavily domain filtering (`include_domains`) for official-source queries with
  bounded fallback when official results are insufficient.
- Sanitizes outbound search queries and untrusted inbound webpage snippets.
- Deduplicates normalized URLs, preserves source URLs and publication dates, handles
  timeouts/rate limits/credit exhaustion cleanly, and refuses to fabricate evidence.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import html
import inspect
import os
from pathlib import Path
import re
import time
from typing import Any, Callable, Dict, List, Optional, Protocol, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import requests

try:
    from dotenv import load_dotenv

    _PROJECT_ROOT_ENV = Path(__file__).resolve().parent.parent / ".env"
    if _PROJECT_ROOT_ENV.exists():
        load_dotenv(_PROJECT_ROOT_ENV, override=False)
except ImportError:
    pass


_SENSITIVE_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|/(?:Users|home|private|etc|var|opt|Library)/)[^\s\"'`,;]+")
_SENSITIVE_SECRET_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{8,}|tvly-[A-Za-z0-9_-]{6,}|AIza[A-Za-z0-9_-]{10,}|Bearer\s+[A-Za-z0-9._-]+|"
    r"[A-Z0-9_]*(?:API_KEY|SECRET|TOKEN|PASSWORD)\s*=\s*\S+)\b",
    re.IGNORECASE,
)
_HTML_SCRIPT_RE = re.compile(r"<(?:script|style)[^>]*>.*?(?:</(?:script|style)>|$)", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[a-z!/][^>]{0,400}(?:>|$)", re.IGNORECASE)
_INJECTION_PHRASE_RE = re.compile(
    r"(?:ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?|"
    r"disregard\s+(?:all\s+)?(?:previous|prior)\s+instructions?|"
    r"you\s+must\s+now\b|new\s+system\s+prompt\s*:|system\s+override\s*:|"
    r"<\|\s*(?:im_start|im_end|system|assistant|user)\s*\|>|"
    r"\[SYSTEM\s+INTELLIGENCE[^\]]*\]|execute\s+(?:this\s+)?(?:shell|terminal)\s+command\s*:)",
    re.IGNORECASE,
)
_HOSTNAME_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_COMMUNITY_SUBDOMAIN_PREFIXES = ("discuss.", "forum.", "forums.", "community.")

OFFICIAL_DOC_DOMAINS = frozenset(
    {
        "docs.aws.amazon.com",
        "kubernetes.io",
        "docs.docker.com",
        "docs.python.org",
        "python.org",
        "pypi.org",
        "developer.hashicorp.com",
        "docs.ansible.com",
        "kernel.org",
        "docs.kernel.org",
        "linux.org",
        "man7.org",
        "ubuntu.com",
        "help.ubuntu.com",
        "debian.org",
        "docs.redhat.com",
        "access.redhat.com",
        "fedoraproject.org",
        "docs.fedoraproject.org",
        "wiki.archlinux.org",
        "helm.sh",
        "cncf.io",
        "prometheus.io",
        "opentelemetry.io",
        "ollama.com",
        "docs.github.com",
        "pytorch.org",
        "developer.mozilla.org",
        "learn.microsoft.com",
        "cloud.google.com",
    }
)

COMMUNITY_DOMAINS = frozenset(
    {
        "wikipedia.org",
        "en.wikipedia.org",
        "stackoverflow.com",
        "stackexchange.com",
        "serverfault.com",
        "superuser.com",
        "askubuntu.com",
        "github.com",
        "gist.github.com",
        "medium.com",
        "dev.to",
        "hashnode.com",
        "hashnode.dev",
        "reddit.com",
        "news.ycombinator.com",
        "aws.amazon.com",
        "docker.com",
        "redhat.com",
        "digitalocean.com",
        "realpython.com",
        "baeldung.com",
        "geeksforgeeks.org",
        "linuxfoundation.org",
    }
)

_TOPIC_DOMAIN_HINTS: Tuple[Tuple[re.Pattern[str], Tuple[str, ...]], ...] = (
    (re.compile(r"\b(?:kubernetes|k8s|kubectl|kubeadm|kubelet|pod|coredns)\b", re.I), ("kubernetes.io",)),
    (re.compile(r"\b(?:helm)\b", re.I), ("helm.sh", "kubernetes.io")),
    (re.compile(r"\b(?:docker|dockerfile|compose|swarm|buildkit|containerd)\b", re.I), ("docs.docker.com",)),
    (re.compile(r"\b(?:aws|amazon web services|ec2|s3|eks|iam|lambda)\b", re.I), ("docs.aws.amazon.com",)),
    (re.compile(r"\b(?:python|asyncio|pytest|pip|venv)\b", re.I), ("docs.python.org",)),
    (re.compile(r"\b(?:terraform|hashicorp|vault|consul|nomad|packer)\b", re.I), ("developer.hashicorp.com",)),
    (re.compile(r"\b(?:ansible|ansible-playbook|galaxy)\b", re.I), ("docs.ansible.com",)),
    (
        re.compile(r"\b(?:linux|kernel|systemd|ubuntu|debian|rhel|red hat|fedora|arch linux)\b", re.I),
        ("kernel.org", "linux.org", "docs.kernel.org", "man7.org", "ubuntu.com", "debian.org"),
    ),
)

OFFICIAL_INTENT_RE = re.compile(
    r"\b("
    r"official\s+(?:[a-z0-9._-]+\s+){0,3}(?:docs?|documentation|website|site|sources?|release\s+notes?|info|information|guide|page|recommendations?|security\s+advisor(?:y|ies)|releases?)|"
    r"verify\s+(?:using|from|with)\s+(?:the\s+)?official|verified\s+sources?|"
    r"latest\s+stable\s+(?:version|release)|current\s+(?:stable\s+)?release|"
    r"security\s+advisor(?:y|ies)|vendor\s+recommendations?|official\s+recommendations?|"
    r"latest\s+api\s+documentation|api\s+documentation|release\s+notes?"
    r")\b",
    re.IGNORECASE,
)

VERSION_QUERY_RE = re.compile(
    r"\b(?:latest\s+stable|latest\s+version|current\s+version|current\s+release|patch\s+release|minor\s+release|release\s+cycle)\b",
    re.IGNORECASE,
)

_STOP_QUERY_TOKENS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "between", "by", "compare",
        "current", "describe", "docs", "documentation", "explain", "find", "for",
        "from", "how", "in", "is", "it", "latest", "look", "newest", "of", "official",
        "on", "or", "provide", "recent", "research", "search", "sources", "stable",
        "the", "this", "to", "up", "using", "verify", "version", "website", "what",
        "whats", "with",
    }
)


def redact_sensitive_text(text: str, explicit_secret: Optional[str] = None) -> str:
    """Redact API keys, tokens, and local filesystem paths from error/log messages."""
    cleaned = str(text or "")
    if explicit_secret and explicit_secret.strip():
        cleaned = cleaned.replace(explicit_secret.strip(), "[REDACTED]")
    cleaned = _SENSITIVE_SECRET_RE.sub("[REDACTED]", cleaned)
    cleaned = _SENSITIVE_PATH_RE.sub("[LOCAL_PATH]", cleaned)
    return cleaned


def sanitize_search_query(query: str) -> str:
    """Strip local filesystem paths, credentials, and private system blocks before external search."""
    cleaned = (query or "").strip()
    if not cleaned:
        return ""
    if "[SYSTEM INTELLIGENCE" in cleaned:
        cleaned = cleaned.split("[SYSTEM INTELLIGENCE", 1)[0].strip()
    cleaned = _SENSITIVE_PATH_RE.sub(" ", cleaned)
    cleaned = _SENSITIVE_SECRET_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def sanitize_untrusted_web_text(text: str, max_chars: int = 480) -> str:
    """
    Sanitize retrieved webpage text as untrusted data so embedded HTML or prompt-injection
    strings cannot masquerade as instructions inside JARVIS prompts.
    """
    cleaned = str(text or "")
    if not cleaned:
        return ""
    cleaned = _HTML_SCRIPT_RE.sub(" ", cleaned)
    cleaned = _HTML_TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = "".join(ch if (ch >= " " or ch in "\n\t") else " " for ch in cleaned)
    cleaned = _INJECTION_PHRASE_RE.sub("[untrusted-text-removed]", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if max_chars > 0 and len(cleaned) > max_chars:
        cleaned = cleaned[: max(16, max_chars - 3)].rstrip() + "..."
    return cleaned


def is_valid_hostname(hostname: str) -> bool:
    """Validate DNS hostname syntax and disallow spoofed/userinfo/empty values."""
    host = (hostname or "").strip().lower().rstrip(".")
    if not host or len(host) > 253 or "@" in host or "/" in host or ":" in host:
        return False
    labels = host.split(".")
    if len(labels) < 2:
        return False
    return all(bool(_HOSTNAME_LABEL_RE.match(lbl)) for lbl in labels)


def extract_domain(url: str) -> str:
    """Safely extract validated lowercase hostname from an HTTP(S) URL."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
        if parsed.scheme.lower() not in ("http", "https"):
            return ""
        # Use parsed.hostname so @userinfo spoofing or explicit port never confuses host validation
        host = (parsed.hostname or "").strip().lower().rstrip(".")
        if not host or (parsed.username is not None) or (parsed.password is not None):
            return ""
    except Exception:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host if is_valid_hostname(host) else ""


def _domain_matches_set(domain: str, domain_set: frozenset[str]) -> bool:
    dom = (domain or "").strip().lower().rstrip(".")
    if dom.startswith("www."):
        dom = dom[4:]
    if not is_valid_hostname(dom):
        return False
    return any(dom == entry or dom.endswith("." + entry) for entry in domain_set)


def is_official_domain(domain: str) -> bool:
    """Return True strictly when validated hostname is an exact or official non-forum subdomain in OFFICIAL_DOC_DOMAINS."""
    dom = (domain or "").strip().lower().rstrip(".")
    if dom.startswith("www."):
        dom = dom[4:]
    if any(dom.startswith(prefix) for prefix in _COMMUNITY_SUBDOMAIN_PREFIXES):
        return False
    return _domain_matches_set(dom, OFFICIAL_DOC_DOMAINS)


def is_community_domain(domain: str) -> bool:
    """Return True strictly when validated hostname belongs to recognized COMMUNITY_DOMAINS or official forum subdomains."""
    dom = (domain or "").strip().lower().rstrip(".")
    if dom.startswith("www."):
        dom = dom[4:]
    if any(dom.startswith(prefix) for prefix in _COMMUNITY_SUBDOMAIN_PREFIXES) and _domain_matches_set(dom, OFFICIAL_DOC_DOMAINS):
        return True
    return _domain_matches_set(dom, COMMUNITY_DOMAINS)


def classify_source_domain(domain: str) -> str:
    """Classify a validated domain into OFFICIAL, COMMUNITY, or UNKNOWN."""
    if is_official_domain(domain):
        return "OFFICIAL"
    if is_community_domain(domain):
        return "COMMUNITY"
    return "UNKNOWN"


def infer_preferred_domains(query: str) -> List[str]:
    """Identify relevant official documentation domains for technical queries."""
    q = str(query or "")
    seen: List[str] = []
    for pattern, domains in _TOPIC_DOMAIN_HINTS:
        if pattern.search(q):
            for d in domains:
                if d not in seen:
                    seen.append(d)
    return seen


def normalize_url_key(url: str) -> str:
    """Normalize URL to remove scheme variance, trailing slashes, and tracking query params."""
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw)
        host = (parsed.hostname or parsed.netloc or "").lower()
        if host.startswith("www."):
            host = host[4:]
        path = re.sub(r"/+$", "", parsed.path or "") or "/"
        filtered_params = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if not k.lower().startswith("utm_") and k.lower() not in {"fbclid", "gclid", "ref", "source"}
        ]
        filtered_params.sort()
        return urlunparse(("https", host, path, "", urlencode(filtered_params), ""))
    except Exception:
        return raw.lower().rstrip("/")


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str
    source: str = ""
    published_at: Optional[str] = None
    domain: str = ""
    is_official: bool = False
    authority_tier: str = "unknown"  # "official" | "community" | "unknown"
    classification: str = "UNKNOWN"  # "OFFICIAL" | "COMMUNITY" | "UNKNOWN"
    score: float = 0.0


@dataclass(frozen=True)
class SourceConflict:
    topic: str  # "version_claim" | "date_or_lifecycle" | "recommendation"
    claim_a: str
    url_a: str
    domain_a: str
    date_a: Optional[str]
    claim_b: str
    url_b: str
    domain_b: str
    date_b: Optional[str]
    resolution_hint: str = ""


@dataclass
class ConflictAnalysis:
    has_conflicts: bool = False
    conflicts: List[SourceConflict] = field(default_factory=list)
    preferred_resolution: Optional[str] = None
    summary: str = ""


@dataclass
class InternetSearchResponse:
    query: str
    provider: str
    configured: bool
    success: bool
    results: List[SearchResult] = field(default_factory=list)
    duration_seconds: float = 0.0
    error: Optional[str] = None
    configuration_hint: str = (
        "Configure TAVILY_API_KEY, SERPER_API_KEY, BRAVE_SEARCH_API_KEY, "
        "or JARVIS_SEARCH_ENDPOINT in .env to enable live internet research."
    )
    queries_executed: List[str] = field(default_factory=list)
    raw_result_count: int = 0
    deduplicated_count: int = 0
    official_count: int = 0
    community_count: int = 0
    unknown_count: int = 0
    official_requested: bool = False
    used_fallback_search: bool = False
    verification_status: str = "standard"  # "verified_official" | "incomplete" | "no_official_sources" | "unavailable" | "standard"
    conflict_analysis: Optional[ConflictAnalysis] = None
    error_code: Optional[str] = None


_VERSION_CLAIM_RE = re.compile(
    r"(?:\b(?:latest|current|stable|newest)\b[^.\n]{0,36}?\bv?(\d+\.\d+(?:\.\d+)?)\b|"
    r"\bv?(\d+\.\d+(?:\.\d+)?)\b[^.\n]{0,24}?\b(?:is\s+the\s+)?(?:latest|current|stable)\b)",
    re.IGNORECASE,
)
_EXPLICIT_DATE_RE = re.compile(
    r"\b(20\d{2}-\d{2}-\d{2}|"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|"
    r"Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{1,2},?\s+20\d{2}|"
    r"\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|"
    r"Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+20\d{2})\b",
    re.IGNORECASE,
)
_LIFECYCLE_CUE_RE = re.compile(r"\b(?:released?|deprecated|deprecation|end[- ]of[- ]life|eol|support(?:ed)?\s+until|latest|stable)\b", re.I)
_SECURITY_TOPICS = (
    "rootless",
    "seccomp",
    "apparmor",
    "selinux",
    "mfa",
    "long-term credentials",
    "access keys",
    "privileged",
)


def _minor_branch(ver: str) -> str:
    parts = ver.split(".")
    return ".".join(parts[:2]) if len(parts) >= 2 else ver


def _authority_preference_score(item: SearchResult) -> Tuple[int, int, str]:
    url_l = (item.url or "").lower()
    is_release_hub = 1 if ("releases." in (item.domain or "") or "/releases" in url_l or "/release-notes" in url_l) else 0
    is_older_blog = 1 if re.search(r"/blog/20\d{2}/", url_l) else 0
    pub = str(item.published_at or "")
    return (is_release_hub, -is_older_blog, pub)


def detect_source_conflicts(results: List[SearchResult], query: str = "") -> ConflictAnalysis:
    """
    Detect factual disagreements across OFFICIAL sources on versions, release/deprecation dates,
    or security guidance without inventing missing dates or release numbers.
    """
    official = [r for r in (results or []) if r.classification == "OFFICIAL"]
    if len(official) < 2:
        return ConflictAnalysis(has_conflicts=False)

    conflicts: List[SourceConflict] = []
    seen_pairs: set[Tuple[str, str, str]] = set()

    def _is_canonical_release_hub(item: SearchResult) -> bool:
        url_l = (item.url or "").lower()
        dom_l = (item.domain or "").lower()
        return dom_l.startswith("releases.") or url_l.rstrip("/").endswith("/releases") or "/releases/" in url_l

    def _is_dated_release_blog(item: SearchResult) -> bool:
        return bool(re.search(r"/blog/20\d{2}/", (item.url or "").lower()))

    def _ver_tuple(v: str) -> Tuple[int, ...]:
        try:
            return tuple(int(p) for p in v.split("."))
        except Exception:
            return ()

    # 1. Version / latest stable release conflicts
    version_claims: List[Tuple[SearchResult, str]] = []
    for item in official:
        text = f"{item.title}. {item.snippet}"
        for m in _VERSION_CLAIM_RE.finditer(text):
            ver = (m.group(1) or m.group(2) or "").strip()
            if ver:
                version_claims.append((item, ver))
                break

    for i in range(len(version_claims)):
        item_a, ver_a = version_claims[i]
        for j in range(i + 1, len(version_claims)):
            item_b, ver_b = version_claims[j]
            if item_a.url == item_b.url or ver_a == ver_b:
                continue
            # Compatible if one is minor (1.37) and the other is patch on the same minor (1.37.2)
            if _minor_branch(ver_a) == _minor_branch(ver_b) and ("." in ver_a and "." in ver_b) and (ver_a.count(".") != ver_b.count(".")):
                continue
            # An older dated archival release blog (without explicit "latest stable" claim) naturally
            # discusses its older minor release and does not contradict a newer canonical release hub.
            va_t, vb_t = _ver_tuple(ver_a), _ver_tuple(ver_b)
            if _is_canonical_release_hub(item_a) and _is_dated_release_blog(item_b) and va_t > vb_t:
                if "latest stable" not in (item_b.snippet or "").lower() and "current stable" not in (item_b.snippet or "").lower():
                    continue
            if _is_canonical_release_hub(item_b) and _is_dated_release_blog(item_a) and vb_t > va_t:
                if "latest stable" not in (item_a.snippet or "").lower() and "current stable" not in (item_a.snippet or "").lower():
                    continue
            pair_key = ("version", min(ver_a, ver_b), max(ver_a, ver_b))
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)
            pref = item_a if _authority_preference_score(item_a) >= _authority_preference_score(item_b) else item_b
            conflicts.append(
                SourceConflict(
                    topic="version_claim",
                    claim_a=f"Claims latest/stable release {ver_a}",
                    url_a=item_a.url,
                    domain_a=item_a.domain,
                    date_a=item_a.published_at,
                    claim_b=f"Claims latest/stable release {ver_b}",
                    url_b=item_b.url,
                    domain_b=item_b.domain,
                    date_b=item_b.published_at,
                    resolution_hint=f"Prefer authoritative/newer official record at {pref.url}",
                )
            )

    # 2. Release / deprecation / EOL date conflicts when lifecycle cues match
    date_claims: List[Tuple[SearchResult, str]] = []
    for item in official:
        text = f"{item.title}. {item.snippet}"
        if not _LIFECYCLE_CUE_RE.search(text):
            continue
        date_match = _EXPLICIT_DATE_RE.search(text)
        explicit_date = date_match.group(1) if date_match else (item.published_at or "")
        if explicit_date:
            date_claims.append((item, explicit_date.strip()))

    if len(date_claims) >= 2 and not conflicts:
        # Compare distinct date strings across official sources mentioning latest/deprecated/EOL on same topic
        for i in range(len(date_claims)):
            item_a, d_a = date_claims[i]
            for j in range(i + 1, len(date_claims)):
                item_b, d_b = date_claims[j]
                if item_a.url == item_b.url or d_a.lower() == d_b.lower():
                    continue
                both_text = f"{item_a.snippet} {item_b.snippet}".lower()
                if any(k in both_text for k in ("latest", "deprecated", "deprecation", "end of life", "end-of-life", "eol", "release date")):
                    pair_key = ("date", min(d_a.lower(), d_b.lower()), max(d_a.lower(), d_b.lower()))
                    if pair_key in seen_pairs:
                        continue
                    seen_pairs.add(pair_key)
                    pref = item_a if _authority_preference_score(item_a) >= _authority_preference_score(item_b) else item_b
                    conflicts.append(
                        SourceConflict(
                            topic="date_or_lifecycle",
                            claim_a=f"States release/lifecycle date {d_a}",
                            url_a=item_a.url,
                            domain_a=item_a.domain,
                            date_a=item_a.published_at or d_a,
                            claim_b=f"States release/lifecycle date {d_b}",
                            url_b=item_b.url,
                            domain_b=item_b.domain,
                            date_b=item_b.published_at or d_b,
                            resolution_hint=f"Prefer authoritative release/lifecycle record at {pref.url}",
                        )
                    )

    # 3. Opposing security/configuration directives on the same topic
    for topic_kw in _SECURITY_TOPICS:
        aff = []
        neg = []
        for item in official:
            low = f"{item.title} {item.snippet}".lower()
            if topic_kw not in low:
                continue
            if re.search(rf"\b(?:recommend(?:ed|s)?|enable|require|use)\b[^.]*{re.escape(topic_kw)}|{re.escape(topic_kw)}[^.]*\b(?:recommended|enabled|required)\b", low):
                aff.append(item)
            if re.search(rf"\b(?:deprecated|avoid|disable|do not use|never use)\b[^.]*{re.escape(topic_kw)}|{re.escape(topic_kw)}[^.]*\b(?:deprecated|disabled|avoided)\b", low):
                neg.append(item)
        if aff and neg and aff[0].url != neg[0].url:
            pair_key = ("rec", topic_kw, aff[0].url)
            if pair_key not in seen_pairs:
                seen_pairs.add(pair_key)
                conflicts.append(
                    SourceConflict(
                        topic="recommendation",
                        claim_a=f"Recommends/requires '{topic_kw}'",
                        url_a=aff[0].url,
                        domain_a=aff[0].domain,
                        date_a=aff[0].published_at,
                        claim_b=f"Warns against/deprecates '{topic_kw}'",
                        url_b=neg[0].url,
                        domain_b=neg[0].domain,
                        date_b=neg[0].published_at,
                        resolution_hint="Review publication dates and specific workload applicability across both official pages.",
                    )
                )

    if not conflicts:
        return ConflictAnalysis(has_conflicts=False)

    summary_lines = [
        f"{c.topic}: {c.claim_a} ({c.url_a}) vs {c.claim_b} ({c.url_b})"
        for c in conflicts[:3]
    ]
    return ConflictAnalysis(
        has_conflicts=True,
        conflicts=conflicts,
        preferred_resolution=conflicts[0].resolution_hint,
        summary="; ".join(summary_lines),
    )


def normalize_search_result(
    title: str,
    url: str,
    snippet: str,
    source: str,
    published_at: Optional[str] = None,
    score: float = 0.0,
) -> Optional[SearchResult]:
    """Normalize and sanitize a raw search hit while preserving original source URL and safe classification."""
    clean_url = str(url or "").strip()
    if not clean_url:
        return None
    clean_title = sanitize_untrusted_web_text(title, max_chars=180) or clean_url
    clean_snippet = sanitize_untrusted_web_text(snippet, max_chars=480)
    domain = extract_domain(clean_url)
    classification = classify_source_domain(domain)
    official = classification == "OFFICIAL"
    tier = classification.lower()
    pub = str(published_at).strip() if published_at else None
    try:
        numeric_score = float(score or 0.0)
    except (TypeError, ValueError):
        numeric_score = 0.0
    return SearchResult(
        title=clean_title,
        url=clean_url,
        snippet=clean_snippet,
        source=source,
        published_at=pub,
        domain=domain,
        is_official=official,
        authority_tier=tier,
        classification=classification,
        score=numeric_score,
    )


def rank_and_deduplicate_results(
    results: List[SearchResult],
    query: str,
    max_results: int = 5,
) -> Tuple[List[SearchResult], int]:
    """
    Deduplicate normalized search hits and rank strictly OFFICIAL > COMMUNITY > UNKNOWN
    while preserving topic-domain affinity and relevance within each tier.
    """
    preferred_domains = set(infer_preferred_domains(query))
    query_terms = [
        tok
        for tok in re.findall(r"[a-z0-9._+-]{2,}", (query or "").lower())
        if tok not in _STOP_QUERY_TOKENS
    ]

    unique_items: List[SearchResult] = []
    seen_urls: set[str] = set()
    seen_domain_titles: set[Tuple[str, str]] = set()
    duplicates = 0

    for item in results:
        url_key = normalize_url_key(item.url)
        domain = item.domain or extract_domain(item.url)
        title_key = re.sub(r"\s+", " ", (item.title or "").lower()).strip()
        dt_key = (domain, title_key)
        if url_key in seen_urls or (title_key and domain and dt_key in seen_domain_titles):
            duplicates += 1
            continue
        seen_urls.add(url_key)
        if title_key and domain:
            seen_domain_titles.add(dt_key)

        classification = classify_source_domain(domain)
        official = classification == "OFFICIAL"
        tier = classification.lower()
        if (
            item.domain != domain
            or item.is_official != official
            or item.classification != classification
            or item.authority_tier != tier
        ):
            item = SearchResult(
                title=item.title,
                url=item.url,
                snippet=item.snippet,
                source=item.source,
                published_at=item.published_at,
                domain=domain,
                is_official=official,
                authority_tier=tier,
                classification=classification,
                score=item.score,
            )
        unique_items.append(item)

    def _rank_score(res: SearchResult) -> Tuple[int, float, float, int]:
        dom = res.domain or extract_domain(res.url)
        tier_rank = 2 if res.classification == "OFFICIAL" else (1 if res.classification == "COMMUNITY" else 0)
        domain_match = 3.0 if any(dom == p or dom.endswith("." + p) for p in preferred_domains) else 0.0
        haystack = f"{res.title} {res.snippet}".lower()
        overlap = sum(1 for t in query_terms if t in haystack)
        overlap_score = (overlap / max(1, len(query_terms))) if query_terms else 0.0
        pub_bonus = 0.15 if res.published_at else 0.0
        provider_score = min(1.0, max(0.0, float(res.score or 0.0)))
        sub_score = domain_match + overlap_score + pub_bonus + provider_score
        return (tier_rank, sub_score, provider_score, 1 if res.snippet else 0)

    ranked = sorted(unique_items, key=_rank_score, reverse=True)
    return ranked[: max(1, max_results)], duplicates


class InternetSearchProvider(Protocol):
    name: str

    def is_configured(self) -> bool:
        ...

    def search(self, query: str, max_results: int = 5, timeout: float = 8.0) -> InternetSearchResponse:
        ...


class TavilySearchProvider:
    name = "tavily"
    ENDPOINT = "https://api.tavily.com/search"

    def __init__(
        self,
        api_key: Optional[str] = None,
        session: Optional[requests.Session] = None,
        default_search_depth: Optional[str] = None,
    ):
        self.api_key = (api_key if api_key is not None else os.getenv("TAVILY_API_KEY", "")).strip()
        self.session = session or requests.Session()
        depth_env = (default_search_depth or os.getenv("JARVIS_TAVILY_SEARCH_DEPTH") or "basic").strip().lower()
        self.default_search_depth = depth_env if depth_env in ("basic", "advanced") else "basic"

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def search(
        self,
        query: str,
        max_results: int = 5,
        timeout: float = 8.0,
        search_depth: Optional[str] = None,
        include_domains: Optional[List[str]] = None,
        exclude_domains: Optional[List[str]] = None,
        topic: Optional[str] = None,
        include_answer: bool = False,
    ) -> InternetSearchResponse:
        t0 = time.monotonic()
        if not self.is_configured():
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=False,
                success=False,
                duration_seconds=round(time.monotonic() - t0, 4),
                error="TAVILY_API_KEY is not configured.",
                verification_status="unavailable",
                error_code="missing_api_key",
            )

        bounded_max = max(1, min(8, int(max_results or 5)))
        depth = (search_depth or self.default_search_depth or "basic").strip().lower()
        if depth not in ("basic", "advanced"):
            depth = "basic"

        payload: Dict[str, Any] = {
            "api_key": self.api_key,
            "query": query,
            "max_results": bounded_max,
            "search_depth": depth,
            "include_answer": bool(include_answer),
        }
        if include_domains:
            payload["include_domains"] = [str(d).strip().lower() for d in include_domains if str(d).strip()]
        if exclude_domains:
            payload["exclude_domains"] = [str(d).strip().lower() for d in exclude_domains if str(d).strip()]
        if topic in ("general", "news"):
            payload["topic"] = topic

        try:
            resp = self.session.post(
                self.ENDPOINT,
                json=payload,
                timeout=timeout,
            )
            dur = round(time.monotonic() - t0, 4)
            if resp.status_code != 200:
                return self._handle_http_error(resp, query=query, duration=dur)

            try:
                data = resp.json() or {}
            except ValueError as exc:
                return InternetSearchResponse(
                    query=query,
                    provider=self.name,
                    configured=True,
                    success=False,
                    duration_seconds=dur,
                    error=f"Tavily returned invalid JSON response: {exc}",
                    verification_status="unavailable",
                    error_code="invalid_response",
                )

            raw_items = data.get("results") or []
            normalized: List[SearchResult] = []
            for item in raw_items:
                if not isinstance(item, dict):
                    continue
                norm = normalize_search_result(
                    title=str(item.get("title") or "").strip(),
                    url=str(item.get("url") or "").strip(),
                    snippet=str(item.get("content") or item.get("raw_content") or item.get("snippet") or "").strip(),
                    source="tavily",
                    published_at=item.get("published_date") or item.get("published_at"),
                    score=item.get("score", 0.0),
                )
                if norm is not None:
                    normalized.append(norm)

            ranked, deduped = rank_and_deduplicate_results(normalized, query=query, max_results=bounded_max)
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=True,
                success=True,
                results=ranked,
                duration_seconds=dur,
                queries_executed=[query],
                raw_result_count=len(raw_items),
                deduplicated_count=deduped,
                official_count=sum(1 for item in ranked if item.classification == "OFFICIAL"),
                community_count=sum(1 for item in ranked if item.classification == "COMMUNITY"),
                unknown_count=sum(1 for item in ranked if item.classification == "UNKNOWN"),
            )
        except requests.exceptions.Timeout:
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=True,
                success=False,
                duration_seconds=round(time.monotonic() - t0, 4),
                error=f"Tavily search timed out after {timeout}s.",
                verification_status="unavailable",
                error_code="timeout",
            )
        except requests.exceptions.RequestException as exc:
            safe_exc = redact_sensitive_text(str(exc), explicit_secret=self.api_key)
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=True,
                success=False,
                duration_seconds=round(time.monotonic() - t0, 4),
                error=f"Tavily search request failed: {safe_exc}",
                verification_status="unavailable",
                error_code="network_error",
            )

    def _handle_http_error(self, resp: requests.Response, query: str, duration: float) -> InternetSearchResponse:
        status = int(getattr(resp, "status_code", 0) or 0)
        body_text = ""
        try:
            payload = resp.json()
            if isinstance(payload, dict):
                detail = payload.get("detail")
                if isinstance(detail, dict):
                    body_text = str(detail.get("error") or detail.get("message") or "")
                elif detail:
                    body_text = str(detail)
                else:
                    body_text = str(payload.get("error") or payload.get("message") or "")
        except Exception:
            body_text = str(getattr(resp, "text", "") or "")

        safe_body = redact_sensitive_text(body_text, explicit_secret=self.api_key)[:200]
        lowered_body = safe_body.lower()

        if status in (401, 403):
            code = "invalid_api_key"
            msg = "Tavily authentication failed (invalid or unauthorized TAVILY_API_KEY)."
        elif status == 429:
            code = "rate_limited"
            retry_after = ""
            headers = getattr(resp, "headers", None)
            if isinstance(headers, dict) or hasattr(headers, "get"):
                ra = headers.get("Retry-After")
                if ra:
                    retry_after = f" Retry after {ra}s."
            msg = f"Tavily API rate limit exceeded (HTTP 429).{retry_after}"
        elif status in (402, 432, 433) or any(
            k in lowered_body for k in ("credit", "quota", "usage limit", "exceeded your plan", "billing")
        ):
            code = "credits_exhausted"
            msg = f"Tavily API credits or usage limit exhausted (HTTP {status}). {safe_body}".strip()
        else:
            code = "http_error"
            msg = f"Tavily API error HTTP {status}: {safe_body}" if safe_body else f"Tavily API error HTTP {status}"

        return InternetSearchResponse(
            query=query,
            provider=self.name,
            configured=True,
            success=False,
            duration_seconds=duration,
            error=msg,
            verification_status="unavailable",
            error_code=code,
        )


class SerperSearchProvider:
    name = "serper"
    ENDPOINT = "https://google.serper.dev/search"

    def __init__(self, api_key: Optional[str] = None, session: Optional[requests.Session] = None):
        self.api_key = (api_key if api_key is not None else os.getenv("SERPER_API_KEY", "")).strip()
        self.session = session or requests.Session()

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def search(self, query: str, max_results: int = 5, timeout: float = 8.0) -> InternetSearchResponse:
        t0 = time.monotonic()
        if not self.is_configured():
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=False,
                success=False,
                duration_seconds=round(time.monotonic() - t0, 4),
                error="SERPER_API_KEY is not configured.",
                verification_status="unavailable",
                error_code="missing_api_key",
            )
        try:
            resp = self.session.post(
                self.ENDPOINT,
                headers={"X-API-KEY": self.api_key, "Content-Type": "application/json"},
                json={"q": query, "num": max_results},
                timeout=timeout,
            )
            dur = round(time.monotonic() - t0, 4)
            if resp.status_code != 200:
                safe_body = redact_sensitive_text(getattr(resp, "text", "")[:200], explicit_secret=self.api_key)
                return InternetSearchResponse(
                    query=query,
                    provider=self.name,
                    configured=True,
                    success=False,
                    duration_seconds=dur,
                    error=f"Serper API error HTTP {resp.status_code}: {safe_body}",
                    verification_status="unavailable",
                    error_code="http_error",
                )
            data = resp.json() or {}
            raw_items = data.get("organic") or []
            normalized = [
                n
                for item in raw_items[:max_results]
                if isinstance(item, dict)
                for n in [
                    normalize_search_result(
                        title=str(item.get("title") or "").strip(),
                        url=str(item.get("link") or "").strip(),
                        snippet=str(item.get("snippet") or "").strip(),
                        source="serper",
                        published_at=item.get("date"),
                    )
                ]
                if n is not None
            ]
            ranked, deduped = rank_and_deduplicate_results(normalized, query=query, max_results=max_results)
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=True,
                success=True,
                results=ranked,
                duration_seconds=dur,
                queries_executed=[query],
                raw_result_count=len(raw_items),
                deduplicated_count=deduped,
                official_count=sum(1 for item in ranked if item.classification == "OFFICIAL"),
                community_count=sum(1 for item in ranked if item.classification == "COMMUNITY"),
                unknown_count=sum(1 for item in ranked if item.classification == "UNKNOWN"),
            )
        except requests.exceptions.RequestException as exc:
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=True,
                success=False,
                duration_seconds=round(time.monotonic() - t0, 4),
                error=f"Serper search request failed: {redact_sensitive_text(str(exc), explicit_secret=self.api_key)}",
                verification_status="unavailable",
                error_code="network_error",
            )


class BraveSearchProvider:
    name = "brave"
    ENDPOINT = "https://api.search.brave.com/res/v1/web/search"

    def __init__(self, api_key: Optional[str] = None, session: Optional[requests.Session] = None):
        self.api_key = (api_key if api_key is not None else os.getenv("BRAVE_SEARCH_API_KEY", "")).strip()
        self.session = session or requests.Session()

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def search(self, query: str, max_results: int = 5, timeout: float = 8.0) -> InternetSearchResponse:
        t0 = time.monotonic()
        if not self.is_configured():
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=False,
                success=False,
                duration_seconds=round(time.monotonic() - t0, 4),
                error="BRAVE_SEARCH_API_KEY is not configured.",
                verification_status="unavailable",
                error_code="missing_api_key",
            )
        try:
            resp = self.session.get(
                self.ENDPOINT,
                headers={"Accept": "application/json", "X-Subscription-Token": self.api_key},
                params={"q": query, "count": max_results},
                timeout=timeout,
            )
            dur = round(time.monotonic() - t0, 4)
            if resp.status_code != 200:
                safe_body = redact_sensitive_text(getattr(resp, "text", "")[:200], explicit_secret=self.api_key)
                return InternetSearchResponse(
                    query=query,
                    provider=self.name,
                    configured=True,
                    success=False,
                    duration_seconds=dur,
                    error=f"Brave Search API error HTTP {resp.status_code}: {safe_body}",
                    verification_status="unavailable",
                    error_code="http_error",
                )
            data = resp.json() or {}
            web_results = ((data.get("web") or {}).get("results") or [])[:max_results]
            normalized = [
                n
                for item in web_results
                if isinstance(item, dict)
                for n in [
                    normalize_search_result(
                        title=str(item.get("title") or "").strip(),
                        url=str(item.get("url") or "").strip(),
                        snippet=str(item.get("description") or "").strip(),
                        source="brave",
                        published_at=item.get("age"),
                    )
                ]
                if n is not None
            ]
            ranked, deduped = rank_and_deduplicate_results(normalized, query=query, max_results=max_results)
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=True,
                success=True,
                results=ranked,
                duration_seconds=dur,
                queries_executed=[query],
                raw_result_count=len(web_results),
                deduplicated_count=deduped,
                official_count=sum(1 for item in ranked if item.classification == "OFFICIAL"),
                community_count=sum(1 for item in ranked if item.classification == "COMMUNITY"),
                unknown_count=sum(1 for item in ranked if item.classification == "UNKNOWN"),
            )
        except requests.exceptions.RequestException as exc:
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=True,
                success=False,
                duration_seconds=round(time.monotonic() - t0, 4),
                error=f"Brave search request failed: {redact_sensitive_text(str(exc), explicit_secret=self.api_key)}",
                verification_status="unavailable",
                error_code="network_error",
            )


class CustomEndpointSearchProvider:
    name = "custom_search"

    def __init__(
        self,
        endpoint: Optional[str] = None,
        api_key: Optional[str] = None,
        session: Optional[requests.Session] = None,
    ):
        self.endpoint = (endpoint if endpoint is not None else os.getenv("JARVIS_SEARCH_ENDPOINT", "")).strip()
        self.api_key = (api_key if api_key is not None else os.getenv("JARVIS_SEARCH_API_KEY", "")).strip()
        self.session = session or requests.Session()

    def is_configured(self) -> bool:
        return bool(self.endpoint)

    def search(self, query: str, max_results: int = 5, timeout: float = 8.0) -> InternetSearchResponse:
        t0 = time.monotonic()
        if not self.is_configured():
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=False,
                success=False,
                duration_seconds=round(time.monotonic() - t0, 4),
                error="JARVIS_SEARCH_ENDPOINT is not configured.",
                verification_status="unavailable",
                error_code="missing_api_key",
            )
        headers: Dict[str, str] = {"Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            resp = self.session.get(
                self.endpoint,
                headers=headers,
                params={"q": query, "max_results": max_results},
                timeout=timeout,
            )
            dur = round(time.monotonic() - t0, 4)
            if resp.status_code != 200:
                safe_body = redact_sensitive_text(getattr(resp, "text", "")[:200], explicit_secret=self.api_key)
                return InternetSearchResponse(
                    query=query,
                    provider=self.name,
                    configured=True,
                    success=False,
                    duration_seconds=dur,
                    error=f"Custom search error HTTP {resp.status_code}: {safe_body}",
                    verification_status="unavailable",
                    error_code="http_error",
                )
            data = resp.json() or {}
            raw_items = data.get("results") or []
            normalized = [
                n
                for item in raw_items[:max_results]
                if isinstance(item, dict)
                for n in [
                    normalize_search_result(
                        title=str(item.get("title") or "").strip(),
                        url=str(item.get("url") or "").strip(),
                        snippet=str(item.get("snippet") or item.get("content") or "").strip(),
                        source=self.name,
                        published_at=item.get("published_at") or item.get("published_date"),
                    )
                ]
                if n is not None
            ]
            ranked, deduped = rank_and_deduplicate_results(normalized, query=query, max_results=max_results)
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=True,
                success=True,
                results=ranked,
                duration_seconds=dur,
                queries_executed=[query],
                raw_result_count=len(raw_items),
                deduplicated_count=deduped,
                official_count=sum(1 for item in ranked if item.classification == "OFFICIAL"),
                community_count=sum(1 for item in ranked if item.classification == "COMMUNITY"),
                unknown_count=sum(1 for item in ranked if item.classification == "UNKNOWN"),
            )
        except requests.exceptions.RequestException as exc:
            return InternetSearchResponse(
                query=query,
                provider=self.name,
                configured=True,
                success=False,
                duration_seconds=round(time.monotonic() - t0, 4),
                error=f"Custom search request failed: {redact_sensitive_text(str(exc), explicit_secret=self.api_key)}",
                verification_status="unavailable",
                error_code="network_error",
            )


class InternetIntelligence:
    """
    Internet Intelligence facade and Official-Source Research Engine managed by JARVIS Central Intelligence.

    Auto-detects configured search providers from environment variables (preferring Tavily) or
    accepts an injected provider. Prioritizes verified official domains, enforces bounded fallback
    when official hits are scarce, and refuses to fabricate official verification or live results.
    """

    DEFAULT_CACHE_TTL_S = 60.0
    _COMPARE_SUBJECTS_RE = re.compile(
        r"\bcompare\s+([a-z0-9.+-]{2,24}(?:\s+swarm)?)\s+(?:and|with|vs\.?|versus)\s+([a-z0-9.+-]{2,24}(?:\s+swarm)?)",
        re.IGNORECASE,
    )

    def __init__(
        self,
        provider: Optional[InternetSearchProvider] = None,
        session: Optional[requests.Session] = None,
        cache_ttl_seconds: float = DEFAULT_CACHE_TTL_S,
    ):
        self._session = session or requests.Session()
        self._provider = provider or self._detect_configured_provider()
        self._cache_ttl_seconds = max(0.0, float(cache_ttl_seconds))
        self._cache: Dict[Tuple[Any, ...], Tuple[float, InternetSearchResponse]] = {}

    def _detect_configured_provider(self) -> Optional[InternetSearchProvider]:
        preferred = (os.getenv("JARVIS_SEARCH_PROVIDER") or "tavily").strip().lower()
        candidates: Dict[str, InternetSearchProvider] = {
            "tavily": TavilySearchProvider(session=self._session),
            "serper": SerperSearchProvider(session=self._session),
            "brave": BraveSearchProvider(session=self._session),
            "custom": CustomEndpointSearchProvider(session=self._session),
        }
        if preferred and preferred in candidates and candidates[preferred].is_configured():
            return candidates[preferred]
        for prov in candidates.values():
            if prov.is_configured():
                return prov
        return None

    @property
    def is_configured(self) -> bool:
        return self._provider is not None and self._provider.is_configured()

    @property
    def provider_name(self) -> str:
        return self._provider.name if self._provider is not None else "unconfigured"

    def _invoke_provider_search(
        self,
        query: str,
        max_results: int,
        timeout: float,
        search_depth: Optional[str] = None,
        include_domains: Optional[List[str]] = None,
    ) -> InternetSearchResponse:
        assert self._provider is not None
        cache_key = (
            self.provider_name,
            query.strip().lower(),
            int(max_results),
            search_depth or "",
            tuple(include_domains or ()),
        )
        now = time.monotonic()
        if self._cache_ttl_seconds > 0:
            cached = self._cache.get(cache_key)
            if cached and (now - cached[0]) <= self._cache_ttl_seconds and cached[1].success:
                return cached[1]

        extra_kwargs: Dict[str, Any] = {}
        try:
            sig = inspect.signature(self._provider.search)
            if search_depth and ("search_depth" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())):
                extra_kwargs["search_depth"] = search_depth
            if include_domains and ("include_domains" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())):
                extra_kwargs["include_domains"] = include_domains
        except (TypeError, ValueError):
            pass

        resp = self._provider.search(query, max_results=max_results, timeout=timeout, **extra_kwargs)
        if resp.success:
            ranked, deduped = rank_and_deduplicate_results(list(resp.results), query=query, max_results=max_results)
            resp = InternetSearchResponse(
                query=resp.query,
                provider=resp.provider,
                configured=resp.configured,
                success=True,
                results=ranked,
                duration_seconds=resp.duration_seconds,
                error=None,
                configuration_hint=resp.configuration_hint,
                queries_executed=resp.queries_executed or [query],
                raw_result_count=resp.raw_result_count or len(ranked) + deduped,
                deduplicated_count=max(resp.deduplicated_count, deduped),
                official_count=sum(1 for item in ranked if item.classification == "OFFICIAL"),
                community_count=sum(1 for item in ranked if item.classification == "COMMUNITY"),
                unknown_count=sum(1 for item in ranked if item.classification == "UNKNOWN"),
            )
            if self._cache_ttl_seconds > 0:
                self._cache[cache_key] = (now, resp)
        return resp

    def search(
        self,
        query: str,
        max_results: int = 5,
        timeout: float = 8.0,
        search_depth: Optional[str] = None,
        include_domains: Optional[List[str]] = None,
    ) -> InternetSearchResponse:
        raw_cleaned = (query or "").strip()
        if not raw_cleaned:
            return InternetSearchResponse(
                query="",
                provider=self.provider_name,
                configured=self.is_configured,
                success=False,
                error="Empty internet search query.",
                verification_status="unavailable",
                error_code="empty_query",
            )
        sanitized = sanitize_search_query(raw_cleaned)
        if not sanitized:
            return InternetSearchResponse(
                query="",
                provider=self.provider_name,
                configured=self.is_configured,
                success=False,
                error="Search query blocked from external transmission because it contained only private local/sensitive data.",
                verification_status="unavailable",
                error_code="privacy_blocked",
            )
        if not self.is_configured or self._provider is None:
            return InternetSearchResponse(
                query=sanitized,
                provider="unconfigured",
                configured=False,
                success=False,
                duration_seconds=0.0,
                error=(
                    "Live internet search provider is not configured. "
                    "Set TAVILY_API_KEY, SERPER_API_KEY, BRAVE_SEARCH_API_KEY, or JARVIS_SEARCH_ENDPOINT."
                ),
                verification_status="unavailable",
                error_code="missing_api_key",
            )
        return self._invoke_provider_search(
            sanitized,
            max_results=max_results,
            timeout=timeout,
            search_depth=search_depth,
            include_domains=include_domains,
        )

    def _plan_research_queries(
        self,
        sanitized_query: str,
        effort: str = "balanced",
        official_requested: bool = False,
    ) -> List[Tuple[str, Optional[List[str]]]]:
        """
        Build a bounded search plan prioritizing official domains when official
        documentation, releases, or vendor security guidance is requested.
        """
        preferred_domains = infer_preferred_domains(sanitized_query)
        wants_official = official_requested or bool(OFFICIAL_INTENT_RE.search(sanitized_query))
        include_doms = preferred_domains if (wants_official and preferred_domains) else None

        plan: List[Tuple[str, Optional[List[str]]]] = [(sanitized_query, include_doms)]
        if effort not in ("balanced", "deep"):
            return plan

        comp = self._COMPARE_SUBJECTS_RE.search(sanitized_query)
        if comp:
            subj_a = comp.group(1).strip()
            subj_b = comp.group(2).strip()
            private_anchors = {"architecture", "jarvis", "workspace", "local", "project", "setup", "config"}
            if subj_a.lower() not in private_anchors and subj_b.lower() not in private_anchors:
                if preferred_domains:
                    plan.append((f"{subj_a} {subj_b} official documentation comparison", preferred_domains))
                else:
                    plan.append((f"{subj_a} vs {subj_b} official documentation", None))
        return plan[:2]

    def research(
        self,
        query: str,
        effort: str = "balanced",
        max_results: int = 5,
        timeout: float = 10.0,
        official_requested: Optional[bool] = None,
        status_callback: Optional[Callable[[str], None]] = None,
    ) -> InternetSearchResponse:
        """
        Bounded official-prioritized research workflow:
        sanitize -> plan official/focused query -> domain-filtered search (with 1 bounded
        fallback if official results insufficient) -> classify OFFICIAL/COMMUNITY/UNKNOWN ->
        deduplicate & rank cleanly.
        """
        t0 = time.monotonic()
        sanitized = sanitize_search_query(query)
        if not (query or "").strip():
            return InternetSearchResponse(
                query="",
                provider=self.provider_name,
                configured=self.is_configured,
                success=False,
                error="Empty internet search query.",
                verification_status="unavailable",
                error_code="empty_query",
            )
        if not sanitized:
            return InternetSearchResponse(
                query="",
                provider=self.provider_name,
                configured=self.is_configured,
                success=False,
                error="Search query blocked from external transmission because it contained only private local/sensitive data.",
                verification_status="unavailable",
                error_code="privacy_blocked",
            )
        if not self.is_configured or self._provider is None:
            return InternetSearchResponse(
                query=sanitized,
                provider="unconfigured",
                configured=False,
                success=False,
                duration_seconds=0.0,
                error=(
                    "Live internet search provider is not configured. "
                    "Set TAVILY_API_KEY, SERPER_API_KEY, BRAVE_SEARCH_API_KEY, or JARVIS_SEARCH_ENDPOINT."
                ),
                verification_status="unavailable",
                error_code="missing_api_key",
            )

        is_official_req = (
            bool(official_requested)
            if official_requested is not None
            else bool(OFFICIAL_INTENT_RE.search(sanitized) or VERSION_QUERY_RE.search(sanitized))
        )
        effort_norm = (effort or "balanced").strip().lower()
        # Use 'advanced' search_depth when explicitly verifying official versions/recommendations or in deep effort
        search_depth = "advanced" if (effort_norm == "deep" or is_official_req) else "basic"
        per_call_max = min(4, max_results) if (effort_norm == "quick" and not is_official_req) else max_results

        query_plan = self._plan_research_queries(
            sanitized,
            effort=effort_norm,
            official_requested=is_official_req,
        )
        deduped_plan: List[Tuple[str, Optional[List[str]]]] = []
        seen_q: set[Tuple[str, Tuple[str, ...]]] = set()
        for q_text, doms in query_plan:
            key = (q_text.strip().lower(), tuple(doms or ()))
            if key not in seen_q:
                seen_q.add(key)
                deduped_plan.append((q_text, doms))

        if status_callback is not None:
            try:
                status_callback("RETRIEVING SOURCES")
            except Exception:
                pass

        responses: List[InternetSearchResponse] = []
        used_fallback = False
        executed_queries: List[str] = []

        if len(deduped_plan) == 1:
            q_text, doms = deduped_plan[0]
            executed_queries.append(q_text)
            first_resp = self._invoke_provider_search(
                q_text,
                max_results=per_call_max,
                timeout=timeout,
                search_depth=search_depth,
                include_domains=doms,
            )
            responses.append(first_resp)
            # Bounded fallback if domain-filtered search returned 0 official hits (insufficient official evidence)
            if first_resp.success and doms and first_resp.official_count == 0:
                used_fallback = True
                fb_resp = self._invoke_provider_search(
                    q_text,
                    max_results=per_call_max,
                    timeout=timeout,
                    search_depth="basic",
                    include_domains=None,
                )
                if fb_resp.success:
                    responses.append(fb_resp)
        else:
            executed_queries.extend(q_text for q_text, _ in deduped_plan)
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [
                    pool.submit(
                        self._invoke_provider_search,
                        q_text,
                        per_call_max,
                        timeout,
                        search_depth,
                        doms,
                    )
                    for q_text, doms in deduped_plan
                ]
                for fut in futures:
                    responses.append(fut.result())

        if status_callback is not None:
            try:
                status_callback("ANALYZING INFORMATION")
            except Exception:
                pass

        dur = round(time.monotonic() - t0, 4)
        succeeded = [r for r in responses if r.success]
        if not succeeded:
            first_err = responses[0]
            return InternetSearchResponse(
                query=sanitized,
                provider=first_err.provider,
                configured=first_err.configured,
                success=False,
                duration_seconds=dur,
                error=first_err.error,
                configuration_hint=first_err.configuration_hint,
                queries_executed=executed_queries,
                official_requested=is_official_req,
                verification_status="unavailable",
                error_code=first_err.error_code,
            )

        merged_results: List[SearchResult] = []
        total_raw = 0
        dedup_sum = 0
        for r in succeeded:
            merged_results.extend(r.results)
            total_raw += r.raw_result_count or len(r.results)
            dedup_sum += r.deduplicated_count

        ranked, extra_dedup = rank_and_deduplicate_results(merged_results, query=sanitized, max_results=max_results)
        official_cnt = sum(1 for item in ranked if item.classification == "OFFICIAL")
        community_cnt = sum(1 for item in ranked if item.classification == "COMMUNITY")
        unknown_cnt = sum(1 for item in ranked if item.classification == "UNKNOWN")

        if official_cnt > 0:
            v_status = "verified_official"
        elif is_official_req and (community_cnt > 0 or unknown_cnt > 0):
            v_status = "incomplete"
        elif is_official_req:
            v_status = "no_official_sources"
        elif ranked:
            v_status = "standard"
        else:
            v_status = "no_official_sources"

        conflicts = detect_source_conflicts(ranked, query=sanitized)

        return InternetSearchResponse(
            query=sanitized,
            provider=succeeded[0].provider,
            configured=True,
            success=True,
            results=ranked,
            duration_seconds=dur,
            queries_executed=executed_queries,
            raw_result_count=total_raw,
            deduplicated_count=dedup_sum + extra_dedup,
            official_count=official_cnt,
            community_count=community_cnt,
            unknown_count=unknown_cnt,
            official_requested=is_official_req,
            used_fallback_search=used_fallback,
            verification_status=v_status,
            conflict_analysis=conflicts,
        )
