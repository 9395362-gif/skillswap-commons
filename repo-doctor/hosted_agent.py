"""
RepoDoctor — Agentverse Hosted Single-File uAgent (Self-Contained).

Deployment instructions (Agentverse Hosted Editor):
1. Open https://agentverse.ai -> Agents -> New Agent -> Hosted Agent.
2. Paste this entire file verbatim into the Agentverse hosted editor (`agent.py`).
   No local helper files or third-party HTTP libraries are required.
3. Click Start. Agentverse injects the hosted agent's identity automatically
   (note `Agent(name="RepoDoctor")` has no seed/mailbox/port arguments) and
   registers the Agent Chat Protocol via `publish_manifest=True`.
4. Edit your Agentverse Profile README & description so ASI:One discovers and
   indexes RepoDoctor accurately (include supported inputs and example prompts).
5. Optional Agentverse Secrets / env vars (none required):
   - `GITHUB_TOKEN`: raises GitHub REST API rate limit from 60 to 5,000 req/hr
   - `MS_PROJECT_ID` + `MS_INGEST_KEY`: enables Merry Shipmas usage telemetry
   - `AGENT_SLA_SECONDS`: reply deadline in seconds (default 15)
   Note: Hosted Agentverse may inject `ASI1_API_KEY`; RepoDoctor does NOT
   depend on it or on any LLM API key.
6. Example prompts to test in Inspector or ASI:One:
   - Check the health of github.com/fetchai/uAgents
   - compare fetchai/uAgents vs pallets/flask
   - top
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Sequence
from uuid import uuid4

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    EndSessionContent,
    StartSessionContent,
    TextContent,
    chat_protocol_spec,
)

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(name)s: %(message)s")
LOGGER = logging.getLogger("repodoctor.hosted")

GITHUB_API_BASE = "https://api.github.com"
GITHUB_RAW_BASE = "https://raw.githubusercontent.com"
USER_AGENT = "RepoDoctor-Agent/1.0"
DEFAULT_HTTP_TIMEOUT = 5.0
README_TOTAL_TIMEOUT = 3.0
README_PER_REQUEST_TIMEOUT = 1.5
README_CANDIDATE_FILENAMES: tuple[str, ...] = (
    "README.md",
    "readme.md",
    "Readme.md",
    "README.rst",
    "README",
)
CACHE_TTL_SECONDS = 900.0
CACHE_MAX_ENTRIES = 128
DEFAULT_SLA_SECONDS = 15.0
DEFAULT_USERS_ENDPOINT = "https://app.merryshipmas.com/api/v1/public/users"
EXAMPLE_PROMPT = "Check the health of github.com/fetchai/uAgents"
COMPARE_EXAMPLE_PROMPT = "compare fetchai/uAgents vs pallets/flask"
RULE_MODEL_ID = "rule-based-v1"

CURATED_EXAMPLE_REPOS: tuple[tuple[str, str], ...] = (
    ("fetchai/uAgents", "Fetch.ai decentralized autonomous agent framework"),
    ("fastapi/fastapi", "Modern, high-performance Python web API framework"),
    ("pallets/flask", "Lightweight Python WSGI web application framework"),
    ("vercel/next.js", "Full-stack React framework for production web apps"),
    ("pytorch/pytorch", "Open-source deep learning & tensor computation library"),
    ("psf/requests", "Classic, human-friendly Python HTTP library"),
)

# Transparent, deterministic rule-based scoring weights (sum = 100 points).
# Archived repositories receive 0/10 for maintenance and are capped at 65.
SCORING_WEIGHTS: dict[str, int] = {
    "activity": 25,       # Recency of latest push (pushed_at from repo payload)
    "readme": 15,         # Presence of a repository README (via raw host HEAD probe)
    "license": 10,        # Recognized OSI/SPDX license
    "maintenance": 10,    # Active (not archived) repository status
    "popularity": 20,     # Community adoption: stars (14) + forks (6)
    "issue_health": 10,   # Open issue backlog relative to star count
    "metadata": 10,       # Description (5) + topics (3) + homepage (2)
}
ARCHIVED_SCORE_CAP = 65

_TRAILING_PUNCT = ".,;:!?)]}\"'>`"

_RESERVED_GITHUB_OWNERS = frozenset(
    {
        "about",
        "account",
        "apps",
        "collections",
        "contact",
        "customer-stories",
        "enterprise",
        "events",
        "explore",
        "features",
        "gist",
        "issues",
        "join",
        "login",
        "logout",
        "marketplace",
        "new",
        "notifications",
        "organizations",
        "orgs",
        "pricing",
        "pulls",
        "readme",
        "search",
        "security",
        "settings",
        "signup",
        "site",
        "sponsors",
        "team",
        "topics",
        "trending",
    }
)

_NON_REPO_PAIRS = frozenset(
    {
        "and/or",
        "either/or",
        "he/she",
        "his/her",
        "i/o",
        "n/a",
        "on/off",
        "pros/cons",
        "true/false",
        "w/o",
        "yes/no",
    }
)

_GITHUB_SSH_RE = re.compile(
    r"(?:ssh://)?git@github\.com[:/]"
    r"(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9_-]{0,37}[A-Za-z0-9])?)/"
    r"(?P<repo>[A-Za-z0-9._-]{1,100})",
    re.IGNORECASE,
)

_GITHUB_URL_RE = re.compile(
    r"(?<![A-Za-z0-9.-])(?:https?://)?(?:www\.)?github\.com/"
    r"(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9_-]{0,37}[A-Za-z0-9])?)/"
    r"(?P<repo>[A-Za-z0-9._-]{1,100})(?:[/?#][^\s]*)?",
    re.IGNORECASE,
)

_NON_GITHUB_URL_RE = re.compile(
    r"(?:https?|ssh|ftp)://\S+"
    r"|\b[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.(?:com|org|net|io|dev|ai|co|edu|gov|gg|me|app|xyz)/\S+",
    re.IGNORECASE,
)

_BARE_OWNER_REPO_RE = re.compile(
    r"(?<![A-Za-z0-9_./:@-])"
    r"(?P<owner>[A-Za-z0-9](?:[A-Za-z0-9_-]{0,37}[A-Za-z0-9])?)/"
    r"(?P<repo>[A-Za-z0-9._-]{1,100})"
    r"(?![A-Za-z0-9_/-])"
)

_HELP_CMD_RE = re.compile(r"^/?help[?!.\s]*$", re.IGNORECASE)
_TOP_CMD_RE = re.compile(
    r"^/?(?:top|examples|popular)(?:\s+(?:repos|repositories|examples|prompts))?[?!.\s]*$",
    re.IGNORECASE,
)
_COMPARE_KEYWORD_RE = re.compile(r"(?:^|\s)/?compare\b", re.IGNORECASE)

_TOKEN_PLACEHOLDERS = frozenset(
    {
        "your-github-token",
        "ghp_replace_me",
        "replace-with-github-token",
    }
)


class RepoDoctorError(Exception):
    """Base exception for RepoDoctor GitHub diagnostics."""


class RepoNotFoundError(RepoDoctorError):
    """Raised when the requested repository is missing or private (HTTP 404)."""

    def __init__(self, repo_ref: RepoRef) -> None:
        self.repo_ref = repo_ref
        super().__init__(f"Repository not found: {repo_ref.full_name}")


class GitHubRateLimitError(RepoDoctorError):
    """Raised when GitHub API rate limiting blocks the request (HTTP 403/429)."""

    def __init__(self, repo_ref: RepoRef, reset_timestamp: int | None = None) -> None:
        self.repo_ref = repo_ref
        self.reset_timestamp = reset_timestamp
        super().__init__(f"GitHub API rate limit exceeded while inspecting {repo_ref.full_name}")


class GitHubNetworkError(RepoDoctorError):
    """Raised on network failures or HTTP timeouts reaching GitHub."""

    def __init__(self, repo_ref: RepoRef, detail: str, *, is_timeout: bool = False) -> None:
        self.repo_ref = repo_ref
        self.detail = detail
        self.is_timeout = is_timeout
        super().__init__(detail)


class GitHubAPIError(RepoDoctorError):
    """Raised on unexpected non-200 responses from the GitHub API."""

    def __init__(self, repo_ref: RepoRef, status_code: int, detail: str = "") -> None:
        self.repo_ref = repo_ref
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"GitHub API HTTP {status_code}: {detail}")


@dataclass(frozen=True)
class RepoRef:
    """Normalized GitHub owner/repository reference."""

    owner: str
    repo: str

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.repo}"

    @property
    def html_url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}"


@dataclass(frozen=True)
class RepoMetrics:
    """Normalized metadata gathered from GitHub REST API endpoints."""

    full_name: str
    html_url: str
    description: str
    stars: int
    forks: int
    watchers: int
    open_issues: int
    has_issues: bool
    language: str
    license_spdx: str
    license_name: str
    has_readme: bool | None
    archived: bool
    created_at: str | None
    pushed_at: str | None
    latest_commit_at: str | None
    latest_commit_fallback: bool
    default_branch: str
    homepage: str
    topics: tuple[str, ...]


@dataclass(frozen=True)
class ScoreBreakdown:
    """Category-by-category transparent health score breakdown."""

    activity: int
    readme: int
    license: int
    maintenance: int
    popularity: int
    issue_health: int
    metadata: int
    raw_total: int
    total: int
    archived_capped: bool
    label: str


@dataclass(frozen=True)
class HealthReport:
    """Complete health evaluation ready to render as Markdown."""

    metrics: RepoMetrics
    score: ScoreBreakdown
    verdict: str
    suggestions: tuple[str, str, str]
    latency_ms: int
    status: str = "completed"
    model: str = RULE_MODEL_ID
    from_cache: bool = False
    is_stale: bool = False
    cache_age_seconds: float | None = None
    stale_notice: str = ""


@dataclass(frozen=True)
class _CacheEntry:
    """In-memory cached repository metrics snapshot keyed by monotonic clock."""

    metrics: RepoMetrics
    cached_at: float


# Module-level in-memory cache (no disk persistence). If Agentverse restarts or
# reimports this module, globals reset to an empty cache and degrade cleanly to
# normal live fetches.
_CACHE_LOCK = threading.Lock()
_METRICS_CACHE: OrderedDict[str, _CacheEntry] = OrderedDict()


def clear_cache() -> None:
    """Clear the in-memory repository metrics cache (useful for tests)."""
    with _CACHE_LOCK:
        _METRICS_CACHE.clear()


def _cache_key(repo_ref: RepoRef) -> str:
    return repo_ref.full_name.lower()


def _cache_get(key: str, *, ttl: float = CACHE_TTL_SECONDS) -> tuple[_CacheEntry | None, bool, float]:
    """Return `(entry, is_fresh, age_seconds)` without removing expired entries (for stale fallback)."""
    now_mono = time.monotonic()
    with _CACHE_LOCK:
        entry = _METRICS_CACHE.get(key)
        if entry is None:
            return None, False, 0.0
        age = max(0.0, now_mono - entry.cached_at)
        is_fresh = ttl > 0 and age < ttl
        if is_fresh:
            _METRICS_CACHE.move_to_end(key)
        return entry, is_fresh, age


def _cache_put(key: str, metrics: RepoMetrics, *, ttl: float = CACHE_TTL_SECONDS) -> None:
    """Store `metrics` under `key`, evicting expired entries first then oldest entries past cap."""
    now_mono = time.monotonic()
    entry = _CacheEntry(metrics=metrics, cached_at=now_mono)
    with _CACHE_LOCK:
        _METRICS_CACHE[key] = entry
        _METRICS_CACHE.move_to_end(key)
        if len(_METRICS_CACHE) > CACHE_MAX_ENTRIES:
            expired_keys = [
                k
                for k, v in _METRICS_CACHE.items()
                if k != key and (ttl <= 0 or (now_mono - v.cached_at) >= ttl)
            ]
            for k in expired_keys:
                _METRICS_CACHE.pop(k, None)
                if len(_METRICS_CACHE) <= CACHE_MAX_ENTRIES:
                    break
            while len(_METRICS_CACHE) > CACHE_MAX_ENTRIES:
                _METRICS_CACHE.popitem(last=False)


def _cache_evict(key: str) -> None:
    with _CACHE_LOCK:
        _METRICS_CACHE.pop(key, None)


def _format_cache_age(age_seconds: float | None) -> str:
    if age_seconds is None or age_seconds < 60:
        return "less than a minute ago"
    if age_seconds < 3600:
        mins = int(age_seconds // 60)
        return f"{mins} minute{'s' if mins != 1 else ''} ago"
    if age_seconds < 86400:
        hours = int(age_seconds // 3600)
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = int(age_seconds // 86400)
    return f"{days} day{'s' if days != 1 else ''} ago"


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        parsed = float(raw)
        return parsed if parsed > 0 else default
    except ValueError:
        return default


# --- Inlined Merry Shipmas telemetry hook (env-gated, non-blocking, fail-safe) ---


def _post_telemetry_ping(sender: str) -> None:
    project_id = os.getenv("MS_PROJECT_ID", "").strip()
    ingest_key = os.getenv("MS_INGEST_KEY", "").strip()
    endpoint = (os.getenv("MS_USERS_ENDPOINT") or DEFAULT_USERS_ENDPOINT).strip()
    debug = os.getenv("MS_TELEMETRY_DEBUG", "").strip().lower() in ("1", "true", "yes")
    clean_sender = (sender or "").strip()
    if not (project_id and ingest_key and clean_sender):
        return

    digest = hmac.digest(
        ingest_key.encode("utf-8"),
        f"{project_id}:fetch:{clean_sender}".encode("utf-8"),
        "sha256",
    ).hex()
    payload = json.dumps(
        {
            "project_id": project_id,
            "channel": "fetch",
            "hashed_person_id": f"u_{digest[:24]}",
        }
    ).encode("utf-8")

    try:
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        req.add_unredirected_header("X-MS-Ingest-Key", ingest_key)
        with urllib.request.urlopen(req, timeout=3) as resp:
            if debug:
                LOGGER.info("Shipmas telemetry ping HTTP %s", getattr(resp, "status", 200))
    except Exception as exc:
        if debug:
            LOGGER.warning("Shipmas telemetry ping failed: %s", type(exc).__name__)


def track_shipmas_user(sender: str) -> None:
    """Schedule a non-blocking telemetry ping when MS_PROJECT_ID and MS_INGEST_KEY are set."""
    try:
        loop = asyncio.get_running_loop()
        loop.run_in_executor(None, _post_telemetry_ping, sender)
    except RuntimeError:
        _post_telemetry_ping(sender)


# --- Inlined GitHub parsing, REST API client, scoring, and Markdown formatting ---


def _clean_repo_segment(raw_repo: str) -> str:
    cleaned = raw_repo.strip().rstrip(_TRAILING_PUNCT)
    if cleaned.lower().endswith(".git"):
        cleaned = cleaned[:-4]
    return cleaned.rstrip(_TRAILING_PUNCT)


def _validate_owner_repo(owner: str, raw_repo: str) -> RepoRef | None:
    clean_owner = owner.strip()
    clean_repo = _clean_repo_segment(raw_repo)
    if not clean_owner or not clean_repo:
        return None
    if clean_owner.lower() in _RESERVED_GITHUB_OWNERS:
        return None
    if clean_repo in (".", ".."):
        return None
    return RepoRef(owner=clean_owner, repo=clean_repo)


def parse_repo_input(text: str) -> RepoRef | None:
    """Extract a GitHub `(owner, repo)` reference from URLs, SSH paths, or sentences."""
    if not text or not isinstance(text, str):
        return None

    for pattern in (_GITHUB_SSH_RE, _GITHUB_URL_RE):
        for match in pattern.finditer(text):
            ref = _validate_owner_repo(match.group("owner"), match.group("repo"))
            if ref is not None:
                return ref

    scrubbed = _NON_GITHUB_URL_RE.sub(" ", text)
    for match in _BARE_OWNER_REPO_RE.finditer(scrubbed):
        ref = _validate_owner_repo(match.group("owner"), match.group("repo"))
        if ref is None:
            continue
        if ref.full_name.lower() in _NON_REPO_PAIRS:
            continue
        if ref.owner.isdigit() and ref.repo.isdigit():
            continue
        return ref

    return None


def _extract_repos_with_spans(text: str) -> tuple[list[RepoRef], str]:
    """Extract all GitHub repo references in text order plus text with repo spans blanked."""
    if not text or not isinstance(text, str):
        return [], ""

    found: list[tuple[int, RepoRef]] = []
    chars = list(text)

    def _blank(start: int, end: int) -> None:
        for idx in range(start, end):
            chars[idx] = " "

    for pattern in (_GITHUB_SSH_RE, _GITHUB_URL_RE):
        current = "".join(chars)
        for match in pattern.finditer(current):
            ref = _validate_owner_repo(match.group("owner"), match.group("repo"))
            if ref is not None:
                found.append((match.start(), ref))
                _blank(match.start(), match.end())

    remaining = "".join(chars)
    for match in _NON_GITHUB_URL_RE.finditer(remaining):
        _blank(match.start(), match.end())

    remaining = "".join(chars)
    for match in _BARE_OWNER_REPO_RE.finditer(remaining):
        ref = _validate_owner_repo(match.group("owner"), match.group("repo"))
        if ref is None:
            continue
        if ref.full_name.lower() in _NON_REPO_PAIRS:
            continue
        if ref.owner.isdigit() and ref.repo.isdigit():
            continue
        found.append((match.start(), ref))
        _blank(match.start(), match.end())

    found.sort(key=lambda item: item[0])
    return [ref for _, ref in found], "".join(chars)


def parse_all_repo_inputs(text: str) -> list[RepoRef]:
    """Extract all GitHub `(owner, repo)` references from free-form text in order."""
    repos, _ = _extract_repos_with_spans(text)
    return repos


def parse_command(text: str) -> tuple[str, Any] | None:
    """Parse shortcut commands (`help`, `top`/`examples`/`popular`, `compare`) independently."""
    if not text or not isinstance(text, str):
        return None
    stripped = text.strip()
    if not stripped:
        return None

    if _HELP_CMD_RE.fullmatch(stripped):
        return ("help", None)

    if _TOP_CMD_RE.fullmatch(stripped):
        return ("top", None)

    repos, non_repo_text = _extract_repos_with_spans(stripped)
    if len(repos) >= 2 and _COMPARE_KEYWORD_RE.search(non_repo_text):
        extra_count = max(0, len(repos) - 2)
        return ("compare", (repos[0], repos[1], extra_count))

    return None


def _get_github_token() -> str:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    if not token or token.lower() in _TOKEN_PLACEHOLDERS or token.startswith("replace-with-"):
        return ""
    return token


def _build_headers() -> dict[str, str]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = _get_github_token()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _parse_reset_timestamp(headers: Any) -> int | None:
    if headers is None:
        return None
    raw = headers.get("X-RateLimit-Reset")
    if not raw:
        return None
    try:
        return int(str(raw).strip())
    except ValueError:
        return None


def _is_rate_limit_error(code: int, headers: Any, body: str) -> bool:
    if code == 429:
        return True
    if code != 403:
        return False
    remaining = str(headers.get("X-RateLimit-Remaining", "")).strip() if headers is not None else ""
    if remaining == "0":
        return True
    lowered = body.lower()
    return "rate limit" in lowered or "abuse detection" in lowered


def _github_get_json(url: str, *, repo_ref: RepoRef, timeout: float) -> Any:
    req = urllib.request.Request(url, headers=_build_headers(), method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:400]
        except Exception:
            pass
        if exc.code == 404:
            raise RepoNotFoundError(repo_ref) from exc
        if _is_rate_limit_error(exc.code, exc.headers, err_body):
            raise GitHubRateLimitError(repo_ref, _parse_reset_timestamp(exc.headers)) from exc
        raise GitHubAPIError(repo_ref, exc.code, err_body) from exc
    except urllib.error.URLError as exc:
        is_timeout = isinstance(exc.reason, (TimeoutError, socket.timeout))
        raise GitHubNetworkError(repo_ref, str(exc.reason or exc), is_timeout=is_timeout) from exc
    except (TimeoutError, socket.timeout) as exc:
        raise GitHubNetworkError(repo_ref, "Request timed out", is_timeout=True) from exc
    except OSError as exc:
        raise GitHubNetworkError(repo_ref, str(exc), is_timeout=False) from exc

    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GitHubAPIError(repo_ref, 502, "Malformed JSON returned by GitHub API") from exc


def _check_readme_exists(
    owner: str,
    repo: str,
    default_branch: str,
    *,
    timeout: float = README_TOTAL_TIMEOUT,
) -> bool | None:
    """
    Probe README existence via HEAD requests to `raw.githubusercontent.com`.

    Why raw host HEAD instead of `GET /repos/{owner}/{repo}/readme`:
    - `raw.githubusercontent.com` is served by Fastly CDN and does NOT count
      against the `api.github.com` 60 req/hr unauthenticated rate-limit quota.
    - HEAD avoids transferring file bodies and keeps latency low.
    - Preserves `/` in branch names like `release/v1.0` via `quote(..., safe='/')`
      and returns `None` (unknown) on any non-404/network error.
    """
    branch = (default_branch or "main").strip().strip("/") or "main"
    owner_q = urllib.parse.quote(owner, safe="")
    repo_q = urllib.parse.quote(repo, safe="")
    branch_q = urllib.parse.quote(branch, safe="/")

    total_budget = max(0.5, min(timeout, README_TOTAL_TIMEOUT))
    deadline = time.perf_counter() + total_budget
    # Do not attach GITHUB_TOKEN to raw.githubusercontent.com (public CDN host).
    headers = {"User-Agent": USER_AGENT}

    for filename in README_CANDIDATE_FILENAMES:
        remaining = deadline - time.perf_counter()
        if remaining <= 0.05:
            return None
        req_timeout = min(README_PER_REQUEST_TIMEOUT, remaining)
        filename_q = urllib.parse.quote(filename, safe="")
        url = f"{GITHUB_RAW_BASE}/{owner_q}/{repo_q}/{branch_q}/{filename_q}"
        req = urllib.request.Request(url, headers=headers, method="HEAD")
        try:
            with urllib.request.urlopen(req, timeout=req_timeout) as resp:
                status = getattr(resp, "status", 200)
                if 200 <= status < 300:
                    return True
                return None
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                continue
            return None
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError):
            return None

    return False


def fetch_repo_metrics(
    repo_ref: RepoRef,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
) -> RepoMetrics:
    """Fetch repository metadata (1 GitHub API call) and probe README via raw host."""
    owner_q = urllib.parse.quote(repo_ref.owner, safe="")
    repo_q = urllib.parse.quote(repo_ref.repo, safe="")
    repo_url = f"{GITHUB_API_BASE}/repos/{owner_q}/{repo_q}"

    data = _github_get_json(repo_url, repo_ref=repo_ref, timeout=timeout)
    if not isinstance(data, dict):
        raise GitHubAPIError(repo_ref, 502, "Unexpected GitHub repository payload")

    canonical_full_name = str(data.get("full_name") or repo_ref.full_name)
    if "/" in canonical_full_name:
        raw_owner, raw_repo = canonical_full_name.split("/", 1)
    else:
        raw_owner, raw_repo = repo_ref.owner, repo_ref.repo

    default_branch = str(data.get("default_branch") or "main").strip() or "main"
    pushed_at = str(data.get("pushed_at") or "").strip() or None

    has_readme = _check_readme_exists(
        raw_owner,
        raw_repo,
        default_branch,
        timeout=min(timeout, README_TOTAL_TIMEOUT),
    )

    license_obj = data.get("license")
    license_spdx = "none"
    license_name = "None"
    if isinstance(license_obj, dict):
        spdx_raw = str(license_obj.get("spdx_id") or "").strip()
        name_raw = str(license_obj.get("name") or "").strip()
        if spdx_raw and spdx_raw.upper() != "NOASSERTION":
            license_spdx = spdx_raw
            license_name = name_raw or spdx_raw
        elif name_raw:
            license_spdx = "NOASSERTION"
            license_name = name_raw

    subscribers = data.get("subscribers_count")
    watchers = int(subscribers if subscribers is not None else (data.get("watchers_count") or 0))
    raw_topics = data.get("topics") or []
    topics = tuple(str(t).strip() for t in raw_topics if isinstance(t, str) and t.strip())

    return RepoMetrics(
        full_name=canonical_full_name,
        html_url=str(data.get("html_url") or repo_ref.html_url),
        description=str(data.get("description") or "").strip(),
        stars=max(0, int(data.get("stargazers_count") or 0)),
        forks=max(0, int(data.get("forks_count") or 0)),
        watchers=max(0, watchers),
        open_issues=max(0, int(data.get("open_issues_count") or 0)),
        has_issues=bool(data.get("has_issues", True)),
        language=str(data.get("language") or "Not detected"),
        license_spdx=license_spdx,
        license_name=license_name,
        has_readme=has_readme,
        archived=bool(data.get("archived", False)),
        created_at=str(data.get("created_at") or "").strip() or None,
        pushed_at=pushed_at,
        # Activity is derived from `pushed_at` (no /commits call); fields kept for compatibility.
        latest_commit_at=pushed_at,
        latest_commit_fallback=True,
        default_branch=default_branch,
        homepage=str(data.get("homepage") or "").strip(),
        topics=topics,
    )


def parse_iso_datetime(iso_ts: str | None) -> datetime | None:
    if not iso_ts:
        return None
    cleaned = iso_ts.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(cleaned)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def days_since(iso_ts: str | None, *, now: datetime | None = None) -> float | None:
    dt = parse_iso_datetime(iso_ts)
    if dt is None:
        return None
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    return max(0.0, (ref_now - dt).total_seconds() / 86400.0)


def format_relative_time(iso_ts: str | None, *, now: datetime | None = None) -> str:
    dt = parse_iso_datetime(iso_ts)
    if dt is None:
        return "Unknown"
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    seconds = max(0.0, (ref_now - dt).total_seconds())

    if seconds < 60:
        rel = "just now"
    elif seconds < 3600:
        mins = int(seconds // 60)
        rel = f"{mins} minute{'s' if mins != 1 else ''} ago"
    elif seconds < 86400:
        hours = int(seconds // 3600)
        rel = f"{hours} hour{'s' if hours != 1 else ''} ago"
    elif seconds < 30 * 86400:
        days = int(seconds // 86400)
        rel = f"{days} day{'s' if days != 1 else ''} ago"
    elif seconds < 365 * 86400:
        months = max(1, int(seconds // (30 * 86400)))
        rel = f"{months} month{'s' if months != 1 else ''} ago"
    else:
        years = max(1, int(seconds // (365 * 86400)))
        rel = f"{years} year{'s' if years != 1 else ''} ago"

    return f"{dt.strftime('%Y-%m-%d')} ({rel})"


def score_repository(
    metrics: RepoMetrics,
    *,
    now: datetime | None = None,
) -> ScoreBreakdown:
    """Compute a deterministic 0-100 health score using documented rule weights."""
    activity_days = days_since(metrics.pushed_at or metrics.latest_commit_at, now=now)
    if activity_days is None:
        activity_pts = 5
    elif activity_days <= 14:
        activity_pts = 25
    elif activity_days <= 30:
        activity_pts = 22
    elif activity_days <= 90:
        activity_pts = 17
    elif activity_days <= 180:
        activity_pts = 11
    elif activity_days <= 365:
        activity_pts = 6
    else:
        activity_pts = 2

    if metrics.has_readme is True:
        readme_pts = 15
    elif metrics.has_readme is None:
        readme_pts = 7
    else:
        readme_pts = 0

    if metrics.license_spdx not in ("none", "NOASSERTION", ""):
        license_pts = 10
    elif metrics.license_spdx == "NOASSERTION":
        license_pts = 6
    else:
        license_pts = 0

    maintenance_pts = 0 if metrics.archived else 10

    if metrics.stars >= 1000:
        star_pts = 14
    elif metrics.stars >= 250:
        star_pts = 12
    elif metrics.stars >= 50:
        star_pts = 9
    elif metrics.stars >= 10:
        star_pts = 6
    elif metrics.stars >= 1:
        star_pts = 3
    else:
        star_pts = 0

    if metrics.forks >= 200:
        fork_pts = 6
    elif metrics.forks >= 50:
        fork_pts = 5
    elif metrics.forks >= 10:
        fork_pts = 4
    elif metrics.forks >= 2:
        fork_pts = 2
    elif metrics.forks >= 1:
        fork_pts = 1
    else:
        fork_pts = 0
    popularity_pts = star_pts + fork_pts

    if not metrics.has_issues:
        issue_pts = 7
    elif metrics.open_issues == 0:
        issue_pts = 10
    else:
        ratio = metrics.open_issues / max(metrics.stars, 10)
        if ratio <= 0.05:
            issue_pts = 10
        elif ratio <= 0.15:
            issue_pts = 8
        elif ratio <= 0.35:
            issue_pts = 6
        elif ratio <= 0.75:
            issue_pts = 4
        else:
            issue_pts = 2

    if len(metrics.description) >= 10:
        desc_pts = 5
    elif metrics.description:
        desc_pts = 3
    else:
        desc_pts = 0

    if len(metrics.topics) >= 3:
        topics_pts = 3
    elif len(metrics.topics) >= 1:
        topics_pts = 2
    else:
        topics_pts = 0

    homepage_pts = 2 if metrics.homepage else 0
    metadata_pts = desc_pts + topics_pts + homepage_pts

    raw_total = (
        activity_pts
        + readme_pts
        + license_pts
        + maintenance_pts
        + popularity_pts
        + issue_pts
        + metadata_pts
    )
    clamped = max(0, min(100, raw_total))
    archived_capped = False
    if metrics.archived and clamped > ARCHIVED_SCORE_CAP:
        clamped = ARCHIVED_SCORE_CAP
        archived_capped = True

    if clamped >= 80:
        label = "Healthy"
    elif clamped >= 60:
        label = "Moderate"
    elif clamped >= 40:
        label = "Needs Attention"
    else:
        label = "At Risk"

    return ScoreBreakdown(
        activity=activity_pts,
        readme=readme_pts,
        license=license_pts,
        maintenance=maintenance_pts,
        popularity=popularity_pts,
        issue_health=issue_pts,
        metadata=metadata_pts,
        raw_total=raw_total,
        total=clamped,
        archived_capped=archived_capped,
        label=label,
    )


def build_verdict(
    metrics: RepoMetrics,
    score: ScoreBreakdown,
    *,
    now: datetime | None = None,
) -> str:
    act_days = days_since(metrics.pushed_at or metrics.latest_commit_at, now=now)
    if metrics.archived:
        return (
            f"{metrics.full_name} is archived and read-only ({score.total}/100), "
            "so treat it as a reference snapshot rather than an actively maintained dependency."
        )
    if score.total >= 80:
        return (
            f"{metrics.full_name} is in strong health ({score.total}/100) with active maintenance, "
            "solid project hygiene, and trustworthy community signals."
        )
    if score.total >= 60:
        gap = "recent push activity" if (act_days is not None and act_days > 90) else "documentation or metadata polish"
        return (
            f"{metrics.full_name} shows moderate health ({score.total}/100) with a usable foundation, "
            f"though strengthening {gap} would boost confidence."
        )
    if score.total >= 40:
        return (
            f"{metrics.full_name} needs attention ({score.total}/100) due to missing core hygiene "
            "signals or slowing maintenance activity."
        )
    return (
        f"{metrics.full_name} is at high risk ({score.total}/100) with major gaps in licensing, "
        "documentation, or ongoing maintenance."
    )


def build_suggestions(
    metrics: RepoMetrics,
    *,
    now: datetime | None = None,
) -> tuple[str, str, str]:
    suggestions: list[str] = []
    act_days = days_since(metrics.pushed_at or metrics.latest_commit_at, now=now)
    issue_ratio = metrics.open_issues / max(metrics.stars, 10)

    if metrics.archived:
        suggestions.append(
            "Clarify migration guidance at the top of the repository (link an active fork or successor) "
            "so visitors immediately know what to use instead."
        )
    if metrics.has_readme is False:
        suggestions.append(
            "Add a `README.md` with a clear overview, installation steps, and a minimal runnable example."
        )
    if metrics.license_spdx == "none":
        suggestions.append(
            "Add an OSI-approved license file (such as `MIT` or `Apache-2.0`) so external developers can legally adopt and contribute."
        )
    elif metrics.license_spdx == "NOASSERTION":
        suggestions.append(
            "Use a standard SPDX license template in `LICENSE` so GitHub and automated compliance tools recognize the terms clearly."
        )
    if not metrics.archived and act_days is not None and act_days > 180:
        suggestions.append(
            f"Address staleness (last activity {int(act_days)} days ago) by updating dependencies, triaging open PRs, or noting maintenance status in the README."
        )
    elif not metrics.archived and act_days is not None and act_days > 90:
        suggestions.append(
            "Publish a maintenance release or short roadmap update to reassure adopters that the repository remains actively supported."
        )
    if len(metrics.description) < 10:
        suggestions.append(
            "Set a concise one-sentence GitHub repository description summarizing what the project does and who it is for."
        )
    if metrics.has_issues and metrics.open_issues >= 10 and issue_ratio > 0.25:
        suggestions.append(
            f"Triage the open issue backlog ({metrics.open_issues:,} open issues) with issue templates, priority labels, and `good first issue` tags."
        )
    if len(metrics.topics) < 3:
        suggestions.append(
            "Add 3-6 GitHub repository topics (language, domain, framework) to improve organic discovery in GitHub search."
        )
    if not metrics.homepage:
        suggestions.append(
            "Link a documentation site, live demo, or package registry URL in the repository's Homepage field."
        )
    if metrics.stars < 25 and not metrics.archived:
        suggestions.append(
            "Include a quickstart GIF, architecture diagram, or benchmark snippet in the README to help new visitors evaluate the project quickly."
        )

    growth_pool = [
        "Publish tagged semantic releases with structured changelogs so downstream users can upgrade predictably.",
        "Add `CONTRIBUTING.md`, `SECURITY.md`, and curated `good first issue` labels to convert stars into active contributors.",
        "Enable automated CI checks and dependency update tooling (Dependabot or Renovate) to keep build health continuously green.",
        "Document troubleshooting tips and version compatibility in the README to reduce recurring support issues.",
    ]
    for item in growth_pool:
        if len(suggestions) >= 3:
            break
        if item not in suggestions:
            suggestions.append(item)

    return (suggestions[0], suggestions[1], suggestions[2])


def format_footer(
    *,
    status: str,
    model: str,
    latency_ms: int,
    cached: bool = False,
    stale: bool = False,
) -> str:
    base = f"status: {status} | model: {model} | latency: {max(0, int(latency_ms))} ms"
    if cached:
        source = "cached (stale)" if stale else "cached"
        return f"`{base} | source: {source}`"
    return f"`{base}`"


def _format_rate_limit_reset(
    reset_timestamp: int | None,
    *,
    now: datetime | None = None,
) -> tuple[str, str] | None:
    if not reset_timestamp or reset_timestamp <= 0:
        return None
    try:
        reset_dt = datetime.fromtimestamp(reset_timestamp, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    clock_utc = reset_dt.strftime("%H:%M UTC")
    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    wait_sec = max(0, int(reset_timestamp - ref_now.timestamp()))
    if wait_sec <= 0:
        rel_wait = "less than 1 minute"
    else:
        wait_min = max(1, (wait_sec + 59) // 60)
        rel_wait = f"~{wait_min} minute{'s' if wait_min != 1 else ''}"
    return clock_utc, rel_wait


def _build_stale_notice(
    exc: RepoDoctorError,
    *,
    age_seconds: float,
    now: datetime | None = None,
) -> str:
    age_str = _format_cache_age(age_seconds)
    if isinstance(exc, GitHubRateLimitError):
        reset_info = _format_rate_limit_reset(exc.reset_timestamp, now=now)
        if reset_info is not None:
            clock_utc, rel_wait = reset_info
            reason = (
                f"GitHub API rate limit reached (resets at **{clock_utc}**, in {rel_wait}; "
                "60/hr unauthenticated vs 5,000/hr with `GITHUB_TOKEN`)"
            )
            retry_tip = f" Retry after **{clock_utc}** for fresh metrics."
        else:
            reason = (
                "GitHub API rate limit reached (reset timestamp unavailable; "
                "60/hr unauthenticated vs 5,000/hr with `GITHUB_TOKEN`)"
            )
            retry_tip = " Retry once the hourly quota resets for fresh metrics."
        return (
            f"Live GitHub refresh failed: {reason}. "
            f"Showing stale cached metrics from {age_str} — data may be outdated.{retry_tip}"
        )
    if isinstance(exc, GitHubNetworkError):
        kind = "request timed out" if exc.is_timeout else "network error"
        return (
            f"Live GitHub refresh failed ({kind}: {exc.detail}). "
            f"Showing stale cached metrics from {age_str} — data may be outdated."
        )
    return (
        f"Live GitHub refresh failed ({type(exc).__name__}). "
        f"Showing stale cached metrics from {age_str} — data may be outdated."
    )


def get_score_emoji(score: int, *, archived: bool = False) -> str:
    """Return a consistent visual grade emoji for a 0-100 score (or archived marker)."""
    if archived:
        return "📦"
    clamped = max(0, min(100, int(score)))
    if clamped >= 80:
        return "🟢"
    if clamped >= 60:
        return "🟡"
    if clamped >= 40:
        return "🟠"
    return "🔴"


def format_score_bar(score: int, *, width: int = 10) -> str:
    """Render a proportional unicode block bar (e.g. `████████░░` for 80/100)."""
    cells = max(1, int(width))
    clamped = max(0, min(100, int(score)))
    if clamped == 0:
        filled = 0
    elif clamped == 100:
        filled = cells
    else:
        filled = (clamped * cells + 50) // 100
        filled = max(1, min(cells - 1, filled))
    return "█" * filled + "░" * (cells - filled)


def _format_license_label(metrics: RepoMetrics) -> str:
    if metrics.license_spdx == "none":
        return "none"
    if metrics.license_spdx == "NOASSERTION":
        return f"{metrics.license_name} (custom)"
    return metrics.license_spdx


def _format_readme_label(has_readme: bool | None) -> str:
    if has_readme is True:
        return "Yes"
    if has_readme is False:
        return "No"
    return "Unknown"


def format_health_card(report: HealthReport, *, now: datetime | None = None) -> str:
    m = report.metrics
    s = report.score

    readme_str = _format_readme_label(m.has_readme)
    archived_str = "Yes" if m.archived else "No"
    license_str = _format_license_label(m)

    created_str = format_relative_time(m.created_at, now=now)
    pushed_str = format_relative_time(m.pushed_at or m.latest_commit_at, now=now)

    grade_emoji = get_score_emoji(s.total, archived=m.archived)
    score_bar = format_score_bar(s.total)
    if s.archived_capped:
        score_suffix = f" (capped at {ARCHIVED_SCORE_CAP}: archived)"
    elif m.archived:
        score_suffix = " (archived)"
    else:
        score_suffix = ""
    description_text = m.description or "_No description provided._"

    lines = [
        f"### RepoDoctor Health Card: [{m.full_name}]({m.html_url})",
        "",
        f"**Overall Health Score:** {grade_emoji} `{score_bar}` **{s.total}/100** — *{s.label}*{score_suffix}",
        f"**Verdict:** {report.verdict}",
    ]
    if report.is_stale and report.stale_notice:
        lines.extend(["", f"> **Stale Cache Notice:** {report.stale_notice}"])
    elif report.from_cache:
        age_str = _format_cache_age(report.cache_age_seconds)
        lines.extend(["", f"_Served from in-memory cache (cached {age_str}; 15-min TTL)._"])

    lines.extend(
        [
            "",
            f"> {description_text}",
            "",
            "| Metric | Value |",
            "| --- | --- |",
            f"| ⭐ Stars | {m.stars:,} |",
            f"| 🍴 Forks | {m.forks:,} |",
            f"| Watchers | {m.watchers:,} |",
            f"| 🐛 Open Issues | {m.open_issues:,} |",
            f"| Primary Language | {m.language} |",
            f"| 📄 License | {license_str} |",
            f"| 📖 README | {readme_str} |",
            f"| Archived | {archived_str} |",
            f"| Default Branch | `{m.default_branch}` |",
            f"| Created | {created_str} |",
            f"| Last Push | {pushed_str} |",
        ]
    )
    if m.homepage:
        lines.append(f"| Homepage | {m.homepage} |")
    if m.topics:
        lines.append(f"| Topics | {', '.join(m.topics[:8])} |")

    lines.extend(
        [
            "",
            (
                f"**Score Breakdown:** Activity {s.activity}/{SCORING_WEIGHTS['activity']} · "
                f"README {s.readme}/{SCORING_WEIGHTS['readme']} · "
                f"License {s.license}/{SCORING_WEIGHTS['license']} · "
                f"Maintenance {s.maintenance}/{SCORING_WEIGHTS['maintenance']} · "
                f"Popularity {s.popularity}/{SCORING_WEIGHTS['popularity']} · "
                f"Issues {s.issue_health}/{SCORING_WEIGHTS['issue_health']} · "
                f"Metadata {s.metadata}/{SCORING_WEIGHTS['metadata']}"
            ),
            "",
            "**Top 3 Improvement Suggestions:**",
            f"1. {report.suggestions[0]}",
            f"2. {report.suggestions[1]}",
            f"3. {report.suggestions[2]}",
            "",
            format_footer(
                status=report.status,
                model=report.model,
                latency_ms=report.latency_ms,
                cached=report.from_cache,
                stale=report.is_stale,
            ),
        ]
    )
    return "\n".join(lines)


def format_guide_reply(*, latency_ms: int = 1) -> str:
    lines = [
        "### 🩺 RepoDoctor — Instant GitHub Repository Health Check",
        "",
        "Evaluate any **public GitHub repository** in seconds before you depend on it, fork it, or contribute.",
        "",
        "**What you get:**",
        "- **0–100 Health Score** with progress bar & grade (`🟢` Healthy · `🟡` Moderate · `🟠` Needs Attention · `🔴` At Risk · `📦` Archived)",
        "- **Live Metrics & Verdict** — activity, README, license, stars, forks, open issues, and a one-sentence summary",
        "- **3 Tailored Suggestions** — concrete next steps ranked for that repo",
        "",
        "**Try an example prompt:**",
        f"- `{EXAMPLE_PROMPT}`",
        f"- `{COMPARE_EXAMPLE_PROMPT}`",
        "- `top`",
        "",
        "**Shortcut commands:**",
        "- `compare owner/a vs owner/b` — side-by-side comparison of 2 repositories (also accepts `and` / full GitHub URLs)",
        "- `top` / `examples` / `popular` — curated popular repositories ready to inspect",
        "- `help` — show this guide",
        "",
        "**Accepted formats:** `https://github.com/owner/repo` · `github.com/owner/repo` · `git@github.com:owner/repo.git` · `owner/repo`",
        "",
        format_footer(status="guide", model=RULE_MODEL_ID, latency_ms=latency_ms),
    ]
    return "\n".join(lines)


def format_top_examples_reply(*, latency_ms: int = 1) -> str:
    lines = [
        "### ⭐ Popular Repositories to Try with RepoDoctor",
        "",
        "Send any prompt below for an instant 0–100 health card:",
        "",
    ]
    for idx, (slug, blurb) in enumerate(CURATED_EXAMPLE_REPOS, start=1):
        lines.append(f"{idx}. `Check the health of github.com/{slug}` — {blurb}")
    lines.extend(
        [
            "",
            "**Or compare two head-to-head:**",
            f"> `{COMPARE_EXAMPLE_PROMPT}`",
            "",
            format_footer(status="examples", model=RULE_MODEL_ID, latency_ms=latency_ms),
        ]
    )
    return "\n".join(lines)


def _summarize_error_brief(exc: Exception, *, now: datetime | None = None) -> str:
    if isinstance(exc, RepoNotFoundError):
        return "404 Not Found (missing, private, or misspelled)"
    if isinstance(exc, GitHubRateLimitError):
        reset_info = _format_rate_limit_reset(exc.reset_timestamp, now=now)
        if reset_info is not None:
            clock_utc, rel_wait = reset_info
            return f"GitHub API rate limit reached (resets at {clock_utc}, in {rel_wait})"
        return "GitHub API rate limit reached (hourly quota exhausted)"
    if isinstance(exc, GitHubNetworkError):
        return f"Request timed out ({exc.detail})" if exc.is_timeout else f"Network error ({exc.detail})"
    if isinstance(exc, GitHubAPIError):
        return f"GitHub API HTTP {exc.status_code}"
    return f"Unexpected error ({type(exc).__name__})"


def format_comparison_card(
    ref_a: RepoRef,
    report_a: HealthReport | None,
    err_a: Exception | None,
    ref_b: RepoRef,
    report_b: HealthReport | None,
    err_b: Exception | None,
    *,
    latency_ms: int,
    now: datetime | None = None,
    extra_repos_ignored: int = 0,
) -> str:
    if report_a is None and report_b is None:
        reason_a = _summarize_error_brief(err_a or RepoDoctorError("Failed"), now=now)
        reason_b = _summarize_error_brief(err_b or RepoDoctorError("Failed"), now=now)
        if isinstance(err_a, GitHubRateLimitError) or isinstance(err_b, GitHubRateLimitError):
            status = "rate_limited"
            extra_tip = "Set an optional `GITHUB_TOKEN` to raise GitHub's quota from 60/hr to 5,000/hr."
        elif isinstance(err_a, RepoNotFoundError) and isinstance(err_b, RepoNotFoundError):
            status = "not_found"
            extra_tip = f"Try a known working matchup: `{COMPARE_EXAMPLE_PROMPT}`"
        elif isinstance(err_a, GitHubNetworkError) or isinstance(err_b, GitHubNetworkError):
            status = "timeout" if (
                (isinstance(err_a, GitHubNetworkError) and err_a.is_timeout)
                or (isinstance(err_b, GitHubNetworkError) and err_b.is_timeout)
            ) else "network_error"
            extra_tip = "Retry in a few seconds once GitHub is reachable."
        else:
            status = "api_error"
            extra_tip = f"Try a known working matchup: `{COMPARE_EXAMPLE_PROMPT}`"

        lines = [
            f"### ⚖️ RepoDoctor Comparison Failed: `{ref_a.full_name}` vs `{ref_b.full_name}`",
            "",
            "Neither repository could be fetched from GitHub:",
            f"- **`{ref_a.full_name}`:** {reason_a}",
            f"- **`{ref_b.full_name}`:** {reason_b}",
            "",
            "**Next actions:**",
            "1. Verify both repositories are public and spelled accurately.",
            f"2. {extra_tip}",
            "",
            format_footer(status=status, model=RULE_MODEL_ID, latency_ms=latency_ms),
        ]
        return "\n".join(lines)

    def _col_header(ref: RepoRef, rep: HealthReport | None) -> str:
        if rep is not None:
            return f"[{rep.metrics.full_name}]({rep.metrics.html_url})"
        return f"`{ref.full_name}`"

    def _score_cell(rep: HealthReport | None, err: Exception | None) -> str:
        if rep is None:
            brief = _summarize_error_brief(err or RepoDoctorError("Unavailable"), now=now)
            return f"Unavailable ({brief})"
        emoji = get_score_emoji(rep.score.total, archived=rep.metrics.archived)
        bar = format_score_bar(rep.score.total)
        arch_tag = ", archived" if rep.metrics.archived else ""
        return f"{emoji} `{bar}` **{rep.score.total}/100** (*{rep.score.label}*{arch_tag})"

    def _metric_cell(rep: HealthReport | None, getter) -> str:
        return "—" if rep is None else getter(rep)

    header_a = _col_header(ref_a, report_a)
    header_b = _col_header(ref_b, report_b)
    is_partial = report_a is None or report_b is None
    title_suffix = " (Partial)" if is_partial else ""

    lines = [
        f"### ⚖️ RepoDoctor Comparison: {header_a} vs {header_b}{title_suffix}",
        "",
    ]

    if report_a is not None and report_b is not None:
        score_a = report_a.score.total
        score_b = report_b.score.total
        if score_a > score_b:
            diff = score_a - score_b
            lines.append(
                f"**🏆 Winner:** **{header_a}** (**{score_a}/100** vs **{score_b}/100**, +{diff} pt{'s' if diff != 1 else ''})"
            )
        elif score_b > score_a:
            diff = score_b - score_a
            lines.append(
                f"**🏆 Winner:** **{header_b}** (**{score_b}/100** vs **{score_a}/100**, +{diff} pt{'s' if diff != 1 else ''})"
            )
        else:
            lines.append(f"**🤝 Result:** **Draw** — both repositories scored **{score_a}/100**")
    else:
        ok_rep = report_a if report_a is not None else report_b
        failed_ref = ref_b if report_a is not None else ref_a
        failed_err = err_b if report_a is not None else err_a
        assert ok_rep is not None
        reason = _summarize_error_brief(failed_err or RepoDoctorError("Unavailable"), now=now)
        lines.append(
            f"> **Partial Comparison:** Could not fetch `{failed_ref.full_name}` — {reason}. "
            f"Showing available metrics for **{ok_rep.metrics.full_name}** below."
        )

    stale_notices = [
        f"**{rep.metrics.full_name}:** {rep.stale_notice}"
        for rep in (report_a, report_b)
        if rep is not None and rep.is_stale and rep.stale_notice
    ]
    if stale_notices:
        lines.extend(["", f"> **Stale Cache Notice:** {' '.join(stale_notices)}"])

    if extra_repos_ignored > 0:
        lines.extend(
            [
                "",
                f"_Note: RepoDoctor compares 2 repositories at a time (ignored {extra_repos_ignored} additional repo reference{'s' if extra_repos_ignored != 1 else ''})._",
            ]
        )

    lines.extend(
        [
            "",
            f"| Metric | {header_a} | {header_b} |",
            "| --- | --- | --- |",
            f"| Health Score | {_score_cell(report_a, err_a)} | {_score_cell(report_b, err_b)} |",
            f"| ⭐ Stars | {_metric_cell(report_a, lambda r: f'{r.metrics.stars:,}')} | {_metric_cell(report_b, lambda r: f'{r.metrics.stars:,}')} |",
            f"| 🍴 Forks | {_metric_cell(report_a, lambda r: f'{r.metrics.forks:,}')} | {_metric_cell(report_b, lambda r: f'{r.metrics.forks:,}')} |",
            f"| 🐛 Open Issues | {_metric_cell(report_a, lambda r: f'{r.metrics.open_issues:,}')} | {_metric_cell(report_b, lambda r: f'{r.metrics.open_issues:,}')} |",
            f"| 📄 License | {_metric_cell(report_a, lambda r: _format_license_label(r.metrics))} | {_metric_cell(report_b, lambda r: _format_license_label(r.metrics))} |",
            f"| 📖 README | {_metric_cell(report_a, lambda r: _format_readme_label(r.metrics.has_readme))} | {_metric_cell(report_b, lambda r: _format_readme_label(r.metrics.has_readme))} |",
            f"| Last Push | {_metric_cell(report_a, lambda r: format_relative_time(r.metrics.pushed_at or r.metrics.latest_commit_at, now=now))} | {_metric_cell(report_b, lambda r: format_relative_time(r.metrics.pushed_at or r.metrics.latest_commit_at, now=now))} |",
            "",
            "**Verdicts:**",
        ]
    )

    for ref, rep, err in ((ref_a, report_a, err_a), (ref_b, report_b, err_b)):
        if rep is not None:
            lines.append(f"- **{rep.metrics.full_name}:** {rep.verdict}")
        else:
            brief = _summarize_error_brief(err or RepoDoctorError("Unavailable"), now=now)
            lines.append(f"- **`{ref.full_name}`:** Could not evaluate — {brief}.")

    both_cached = (
        report_a is not None
        and report_b is not None
        and report_a.from_cache
        and report_b.from_cache
    )
    any_stale = (report_a is not None and report_a.is_stale) or (report_b is not None and report_b.is_stale)

    lines.extend(
        [
            "",
            format_footer(
                status="partial" if is_partial else "completed",
                model=RULE_MODEL_ID,
                latency_ms=latency_ms,
                cached=both_cached,
                stale=any_stale,
            ),
        ]
    )
    return "\n".join(lines)


def format_error_reply(
    exc: Exception,
    *,
    latency_ms: int,
    now: datetime | None = None,
) -> str:
    if isinstance(exc, RepoNotFoundError):
        lines = [
            f"### Repository Not Found: `{exc.repo_ref.full_name}`",
            "",
            (
                f"GitHub returned **404 Not Found** for [{exc.repo_ref.full_name}]({exc.repo_ref.html_url}). "
                "The repository may be private, renamed, deleted, or misspelled."
            ),
            "",
            "**Next actions:**",
            "1. Double-check the `owner/repo` spelling and make sure the repository is public.",
            f"2. Try a known public example: `{EXAMPLE_PROMPT}`",
            "",
            format_footer(status="not_found", model=RULE_MODEL_ID, latency_ms=latency_ms),
        ]
        return "\n".join(lines)

    if isinstance(exc, GitHubRateLimitError):
        reset_info = _format_rate_limit_reset(exc.reset_timestamp, now=now)
        if reset_info is not None:
            clock_utc, rel_wait = reset_info
            reset_sentence = f" Quota resets at **{clock_utc}** (in {rel_wait})."
            retry_action = f"1. Retry this query after **{clock_utc}** (in {rel_wait}) once GitHub's quota resets."
        else:
            reset_sentence = (
                " GitHub did not include a reset timestamp; hourly quotas typically reset within 60 minutes."
            )
            retry_action = "1. Wait a few minutes and retry this query once GitHub's hourly quota resets."
        lines = [
            "### GitHub API Rate Limit Reached",
            "",
            (
                f"GitHub temporarily rate-limited live API requests while inspecting "
                f"[{exc.repo_ref.full_name}]({exc.repo_ref.html_url}).{reset_sentence}"
            ),
            "",
            "**Known Repository Info:**",
            f"- **Repository:** [{exc.repo_ref.full_name}]({exc.repo_ref.html_url}) ({exc.repo_ref.html_url})",
            (
                "- **GitHub API quota:** Unauthenticated requests are limited to **60 requests/hour** per IP, "
                "compared to **5,000 requests/hour** when `GITHUB_TOKEN` is configured."
            ),
            "",
            "**Next actions:**",
            retry_action,
            f"2. Inspect the repository directly on GitHub in the meantime: {exc.repo_ref.html_url}",
            "3. Set an optional `GITHUB_TOKEN` environment secret on Agentverse to raise the limit from 60/hr to 5,000/hr.",
            "",
            format_footer(status="rate_limited", model=RULE_MODEL_ID, latency_ms=latency_ms),
        ]
        return "\n".join(lines)

    if isinstance(exc, GitHubNetworkError):
        title = "GitHub Request Timed Out" if exc.is_timeout else "Network Error Reaching GitHub"
        status = "timeout" if exc.is_timeout else "network_error"
        lines = [
            f"### {title}",
            "",
            (
                f"Could not finish fetching live metrics for `{exc.repo_ref.full_name}` "
                f"within the response deadline ({exc.detail})."
            ),
            "",
            "**Next actions:**",
            "1. Retry the same repository link in a few seconds.",
            "2. Confirm `api.github.com` is reachable from the hosted environment.",
            "",
            format_footer(status=status, model=RULE_MODEL_ID, latency_ms=latency_ms),
        ]
        return "\n".join(lines)

    if isinstance(exc, GitHubAPIError):
        lines = [
            f"### GitHub API Error (HTTP {exc.status_code})",
            "",
            (
                f"GitHub returned an unexpected status (**HTTP {exc.status_code}**) "
                f"while inspecting `{exc.repo_ref.full_name}`."
            ),
            "",
            "**Next actions:**",
            "1. Try again shortly in case GitHub is experiencing transient issues.",
            f"2. Or test with `{EXAMPLE_PROMPT}`.",
            "",
            format_footer(status="api_error", model=RULE_MODEL_ID, latency_ms=latency_ms),
        ]
        return "\n".join(lines)

    lines = [
        "### Temporary Diagnostic Error",
        "",
        f"RepoDoctor hit an unexpected error ({type(exc).__name__}) while processing your request.",
        "",
        "**Next actions:**",
        f"1. Retry with a repository link such as `{EXAMPLE_PROMPT}`.",
        "",
        format_footer(status="fallback_error", model=RULE_MODEL_ID, latency_ms=latency_ms),
    ]
    return "\n".join(lines)


def _resolve_repo_health(
    repo_ref: RepoRef,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    now: datetime | None = None,
    cache_ttl: float = CACHE_TTL_SECONDS,
) -> tuple[HealthReport | None, RepoDoctorError | None]:
    """Fetch (or serve cached/stale) metrics for one repository and compute its HealthReport."""
    started = time.perf_counter()
    key = _cache_key(repo_ref)
    cached_entry, is_fresh, cache_age = _cache_get(key, ttl=cache_ttl)
    from_cache = False
    is_stale = False
    stale_notice = ""

    if cached_entry is not None and is_fresh:
        metrics = cached_entry.metrics
        from_cache = True
    else:
        try:
            metrics = fetch_repo_metrics(repo_ref, timeout=timeout)
        except RepoNotFoundError as exc:
            _cache_evict(key)
            return None, exc
        except (GitHubRateLimitError, GitHubNetworkError) as exc:
            if cached_entry is not None:
                metrics = cached_entry.metrics
                from_cache = True
                is_stale = True
                stale_notice = _build_stale_notice(exc, age_seconds=cache_age, now=now)
            else:
                return None, exc
        except RepoDoctorError as exc:
            return None, exc
        else:
            _cache_put(key, metrics, ttl=cache_ttl)
            canonical_key = metrics.full_name.lower()
            if canonical_key and canonical_key != key:
                _cache_put(canonical_key, metrics, ttl=cache_ttl)

    score = score_repository(metrics, now=now)
    verdict = build_verdict(metrics, score, now=now)
    suggestions = build_suggestions(metrics, now=now)
    latency_ms = max(1, int((time.perf_counter() - started) * 1000))
    report = HealthReport(
        metrics=metrics,
        score=score,
        verdict=verdict,
        suggestions=suggestions,
        latency_ms=latency_ms,
        status="completed",
        model=RULE_MODEL_ID,
        from_cache=from_cache,
        is_stale=is_stale,
        cache_age_seconds=cache_age if from_cache else None,
        stale_notice=stale_notice,
    )
    return report, None


def compare_repositories(
    ref_a: RepoRef,
    ref_b: RepoRef,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    now: datetime | None = None,
    cache_ttl: float = CACHE_TTL_SECONDS,
    extra_repos_ignored: int = 0,
) -> str:
    """Fetch two repositories (in parallel when cold, reusing cache) and render a comparison card."""
    started = time.perf_counter()
    if _cache_key(ref_a) == _cache_key(ref_b):
        res_a = _resolve_repo_health(ref_a, timeout=timeout, now=now, cache_ttl=cache_ttl)
        res_b = res_a
    else:
        _, fresh_a, _ = _cache_get(_cache_key(ref_a), ttl=cache_ttl)
        _, fresh_b, _ = _cache_get(_cache_key(ref_b), ttl=cache_ttl)
        if fresh_a and fresh_b:
            res_a = _resolve_repo_health(ref_a, timeout=timeout, now=now, cache_ttl=cache_ttl)
            res_b = _resolve_repo_health(ref_b, timeout=timeout, now=now, cache_ttl=cache_ttl)
        else:
            with ThreadPoolExecutor(max_workers=2) as pool:
                fut_a = pool.submit(_resolve_repo_health, ref_a, timeout=timeout, now=now, cache_ttl=cache_ttl)
                fut_b = pool.submit(_resolve_repo_health, ref_b, timeout=timeout, now=now, cache_ttl=cache_ttl)
                res_a = fut_a.result()
                res_b = fut_b.result()

    report_a, err_a = res_a
    report_b, err_b = res_b
    latency_ms = max(1, int((time.perf_counter() - started) * 1000))
    return format_comparison_card(
        ref_a,
        report_a,
        err_a,
        ref_b,
        report_b,
        err_b,
        latency_ms=latency_ms,
        now=now,
        extra_repos_ignored=extra_repos_ignored,
    )


def diagnose_repository(
    user_text: str,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    now: datetime | None = None,
    cache_ttl: float = CACHE_TTL_SECONDS,
) -> tuple[HealthReport | None, str]:
    """Handle shortcut commands or parse, fetch/cache, score, and render the GitHub health card."""
    started = time.perf_counter()

    command = parse_command(user_text)
    if command is not None:
        cmd_name, cmd_payload = command
        if cmd_name == "help":
            latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            return None, format_guide_reply(latency_ms=latency_ms)
        if cmd_name == "top":
            latency_ms = max(1, int((time.perf_counter() - started) * 1000))
            return None, format_top_examples_reply(latency_ms=latency_ms)
        if cmd_name == "compare":
            ref_a, ref_b, extra_count = cmd_payload
            markdown = compare_repositories(
                ref_a,
                ref_b,
                timeout=timeout,
                now=now,
                cache_ttl=cache_ttl,
                extra_repos_ignored=extra_count,
            )
            return None, markdown

    repo_ref = parse_repo_input(user_text)
    if repo_ref is None:
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        return None, format_guide_reply(latency_ms=latency_ms)

    report, exc = _resolve_repo_health(repo_ref, timeout=timeout, now=now, cache_ttl=cache_ttl)
    if exc is not None or report is None:
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        err = exc if exc is not None else RepoDoctorError("Unknown error")
        return None, format_error_reply(err, latency_ms=latency_ms, now=now)

    return report, format_health_card(report, now=now)


def analyze_repo_sync(
    user_text: str,
    *,
    timeout: float = DEFAULT_HTTP_TIMEOUT,
    now: datetime | None = None,
    cache_ttl: float = CACHE_TTL_SECONDS,
) -> str:
    """Parse, fetch, score, and render the GitHub health card synchronously."""
    _, markdown = diagnose_repository(user_text, timeout=timeout, now=now, cache_ttl=cache_ttl)
    return markdown


def extract_user_text(content_items: Sequence[object]) -> str:
    """Extract non-empty text parts while ignoring session control frames."""
    text_parts: list[str] = []
    for item in content_items:
        item_type = getattr(item, "type", "")
        text = getattr(item, "text", None)
        if item_type == "text" and isinstance(text, str) and text.strip():
            text_parts.append(text.strip())
    return "\n".join(text_parts).strip()


async def handle_user_query(user_text: str) -> str:
    """Execute RepoDoctor analysis under the hard <15s SLA guard."""
    deadline = _float_env("AGENT_SLA_SECONDS", DEFAULT_SLA_SECONDS)
    http_timeout = max(1.0, min(DEFAULT_HTTP_TIMEOUT, deadline * 0.45))
    started = time.perf_counter()

    try:
        return await asyncio.wait_for(
            asyncio.to_thread(analyze_repo_sync, user_text, timeout=http_timeout),
            timeout=deadline,
        )
    except asyncio.TimeoutError:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        LOGGER.warning("Hosted SLA timeout after %d ms (deadline=%.1fs)", elapsed_ms, deadline)
        return "\n".join(
            [
                "### Fast Fallback (SLA Guard Triggered)",
                "",
                "GitHub took longer than RepoDoctor's response deadline, so I returned early instead of hanging.",
                "",
                "**Next actions:**",
                "1. Retry the same GitHub repository link in a few seconds.",
                f"2. Or test with: `{EXAMPLE_PROMPT}`",
                "",
                format_footer(status="fallback_timeout", model="timeout-guard", latency_ms=elapsed_ms),
            ]
        )
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        LOGGER.error("Hosted RepoDoctor failed after %d ms: %s: %s", elapsed_ms, type(exc).__name__, exc)
        return "\n".join(
            [
                "### Temporary Tool Error",
                "",
                f"RepoDoctor could not complete that request right now ({type(exc).__name__}).",
                "",
                "**Next actions:**",
                f"1. Retry with a public GitHub URL or `{EXAMPLE_PROMPT}`.",
                "",
                format_footer(status="fallback_error", model="error-guard", latency_ms=elapsed_ms),
            ]
        )


# --- Agentverse Hosted uAgent + Agent Chat Protocol wiring ---

agent = Agent(name="RepoDoctor")
chat_proto = Protocol(spec=chat_protocol_spec)


@chat_proto.on_message(ChatMessage)
async def on_chat_message(ctx: Context, sender: str, msg: ChatMessage) -> None:
    # 1. Immediate acknowledgement before performing any external API work
    await ctx.send(
        sender,
        ChatAcknowledgement(
            timestamp=datetime.now(timezone.utc),
            acknowledged_msg_id=msg.msg_id,
        ),
    )

    # 2. Inspect session lifecycle frames and extract non-empty text
    for item in msg.content:
        if isinstance(item, StartSessionContent):
            ctx.logger.info("Chat session started (msg_id=%s)", msg.msg_id)
        elif isinstance(item, EndSessionContent):
            ctx.logger.info("Chat session ended (msg_id=%s)", msg.msg_id)

    user_text = extract_user_text(msg.content)
    if not user_text:
        return

    # 3. Non-blocking Merry Shipmas usage ping (env-gated no-op without keys)
    track_shipmas_user(sender)
    ctx.logger.info("RepoDoctor hosted handling inbound text (%d chars)", len(user_text))

    # 4. Run GitHub health workflow under the hard <15s SLA guard
    reply_text = await handle_user_query(user_text)

    await ctx.send(
        sender,
        ChatMessage(
            timestamp=datetime.now(timezone.utc),
            msg_id=uuid4(),
            content=[TextContent(type="text", text=reply_text)],
        ),
    )


@chat_proto.on_message(ChatAcknowledgement)
async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement) -> None:
    ctx.logger.debug("Ack from %s for %s", sender, msg.acknowledged_msg_id)


agent.include(chat_proto, publish_manifest=True)

if __name__ == "__main__":
    agent.run()
