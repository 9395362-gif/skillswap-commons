"""Offline unit tests for RepoDoctor (no network access, no uagents required)."""

from __future__ import annotations

import ast
import asyncio
import email.message
import importlib.util
import io
import json
import os
import pathlib
import re
import socket
import sys
import time
import types
import unittest
import urllib.error
import urllib.parse
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import agent
import fetch_users_ping
import github_health

REPO_DIR = pathlib.Path(__file__).resolve().parent


class _FakeHTTPResponse:
    """Minimal context-manager mock for `urllib.request.urlopen` responses."""

    def __init__(self, payload: object, status: int = 200) -> None:
        self._body = json.dumps(payload).encode("utf-8")
        self.status = status

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


def _make_http_error(
    url: str,
    code: int,
    body: dict | str,
    headers: dict[str, str] | None = None,
) -> urllib.error.HTTPError:
    msg = email.message.Message()
    for key, val in (headers or {}).items():
        msg[key] = val
    raw = json.dumps(body).encode("utf-8") if isinstance(body, dict) else body.encode("utf-8")
    return urllib.error.HTTPError(url, code, f"HTTP {code}", msg, io.BytesIO(raw))


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _healthy_repo_payload(now: datetime) -> dict:
    return {
        "full_name": "fetchai/uAgents",
        "html_url": "https://github.com/fetchai/uAgents",
        "description": "A fast and lightweight framework for creating decentralized agents.",
        "stargazers_count": 1850,
        "forks_count": 310,
        "subscribers_count": 64,
        "watchers_count": 1850,
        "open_issues_count": 42,
        "has_issues": True,
        "language": "Python",
        "license": {"spdx_id": "Apache-2.0", "name": "Apache License 2.0"},
        "archived": False,
        "created_at": _iso(now - timedelta(days=900)),
        "pushed_at": _iso(now - timedelta(days=3)),
        "default_branch": "main",
        "homepage": "https://docs.fetch.ai",
        "topics": ["agents", "fetch-ai", "python", "ai", "autonomous"],
    }


def _unhealthy_archived_payload(now: datetime) -> dict:
    return {
        "full_name": "legacy/old-tool",
        "html_url": "https://github.com/legacy/old-tool",
        "description": None,
        "stargazers_count": 4,
        "forks_count": 0,
        "subscribers_count": 1,
        "watchers_count": 4,
        "open_issues_count": 18,
        "has_issues": True,
        "language": "Shell",
        "license": None,
        "archived": True,
        "created_at": _iso(now - timedelta(days=1500)),
        "pushed_at": _iso(now - timedelta(days=520)),
        "default_branch": "master",
        "homepage": "",
        "topics": [],
    }


def _extract_numbered_suggestions(markdown: str) -> list[str]:
    marker = "**Top 3 Improvement Suggestions:**"
    idx = markdown.find(marker)
    if idx == -1:
        return []
    section = markdown[idx + len(marker) :]
    items: list[str] = []
    for line in section.splitlines():
        stripped = line.strip()
        if re.match(r"^\d+\.\s+", stripped):
            items.append(stripped)
        elif stripped.startswith("`status:"):
            break
    return items


class RepoDoctorParserTests(unittest.TestCase):
    """Tests for robust GitHub repository reference parsing."""

    def test_parse_valid_variants(self) -> None:
        cases = [
            ("https://github.com/fetchai/uAgents", "fetchai", "uAgents"),
            ("http://github.com/fetchai/uAgents", "fetchai", "uAgents"),
            ("https://www.github.com/fetchai/uAgents", "fetchai", "uAgents"),
            ("www.github.com/fetchai/uAgents", "fetchai", "uAgents"),
            ("github.com/fetchai/uAgents", "fetchai", "uAgents"),
            ("https://github.com/fetchai/uAgents.git", "fetchai", "uAgents"),
            ("https://github.com/fetchai/uAgents/tree/main", "fetchai", "uAgents"),
            ("https://github.com/fetchai/uAgents/blob/main/README.md#install", "fetchai", "uAgents"),
            ("https://github.com/fetchai/uAgents?tab=readme-ov-file", "fetchai", "uAgents"),
            ("git@github.com:fetchai/uAgents.git", "fetchai", "uAgents"),
            ("git@github.com:fetchai/uAgents", "fetchai", "uAgents"),
            ("ssh://git@github.com/fetchai/uAgents.git", "fetchai", "uAgents"),
            ("fetchai/uAgents", "fetchai", "uAgents"),
            ("Check the health of github.com/fetchai/uAgents", "fetchai", "uAgents"),
            ("Check the health of https://github.com/fetchai/uAgents.git!", "fetchai", "uAgents"),
            ("Please audit (vercel/next.js), thanks.", "vercel", "next.js"),
            ("Inspect `pallets/flask`?", "pallets", "flask"),
            ("How healthy is fetchai/uAgents.", "fetchai", "uAgents"),
        ]
        for raw, expected_owner, expected_repo in cases:
            with self.subTest(raw=raw):
                ref = github_health.parse_repo_input(raw)
                self.assertIsNotNone(ref)
                assert ref is not None
                self.assertEqual(ref.owner, expected_owner)
                self.assertEqual(ref.repo, expected_repo)

    def test_parse_rejects_non_repos(self) -> None:
        negatives = [
            "",
            "   ",
            "hello",
            "What can RepoDoctor do?",
            "Check https://gitlab.com/foo/bar",
            "Visit bitbucket.org/team/project",
            "Is this good? yes/no",
            "Ratio 12/25 and 50/100",
            "Path /etc/passwd",
            "https://github.com/settings/profile",
            "https://github.com/topics/python",
        ]
        for raw in negatives:
            with self.subTest(raw=raw):
                self.assertIsNone(github_health.parse_repo_input(raw))


