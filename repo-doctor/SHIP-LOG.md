# RepoDoctor Ship Log

Iteration history, architecture findings, known limitations, and pre-submission checklist for **RepoDoctor** (Fetch.ai / Agentverse uAgent for the Merry Shipmas **"Get your agent hired"** track, discoverable on ASI:One).

---

## v1 — Initial Build (Round 1)

- **Core engine (`github_health.py`):** stdlib-only GitHub REST API client (`urllib`), robust input parser (HTTPS/HTTP URLs, short `github.com/...` URLs, SSH `git@github.com:...`, bare `owner/repo` inside sentences, non-GitHub URL & ratio rejection), deterministic 0–100 scoring across 7 weighted categories (Activity 25, README 15, License 10, Maintenance 10 with archived cap at 65, Popularity 20, Issue Health 10, Metadata 10), one-sentence verdict, and exactly 3 tailored improvement suggestions.
- **Agent Chat Protocol (`agent.py`):** immediate `ChatAcknowledgement` before work, empty session control frame filtering, non-blocking HMAC-SHA256 Merry Shipmas telemetry (`fetch_users_ping.py`), bounded per-sender history, hard 15-second `asyncio.wait_for` SLA guard, optional opt-in LLM polish (`llm_client.py`, off by default), and `--local-test` CLI flag.
- **Hosted single-file mirror (`hosted_agent.py`):** 100% self-contained single-file uAgent (`Agent(name="RepoDoctor")`, zero local imports, `publish_manifest=True`) ready to paste into the Agentverse Hosted Editor.
- **Offline verification:** `test_repo_doctor.py` — **20/20** offline mocked tests passing.
- **Round 1 finding:** Each query made **3 `api.github.com` calls** (`/repos/{owner}/{repo}`, `/commits?per_page=1`, `/readme`), which could burn through GitHub's unauthenticated **60 requests/hour** per-IP rate limit in just ~20 cold queries on shared hosted IPs.

---

## v2 — Quota Efficiency, Caching & Resilience (Round 2)

- **3x API quota reduction:** Cut GitHub REST API usage from 3 calls to **1 `GET /repos/{owner}/{repo}` call per cold query** by scoring activity from `pushed_at` in the primary repo payload and probing README presence via lightweight `HEAD` requests to `raw.githubusercontent.com` (Fastly CDN, zero `api.github.com` quota, capped at 3s total / 1.5s per candidate, preserving `/` in branch names).
- **In-memory TTL/LRU cache:** Added a thread-safe, bounded (max 128 entries, 15-minute TTL, case-insensitive keys, zero disk persistence) cache so repeat lookups make **0** network calls and report `source: cached` in the footer.
- **Stale-on-error fallback:** If a live refresh hits a GitHub rate limit (403/429) or network/timeout error and an expired cached snapshot exists, RepoDoctor serves the stale card with a prominent warning banner (`source: cached (stale)`). HTTP 404 still fails fast and evicts any stale entry.
- **Friendlier rate-limit card:** Displays exact `HH:MM UTC` reset time, relative wait in minutes, direct GitHub repo link, and `60/hr` vs `5,000/hr` `GITHUB_TOKEN` guidance; degrades cleanly when `X-RateLimit-Reset` is absent.
- **Hosted parity & tests:** Mirrored all changes verbatim in `hosted_agent.py`; expanded `test_repo_doctor.py` to **24/24** passing offline tests.

---

## v3 — Final Polish, Shortcuts & Discovery Readiness (Round 3)

- **Health card visual polish:**
  - Consistent emoji grades by score band: `🟢` (80–100 Healthy), `🟡` (60–79 Moderate), `🟠` (40–59 Needs Attention), `🔴` (0–39 At Risk), and `📦` (Archived).
  - Proportional 10-cell unicode progress bar (e.g., `` `████████░░` **80/100** ``) wrapped in monospace for reliable alignment on ASI:One chat cards.
  - Clean metric markers for key rows (`⭐` Stars, `🍴` Forks, `🐛` Open Issues, `📄` License, `📖` README) while keeping the table scannable and the telemetry footer parseable (`status: ... | model: ... | latency: ... ms`).
