"""
RepoDoctor — Fetch.ai / Agentverse uAgent (Local / Mailbox Edition).

Features:
- Real-time GitHub repository health diagnostics via GitHub public REST API
- Transparent 0-100 rule-based scoring, verdict, and 3 tailored suggestions
- Immediate ChatAcknowledgement on every inbound ChatMessage (Agent Chat Protocol)
- Non-blocking Merry Shipmas telemetry via `fetch_users_ping.track_shipmas_user(sender)`
  (only on non-empty user text messages, never on empty session control frames)
- Hard 15-second SLA guard (`asyncio.wait_for`) with clean structured fallback
- Bounded in-memory per-sender history
- Optional LLM narrative polish (`ENABLE_LLM_POLISH=true`, default off) with
  silent fallback to pure deterministic rule-based output
- `--local-test` CLI flag for offline/local verification without starting uAgents
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import time
from collections import OrderedDict
from dataclasses import replace
from datetime import datetime, timezone
from typing import Awaitable, Callable, Sequence
from uuid import uuid4

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from fetch_users_ping import track_shipmas_user
from github_health import (
    DEFAULT_HTTP_TIMEOUT,
    EXAMPLE_PROMPT,
    RULE_MODEL_ID,
    diagnose_repository,
    format_footer,
    format_health_card,
)
from llm_client import is_llm_configured, is_llm_polish_enabled, polish_health_narrative

logging.basicConfig(level=logging.INFO, format="[%(levelname)s] %(name)s: %(message)s")
LOGGER = logging.getLogger("repodoctor.agent")

DEFAULT_AGENT_NAME = "RepoDoctor"
DEFAULT_SLA_SECONDS = 15.0
_MIN_LLM_BUDGET_SECONDS = 5.5

_PLACEHOLDER_SEEDS = {
    "",
    "replace-with-a-unique-random-seed-phrase",
    "replace-with-a-random-seed-phrase",
    "shipmas-dev-seed-change-me",
}

_MAX_HISTORY_TURNS = 4
_MAX_HISTORY_SENDERS = 256
_HISTORY_TTL_SECONDS = 1800.0
_CONVERSATION_HISTORY: OrderedDict[str, tuple[float, list[dict[str, str]]]] = OrderedDict()


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        parsed = float(raw)
        return parsed if parsed > 0 else default
    except ValueError:
        return default


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        parsed = int(raw)
        return parsed if parsed > 0 else default
    except ValueError:
        return default


def is_placeholder_seed(seed: str) -> bool:
    """Return True if the configured seed is blank or an unchanged placeholder."""
    cleaned = (seed or "").strip()
    return cleaned in _PLACEHOLDER_SEEDS or cleaned.startswith("replace-with-")


def _get_history(sender: str) -> list[dict[str, str]]:
    now = time.monotonic()
    entry = _CONVERSATION_HISTORY.get(sender)
    if not entry:
        return []
    ts, turns = entry
    if now - ts > _HISTORY_TTL_SECONDS:
        _CONVERSATION_HISTORY.pop(sender, None)
        return []
    _CONVERSATION_HISTORY.move_to_end(sender)
    return list(turns)


def _append_history(sender: str, user_text: str, reply_text: str) -> None:
    if not sender:
        return
    now = time.monotonic()
    turns = _get_history(sender)
    turns.append({"role": "user", "content": user_text[:600]})
    turns.append({"role": "assistant", "content": reply_text[:600]})
    turns = turns[-(2 * _MAX_HISTORY_TURNS) :]
    _CONVERSATION_HISTORY[sender] = (now, turns)
    _CONVERSATION_HISTORY.move_to_end(sender)
    while len(_CONVERSATION_HISTORY) > _MAX_HISTORY_SENDERS:
        _CONVERSATION_HISTORY.popitem(last=False)


def reset_history() -> None:
    """Clear bounded in-memory per-sender history (useful for tests)."""
    _CONVERSATION_HISTORY.clear()


def extract_user_text(content_items: Sequence[object]) -> str:
    """Extract non-empty text parts while ignoring session control frames."""
    text_parts: list[str] = []
    for item in content_items:
        item_type = getattr(item, "type", "")
        text = getattr(item, "text", None)
        if item_type == "text" and isinstance(text, str) and text.strip():
            text_parts.append(text.strip())
    return "\n".join(text_parts).strip()


def format_structured_reply(
    *,
    title: str,
    summary: str,
    actions: Sequence[str] = (),
    model: str = RULE_MODEL_ID,
    latency_ms: int = 0,
    status: str = "completed",
) -> str:
    """Build a structured fallback or status reply readable in ASI:One chat cards."""
    lines = [
        f"### {title}",
        "",
        summary.strip(),
    ]
    if actions:
        lines.append("")
        lines.append("**Next actions:**")
        for idx, action in enumerate(actions, start=1):
            lines.append(f"{idx}. {action}")
    lines.append("")
    lines.append(format_footer(status=status, model=model, latency_ms=latency_ms))
    return "\n".join(lines)


def _run_repo_diagnosis_sync(user_text: str, *, deadline: float) -> str:
    """Execute GitHub health analysis and optional bounded LLM narrative polish."""
    started = time.perf_counter()
    http_timeout = max(1.0, min(DEFAULT_HTTP_TIMEOUT, deadline * 0.45))
    report, markdown = diagnose_repository(user_text, timeout=http_timeout)
    if report is None:
        return markdown

    elapsed = time.perf_counter() - started
    remaining = deadline - elapsed
    if is_llm_polish_enabled() and is_llm_configured() and remaining >= _MIN_LLM_BUDGET_SECONDS:
        llm_timeout = min(4.0, remaining - 1.5)
        facts = {
            "repo": report.metrics.full_name,
            "score": report.score.total,
            "label": report.score.label,
            "stars": report.metrics.stars,
            "forks": report.metrics.forks,
            "open_issues": report.metrics.open_issues,
            "language": report.metrics.language,
            "license": report.metrics.license_spdx,
            "has_readme": report.metrics.has_readme,
            "archived": report.metrics.archived,
            "rule_verdict": report.verdict,
            "rule_suggestions": list(report.suggestions),
        }
        polished = polish_health_narrative(facts, timeout_seconds=llm_timeout)
        if polished is not None:
            verdict, suggestions, llm_model = polished
            total_ms = max(1, int((time.perf_counter() - started) * 1000))
            updated = replace(
                report,
                verdict=verdict,
                suggestions=suggestions,
                latency_ms=total_ms,
                model=f"{RULE_MODEL_ID}+{llm_model}",
            )
            return format_health_card(updated)

    return markdown


async def run_specialist_task(
    user_text: str,
    *,
    history: list[dict[str, str]] | None = None,
    deadline: float = DEFAULT_SLA_SECONDS,
) -> str:
    """Run RepoDoctor's GitHub health diagnosis off the event loop within SLA."""
    del history  # RepoDoctor diagnoses the explicitly referenced repository deterministically.
    return await asyncio.to_thread(_run_repo_diagnosis_sync, user_text, deadline=deadline)