class RepoDoctorHealthCardTests(unittest.TestCase):
    """Tests for GitHub API mocking, scoring, cards, and error handling."""

    def setUp(self) -> None:
        github_health.clear_cache()
        self._orig_env = dict(os.environ)
        os.environ.pop("GITHUB_TOKEN", None)
        os.environ.pop("ENABLE_LLM_POLISH", None)
        os.environ.pop("MS_PROJECT_ID", None)
        os.environ.pop("MS_INGEST_KEY", None)
        self.now = datetime(2026, 12, 16, 12, 0, 0, tzinfo=timezone.utc)

    def tearDown(self) -> None:
        github_health.clear_cache()
        os.environ.clear()
        os.environ.update(self._orig_env)

    def test_healthy_repo_success_card_and_headers(self) -> None:
        repo_payload = _healthy_repo_payload(self.now)
        seen_requests: list = []

        def fake_urlopen(req, timeout=5.0):
            seen_requests.append(req)
            url = req.full_url
            host = urllib.parse.urlparse(url).netloc
            if host == "api.github.com" and url.endswith("/repos/fetchai/uAgents"):
                return _FakeHTTPResponse(repo_payload)
            if host == "raw.githubusercontent.com" and url.endswith("/fetchai/uAgents/main/README.md"):
                return _FakeHTTPResponse({}, status=200)
            raise AssertionError(f"Unexpected request: {req.get_method()} {url}")

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            report, card = github_health.diagnose_repository(
                "Check the health of github.com/fetchai/uAgents",
                now=self.now,
            )

        self.assertIsNotNone(report)
        assert report is not None
        self.assertGreaterEqual(report.score.total, 90)
        self.assertLessEqual(report.score.total, 100)
        self.assertEqual(report.score.label, "Healthy")
        self.assertEqual(len(report.suggestions), 3)
        self.assertFalse(report.from_cache)

        # Verify exactly 1 api.github.com call and 1 raw.githubusercontent.com HEAD call.
        api_reqs = [r for r in seen_requests if urllib.parse.urlparse(r.full_url).netloc == "api.github.com"]
        raw_reqs = [r for r in seen_requests if urllib.parse.urlparse(r.full_url).netloc == "raw.githubusercontent.com"]
        self.assertEqual(len(api_reqs), 1)
        self.assertEqual(len(raw_reqs), 1)
        self.assertEqual(api_reqs[0].get_method(), "GET")
        self.assertEqual(api_reqs[0].get_header("User-agent"), "RepoDoctor-Agent/1.0")
        self.assertEqual(api_reqs[0].get_header("Accept"), "application/vnd.github+json")
        self.assertIsNone(api_reqs[0].get_header("Authorization"))
        self.assertEqual(raw_reqs[0].get_method(), "HEAD")
        self.assertEqual(raw_reqs[0].get_header("User-agent"), "RepoDoctor-Agent/1.0")
        self.assertIsNone(raw_reqs[0].get_header("Authorization"))

        # Verify key Markdown card fields including visual grade, bar, and metric icons.
        self.assertIn("[fetchai/uAgents](https://github.com/fetchai/uAgents)", card)
        expected_bar = github_health.format_score_bar(report.score.total)
        self.assertIn(f"🟢 `{expected_bar}` **{report.score.total}/100**", card)
        self.assertIn("| ⭐ Stars | 1,850 |", card)
        self.assertIn("| 🍴 Forks | 310 |", card)
        self.assertIn("| Watchers | 64 |", card)
        self.assertIn("| 🐛 Open Issues | 42 |", card)
        self.assertIn("| Primary Language | Python |", card)
        self.assertIn("| 📄 License | Apache-2.0 |", card)
        self.assertIn("| 📖 README | Yes |", card)
        self.assertIn("| Archived | No |", card)
        self.assertIn("| Default Branch | `main` |", card)
        self.assertIn("| Last Push |", card)
        self.assertNotIn("| Latest Commit |", card)
        self.assertIn("| Homepage | https://docs.fetch.ai |", card)
        self.assertIn("3 days ago", card)
        self.assertIn("**Verdict:**", card)
        self.assertEqual(len(_extract_numbered_suggestions(card)), 3)
        self.assertIn("status: completed | model: rule-based-v1 | latency:", card)
        self.assertNotIn("source: cached", card)

    def test_optional_github_token_header_attached_when_set(self) -> None:
        os.environ["GITHUB_TOKEN"] = "ghp_test_token_12345"
        repo_payload = _healthy_repo_payload(self.now)
        api_auth_headers: list[str | None] = []
        raw_auth_headers: list[str | None] = []

        def fake_urlopen(req, timeout=5.0):
            host = urllib.parse.urlparse(req.full_url).netloc
            if host == "raw.githubusercontent.com":
                raw_auth_headers.append(req.get_header("Authorization"))
                return _FakeHTTPResponse({}, status=200)
            api_auth_headers.append(req.get_header("Authorization"))
            return _FakeHTTPResponse(repo_payload)

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            report, _ = github_health.diagnose_repository("fetchai/uAgents", now=self.now)

        self.assertIsNotNone(report)
        self.assertEqual(api_auth_headers, ["Bearer ghp_test_token_12345"])
        # Token must never be leaked to public raw.githubusercontent.com CDN host.
        self.assertEqual(raw_auth_headers, [None])

        # Placeholder token should be ignored.
        github_health.clear_cache()
        os.environ["GITHUB_TOKEN"] = "ghp_replace_me"
        api_auth_headers.clear()
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            report2, _ = github_health.diagnose_repository("fetchai/uAgents", now=self.now)
        self.assertIsNotNone(report2)
        self.assertEqual(api_auth_headers, [None])

    def test_404_not_found_returns_friendly_markdown(self) -> None:
        calls = 0

        def fake_urlopen(req, timeout=5.0):
            nonlocal calls
            calls += 1
            raise _make_http_error(req.full_url, 404, {"message": "Not Found"})

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            report, card = github_health.diagnose_repository("https://github.com/no-such-org/no-such-repo")

        self.assertIsNone(report)
        self.assertEqual(calls, 1)  # Fails fast without making raw README HEAD requests.
        self.assertIn("Repository Not Found", card)
        self.assertIn("no-such-org/no-such-repo", card)
        self.assertIn("404", card)
        self.assertIn("status: not_found", card)

    def test_no_repo_input_returns_guide_with_example(self) -> None:
        with patch("urllib.request.urlopen") as mocked_open:
            report, card = github_health.diagnose_repository("hello, what can you do?")

        mocked_open.assert_not_called()
        self.assertIsNone(report)
        self.assertIn("RepoDoctor", card)
        self.assertIn("Check the health of github.com/fetchai/uAgents", card)
        self.assertIn("compare owner/a vs owner/b", card)
        self.assertIn("`top`", card)
        self.assertIn("`help`", card)
        self.assertIn("status: guide", card)

    def test_rate_limit_403_and_429_return_helpful_message(self) -> None:
        reset_ts = int((self.now + timedelta(minutes=18)).timestamp())

        def fake_403(req, timeout=5.0):
            raise _make_http_error(
                req.full_url,
                403,
                {"message": "API rate limit exceeded"},
                headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset_ts)},
            )

        with patch("urllib.request.urlopen", side_effect=fake_403):
            report, card = github_health.diagnose_repository("fetchai/uAgents", now=self.now)

        self.assertIsNone(report)
        self.assertIn("Rate Limit", card)
        self.assertIn("12:18 UTC", card)
        self.assertIn("18 minutes", card)
        self.assertIn("https://github.com/fetchai/uAgents", card)
        self.assertIn("Retry", card)
        self.assertIn("60 requests/hour", card)
        self.assertIn("5,000 requests/hour", card)
        self.assertIn("GITHUB_TOKEN", card)
        self.assertIn("status: rate_limited", card)

        # Missing X-RateLimit-Reset header must degrade gracefully.
        def fake_429(req, timeout=5.0):
            raise _make_http_error(req.full_url, 429, {"message": "Too Many Requests"})

        with patch("urllib.request.urlopen", side_effect=fake_429):
            report_429, card_429 = github_health.diagnose_repository("fetchai/uAgents", now=self.now)

        self.assertIsNone(report_429)
        self.assertIn("https://github.com/fetchai/uAgents", card_429)
        self.assertIn("did not include a reset timestamp", card_429)
        self.assertIn("GITHUB_TOKEN", card_429)
        self.assertIn("status: rate_limited", card_429)

    def test_archived_no_license_no_readme_scores_lower_than_healthy(self) -> None:
        healthy_payload = _healthy_repo_payload(self.now)
        unhealthy_payload = _unhealthy_archived_payload(self.now)
        healthy_api_calls = 0
        unhealthy_api_calls = 0

        def fake_healthy(req, timeout=5.0):
            nonlocal healthy_api_calls
            host = urllib.parse.urlparse(req.full_url).netloc
            if host == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            healthy_api_calls += 1
            return _FakeHTTPResponse(healthy_payload)

        def fake_unhealthy(req, timeout=5.0):
            nonlocal unhealthy_api_calls
            host = urllib.parse.urlparse(req.full_url).netloc
            if host == "raw.githubusercontent.com":
                raise _make_http_error(req.full_url, 404, "Not Found")
            unhealthy_api_calls += 1
            return _FakeHTTPResponse(unhealthy_payload)

        with patch("urllib.request.urlopen", side_effect=fake_healthy):
            healthy_report, _ = github_health.diagnose_repository("fetchai/uAgents", now=self.now)

        with patch("urllib.request.urlopen", side_effect=fake_unhealthy):
            unhealthy_report, unhealthy_card = github_health.diagnose_repository("legacy/old-tool", now=self.now)

        assert healthy_report is not None and unhealthy_report is not None
        self.assertEqual(healthy_api_calls, 1)
        self.assertEqual(unhealthy_api_calls, 1)
        self.assertLess(unhealthy_report.score.total, healthy_report.score.total - 40)
        self.assertGreaterEqual(unhealthy_report.score.total, 0)
        self.assertLessEqual(unhealthy_report.score.total, 100)
        self.assertIn("| 📄 License | none |", unhealthy_card)
        self.assertIn("| 📖 README | No |", unhealthy_card)
        self.assertIn("| Archived | Yes |", unhealthy_card)
        self.assertIn("📦 `", unhealthy_card)

        suggestions = _extract_numbered_suggestions(unhealthy_card)
        self.assertEqual(len(suggestions), 3)
        joined = " ".join(suggestions).lower()
        self.assertIn("readme", joined)
        self.assertIn("license", joined)

    def test_activity_uses_pushed_at_without_commits_api_call(self) -> None:
        repo_payload = _healthy_repo_payload(self.now)
        seen_urls: list[str] = []

        def fake_urlopen(req, timeout=5.0):
            seen_urls.append(req.full_url)
            host = urllib.parse.urlparse(req.full_url).netloc
            if host == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            if "/commits" in req.full_url or req.full_url.endswith("/readme"):
                raise AssertionError(f"Should not call legacy API endpoint: {req.full_url}")
            return _FakeHTTPResponse(repo_payload)

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            report, card = github_health.diagnose_repository("fetchai/uAgents", now=self.now)

        self.assertIsNotNone(report)
        assert report is not None
        api_urls = [u for u in seen_urls if urllib.parse.urlparse(u).netloc == "api.github.com"]
        self.assertEqual(len(api_urls), 1)
        self.assertEqual(report.metrics.pushed_at, repo_payload["pushed_at"])
        self.assertEqual(report.metrics.latest_commit_at, repo_payload["pushed_at"])
        self.assertTrue(report.metrics.latest_commit_fallback)
        self.assertEqual(report.score.activity, 25)
        self.assertIn("| Last Push |", card)
        self.assertIn("3 days ago", card)
        self.assertNotIn("| Latest Commit |", card)
        self.assertNotIn("(via push date)", card)

    def test_readme_raw_head_variants_404_unknown_and_slashed_branch(self) -> None:
        # 1. Variant fallback: README.md -> 404, readme.md -> 200 (stops immediately).
        raw_urls: list[str] = []

        def fake_second_variant(req, timeout=5.0):
            host = urllib.parse.urlparse(req.full_url).netloc
            if host == "api.github.com":
                payload = _healthy_repo_payload(self.now)
                payload["default_branch"] = "release/v1.0"
                return _FakeHTTPResponse(payload)
            self.assertEqual(req.get_method(), "HEAD")
            raw_urls.append(req.full_url)
            if req.full_url.endswith("/release/v1.0/README.md"):
                raise _make_http_error(req.full_url, 404, "Not Found")
            if req.full_url.endswith("/release/v1.0/readme.md"):
                return _FakeHTTPResponse({}, status=200)
            raise AssertionError(f"Unexpected probe after match: {req.full_url}")

        with patch("urllib.request.urlopen", side_effect=fake_second_variant):
            report, card = github_health.diagnose_repository("fetchai/uAgents", now=self.now)

        assert report is not None
        self.assertTrue(report.metrics.has_readme)
        self.assertEqual(report.score.readme, 15)
        self.assertIn("| 📖 README | Yes |", card)
        self.assertEqual(
            raw_urls,
            [
                "https://raw.githubusercontent.com/fetchai/uAgents/release/v1.0/README.md",
                "https://raw.githubusercontent.com/fetchai/uAgents/release/v1.0/readme.md",
            ],
        )

        # 2. Slashed branch with spaces & '#' encodes unsafe chars while preserving '/'.
        github_health.clear_cache()
        special_raw_urls: list[str] = []

        def fake_special_branch(req, timeout=5.0):
            host = urllib.parse.urlparse(req.full_url).netloc
            if host == "api.github.com":
                payload = _healthy_repo_payload(self.now)
                payload["default_branch"] = "feature/my branch#2"
                return _FakeHTTPResponse(payload)
            special_raw_urls.append(req.full_url)
            return _FakeHTTPResponse({}, status=200)

        with patch("urllib.request.urlopen", side_effect=fake_special_branch):
            report_sp, _ = github_health.diagnose_repository("fetchai/uAgents", now=self.now)

        assert report_sp is not None
        self.assertTrue(report_sp.metrics.has_readme)
        self.assertEqual(
            special_raw_urls,
            ["https://raw.githubusercontent.com/fetchai/uAgents/feature/my%20branch%232/README.md"],
        )

        # 3. All candidate variants 404 -> has_readme is False (0/15 pts).
        github_health.clear_cache()
        missing_raw_urls: list[str] = []

        def fake_all_404(req, timeout=5.0):
            host = urllib.parse.urlparse(req.full_url).netloc
            if host == "api.github.com":
                return _FakeHTTPResponse(_healthy_repo_payload(self.now))
            missing_raw_urls.append(req.full_url)
            raise _make_http_error(req.full_url, 404, "Not Found")

        with patch("urllib.request.urlopen", side_effect=fake_all_404):
            report_missing, card_missing = github_health.diagnose_repository("fetchai/uAgents", now=self.now)

        assert report_missing is not None
        self.assertFalse(report_missing.metrics.has_readme)
        self.assertEqual(report_missing.score.readme, 0)
        self.assertIn("| 📖 README | No |", card_missing)
        self.assertEqual(len(missing_raw_urls), len(github_health.README_CANDIDATE_FILENAMES))

        # 4. Non-404 HTTP error (503) -> immediate abort, has_readme is None (Unknown, 7/15 pts).
        github_health.clear_cache()
        err_raw_calls = 0

        def fake_raw_503(req, timeout=5.0):
            nonlocal err_raw_calls
            host = urllib.parse.urlparse(req.full_url).netloc
            if host == "api.github.com":
                return _FakeHTTPResponse(_healthy_repo_payload(self.now))
            err_raw_calls += 1
            raise _make_http_error(req.full_url, 503, "Service Unavailable")

        with patch("urllib.request.urlopen", side_effect=fake_raw_503):
            report_unk, card_unk = github_health.diagnose_repository("fetchai/uAgents", now=self.now)

        assert report_unk is not None
        self.assertIsNone(report_unk.metrics.has_readme)
        self.assertEqual(report_unk.score.readme, 7)
        self.assertIn("| 📖 README | Unknown |", card_unk)
        self.assertEqual(err_raw_calls, 1)

        # 5. Network timeout on raw host -> immediate abort, has_readme is None (Unknown).
        github_health.clear_cache()
        timeout_raw_calls = 0

        def fake_raw_timeout(req, timeout=5.0):
            nonlocal timeout_raw_calls
            host = urllib.parse.urlparse(req.full_url).netloc
            if host == "api.github.com":
                return _FakeHTTPResponse(_healthy_repo_payload(self.now))
            timeout_raw_calls += 1
            raise socket.timeout("raw timed out")

        with patch("urllib.request.urlopen", side_effect=fake_raw_timeout):
            report_to, card_to = github_health.diagnose_repository("fetchai/uAgents", now=self.now)

        assert report_to is not None
        self.assertIsNone(report_to.metrics.has_readme)
        self.assertIn("| 📖 README | Unknown |", card_to)
        self.assertEqual(timeout_raw_calls, 1)

    def test_cache_hit_case_insensitive_and_ttl_expiry_refetch(self) -> None:
        repo_payload = _healthy_repo_payload(self.now)
        clock = [1000.0]
        calls: list[str] = []

        def fake_urlopen(req, timeout=5.0):
            calls.append(req.full_url)
            host = urllib.parse.urlparse(req.full_url).netloc
            if host == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            return _FakeHTTPResponse(repo_payload)

        with (
            patch("time.monotonic", side_effect=lambda: clock[0]),
            patch("urllib.request.urlopen", side_effect=fake_urlopen),
        ):
            # 1st query: cold fetch (1 api.github.com + 1 raw HEAD).
            r1, c1 = github_health.diagnose_repository("fetchai/uAgents", now=self.now)
            assert r1 is not None
            self.assertFalse(r1.from_cache)
            self.assertEqual(len([u for u in calls if "api.github.com" in u]), 1)
            self.assertNotIn("source: cached", c1)

            # 2nd query with different case within 15-minute TTL -> ZERO network calls.
            clock[0] = 1300.0  # +5 minutes
            calls.clear()
            r2, c2 = github_health.diagnose_repository("FETCHAI/UAGENTS", now=self.now)
            assert r2 is not None
            self.assertEqual(calls, [])
            self.assertTrue(r2.from_cache)
            self.assertFalse(r2.is_stale)
            self.assertIn("status: completed | model: rule-based-v1 | latency:", c2)
            self.assertRegex(
                c2,
                r"`status: completed \| model: rule-based-v1 \| latency: \d+ ms \| source: cached`",
            )
            self.assertIn("cached 5 minutes ago", c2)

            # 3rd query after 900s TTL expiry -> refetches from GitHub.
            clock[0] = 1900.0  # +900s from initial cache put
            calls.clear()
            r3, c3 = github_health.diagnose_repository("https://github.com/fetchai/uAgents", now=self.now)
            assert r3 is not None
            self.assertFalse(r3.from_cache)
            self.assertEqual(len([u for u in calls if "api.github.com" in u]), 1)
            self.assertEqual(len([u for u in calls if "raw.githubusercontent.com" in u]), 1)
            self.assertNotIn("source: cached", c3)

    def test_cache_stale_fallback_on_rate_limit_network_error_and_evict_on_404(self) -> None:
        repo_payload = _healthy_repo_payload(self.now)
        reset_ts = int((self.now + timedelta(minutes=18)).timestamp())
        clock = [1000.0]

        def fake_ok(req, timeout=5.0):
            if urllib.parse.urlparse(req.full_url).netloc == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            return _FakeHTTPResponse(repo_payload)

        def fake_rate_limit(req, timeout=5.0):
            raise _make_http_error(
                req.full_url,
                403,
                {"message": "API rate limit exceeded"},
                headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset_ts)},
            )

        def fake_404(req, timeout=5.0):
            raise _make_http_error(req.full_url, 404, {"message": "Not Found"})

        with patch("time.monotonic", side_effect=lambda: clock[0]):
            with patch("urllib.request.urlopen", side_effect=fake_ok):
                r_init, _ = github_health.diagnose_repository("fetchai/uAgents", now=self.now)
            assert r_init is not None

            # Expire cache (20 minutes later), then hit rate limit -> serve stale cached card.
            clock[0] = 2200.0
            with patch("urllib.request.urlopen", side_effect=fake_rate_limit):
                r_stale_rl, c_stale_rl = github_health.diagnose_repository("fetchai/uAgents", now=self.now)

            assert r_stale_rl is not None
            self.assertTrue(r_stale_rl.from_cache)
            self.assertTrue(r_stale_rl.is_stale)
            self.assertEqual(r_stale_rl.score.total, r_init.score.total)
            self.assertIn("Stale Cache Notice", c_stale_rl)
            self.assertIn("12:18 UTC", c_stale_rl)
            self.assertIn("20 minutes ago", c_stale_rl)
            self.assertIn("source: cached (stale)", c_stale_rl)
            self.assertIn("status: completed | model: rule-based-v1 | latency:", c_stale_rl)

            # Still expired, hit network timeout -> serve stale cached card.
            with patch("urllib.request.urlopen", side_effect=socket.timeout("timed out")):
                r_stale_net, c_stale_net = github_health.diagnose_repository("fetchai/uAgents", now=self.now)

            assert r_stale_net is not None
            self.assertTrue(r_stale_net.from_cache)
            self.assertTrue(r_stale_net.is_stale)
            self.assertIn("Stale Cache Notice", c_stale_net)
            self.assertIn("timed out", c_stale_net)
            self.assertIn("source: cached (stale)", c_stale_net)

            # 404 must NOT serve stale data and must evict the stale entry.
            with patch("urllib.request.urlopen", side_effect=fake_404):
                r_404, c_404 = github_health.diagnose_repository("fetchai/uAgents", now=self.now)
            self.assertIsNone(r_404)
            self.assertIn("status: not_found", c_404)

            # After eviction, a subsequent timeout returns the normal timeout error card.
            with patch("urllib.request.urlopen", side_effect=socket.timeout("timed out")):
                r_after, c_after = github_health.diagnose_repository("fetchai/uAgents", now=self.now)
            self.assertIsNone(r_after)
            self.assertIn("status: timeout", c_after)

    def test_cache_bounded_size_evicts_expired_then_oldest(self) -> None:
        clock = [1000.0]

        def make_payload(name: str) -> dict:
            p = _healthy_repo_payload(self.now)
            p["full_name"] = name
            p["html_url"] = f"https://github.com/{name}"
            return p

        def fake_urlopen(req, timeout=5.0):
            parsed = urllib.parse.urlparse(req.full_url)
            if parsed.netloc == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            slug = parsed.path.split("/repos/", 1)[1]
            return _FakeHTTPResponse(make_payload(slug))

        with (
            patch.object(github_health, "CACHE_MAX_ENTRIES", 3),
            patch("time.monotonic", side_effect=lambda: clock[0]),
            patch("urllib.request.urlopen", side_effect=fake_urlopen),
        ):
            for idx, slug in enumerate(("org/r1", "org/r2", "org/r3")):
                clock[0] = 1000.0 + idx
                github_health.diagnose_repository(slug, now=self.now)
            self.assertEqual(list(github_health._METRICS_CACHE.keys()), ["org/r1", "org/r2", "org/r3"])

            # Inserting 4th while all 3 are fresh evicts oldest ("org/r1").
            clock[0] = 1005.0
            github_health.diagnose_repository("org/r4", now=self.now)
            self.assertEqual(list(github_health._METRICS_CACHE.keys()), ["org/r2", "org/r3", "org/r4"])

            # Touch org/r2 at t=1500 so it moves to the MRU end while keeping cached_at=1001.
            clock[0] = 1500.0
            r2_hit, _ = github_health.diagnose_repository("org/r2", now=self.now)
            assert r2_hit is not None
            self.assertTrue(r2_hit.from_cache)
            self.assertEqual(list(github_health._METRICS_CACHE.keys()), ["org/r3", "org/r4", "org/r2"])

            # At t=1901.5, org/r2 (cached_at=1001) is expired while org/r3 (1002) and org/r4 (1005)
            # are still fresh. Inserting org/r5 must evict expired org/r2 first rather than LRU org/r3.
            clock[0] = 1901.5
            github_health.diagnose_repository("org/r5", now=self.now)
            keys = list(github_health._METRICS_CACHE.keys())
            self.assertEqual(keys, ["org/r3", "org/r4", "org/r5"])

    def test_timeout_and_network_error_return_friendly_markdown(self) -> None:
        with patch("urllib.request.urlopen", side_effect=socket.timeout("timed out")):
            report, card = github_health.diagnose_repository("fetchai/uAgents")

        self.assertIsNone(report)
        self.assertIn("Timed Out", card)
        self.assertIn("status: timeout", card)

    def test_score_bar_and_emoji_grade_bands_healthy_at_risk_archived(self) -> None:
        # Direct unit checks for format_score_bar and get_score_emoji across all bands.
        self.assertEqual(github_health.format_score_bar(0), "░░░░░░░░░░")
        self.assertEqual(github_health.format_score_bar(50), "█████░░░░░")
        self.assertEqual(github_health.format_score_bar(80), "████████░░")
        self.assertEqual(github_health.format_score_bar(100), "██████████")
        for val in (0, 7, 39, 40, 59, 60, 79, 80, 98, 100):
            bar = github_health.format_score_bar(val)
            self.assertEqual(len(bar), 10)
            self.assertTrue(set(bar) <= {"█", "░"})

        self.assertEqual(github_health.get_score_emoji(95), "🟢")
        self.assertEqual(github_health.get_score_emoji(80), "🟢")
        self.assertEqual(github_health.get_score_emoji(72), "🟡")
        self.assertEqual(github_health.get_score_emoji(50), "🟠")
        self.assertEqual(github_health.get_score_emoji(25), "🔴")
        self.assertEqual(github_health.get_score_emoji(65, archived=True), "📦")
        self.assertEqual(github_health.get_score_emoji(10, archived=True), "📦")

        # Full card checks for Healthy (🟢), Moderate (🟡), Needs Attention (🟠), At Risk (🔴), Archived (📦).
        healthy_payload = _healthy_repo_payload(self.now)

        moderate_payload = _healthy_repo_payload(self.now)
        moderate_payload["full_name"] = "demo/moderate-repo"
        moderate_payload["html_url"] = "https://github.com/demo/moderate-repo"
        moderate_payload["stargazers_count"] = 20
        moderate_payload["forks_count"] = 3
        moderate_payload["pushed_at"] = _iso(self.now - timedelta(days=120))
        moderate_payload["topics"] = []
        moderate_payload["homepage"] = ""

        attention_payload = _unhealthy_archived_payload(self.now)
        attention_payload["full_name"] = "demo/needs-attention"
        attention_payload["html_url"] = "https://github.com/demo/needs-attention"
        attention_payload["archived"] = False
        attention_payload["description"] = "Small helper library for scripts."
        attention_payload["pushed_at"] = _iso(self.now - timedelta(days=120))
        attention_payload["open_issues_count"] = 0

        at_risk_payload = _unhealthy_archived_payload(self.now)
        at_risk_payload["full_name"] = "demo/at-risk-repo"
        at_risk_payload["html_url"] = "https://github.com/demo/at-risk-repo"
        at_risk_payload["archived"] = False

        archived_capped_payload = _healthy_repo_payload(self.now)
        archived_capped_payload["full_name"] = "demo/archived-repo"
        archived_capped_payload["html_url"] = "https://github.com/demo/archived-repo"
        archived_capped_payload["archived"] = True

        cases = [
            ("fetchai/uAgents", healthy_payload, True, "🟢", "Healthy"),
            ("demo/moderate-repo", moderate_payload, True, "🟡", "Moderate"),
            ("demo/needs-attention", attention_payload, True, "🟠", "Needs Attention"),
            ("demo/at-risk-repo", at_risk_payload, False, "🔴", "At Risk"),
            ("demo/archived-repo", archived_capped_payload, True, "📦", "Moderate"),
        ]
        for slug, payload, has_readme, expected_emoji, expected_label in cases:
            with self.subTest(slug=slug, expected_emoji=expected_emoji):
                github_health.clear_cache()

                def fake_open(req, timeout=5.0, _p=payload, _rm=has_readme):
                    if urllib.parse.urlparse(req.full_url).netloc == "raw.githubusercontent.com":
                        if _rm:
                            return _FakeHTTPResponse({}, status=200)
                        raise _make_http_error(req.full_url, 404, "Not Found")
                    return _FakeHTTPResponse(_p)

                with patch("urllib.request.urlopen", side_effect=fake_open):
                    rep, card = github_health.diagnose_repository(slug, now=self.now)

                assert rep is not None
                self.assertEqual(rep.score.label, expected_label)
                bar = github_health.format_score_bar(rep.score.total)
                self.assertIn(f"{expected_emoji} `{bar}` **{rep.score.total}/100**", card)

    def test_compare_two_repos_winner_draw_cache_and_cap(self) -> None:
        payload_a = _healthy_repo_payload(self.now)
        payload_b = _healthy_repo_payload(self.now)
        payload_b["full_name"] = "pallets/flask"
        payload_b["html_url"] = "https://github.com/pallets/flask"
        payload_b["stargazers_count"] = 45
        payload_b["forks_count"] = 8
        payload_b["open_issues_count"] = 12
        payload_b["license"] = None
        payload_b["pushed_at"] = _iso(self.now - timedelta(days=120))
        payload_b["topics"] = []
        payload_b["homepage"] = ""

        payload_tie = _healthy_repo_payload(self.now)
        payload_tie["full_name"] = "clone/uAgents"
        payload_tie["html_url"] = "https://github.com/clone/uAgents"

        api_calls: list[str] = []

        def fake_urlopen(req, timeout=5.0):
            parsed = urllib.parse.urlparse(req.full_url)
            if parsed.netloc == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            api_calls.append(req.full_url)
            if req.full_url.endswith("/repos/fetchai/uAgents"):
                return _FakeHTTPResponse(payload_a)
            if req.full_url.endswith("/repos/pallets/flask"):
                return _FakeHTTPResponse(payload_b)
            if req.full_url.endswith("/repos/clone/uAgents"):
                return _FakeHTTPResponse(payload_tie)
            raise AssertionError(f"Unexpected URL: {req.full_url}")

        # 1. Cold compare: exactly 2 api.github.com calls, table + winner.
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            rep, card = github_health.diagnose_repository(
                "compare fetchai/uAgents vs pallets/flask",
                now=self.now,
            )

        self.assertIsNone(rep)
        self.assertEqual(len(api_calls), 2)
        self.assertIn("RepoDoctor Comparison", card)
        self.assertIn("**🏆 Winner:** **[fetchai/uAgents](https://github.com/fetchai/uAgents)**", card)
        self.assertIn("| Health Score |", card)
        self.assertIn("| ⭐ Stars | 1,850 | 45 |", card)
        self.assertIn("| 🍴 Forks | 310 | 8 |", card)
        self.assertIn("| 🐛 Open Issues | 42 | 12 |", card)
        self.assertIn("| 📄 License | Apache-2.0 | none |", card)
        self.assertIn("| 📖 README | Yes | Yes |", card)
        self.assertIn("| Last Push |", card)
        self.assertIn("**Verdicts:**", card)
        self.assertIn("- **fetchai/uAgents:**", card)
        self.assertIn("- **pallets/flask:**", card)
        self.assertIn("status: completed | model: rule-based-v1 | latency:", card)
        self.assertNotIn("source: cached", card)

        # 2. Repeat compare using `and` + full URLs -> 0 extra API calls, served from cache.
        api_calls.clear()
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            _, cached_card = github_health.diagnose_repository(
                "compare github.com/fetchai/uAgents and https://github.com/pallets/flask",
                now=self.now,
            )
        self.assertEqual(api_calls, [])
        self.assertIn("source: cached", cached_card)
        self.assertIn("**🏆 Winner:** **[fetchai/uAgents](https://github.com/fetchai/uAgents)**", cached_card)

        # 3. Equal scores -> Draw.
        api_calls.clear()
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            _, draw_card = github_health.diagnose_repository(
                "compare fetchai/uAgents vs clone/uAgents",
                now=self.now,
            )
        self.assertEqual(len(api_calls), 1)  # fetchai/uAgents was already cached; only clone/uAgents fetched.
        self.assertIn("**Draw**", draw_card)

        # 4. Cap at 2 repos when 3 are supplied: 3rd repo must NEVER be fetched.
        github_health.clear_cache()
        api_calls.clear()
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            _, capped_card = github_health.diagnose_repository(
                "compare fetchai/uAgents vs pallets/flask vs third/never-fetched",
                now=self.now,
            )
        self.assertEqual(len(api_calls), 2)
        self.assertIn("compares 2 repositories at a time", capped_card)

    def test_compare_one_side_404_or_rate_limited_graceful_partial(self) -> None:
        payload_a = _healthy_repo_payload(self.now)
        reset_ts = int((self.now + timedelta(minutes=15)).timestamp())

        def fake_one_404(req, timeout=5.0):
            parsed = urllib.parse.urlparse(req.full_url)
            if parsed.netloc == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            if req.full_url.endswith("/repos/fetchai/uAgents"):
                return _FakeHTTPResponse(payload_a)
            raise _make_http_error(req.full_url, 404, {"message": "Not Found"})

        with patch("urllib.request.urlopen", side_effect=fake_one_404):
            _, partial_404 = github_health.diagnose_repository(
                "compare fetchai/uAgents vs ghost/missing-repo",
                now=self.now,
            )

        self.assertIn("(Partial)", partial_404)
        self.assertIn("fetchai/uAgents", partial_404)
        self.assertIn("ghost/missing-repo", partial_404)
        self.assertIn("404 Not Found", partial_404)
        self.assertIn("| ⭐ Stars | 1,850 | — |", partial_404)
        self.assertIn("status: partial | model: rule-based-v1 | latency:", partial_404)

        # One side rate-limited while the other side is cached/valid.
        def fake_one_rl(req, timeout=5.0):
            parsed = urllib.parse.urlparse(req.full_url)
            if parsed.netloc == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            if req.full_url.endswith("/repos/fetchai/uAgents"):
                return _FakeHTTPResponse(payload_a)
            raise _make_http_error(
                req.full_url,
                403,
                {"message": "API rate limit exceeded"},
                headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset_ts)},
            )

        with patch("urllib.request.urlopen", side_effect=fake_one_rl):
            _, partial_rl = github_health.diagnose_repository(
                "compare fetchai/uAgents vs busy/rate-limited",
                now=self.now,
            )
        self.assertIn("(Partial)", partial_rl)
        self.assertIn("12:15 UTC", partial_rl)
        self.assertIn("status: partial", partial_rl)

        # Both sides 404 -> graceful failure card.
        def fake_both_404(req, timeout=5.0):
            raise _make_http_error(req.full_url, 404, {"message": "Not Found"})

        with patch("urllib.request.urlopen", side_effect=fake_both_404):
            _, both_404 = github_health.diagnose_repository(
                "compare nope/a vs nope/b",
                now=self.now,
            )
        self.assertIn("Comparison Failed", both_404)
        self.assertIn("status: not_found", both_404)

    def test_compare_fallbacks_when_fewer_than_two_repos(self) -> None:
        payload = _healthy_repo_payload(self.now)

        def fake_ok(req, timeout=5.0):
            if urllib.parse.urlparse(req.full_url).netloc == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            return _FakeHTTPResponse(payload)

        # Sentence with "compare" + 1 repo falls back cleanly to single-repo diagnosis.
        with patch("urllib.request.urlopen", side_effect=fake_ok):
            rep1, card1 = github_health.diagnose_repository(
                "Can you compare fetchai/uAgents to other frameworks?",
                now=self.now,
            )
        self.assertIsNotNone(rep1)
        self.assertIn("### RepoDoctor Health Card: [fetchai/uAgents]", card1)

        # GitHub /compare/ URL must NOT trigger the compare shortcut.
        github_health.clear_cache()
        with patch("urllib.request.urlopen", side_effect=fake_ok):
            rep2, card2 = github_health.diagnose_repository(
                "Check https://github.com/fetchai/uAgents/compare/v0.1...v0.2",
                now=self.now,
            )
        self.assertIsNotNone(rep2)
        self.assertIn("### RepoDoctor Health Card: [fetchai/uAgents]", card2)

        # Bare "compare" with 0 repos falls back to guide with 0 network calls.
        with patch("urllib.request.urlopen") as mocked_open:
            rep3, card3 = github_health.diagnose_repository("compare")
        mocked_open.assert_not_called()
        self.assertIsNone(rep3)
        self.assertIn("status: guide", card3)

    def test_top_examples_popular_help_zero_network_and_slug_safety(self) -> None:
        # 1. top / examples / popular -> zero network calls, lists curated ready-to-send prompts.
        for cmd in ("top", "TOP", "/top", "examples", "/examples", "popular", "popular repos"):
            with self.subTest(cmd=cmd):
                with patch("urllib.request.urlopen") as mocked_open:
                    rep, card = github_health.diagnose_repository(cmd)
                mocked_open.assert_not_called()
                self.assertIsNone(rep)
                self.assertIn("Check the health of github.com/fetchai/uAgents", card)
                self.assertIn("compare fetchai/uAgents vs pallets/flask", card)
                self.assertGreaterEqual(card.count("Check the health of github.com/"), 5)
                self.assertIn("status: examples | model: rule-based-v1 | latency:", card)

        # 2. help -> zero network calls, returns guide with shortcuts.
        for cmd in ("help", "/help", "HELP?"):
            with self.subTest(cmd=cmd):
                with patch("urllib.request.urlopen") as mocked_open:
                    rep, card = github_health.diagnose_repository(cmd)
                mocked_open.assert_not_called()
                self.assertIsNone(rep)
                self.assertIn("compare owner/a vs owner/b", card)
                self.assertIn("`top`", card)
                self.assertIn("status: guide | model: rule-based-v1 | latency:", card)

        # 3. "top" / "examples" / "popular" / "help" inside repo slugs MUST NOT trigger shortcuts.
        slug_cases = [
            ("top/my-repo", "top", "my-repo"),
            ("owner/top", "owner", "top"),
            ("Check github.com/acme/top", "acme", "top"),
            ("examples/starter", "examples", "starter"),
            ("popular/tool", "popular", "tool"),
            ("help/docs", "help", "docs"),
        ]
        for query, expected_owner, expected_repo in slug_cases:
            with self.subTest(query=query):
                github_health.clear_cache()
                self.assertIsNone(github_health.parse_command(query))
                payload = _healthy_repo_payload(self.now)
                payload["full_name"] = f"{expected_owner}/{expected_repo}"
                payload["html_url"] = f"https://github.com/{expected_owner}/{expected_repo}"

                def fake_open(req, timeout=5.0, _p=payload):
                    if urllib.parse.urlparse(req.full_url).netloc == "raw.githubusercontent.com":
                        return _FakeHTTPResponse({}, status=200)
                    return _FakeHTTPResponse(_p)

                with patch("urllib.request.urlopen", side_effect=fake_open):
                    rep, card = github_health.diagnose_repository(query, now=self.now)
                self.assertIsNotNone(rep)
                assert rep is not None
                self.assertEqual(rep.metrics.full_name, f"{expected_owner}/{expected_repo}")
                self.assertIn(f"### RepoDoctor Health Card: [{expected_owner}/{expected_repo}]", card)


