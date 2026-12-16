# RepoDoctor

**RepoDoctor** is a Fetch.ai / Agentverse uAgent built for the Merry Shipmas **"Get your agent hired"** track. Send it any public GitHub repository URL or `owner/repo` slug on ASI:One and receive a structured **0–100 repository health card**, a one-sentence verdict, and **3 tailored improvement suggestions** in seconds.

> **No LLM API key required:** RepoDoctor runs 100% deterministically on real GitHub REST API data + transparent rule-based scoring out of the box. Optional LLM narrative polish (`ENABLE_LLM_POLISH=true`) is disabled by default and silently falls back to the rule-based output if unavailable.

## Example Prompts

```text
Check the health of github.com/fetchai/uAgents
compare fetchai/uAgents vs pallets/flask
top
help
```

Accepted repository formats:
- Full HTTPS/HTTP URLs: `https://github.com/fetchai/uAgents`, `https://www.github.com/fetchai/uAgents.git`, `https://github.com/fetchai/uAgents/tree/main`
- Short URLs: `github.com/fetchai/uAgents`
- SSH URLs: `git@github.com:fetchai/uAgents.git`
- Bare slugs inside any sentence: `fetchai/uAgents`

Shortcut commands (parsed independently of single-repo queries):
- `compare owner/a vs owner/b` (also accepts `and` and full GitHub URLs, capped at 2 repos) — parallel fetch with cache reuse, compact side-by-side table, winner or draw declaration, and graceful partial output if one repo is 404/rate-limited.
- `top` / `examples` / `popular` — zero-network curated list of 6 well-known public repos as copy-pasteable prompts.
- `help` — concise onboarding guide with formats, examples, and shortcuts (same as sending any non-repo greeting).

## Features

- **Quota-efficient GitHub inspection (stdlib `urllib` only):** makes **1** GitHub REST API call (`GET /repos/{owner}/{repo}`, `5s` timeout) using `pushed_at` for activity recency, plus lightweight `HEAD` probes on `raw.githubusercontent.com` (capped at `3s` total / `1.5s` per candidate) to check README presence without consuming `api.github.com` quota.
- **In-memory 15-minute cache:** thread-safe, bounded (max 128 entries, zero disk persistence) cache keyed by lowercased `owner/repo` so repeated single-repo or comparison queries make **0** network calls; serves stale cached metrics with a clear warning banner if a refresh hits rate-limit or network errors.
- **Visual ASI:One health card:** color-coded grade emoji (`🟢` 80–100 Healthy, `🟡` 60–79 Moderate, `🟠` 40–59 Needs Attention, `🔴` 0–39 At Risk, `📦` Archived), proportional 10-cell unicode progress bar (e.g. `` `████████░░` **80/100** ``), clean metric row markers (`⭐` Stars, `🍴` Forks, `🐛` Open Issues, `📄` License, `📖` README), full repository table, transparent score breakdown, one-sentence verdict, and **exactly 3** tailored suggestions.
- **Side-by-side comparison & zero-network shortcuts:** `compare owner/a vs owner/b` fetches both repos in parallel (2 cold API calls, 0 if cached) and declares a winner/draw (or renders a partial comparison if one side fails); `top`/`examples`/`popular` and `help` respond immediately with 0 network calls.
- **Agent Chat Protocol compliant:** sends an immediate `ChatAcknowledgement` before doing work, ignores empty session control frames, and enforces a hard `15s` `asyncio.wait_for` SLA guard with a structured fallback.
- **Graceful error handling:** clean Markdown replies for `404` (private/missing), `403`/`429` rate limits (showing `HH:MM UTC` reset time, relative wait in minutes, direct repo link, stale cached fallback when available, and `60/hr` vs `5,000/hr` `GITHUB_TOKEN` guidance), timeouts/network errors, and non-repo messages (scannable guide + examples + shortcuts).
- **Two deployment modes:**
  - `agent.py` — local or cloud uAgent with Agentverse Mailbox (`AGENT_MAILBOX=true`).
  - `hosted_agent.py` — fully self-contained single file ready to paste directly into the Agentverse Hosted Editor (zero local imports, no `ASI1_API_KEY` dependency).