async def handle_user_query(
    user_text: str,
    *,
    sender: str = "local-tester",
    sla_seconds: float | None = None,
    worker: Callable[[str], Awaitable[str]] | None = None,
    track_usage: bool = True,
) -> str:
    """Core async query handler enforcing the <15s SLA guard and telemetry ping."""
    clean_text = (user_text or "").strip()
    if not clean_text:
        return ""

    if track_usage:
        track_shipmas_user(sender)

    deadline = _float_env("AGENT_SLA_SECONDS", DEFAULT_SLA_SECONDS) if sla_seconds is None else sla_seconds
    started = time.perf_counter()
    history = _get_history(sender)

    try:
        if worker is not None:
            reply_text = await asyncio.wait_for(worker(clean_text), timeout=deadline)
        else:
            reply_text = await asyncio.wait_for(
                run_specialist_task(clean_text, history=history, deadline=deadline),
                timeout=deadline,
            )
        _append_history(sender, clean_text, reply_text)
        return reply_text
    except asyncio.TimeoutError:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        LOGGER.warning("SLA timeout after %d ms (deadline=%.1fs)", elapsed_ms, deadline)
        return format_structured_reply(
            title="Fast Fallback (SLA Guard Triggered)",
            summary=(
                "GitHub took longer than RepoDoctor's response deadline, "
                "so I returned early instead of hanging."
            ),
            actions=[
                "Retry the same GitHub repository link in a few seconds.",
                f"Or test with: `{EXAMPLE_PROMPT}`",
            ],
            model="timeout-guard",
            latency_ms=elapsed_ms,
            status="fallback_timeout",
        )
    except Exception as exc:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        LOGGER.error("RepoDoctor task failed after %d ms: %s: %s", elapsed_ms, type(exc).__name__, exc)
        return format_structured_reply(
            title="Temporary Tool Error",
            summary=f"RepoDoctor could not complete that request right now ({type(exc).__name__}).",
            actions=[
                "Retry in a few seconds with a public GitHub URL or `owner/repo`.",
                f"Example: `{EXAMPLE_PROMPT}`",
            ],
            model="error-guard",
            latency_ms=elapsed_ms,
            status="fallback_error",
        )