class RepoDoctorAgentIntegrationTests(unittest.TestCase):
    """End-to-end tests for `agent.py`, SLA guard, telemetry, and `hosted_agent.py`."""

    def setUp(self) -> None:
        agent.reset_history()
        github_health.clear_cache()
        self._orig_env = dict(os.environ)
        os.environ.pop("GITHUB_TOKEN", None)
        os.environ.pop("ENABLE_LLM_POLISH", None)
        os.environ.pop("MS_PROJECT_ID", None)
        os.environ.pop("MS_INGEST_KEY", None)
        self.now = datetime.now(timezone.utc)

    def tearDown(self) -> None:
        github_health.clear_cache()
        os.environ.clear()
        os.environ.update(self._orig_env)

    def test_handle_user_query_end_to_end_under_sla_and_tracks_hashed_sender(self) -> None:
        os.environ["MS_PROJECT_ID"] = "proj_repodoctor_test"
        os.environ["MS_INGEST_KEY"] = "test_secret_ingest_key"
        repo_payload = _healthy_repo_payload(self.now)
        telemetry_payloads: list[dict] = []
        api_calls = 0

        def fake_urlopen(req, timeout=5.0):
            nonlocal api_calls
            url = req.full_url
            host = urllib.parse.urlparse(url).netloc
            if "merryshipmas.com" in url:
                body = json.loads(req.data.decode("utf-8"))
                telemetry_payloads.append(
                    {
                        "body": body,
                        "raw": req.data.decode("utf-8"),
                        "key": req.get_header("X-ms-ingest-key"),
                    }
                )
                return _FakeHTTPResponse({"ok": True})
            if host == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            if host == "api.github.com":
                api_calls += 1
                return _FakeHTTPResponse(repo_payload)
            raise AssertionError(f"Unexpected URL: {url}")

        sender = "agent1qtestuser9999"
        started = time.perf_counter()
        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            reply = asyncio.run(
                agent.handle_user_query(
                    "Check the health of https://github.com/fetchai/uAgents",
                    sender=sender,
                    sla_seconds=5.0,
                    track_usage=True,
                )
            )
        elapsed = time.perf_counter() - started

        self.assertLess(elapsed, 5.0)
        self.assertEqual(api_calls, 1)
        self.assertIn("### RepoDoctor Health Card: [fetchai/uAgents]", reply)
        self.assertIn("status: completed | model: rule-based-v1", reply)
        self.assertEqual(len(_extract_numbered_suggestions(reply)), 3)

        self.assertEqual(len(telemetry_payloads), 1)
        self.assertNotIn(sender, telemetry_payloads[0]["raw"])
        self.assertEqual(telemetry_payloads[0]["key"], "test_secret_ingest_key")
        self.assertEqual(telemetry_payloads[0]["body"]["project_id"], "proj_repodoctor_test")
        self.assertEqual(telemetry_payloads[0]["body"]["channel"], "fetch")
        self.assertTrue(telemetry_payloads[0]["body"]["hashed_person_id"].startswith("u_"))

    def test_sla_timeout_guard_returns_fast_fallback(self) -> None:
        async def slow_worker(_prompt: str) -> str:
            await asyncio.sleep(2.0)
            return "too late"

        started = time.perf_counter()
        reply = asyncio.run(
            agent.handle_user_query(
                "fetchai/uAgents",
                sender="agent1qslow",
                sla_seconds=0.15,
                worker=slow_worker,
                track_usage=False,
            )
        )
        elapsed = time.perf_counter() - started

        self.assertLess(elapsed, 0.8)
        self.assertIn("Fast Fallback (SLA Guard Triggered)", reply)
        self.assertIn("status: fallback_timeout", reply)

    def test_session_control_frames_and_empty_text_skip_telemetry(self) -> None:
        frames = [
            SimpleNamespace(type="start-session"),
            SimpleNamespace(type="end-session"),
            SimpleNamespace(type="text", text="   "),
        ]
        self.assertEqual(agent.extract_user_text(frames), "")

        with patch("fetch_users_ping.track_shipmas_user") as ping_mock:
            reply = asyncio.run(agent.handle_user_query("   ", sender="agent1qempty", track_usage=True))

        self.assertEqual(reply, "")
        ping_mock.assert_not_called()

    def test_placeholder_seed_rejection(self) -> None:
        self.assertTrue(agent.is_placeholder_seed(""))
        self.assertTrue(agent.is_placeholder_seed("replace-with-a-unique-random-seed-phrase"))
        self.assertTrue(agent.is_placeholder_seed("replace-with-anything"))
        self.assertFalse(agent.is_placeholder_seed("a1b2c3d4e5f60718293a4b5c6d7e8f90"))

    def test_telemetry_never_raises_on_network_error(self) -> None:
        os.environ["MS_PROJECT_ID"] = "proj_test"
        os.environ["MS_INGEST_KEY"] = "key_test"
        with patch("urllib.request.urlopen", side_effect=OSError("unreachable")) as mocked:
            fetch_users_ping._post_ping("agent1qunreachable")
        mocked.assert_called_once()

    def test_optional_llm_polish_failure_falls_back_silently(self) -> None:
        os.environ["ENABLE_LLM_POLISH"] = "true"
        os.environ["OPENAI_API_KEY"] = "sk-test-fake"
        os.environ["OPENAI_MODEL"] = "gpt-4o-mini"
        repo_payload = _healthy_repo_payload(self.now)

        def fake_urlopen(req, timeout=5.0):
            url = req.full_url
            host = urllib.parse.urlparse(url).netloc
            if "chat/completions" in url:
                raise socket.timeout("LLM timed out")
            if host == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            return _FakeHTTPResponse(repo_payload)

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            reply = asyncio.run(
                agent.handle_user_query("fetchai/uAgents", sla_seconds=15.0, track_usage=False)
            )

        self.assertIn("### RepoDoctor Health Card: [fetchai/uAgents]", reply)
        self.assertIn("status: completed | model: rule-based-v1", reply)
        self.assertEqual(len(_extract_numbered_suggestions(reply)), 3)

    def test_local_test_cli_offline_guide_does_not_track(self) -> None:
        output = io.StringIO()
        with (
            patch("sys.argv", ["agent.py", "--local-test", "hello"]),
            patch("urllib.request.urlopen") as mocked_open,
            redirect_stdout(output),
        ):
            agent.main()

        mocked_open.assert_not_called()
        text = output.getvalue()
        self.assertIn("Check the health of github.com/fetchai/uAgents", text)
        self.assertIn("compare owner/a vs owner/b", text)
        self.assertIn("status: guide", text)

    def test_local_test_cli_offline_top_shortcut_zero_network(self) -> None:
        output = io.StringIO()
        with (
            patch("sys.argv", ["agent.py", "--local-test", "top"]),
            patch("urllib.request.urlopen") as mocked_open,
            redirect_stdout(output),
        ):
            agent.main()

        mocked_open.assert_not_called()
        text = output.getvalue()
        self.assertIn("Check the health of github.com/fetchai/uAgents", text)
        self.assertIn("status: examples", text)

    def test_hosted_agent_is_self_contained_and_matches_agentverse_pattern(self) -> None:
        source = (REPO_DIR / "hosted_agent.py").read_text(encoding="utf-8")
        tree = ast.parse(source)

        forbidden_imports = {"github_health", "llm_client", "fetch_users_ping", "dotenv", "requests"}
        imported_roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported_roots.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_roots.add(node.module.split(".")[0])

        self.assertTrue(forbidden_imports.isdisjoint(imported_roots))
        self.assertIn("uagents", imported_roots)
        self.assertIn("uagents_core", imported_roots)

        # Verify Agent(name="RepoDoctor") has no seed/mailbox/port arguments.
        found_agent_ctor = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Agent":
                kw_names = {kw.arg for kw in node.keywords}
                self.assertEqual(kw_names, {"name"})
                found_agent_ctor = True
        self.assertTrue(found_agent_ctor)
        self.assertIn("publish_manifest=True", source)
        self.assertIn('if __name__ == "__main__":', source)

    def test_hosted_agent_runtime_chat_handler_acks_first_and_replies(self) -> None:
        """Load hosted_agent.py with stubbed uagents modules to verify runtime behavior."""
        sent_messages: list[tuple[str, object]] = []

        class StubAgent:
            def __init__(self, *, name: str) -> None:
                self.name = name
                self.protocols: list[object] = []

            def include(self, proto: object, *, publish_manifest: bool = False) -> None:
                self.protocols.append((proto, publish_manifest))

            def run(self) -> None:
                return None

        class StubProtocol:
            def __init__(self, *, spec: object) -> None:
                self.spec = spec
                self.handlers: dict[type, object] = {}

            def on_message(self, msg_type: type):
                def decorator(fn):
                    self.handlers[msg_type] = fn
                    return fn

                return decorator

        class StubContext:
            def __init__(self) -> None:
                self.logger = SimpleNamespace(info=lambda *a, **k: None, debug=lambda *a, **k: None)

            async def send(self, recipient: str, payload: object) -> None:
                sent_messages.append((recipient, payload))

        class StubTextContent:
            def __init__(self, *, type: str = "text", text: str = "") -> None:
                self.type = type
                self.text = text

        class StubStartSessionContent:
            type = "start-session"

        class StubEndSessionContent:
            type = "end-session"

        class StubChatMessage:
            def __init__(self, *, timestamp, msg_id, content) -> None:
                self.timestamp = timestamp
                self.msg_id = msg_id
                self.content = content

        class StubChatAcknowledgement:
            def __init__(self, *, timestamp, acknowledged_msg_id) -> None:
                self.timestamp = timestamp
                self.acknowledged_msg_id = acknowledged_msg_id

        uagents_mod = types.ModuleType("uagents")
        uagents_mod.Agent = StubAgent
        uagents_mod.Context = StubContext
        uagents_mod.Protocol = StubProtocol

        uagents_core_mod = types.ModuleType("uagents_core")
        contrib_mod = types.ModuleType("uagents_core.contrib")
        protocols_mod = types.ModuleType("uagents_core.contrib.protocols")
        chat_mod = types.ModuleType("uagents_core.contrib.protocols.chat")
        chat_mod.ChatAcknowledgement = StubChatAcknowledgement
        chat_mod.ChatMessage = StubChatMessage
        chat_mod.EndSessionContent = StubEndSessionContent
        chat_mod.StartSessionContent = StubStartSessionContent
        chat_mod.TextContent = StubTextContent
        chat_mod.chat_protocol_spec = "chat-protocol-spec"

        stub_modules = {
            "uagents": uagents_mod,
            "uagents_core": uagents_core_mod,
            "uagents_core.contrib": contrib_mod,
            "uagents_core.contrib.protocols": protocols_mod,
            "uagents_core.contrib.protocols.chat": chat_mod,
        }

        repo_payload = _healthy_repo_payload(self.now)
        seen_urls: list[str] = []

        def fake_urlopen(req, timeout=5.0):
            seen_urls.append(req.full_url)
            host = urllib.parse.urlparse(req.full_url).netloc
            if host == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            if host == "api.github.com":
                return _FakeHTTPResponse(repo_payload)
            raise AssertionError(f"Unexpected URL in hosted test: {req.full_url}")

        with patch.dict(sys.modules, stub_modules):
            spec = importlib.util.spec_from_file_location(
                "_test_hosted_agent_runtime",
                REPO_DIR / "hosted_agent.py",
            )
            assert spec is not None and spec.loader is not None
            hosted_mod = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = hosted_mod
            try:
                spec.loader.exec_module(hosted_mod)
                hosted_mod.clear_cache()
                self.assertEqual(hosted_mod.agent.name, "RepoDoctor")
                self.assertEqual(len(hosted_mod.agent.protocols), 1)
                self.assertTrue(hosted_mod.agent.protocols[0][1])

                inbound = StubChatMessage(
                    timestamp=self.now,
                    msg_id="msg-123",
                    content=[
                        StubStartSessionContent(),
                        StubTextContent(text="Check the health of github.com/fetchai/uAgents"),
                    ],
                )
                with patch("urllib.request.urlopen", side_effect=fake_urlopen):
                    asyncio.run(hosted_mod.on_chat_message(StubContext(), "agent1qsender", inbound))

                self.assertEqual(len([u for u in seen_urls if "api.github.com" in u]), 1)
                self.assertEqual(len([u for u in seen_urls if "raw.githubusercontent.com" in u]), 1)

                # Second query with different case must hit hosted module cache (0 network calls).
                seen_urls.clear()
                inbound_cached = StubChatMessage(
                    timestamp=self.now,
                    msg_id="msg-124",
                    content=[StubTextContent(text="FETCHAI/UAGENTS")],
                )
                with patch("urllib.request.urlopen", side_effect=fake_urlopen):
                    asyncio.run(hosted_mod.on_chat_message(StubContext(), "agent1qsender", inbound_cached))
                self.assertEqual(seen_urls, [])

                # Verify hosted_agent rate-limit card parity (UTC reset time, repo link, retry guidance).
                hosted_mod.clear_cache()
                fixed_now = datetime(2026, 12, 16, 12, 0, 0, tzinfo=timezone.utc)
                reset_ts = int((fixed_now + timedelta(minutes=12)).timestamp())

                def fake_rl(req, timeout=5.0):
                    raise _make_http_error(
                        req.full_url,
                        403,
                        {"message": "API rate limit exceeded"},
                        headers={"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(reset_ts)},
                    )

                with patch("urllib.request.urlopen", side_effect=fake_rl):
                    rl_card = hosted_mod.analyze_repo_sync("fetchai/uAgents", now=fixed_now)
                self.assertIn("12:12 UTC", rl_card)
                self.assertIn("12 minutes", rl_card)
                self.assertIn("https://github.com/fetchai/uAgents", rl_card)
                self.assertIn("GITHUB_TOKEN", rl_card)
                self.assertIn("status: rate_limited", rl_card)

                # Verify Round 3 parity in hosted_agent: emoji/bar helpers, guide, top, help, compare.
                for val in (0, 25, 50, 65, 80, 100):
                    self.assertEqual(
                        hosted_mod.format_score_bar(val),
                        github_health.format_score_bar(val),
                    )
                    self.assertEqual(
                        hosted_mod.get_score_emoji(val),
                        github_health.get_score_emoji(val),
                    )
                self.assertEqual(hosted_mod.get_score_emoji(65, archived=True), "📦")

                with patch("urllib.request.urlopen") as no_net:
                    top_reply = hosted_mod.analyze_repo_sync("top")
                    help_reply = hosted_mod.analyze_repo_sync("help")
                no_net.assert_not_called()
                self.assertIn("status: examples", top_reply)
                self.assertIn("Check the health of github.com/fetchai/uAgents", top_reply)
                self.assertIn("status: guide", help_reply)
                self.assertIn("compare owner/a vs owner/b", help_reply)
                self.assertIsNone(hosted_mod.parse_command("top/my-repo"))
                self.assertIsNone(hosted_mod.parse_command("owner/top"))

                # Hosted compare: cold 2 calls -> winner; repeat -> 0 calls + cached; one 404 -> partial.
                hosted_mod.clear_cache()
                payload_b = _healthy_repo_payload(fixed_now)
                payload_b["full_name"] = "pallets/flask"
                payload_b["html_url"] = "https://github.com/pallets/flask"
                payload_b["stargazers_count"] = 20
                payload_b["license"] = None
                hosted_cmp_calls: list[str] = []

                def fake_hosted_cmp(req, timeout=5.0):
                    parsed = urllib.parse.urlparse(req.full_url)
                    if parsed.netloc == "raw.githubusercontent.com":
                        return _FakeHTTPResponse({}, status=200)
                    hosted_cmp_calls.append(req.full_url)
                    if req.full_url.endswith("/repos/fetchai/uAgents"):
                        return _FakeHTTPResponse(repo_payload)
                    if req.full_url.endswith("/repos/pallets/flask"):
                        return _FakeHTTPResponse(payload_b)
                    raise _make_http_error(req.full_url, 404, {"message": "Not Found"})

                with patch("urllib.request.urlopen", side_effect=fake_hosted_cmp):
                    cmp_card = hosted_mod.analyze_repo_sync(
                        "compare fetchai/uAgents vs pallets/flask",
                        now=fixed_now,
                    )
                self.assertEqual(len(hosted_cmp_calls), 2)
                self.assertIn("**🏆 Winner:**", cmp_card)
                self.assertIn("status: completed", cmp_card)

                hosted_cmp_calls.clear()
                with patch("urllib.request.urlopen", side_effect=fake_hosted_cmp):
                    cmp_cached = hosted_mod.analyze_repo_sync(
                        "compare fetchai/uAgents vs pallets/flask",
                        now=fixed_now,
                    )
                self.assertEqual(hosted_cmp_calls, [])
                self.assertIn("source: cached", cmp_cached)

                with patch("urllib.request.urlopen", side_effect=fake_hosted_cmp):
                    cmp_partial = hosted_mod.analyze_repo_sync(
                        "compare fetchai/uAgents vs no-org/missing",
                        now=fixed_now,
                    )
                self.assertIn("(Partial)", cmp_partial)
                self.assertIn("404 Not Found", cmp_partial)
                self.assertIn("status: partial", cmp_partial)
            finally:
                sys.modules.pop(spec.name, None)

        self.assertEqual(len(sent_messages), 4)
        self.assertIsInstance(sent_messages[0][1], StubChatAcknowledgement)
        self.assertEqual(sent_messages[0][1].acknowledged_msg_id, "msg-123")
        self.assertIsInstance(sent_messages[1][1], StubChatMessage)
        reply_text = sent_messages[1][1].content[0].text
        self.assertIn("### RepoDoctor Health Card: [fetchai/uAgents]", reply_text)
        self.assertIn("🟢 `", reply_text)
        self.assertIn("| ⭐ Stars | 1,850 |", reply_text)
        self.assertIn("status: completed | model: rule-based-v1", reply_text)
        self.assertNotIn("source: cached", reply_text)

        self.assertIsInstance(sent_messages[2][1], StubChatAcknowledgement)
        self.assertEqual(sent_messages[2][1].acknowledged_msg_id, "msg-124")
        cached_reply = sent_messages[3][1].content[0].text
        self.assertIn("status: completed | model: rule-based-v1 | latency:", cached_reply)
        self.assertIn("source: cached", cached_reply)

    def test_analyze_repo_markdown_convenience_and_archived_cap(self) -> None:
        capped_payload = _healthy_repo_payload(self.now)
        capped_payload["archived"] = True

        def fake_urlopen(req, timeout=5.0):
            host = urllib.parse.urlparse(req.full_url).netloc
            if host == "raw.githubusercontent.com":
                return _FakeHTTPResponse({}, status=200)
            return _FakeHTTPResponse(capped_payload)

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            card = github_health.analyze_repo_markdown("fetchai/uAgents", now=self.now)

        self.assertIn("65/100", card)
        self.assertIn("📦 `███████░░░` **65/100**", card)
        self.assertIn("capped at 65: archived", card)
        self.assertEqual(len(_extract_numbered_suggestions(card)), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
