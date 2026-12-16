"""
Agentverse registration readiness helper for RepoDoctor.

Prints your derived `agent1q...` address, canonical Agentverse profile URL,
optional ASI:One `@handle` link, GitHub/LLM/telemetry readiness status, and
registration steps (local Mailbox or Agentverse Hosted).
"""

from __future__ import annotations

import os
from urllib.parse import quote

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

from agent import DEFAULT_AGENT_NAME, is_placeholder_seed
from github_health import EXAMPLE_PROMPT
from llm_client import is_llm_configured, is_llm_polish_enabled, resolve_llm_config


def get_agent_address() -> str:
    """Derive the local agent's `agent1q...` address when AGENT_SEED and uagents exist."""
    seed = os.getenv("AGENT_SEED", "").strip()
    if is_placeholder_seed(seed):
        return "(set a unique AGENT_SEED in .env first)"
    name = os.getenv("AGENT_NAME", DEFAULT_AGENT_NAME)
    try:
        from uagents import Agent

        agent = Agent(name=name, seed=seed)
        return str(agent.address)
    except ImportError:
        return "(install requirements.txt to derive your live agent1q... address)"


def main() -> None:
    """Print RepoDoctor's registration summary card and setup checklist."""
    agent_name = os.getenv("AGENT_NAME", DEFAULT_AGENT_NAME)
    seed = os.getenv("AGENT_SEED", "").strip()
    handle = os.getenv("NEXT_PUBLIC_FETCH_HANDLE", "").strip().lstrip("@")
    address = get_agent_address()
    github_token = os.getenv("GITHUB_TOKEN", "").strip()
    project_id = os.getenv("MS_PROJECT_ID", "").strip()
    ingest_key = os.getenv("MS_INGEST_KEY", "").strip()
    llm_cfg = resolve_llm_config()
    polish_on = is_llm_polish_enabled()
    has_live_address = address.startswith("agent1")
    profile_url = (
        f"https://agentverse.ai/agents/details/{address}/profile"
        if has_live_address
        else "(derived once AGENT_SEED is set and requirements.txt is installed)"
    )

    if polish_on and is_llm_configured():
        llm_status = f"ENABLED ({llm_cfg['provider']} | {llm_cfg['model_id']})"
    elif polish_on:
        llm_status = "ENABLE_LLM_POLISH=true, but no LLM key/model set (falls back to rule-based)"
    else:
        llm_status = "OFF (pure rule-based scoring — no LLM key required)"

    gh_status = (
        "AUTHENTICATED (GITHUB_TOKEN set — 5,000 req/hr)"
        if github_token
        else "PUBLIC (no GITHUB_TOKEN needed — 60 req/hr)"
    )

    print("=== RepoDoctor Fetch.ai Registration Card ===")
    print(f"Agent name:         {agent_name}")
    print(f"Agentverse address: {address}")
    print(f"Public profile URL: {profile_url}")
    if handle and handle != "your-agent-handle":
        print(f"ASI:One handle:     @{handle} (claim on Agentverse first)")
        print(f"Direct ASI:One URL: https://asi1.ai/ai/{quote(handle, safe='')}")
    print(f"GitHub API mode:    {gh_status}")
    print(f"Optional LLM mode:  {llm_status}")
    print(
        f"Shipmas telemetry:  {'READY' if (project_id and ingest_key) else 'OPTIONAL / UNSET (MS_PROJECT_ID + MS_INGEST_KEY)'}"
    )
    print(f"Example prompt:     {EXAMPLE_PROMPT}")
    print("")
    if is_placeholder_seed(seed):
        print("ACTION REQUIRED (for local/mailbox mode): generate a unique AGENT_SEED in .env:")
        print('  python3 -c "import secrets; print(secrets.token_hex(24))"')
        print("")
    print("Next steps:")
    print("Option A — Local Mailbox:")
    print("  1. Run `python3 agent.py` and open the Agent Inspector URL printed in your terminal.")
    print("  2. Click Connect -> Mailbox in Agentverse (Chat Protocol is included automatically).")
    print("Option B — Agentverse Hosted (always online):")
    print("  1. Create a Hosted Agent on https://agentverse.ai and paste `hosted_agent.py` verbatim.")
    print("  2. Start the agent (Agentverse injects identity automatically; no LLM key needed).")
    print("Common final steps:")
    print("  3. Add your Agentverse Profile README/description so ASI:One indexes RepoDoctor.")
    print(f'  4. Test in Inspector or https://asi1.ai with: "{EXAMPLE_PROMPT}"')
    print("  5. Paste your Agentverse Public profile URL on https://app.merryshipmas.com/ms/build")
    print("     and copy MS_PROJECT_ID + MS_INGEST_KEY into your environment.")


if __name__ == "__main__":
    main()