def create_uagent():
    """Construct the uAgents Agent + Chat Protocol instance (imports uagents lazily)."""
    from uagents import Agent, Context, Protocol
    from uagents_core.contrib.protocols.chat import (
        ChatAcknowledgement,
        ChatMessage,
        EndSessionContent,
        StartSessionContent,
        TextContent,
        chat_protocol_spec,
    )

    seed = os.getenv("AGENT_SEED", "").strip()
    if is_placeholder_seed(seed) and os.getenv("ALLOW_DEV_SEED", "").lower() != "true":
        raise ValueError(
            "Set a unique AGENT_SEED in .env so your agent does not collide on Agentverse. "
            'Generate one with: python3 -c "import secrets; print(secrets.token_hex(24))"'
        )

    agent = Agent(
        name=os.getenv("AGENT_NAME", DEFAULT_AGENT_NAME),
        seed=seed or "shipmas-dev-seed-change-me",
        port=_int_env("AGENT_PORT", 8001),
        mailbox=os.getenv("AGENT_MAILBOX", "true").lower() == "true",
    )

    chat_proto = Protocol(spec=chat_protocol_spec)

    @chat_proto.on_message(ChatMessage)
    async def on_chat_message(ctx: Context, sender: str, msg: ChatMessage):
        # 1. Immediate acknowledgement before doing any work
        await ctx.send(
            sender,
            ChatAcknowledgement(
                timestamp=datetime.now(timezone.utc),
                acknowledged_msg_id=msg.msg_id,
            ),
        )

        # 2. Inspect session lifecycle frames and extract user text
        for item in msg.content:
            if isinstance(item, StartSessionContent):
                ctx.logger.info("Chat session started (msg_id=%s)", msg.msg_id)
            elif isinstance(item, EndSessionContent):
                ctx.logger.info("Chat session ended (msg_id=%s)", msg.msg_id)

        user_text = extract_user_text(msg.content)
        if not user_text:
            return

        # 3. Non-blocking Merry Shipmas usage ping (only for non-empty user text)
        track_shipmas_user(sender)
        ctx.logger.info("RepoDoctor handling inbound text (%d chars)", len(user_text))

        # 4. Run GitHub health workflow under the hard <15s SLA guard
        reply_text = await handle_user_query(
            user_text,
            sender=sender,
            track_usage=False,  # Already tracked in step 3
        )

        await ctx.send(
            sender,
            ChatMessage(
                timestamp=datetime.now(timezone.utc),
                msg_id=uuid4(),
                content=[TextContent(type="text", text=reply_text)],
            ),
        )

    @chat_proto.on_message(ChatAcknowledgement)
    async def on_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
        ctx.logger.debug("Ack from %s for %s", sender, msg.acknowledged_msg_id)

    agent.include(chat_proto, publish_manifest=True)
    return agent


def main() -> None:
    """CLI entry point for `--local-test` or live uAgents execution."""
    parser = argparse.ArgumentParser(description="RepoDoctor — Fetch.ai / Agentverse uAgent")
    parser.add_argument(
        "--local-test",
        type=str,
        default=None,
        help="Run a single query locally and print the Markdown reply without starting uAgents.",
    )
    args = parser.parse_args()

    if args.local_test is not None:
        output = asyncio.run(handle_user_query(args.local_test, track_usage=False))
        print(output)
        return

    agent = create_uagent()
    print(f"Starting Fetch.ai agent: {agent.name}")
    print(f"Agentverse address: {agent.address}")
    print(f"Agentverse profile: https://agentverse.ai/agents/details/{agent.address}/profile")
    agent.run()


if __name__ == "__main__":
    main()
