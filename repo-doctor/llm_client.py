"""
Optional Nebius Token Factory / OpenAI-compatible client for RepoDoctor.

RepoDoctor runs 100% deterministically without any LLM key. When explicitly
enabled via `ENABLE_LLM_POLISH=true` alongside `NEBIUS_API_KEY` +
`NEBIUS_MODEL_ID` (or `OPENAI_API_KEY`), this module can lightly polish the
one-sentence verdict and 3 improvement suggestions under a tight timeout.
Any failure, timeout, or malformed response silently falls back to the
rule-based output.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

DEFAULT_NEBIUS_BASE_URL = "https://api.tokenfactory.nebius.com/v1"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_SYSTEM_PROMPT = (
    "You are RepoDoctor, a concise GitHub repository health specialist. "
    "Return strictly valid JSON with keys 'verdict' (one concise sentence) and "
    "'suggestions' (an array of exactly 3 concrete, actionable strings). "
    "Never invent metrics or alter the given score."
)

_PLACEHOLDERS = {
    "your-nebius-api-key",
    "your-active-nebius-model-id",
    "your-openai-api-key",
}


def _clean_env(name: str, default: str = "") -> str:
    val = os.getenv(name, "").strip()
    if not val or val in _PLACEHOLDERS or val.startswith("replace-with-"):
        return default
    return val


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        parsed = float(raw)
        return parsed if parsed > 0 else default
    except ValueError:
        return default


def is_llm_polish_enabled() -> bool:
    """Return True only when optional LLM polish is explicitly enabled via env."""
    return os.getenv("ENABLE_LLM_POLISH", "false").strip().lower() in ("1", "true", "yes")


def resolve_llm_config() -> dict[str, str]:
    """Resolve Nebius Token Factory (primary) or OpenAI (fallback) configuration."""
    nebius_key = _clean_env("NEBIUS_API_KEY")
    openai_key = _clean_env("OPENAI_API_KEY")

    if nebius_key:
        base_url = _clean_env("NEBIUS_BASE_URL", DEFAULT_NEBIUS_BASE_URL).rstrip("/")
        model_id = _clean_env("NEBIUS_MODEL_ID") or _clean_env("NEBIUS_MODEL")
        return {
            "provider": "nebius-token-factory",
            "api_key": nebius_key,
            "base_url": base_url,
            "model_id": model_id,
        }

    if openai_key:
        base_url = _clean_env("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL).rstrip("/")
        model_id = _clean_env("OPENAI_MODEL", DEFAULT_OPENAI_MODEL)
        return {
            "provider": "openai",
            "api_key": openai_key,
            "base_url": base_url,
            "model_id": model_id,
        }

    return {
        "provider": "disabled",
        "api_key": "",
        "base_url": DEFAULT_NEBIUS_BASE_URL,
        "model_id": "",
    }


def is_llm_configured() -> bool:
    """Return True if an API key and model ID are both configured."""
    cfg = resolve_llm_config()
    return bool(cfg["api_key"] and cfg["model_id"])


def _is_reasoning_model(model_id: str) -> bool:
    lower = model_id.lower()
    return lower.startswith(("o1", "o3", "o4", "gpt-5"))


def complete_sync(
    user_text: str,
    *,
    system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    history: list[dict[str, str]] | None = None,
    timeout_seconds: float | None = None,
) -> dict[str, Any]:
    """Run a bounded chat completion against Nebius Token Factory or OpenAI."""
    started = time.perf_counter()
    cfg = resolve_llm_config()
    timeout = timeout_seconds if timeout_seconds is not None else _float_env("LLM_TIMEOUT_SECONDS", 4.0)
    clean_prompt = (user_text or "").strip()

    if not cfg["api_key"] or not cfg["model_id"]:
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        return {
            "text": "",
            "model": "unconfigured",
            "provider": "disabled",
            "latency_ms": latency_ms,
        }

    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": clean_prompt or "Polish repository summary."})

    body: dict[str, Any] = {
        "model": cfg["model_id"],
        "messages": messages,
    }
    if cfg["provider"] == "openai" and _is_reasoning_model(cfg["model_id"]):
        body["max_completion_tokens"] = 260
    else:
        body["temperature"] = 0.2
        body["max_tokens"] = 260

    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        f'{cfg["base_url"]}/chat/completions',
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f'Bearer {cfg["api_key"]}',
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = ""
        try:
            err_body = exc.read().decode("utf-8", errors="replace")[:200]
        except Exception:
            pass
        raise RuntimeError(f"LLM HTTP {exc.code} ({cfg['provider']}): {err_body}") from exc

    latency_ms = max(1, int((time.perf_counter() - started) * 1000))
    choices = data.get("choices") or []
    content = ""
    if choices:
        content = ((choices[0].get("message") or {}).get("content") or "").strip()

    return {
        "text": content,
        "model": str(data.get("model") or cfg["model_id"]),
        "provider": cfg["provider"],
        "latency_ms": latency_ms,
    }


def _strip_code_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if len(lines) >= 2 and lines[-1].strip().startswith("```"):
            cleaned = "\n".join(lines[1:-1]).strip()
    return cleaned


def polish_health_narrative(
    facts: dict[str, Any],
    *,
    timeout_seconds: float = 4.0,
) -> tuple[str, tuple[str, str, str], str] | None:
    """
    Optionally polish verdict + 3 suggestions with an LLM within `timeout_seconds`.

    Returns `(verdict, (s1, s2, s3), model_id)` if valid, or `None` on any
    error, timeout, disabled flag, or malformed response.
    """
    if not is_llm_polish_enabled() or not is_llm_configured():
        return None

    bounded_timeout = max(0.5, min(float(timeout_seconds), 4.0))
    prompt = (
        "Polish the one-sentence verdict and 3 concrete improvement suggestions for this "
        "GitHub repository health report. Keep all numbers accurate and return ONLY JSON "
        'matching {"verdict": "...", "suggestions": ["...", "...", "..."]}.\n\n'
        f"Facts:\n{json.dumps(facts, ensure_ascii=True)}"
    )

    try:
        resp = complete_sync(prompt, timeout_seconds=bounded_timeout)
        raw_content = _strip_code_fences(str(resp.get("text") or ""))
        if not raw_content:
            return None
        parsed = json.loads(raw_content)
        if not isinstance(parsed, dict):
            return None
        verdict = str(parsed.get("verdict") or "").strip()
        raw_suggestions = parsed.get("suggestions")
        if not verdict or not isinstance(raw_suggestions, list) or len(raw_suggestions) != 3:
            return None
        clean_suggestions = [str(item).strip() for item in raw_suggestions]
        if not all(clean_suggestions):
            return None
        model_id = str(resp.get("model") or "llm").strip()
        return (
            verdict,
            (clean_suggestions[0], clean_suggestions[1], clean_suggestions[2]),
            model_id,
        )
    except Exception:
        return None