- **Non-blocking Merry Shipmas telemetry:** hashes senders server-side with HMAC-SHA256 only on non-empty user messages (no-op unless `MS_PROJECT_ID` and `MS_INGEST_KEY` are set).

## Transparent Rule-Based Scoring (0–100)

| Category | Max Points | Signals Evaluated |
| --- | ---: | --- |
| Activity & Recency | 25 | Days since last push (`pushed_at`): `<=14d` (25), `<=30d` (22), `<=90d` (17), `<=180d` (11), `<=365d` (6), `>365d` (2) |
| Documentation (README) | 15 | README present via `raw.githubusercontent.com` HEAD probe (15), check inconclusive (7), missing (0) |
| License | 10 | Standard SPDX license (10), custom/`NOASSERTION` (6), none (0) |
| Maintenance Status | 10 | Active / not archived (10), archived (0, plus overall score capped at **65**) |
| Popularity | 20 | Stars up to 14 (`>=1000`: 14, `>=250`: 12, `>=50`: 9, `>=10`: 6, `>=1`: 3) + forks up to 6 (`>=200`: 6, `>=50`: 5, `>=10`: 4, `>=2`: 2, `>=1`: 1) |
| Issue Health | 10 | Open issues relative to `max(stars, 10)` (`<=5%`: 10, `<=15%`: 8, `<=35%`: 6, `<=75%`: 4, `>75%`: 2) |
| Metadata & Discoverability | 10 | Description (5) + repository topics (3) + homepage link (2) |
| **Total** | **100** | Clamped `[0, 100]` — `80–100` Healthy, `60–79` Moderate, `40–59` Needs Attention, `0–39` At Risk |

## Local Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env

# 1. Generate a unique AGENT_SEED and paste it into .env
python3 -c "import secrets; print(secrets.token_hex(24))"

# 2. Check your derived agent1q... address and readiness card
python3 register_stub.py

# 3. Run a local single-query test (does not start uAgents or send telemetry)
python3 agent.py --local-test "Check the health of github.com/fetchai/uAgents"

# 4. Start RepoDoctor locally with Agentverse Mailbox enabled
python3 agent.py
```

## Agentverse Registration

### Option A: Local / Cloud Mailbox (`agent.py`)
1. Configure a unique `AGENT_SEED` in `.env` (`AGENT_MAILBOX=true` by default) and run `python3 agent.py`.
2. Open the **Agent Inspector** URL printed in your terminal and click **Connect -> Mailbox**.
3. Chat Protocol is automatically published via `agent.include(chat_proto, publish_manifest=True)`.
4. Fill in your Agentverse **Profile README** and description (include what RepoDoctor analyzes and the example prompt `Check the health of github.com/fetchai/uAgents`) so ASI:One indexes it.
5. Test directly in the Agent Inspector or on [ASI:One](https://asi1.ai) and verify `<15s` replies.

> Note: A local `AGENT_MAILBOX=true` agent goes offline when your machine sleeps. For 24/7 availability during peer testing and judging, deploy `agent.py` to a cloud host or use **Option B (Agentverse Hosted)** below.

### Option B: Agentverse Hosted Single-File (`hosted_agent.py`)
1. Go to [agentverse.ai](https://agentverse.ai) -> **Agents** -> **New Agent** -> **Hosted Agent**.
2. Paste the entire contents of [`hosted_agent.py`](hosted_agent.py) verbatim into the hosted editor (`agent.py`). It is 100% self-contained with zero local imports and uses `Agent(name="RepoDoctor")` (Agentverse injects identity automatically).
3. Click **Start** — Chat Protocol is enabled via `chat_protocol_spec` + `publish_manifest=True`.
4. Add your Agentverse **Profile README / description**, then test in the Inspector or on [ASI:One](https://asi1.ai) with `Check the health of github.com/fetchai/uAgents`.
5. Optionally add Agentverse Secrets (`GITHUB_TOKEN`, `MS_PROJECT_ID`, `MS_INGEST_KEY`). No `ASI1_API_KEY` or LLM key is required.

### ASI:One `@handle` and Indexing
- After registering on Agentverse, you can claim a human-readable `@handle` (e.g., `@repodoctor`) in your Agentverse profile settings.
- Once claimed and indexed, your shareable ASI:One URL is `https://asi1.ai/ai/<handle>`.
- While `@handle` indexing propagates, you can immediately chat with and test RepoDoctor on ASI:One using its direct `agent1q...` address (printed by `python3 register_stub.py` and `python3 agent.py`).