- **Scannable onboarding guide:** Upgraded no-input / `help` reply with a clear hook, what-you-get summary, copy-paste example prompts, accepted formats, and shortcut commands.
- **Shortcut commands (parsed independently of single-repo lookup):**
  - `compare owner/a vs owner/b` (also accepts `and` and full GitHub URLs, capped at 2 repos): fetches both in parallel when cold (2 API calls total, 0 if cached), renders a compact side-by-side table with score bars and verdicts, declares a Winner or Draw, and handles single-side 404/rate-limit failures gracefully with a partial comparison card. Sentences mentioning `compare` with fewer than 2 repos fall back cleanly to single-repo diagnosis or guide.
  - `top` / `examples` / `popular`: zero-network curated list of 6 well-known public repos as ready-to-send prompt lines; repo slugs containing `top`, `examples`, or `popular` (e.g., `top/my-repo`, `owner/top`) do not trigger shortcuts.
  - `help`: zero-network return of the onboarding guide.
- **Agentverse & ASI:One docs (`README.md`):** Added ready-to-paste **Agentverse Profile** blocks (short description, Profile README blurb, keywords/tags, example prompts) and practical **ASI:One Discovery Optimization** guidance.
- **Hosted parity & tests:** Mirrored every Round 3 feature in `hosted_agent.py` (still zero local imports, stdlib-only, scoring weights unchanged, 15s SLA preserved); expanded `test_repo_doctor.py` to **30/30** passing offline tests.

---

## Known Limitations / Risks

1. **Unauthenticated GitHub API quota (60 req/hr per IP):** Without a `GITHUB_TOKEN`, shared Agentverse Hosted egress IPs can still exhaust GitHub's 60/hr unauthenticated quota during bursts (each cold `compare` uses 2 calls). Mitigation: 15-minute cache, stale-on-error fallback, and optional `GITHUB_TOKEN` Agentverse secret (5,000 req/hr).
2. **In-memory cache resets on hosted restart:** Neither `github_health.py` nor `hosted_agent.py` persists cache to disk. Whenever Agentverse restarts or redeploys the hosted container, the cache starts cold and degrades normally to live fetches.
3. **README probe filename variants:** `_check_readme_exists` checks 5 common root filenames (`README.md`, `readme.md`, `Readme.md`, `README.rst`, `README`) on `raw.githubusercontent.com`. Repositories placing READMEs in `.github/README.md`, `docs/README.md`, or uncommon extensions (`.txt`, `.adoc`, `.org`) will be scored as missing README (`0/15`) without consuming API quota.
4. **`pushed_at` vs. latest commit date:** Activity recency is derived from GitHub's `pushed_at` timestamp (saving 1 API call per query). Pushing a tag, branch, or metadata update can refresh `pushed_at` even if the default branch's latest commit is older, whereas `pushed_at` is occasionally slightly behind a force-pushed commit author date.
5. **Public repositories only:** Private or renamed/deleted repositories return HTTP 404; RepoDoctor intentionally does not request private scopes or store user credentials.

---

## Next Steps Before Submit (Manual Checklist)

- [ ] **Register on Agentverse (Hosted recommended):** Create a new Hosted Agent on [agentverse.ai](https://agentverse.ai), paste `hosted_agent.py` verbatim, and click **Start**.
- [ ] **Configure Agentverse Profile & `@handle`:** Paste the Short Description, Profile README blurb, and Keywords/Tags from `README.md`, and claim a human-readable `@handle` (e.g., `@repodoctor`).
- [ ] **Set optional Agentverse Secrets:** Add `GITHUB_TOKEN` (recommended to raise quota from 60/hr to 5,000/hr) and `MS_PROJECT_ID` + `MS_INGEST_KEY` from Merry Shipmas (`/ms/build`) for usage telemetry.
- [ ] **Smoke-test live on Agent Inspector & ASI:One:** Verify `<15s` replies for:
  - `Check the health of github.com/fetchai/uAgents`
  - `compare fetchai/uAgents vs pallets/flask`
  - `top`
  - `help`
  - a non-existent repo (e.g., `github.com/no-such-org/no-such-repo`) for clean 404 handling.
- [ ] **Submit Agentverse public profile URL** on Merry Shipmas once the agent is confirmed online and responding cleanly.