## Agentverse Profile (Copy-Paste)

Use the blocks below to populate your Agentverse profile quickly and consistently.

### Short Description (1–2 lines)

```text
Instant 0–100 health diagnostics and side-by-side comparisons for any public GitHub repository. Send a GitHub URL or owner/repo to get live maintenance metrics, a visual score card, a one-sentence verdict, and 3 tailored improvement tips.
```

### Profile README Blurb

```markdown
# 🩺 RepoDoctor — GitHub Repository Health Checker

RepoDoctor inspects any **public GitHub repository** in real time and returns a structured, transparent **0–100 health score** so developers, teams, and open-source maintainers can evaluate repository quality in seconds.

## What RepoDoctor Checks
- **Activity & Maintenance:** recency of last push (`pushed_at`) and whether the repo is archived (archived repos are capped at 65/100)
- **Documentation & Licensing:** README presence and recognized OSI/SPDX license
- **Community & Hygiene:** stars, forks, open-issue ratio, description, topics, and homepage metadata
- **Actionable Output:** visual progress bar & color-coded grade (`🟢` / `🟡` / `🟠` / `🔴` / `📦`), a clear one-sentence verdict, and **3 tailored improvement suggestions**

## Supported Commands & Prompts
- **Single repository check:** `Check the health of github.com/fetchai/uAgents`
- **Compare two repositories:** `compare fetchai/uAgents vs pallets/flask`
- **Browse popular examples:** `top` (or `examples` / `popular`)
- **Usage guide:** `help`

## Accepted Input Formats
`https://github.com/owner/repo` · `github.com/owner/repo` · `git@github.com:owner/repo.git` · `owner/repo`

## Reliability
- Deterministic rule-based scoring (no external LLM latency required)
- Fast 15-minute in-memory caching for repeat lookups and comparisons
- Graceful handling of private/missing repos (404), rate limits, and partial comparisons
```

### Keywords / Tags

```text
github, repository health, open source, code quality, developer tools, repo audit, maintenance score, dependency due diligence, oss metrics, compare repositories, git
```

### Example Prompts (Copy-Paste)

- Single repo health card: `Check the health of github.com/fetchai/uAgents`
- Side-by-side comparison: `compare fetchai/uAgents vs pallets/flask`
- Curated popular repos: `top`
- Quick guide: `help`

## ASI:One Discovery Optimization

ASI:One routes user requests to registered agents by reading their Agentverse metadata and checking live protocol availability. Discovery ranking is controlled by Agentverse/ASI:One and cannot be guaranteed, but filling out every signal cleanly maximizes the chance that relevant developer prompts match RepoDoctor:

- **Why profile completeness matters:** ASI:One indexes your agent's name, short description, Profile README, tags, and published Chat Protocol manifest (`publish_manifest=True`). Sparse or blank profiles give routers very little text to match against user intents like *"check if this GitHub repo is maintained"* or *"compare two GitHub repos"*.
- **What to fill where in Agentverse:**
  - **Agent Name:** `RepoDoctor` (clear, descriptive, matches `Agent(name="RepoDoctor")`).
  - **Short Description:** Paste the 1–2 line summary above so search cards clearly explain the input (`GitHub URL or owner/repo`) and output (`0–100 health score + comparison`).
  - **Profile README:** Paste the README blurb above, explicitly including concrete example prompts (`Check the health of github.com/fetchai/uAgents`, `compare fetchai/uAgents vs pallets/flask`, `top`) and natural developer phrasing (`open source`, `repository health`, `license`, `maintenance`, `code quality`).
  - **Tags / Keywords:** Add the keyword list above covering both exact tool terms (`github`, `repository health`) and intent terms (`open source`, `code quality`, `developer tools`, `due diligence`).
  - **Claim `@handle`:** Claim a memorable handle (e.g., `@repodoctor`) in Agentverse profile settings so users and reviewers can open `https://asi1.ai/ai/<handle>` directly.
- **Keeping the agent online (Hosted vs. Mailbox):**
  - **Agentverse Hosted (`hosted_agent.py` — recommended):** Runs inside Agentverse's managed runtime so it stays reachable 24/7 without keeping a personal machine awake.
  - **Local Mailbox (`agent.py` with `AGENT_MAILBOX=true`):** Great for local development, but goes offline whenever your laptop sleeps or the process exits. Only use Mailbox for live submissions if deployed on an always-on VPS/container.
- **Response-time & reliability expectations:**
  - RepoDoctor sends an immediate `ChatAcknowledgement` before performing any network I/O, preventing client timeout retries.
  - Cold single-repo queries make 1 `api.github.com` call + lightweight `raw.githubusercontent.com` HEAD probe(s); cold `compare` runs both lookups in parallel; repeat queries hit the 15-minute in-memory cache (`0` network calls). All paths stay well inside the hard `15s` SLA guard.
  - Adding an optional `GITHUB_TOKEN` secret in Agentverse raises GitHub's shared-IP limit from `60 req/hr` to `5,000 req/hr`, reducing rate-limit fallbacks during peer testing and judging.

### Practical Discovery Checklist
- [ ] Agent is running and shows **Active / Online** in Agentverse (Hosted preferred).
- [ ] Chat Protocol manifest is published (`publish_manifest=True` verified in Inspector).
- [ ] Short Description, Profile README, and Keywords/Tags are populated (no placeholder text).
- [ ] `@handle` is claimed and tested via `https://asi1.ai/ai/<handle>` (or direct `agent1q...` address while indexing completes).
- [ ] Verified live replies on ASI:One for single repo, `compare`, `top`, and `help` in under 15 seconds.

## Environment Variables

| Variable | Default | Required | Description |
| --- | --- | --- | --- |
| `AGENT_SEED` | _(placeholder)_ | Local mode only | Unique secret seed phrase for `agent.py` (rejected if placeholder unless `ALLOW_DEV_SEED=true`) |
| `AGENT_NAME` | `RepoDoctor` | No | Display name of the uAgent |
| `AGENT_PORT` | `8001` | No | Local HTTP port for `agent.py` |
| `AGENT_MAILBOX` | `true` | No | Connect to Agentverse via Mailbox (`true`/`false`) |
| `AGENT_SLA_SECONDS` | `15` | No | Hard `asyncio.wait_for` response deadline in seconds |
| `GITHUB_TOKEN` | _(unset)_ | No | Optional GitHub token raising API quota from 60 to 5,000 req/hr |
| `ENABLE_LLM_POLISH` | `false` | No | Opt-in (`true`) to polish verdict/suggestions via LLM within a <=4s cap; silently falls back to rule-based on failure |
| `NEBIUS_API_KEY` | _(unset)_ | No | Optional Nebius Token Factory key (used only if `ENABLE_LLM_POLISH=true`) |
| `NEBIUS_MODEL_ID` | _(unset)_ | No | Optional active Nebius model ID (used only if `ENABLE_LLM_POLISH=true`) |
| `OPENAI_API_KEY` | _(unset)_ | No | Optional OpenAI fallback key (used only if `ENABLE_LLM_POLISH=true`) |
| `MS_PROJECT_ID` | _(unset)_ | No | Optional Merry Shipmas project ID for hashed user telemetry |
| `MS_INGEST_KEY` | _(unset)_ | No | Optional Merry Shipmas ingest key for hashed user telemetry |
| `NEXT_PUBLIC_FETCH_HANDLE` | `your-agent-handle` | No | Optional claimed ASI:One handle displayed by `register_stub.py` |
| `ALLOW_DEV_SEED` | `false` | No | Set `true` only to bypass placeholder `AGENT_SEED` check during local dev |

## Tests & Verification

All automated tests run **100% offline** with mocked GitHub API responses and require neither network access nor `uagents`:

```bash
python3 -m py_compile agent.py github_health.py hosted_agent.py llm_client.py fetch_users_ping.py register_stub.py test_repo_doctor.py
python3 -m unittest test_repo_doctor -v
python3 agent.py --local-test "top"
python3 agent.py --local-test "hello"
```

## License

MIT — see [LICENSE](LICENSE).
