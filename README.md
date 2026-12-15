# SkillSwap Commons (+ Community Tool Library Partner Site)

**SkillSwap Commons** is a static, browser-native open agentic website built for the [Worldwide Agentic Web MVP Specification (Profile 0.3)](https://github.com/cognizant-ai-labs/agentic-web/blob/main/docs/worldwide_agentic_web_mvp_spec.md). Neighbors browse 18 demo listings (12 teaching offers + 6 learning requests), run a deterministic match finder, reserve or cancel 60-minute skill sessions (with double-booking prevention and `localStorage` persistence), post new listings, and run a **live in-browser conformance self-check**—all usable directly on the page with **no AI key required**.

When a visitor adds their own LLM API key (**BYOK**) in **⚙ AI model settings**, an embedded three-agent Neuro SAN network (`commons_concierge`, `matcher`, `scheduler`) runs in the visitor's browser, answers strictly from live site data, calls the site's own functions via `website_*` tools, requires explicit confirmation dialogs for irreversible actions (`book_session`, `cancel_session`), and composes across origins with a separate partner agentic website—the **Community Tool Library** (`tool-library/`)—after visitor consent.

> **Privacy & inference note:** The embedded assistant runs in your browser and sends your chat messages, plus the page data its read actions return, directly to the LLM provider you choose in **⚙ AI model settings**. All seeded listings and tool schedules are synthetic demo data. No server receives your data, no emails are sent, and no payments are collected.

---

## MVP Spec Section 6 Conformance Checklist

Maps every interoperability check in [Worldwide Agentic Web MVP Spec §6](https://github.com/cognizant-ai-labs/agentic-web/blob/main/docs/worldwide_agentic_web_mvp_spec.md) to how SkillSwap Commons + Community Tool Library satisfy it:

| # | MVP Spec §6 Interoperability Check | How this site satisfies it | Verification |
| --- | --- | --- | --- |
| 1 | **Publish a two-agent HOCON network and a manifest from an ordinary HTTPS web host.** | Publishes a **three-agent** Neuro SAN HOCON source (`skillswap_commons.hocon`: `commons_concierge`, `matcher`, `scheduler`), compiled data-only `skillswap_commons.network.json`, `agent-manifest.json`, `links.json`, and `.well-known/` discovery files (plus partner `tool_library.hocon` / `tool_library.network.json`) as ordinary static HTTPS files. | `build_network.mjs --check`, `testNetworkIsValid`, and in-browser **Run conformance self-check** button on `#agent-network`. |
| 2 | **Load and run that network in a browser with the site's published default router and model; if BYOK is offered, also demonstrate the user-selected path.** | Static BYOK deployment (`deployment.mode: "static"`, `direct_byok: true`, `mock: false`) publishes default router `https://api.otari.ai/api/v1` and model `alibaba/qwen3.8-flash` (per spec §4 "Static BYOK option", missing keys stop with a clear setup prompt). Visitors can connect via **Connect with Otari** / **Connect with OpenRouter** or enter any CORS-enabled OpenAI/Anthropic-compatible router, model, and key in **⚙ AI model settings**. *(A publisher-funded no-key proxy is intentionally omitted to keep this a pure zero-secret static site.)* | `testNeedsKey`, `site.js` boot + `runtime/ui.js` BYOK settings panel, and interactive sample-query chips. |
| 3 | **Call an internal agent and at least one grounded capability through MCP or a registered local site action.** | `commons_concierge` delegates to internal specialists `matcher` and `scheduler` and invokes 7 registered local site actions (`website_get_state`, `website_search_listings`, `website_propose_matches`, `website_fill_booking_form`, `website_add_listing`, `website_book_session`, `website_cancel_session`) wrapping `App.page` / `CommonsStore`. Irreversible actions (`book_session`, `cancel_session`) are isolated on `scheduler` and require custom visitor confirmation dialogs in `site.js`. | `testReadActionRunsAsTool`, `testMultiAgentDelegationEndToEnd`, `testApprovedBookDoubleBookCancelAndFormParity`, `testDialogShowsTheRealCall`. |
| 4 | **After user approval, load an exact named network from a second origin and run it locally in the caller's browser.** | `commons_concierge` references exact partner network URL `https://cdn.jsdelivr.net/gh/9395362-gif/skillswap-commons@main/tool-library/tool_library` under `peer_policy.mode: "closed"` and `allowed_peers: ["https://cdn.jsdelivr.net"]`. The runtime displays a consent card naming **Community Tool Library** (`link_labels`) before any fetch; after approval, it loads `agent-manifest.json` + exact network `tool_library` and executes `tool_librarian` in the caller's browser. | `testNetworkIsValid`, `testConsentFocusesTheCardThenTheChat`, `check_partner.mjs`, and live two-origin run with `serve_site.mjs`. |
| 5 | **When a user key is active, show that the second site never receives it and cannot change the caller's router.** | `runtime/engine.js` (`_compile`) runs `tool_library` locally against the caller's active BYOK router and model policy, ignores peer `llm_router` metadata during composition, and sends no `Authorization` header to the partner origin. Locally, serving the sites on distinct loopback hostnames (`127.0.0.1` vs `localhost`) prevents BYOK host-cookie bleed. | `serve_site.mjs --log` (confirms zero `Authorization` headers and zero BYOK cookies on partner requests) and `runtime/engine.js`. |
| 6 | **Show that private context is absent at the peer unless a named field is explicitly allowed.** | Neither network configures downstream `sly_data` forwarding (deny-by-default in `runtime/runner.js`). `commons_concierge` enforces `<140`-char equipment-only requests with explicit rules forbidding names, emails, phones, or session codes. On SkillSwap Commons' own bridge, `bridge/bridge-actions.js` instantiates `new CommonsStore(null)` so visitor `localStorage` sessions (`mySessions`) are never exposed across origins. | `testBridgeSharesOnlyPublicReadsNeverPersonalSessions`, `testNetworkIsValid` (partner privacy rule checks). |
| 7 | **Stop an invalid network, a composition cycle, an over-budget request, and a denied origin with visible errors.** | `validateNetwork` rejects invalid graphs before any model call; `peer_policy.mode: "closed"` with `allowed_peers` fails closed on unlisted origins; `runtime/engine.js` & `runtime/runner.js` enforce composition depth (max 5), cycle skipping, `max_steps: 12`, and per-turn budgets (4 partner calls, 1 per partner, 24 agent calls, 90 s elapsed), surfacing visible errors/skipped statuses in chat and the **⚙ Developer** trace log. | `build_network.mjs --check`, `testNetworkIsValid`, `testRefusedCallsOpenNoDialog`, and **⚙ Developer** trace view. |

---

## Network URLs & Discovery

- **Main site (GitHub Pages production target):** `https://9395362-gif.github.io/skillswap-commons/`
- **Main network URL:** `https://9395362-gif.github.io/skillswap-commons/skillswap_commons`
- **Partner site page (same repo subpath):** `https://9395362-gif.github.io/skillswap-commons/tool-library/`
- **Partner network URL (jsDelivr cross-origin production target):** `https://cdn.jsdelivr.net/gh/9395362-gif/skillswap-commons@main/tool-library/tool_library`

### Calling these networks from other agent websites

- **SkillSwap Commons (`skillswap_commons`):** Other agent sites can load this network in their visitor's browser. Through `bridge/bridge-actions.js`, it shares only three public read actions (`get_state`, `search_listings`, `propose_matches`) with `callerOrigins: ["*"]` because they return purely public seeded listings, open/booked slot flags, and public HTML guidelines—never a visitor's `localStorage` sessions, personal contacts, or booking/write actions. Bookings, cancellations, and adding listings stay on this site's own page. A calling site's visitor also receives a consent card if `commons_concierge` asks the partner Community Tool Library network.
- **Community Tool Library (`tool_library`):** Shares its three public read actions (`get_library_state`, `search_tools`, `check_availability`) via `tool-library/bridge/bridge-actions.js` with `callerOrigins: ["*"]`. Wildcard `"*"` is used (and documented alongside primary caller `https://9395362-gif.github.io`) because all three reads return purely public tool catalog, weekly availability, and pickup-hour facts already published on `tool-library/index.html`, with no personal or borrower records.

Once hosted over HTTPS, the site can be listed in open registries such as the [NANDA Index](https://nandaindex.org/) or the [list of agentic websites](https://github.com/cognizant-ai-labs/agentic-web/blob/main/docs/agentic_websites.md).

---

## Deployment Notes (GitHub Pages, `.nojekyll`, jsDelivr & Bridge Caveat)

### 1. Root `.nojekyll` is required on GitHub Pages
An empty **`.nojekyll`** file sits at the site root (`site/.nojekyll` only—`tool-library/.nojekyll` is not needed because GitHub Pages evaluates `.nojekyll` at the published root). Without `.nojekyll`, GitHub Pages runs Jekyll, which strips dot-prefixed directories like `.well-known/` and breaks `.well-known/nsdeploy.json`, `.well-known/nsdeploy-agent.json`, and `tool-library/.well-known/*`.

### 2. Why jsDelivr is used as the partner origin
GitHub Pages hosts the whole repository under one origin (`https://9395362-gif.github.io`). Pointing the main network's partner tool at `https://cdn.jsdelivr.net/gh/9395362-gif/skillswap-commons@main/tool-library/tool_library` puts the Community Tool Library on a genuinely separate HTTPS origin (`https://cdn.jsdelivr.net`) with automatic `Access-Control-Allow-Origin: *` on JSON/JS artifacts—so the browser runtime triggers real cross-origin CORS fetches, `allowed_peers` checks, and the **Community Tool Library** consent card without needing a second domain.

- **Caching note:** `@main` on jsDelivr caches files for up to ~12–24 hours after a push. To refresh immediately after updating `tool-library/`, purge via `https://purge.jsdelivr.net/gh/9395362-gif/skillswap-commons@main/tool-library/<file>` or pin to a release tag / commit SHA.

### 3. jsDelivr `bridge/action-bridge.html` caveat & fallbacks
**Important hosting caveat:** As an anti-XSS policy, `cdn.jsdelivr.net` serves `.html` files—including `tool-library/bridge/action-bridge.html`—with **`Content-Type: text/plain; charset=utf-8`** and `X-Content-Type-Options: nosniff`. Because `runtime/action-transport.js` loads `actions.bridge` in a hidden `<iframe>` (and falls back to a user-opened popup after 10 s) expecting the browser to execute `<script type="module" src="../runtime/action-bridge.js">`, a `text/plain` response causes the browser to display raw HTML source instead of completing the `nsdeploy-actions-v1` postMessage handshake.

**Fallbacks depending on your deployment goal:**
1. **Recommended production fallback for live cross-origin bridge reads:** Deploy the `tool-library/` folder to a free, distinct HTTPS static host that serves `.html` as `text/html`, adds `Access-Control-Allow-Origin: *` on public JSON files, and does not send `X-Frame-Options` on `bridge/`—such as **Cloudflare Pages** (`*.pages.dev`), **Netlify** (`*.netlify.app`), or a second GitHub Pages account/custom domain. Then update the partner URL in `skillswap_commons.hocon` (`tools`, `link_labels`, and the `How to work` tool name) and `agent-manifest.json` (`allowed_peers`), rebuild via `build_network.mjs`, and verify with `check_partner.mjs`.
2. **Local two-origin fallback (for live judging demos & recordings):** Serve `site/` on `http://127.0.0.1:8080` and `site/tool-library/` on `http://localhost:8081` using `serve_site.mjs` (which serves `bridge/action-bridge.html` as `text/html` with CORS and no frame blocking), temporarily pointing `skillswap_commons.hocon` and `agent-manifest.json` at `http://localhost:8081/tool_library` and rebuilding.
3. **Declarative-only MVP behavior on jsDelivr:** On `cdn.jsdelivr.net`, `agent-manifest.json`, `tool_library.network.json`, and `links.json` are served with valid JSON MIME types and `Access-Control-Allow-Origin: *`, so cross-origin manifest resolution, consent gating, and local browser execution of `tool_library` work under MVP §3.2 (which treats cross-origin action bridges as an extension). Visitors can always visit the live interactive partner page directly at `tool-library/index.html` on GitHub Pages (where HTML executes normally as `text/html` and all 3 local `website_*` actions run).

---

## Running Locally

ES modules and `fetch` require HTTP (not `file://`). Use the official `serve_site.mjs` server from the `agentify-website` skill because it sends `Access-Control-Allow-Origin: *` on public agent files, serves `bridge/action-bridge.html` as `text/html`, and does not block framing for `bridge/`.

Assuming `SKILL_DIR` points to `skills/agentify-website` in the spec repository and commands run from the parent directory containing `site/`:

```shell
# Terminal 1 — Main site (SkillSwap Commons) on 127.0.0.1:8080
node "$SKILL_DIR/scripts/serve_site.mjs" site --port 8080 --open-as 127.0.0.1

# Terminal 2 — Partner site (Community Tool Library) on localhost:8081
node "$SKILL_DIR/scripts/serve_site.mjs" site/tool-library --port 8081 --open-as localhost
```

Open:
- Main site: `http://127.0.0.1:8080/`
- Partner site: `http://localhost:8081/`

**Why two different host names (`127.0.0.1` and `localhost`)?** On loopback hosts, the runtime mirrors saved BYOK settings (including API keys) into a host-scoped cookie so settings follow local ports. Serving linked sites on distinct host names prevents one local site's key cookie from reaching the other site's bridge requests.

### Trying BYOK safely on loopback

1. Open **⚙ AI model settings** under **Ask SkillSwap Commons**, choose a provider (default: hosted Otari `https://api.otari.ai/api/v1` with `alibaba/qwen3.8-flash`; OpenRouter, Google AI Studio, Groq, OpenAI, Anthropic, and compatible CORS-enabled routers also work), enter a key with a low spending limit, and select **Save and start**.
2. Click any of the sample-query chips above the chat to populate the input—including the Community Tool Library partner query and the decline boundary check asking for a teacher's home address and payment.
3. When finished testing locally, open **⚙ AI model settings → Advanced settings (optional)**, select **Delete setup**, and **close the tab** (the open tab keeps using the key in memory until closed).

---

## Linked Site: Community Tool Library

- **Partner network URL:** `https://cdn.jsdelivr.net/gh/9395362-gif/skillswap-commons@main/tool-library/tool_library`
- **Peer policy:** `peer_policy.mode` is `"closed"`, and `allowed_peers` lists only `["https://cdn.jsdelivr.net"]`.
- **Consent card:** Before any file is fetched from the partner origin, the runtime displays a consent card showing the label (**Community Tool Library**), the partner host (`cdn.jsdelivr.net`), and the first **140 characters** of the request. **Always allow** skips the consent card for every partner on that host until the page is reloaded.
- **What requests contain:** `commons_concierge` is instructed to keep requests under 140 characters and include only equipment and day details—never names, emails, phone numbers, or session codes. The runtime does not filter request text automatically, so visitors should review the request on the consent card before clicking Allow.
- **Execution & cost:** After the visitor approves, `tool_library` runs locally inside this browser on the visitor's active LLM router, model, and API key (never sent to the partner) within this site's step limit, using only the read actions shared by `tool-library/bridge/bridge-actions.js` in a hidden frame on the partner's origin (when hosted on an HTML-serving origin; see Deployment Notes §3 above). A partner call runs a full agent turn and costs more than the consent card's request-only token estimate.
- **No partner writes:** Community Tool Library shares reads only; tool checkouts happen in person at the Maple Street Tool Shed.

---

## Agent Networks & Actions

### Main network: `skillswap_commons` (3 agents)

| Agent | Role | Tools |
| --- | --- | --- |
| `commons_concierge` (front) | Understands requests, reads site state/guidelines, posts new listings, delegates to specialists, consults partner | `website_get_state`, `website_add_listing`, `matcher`, `scheduler`, `https://cdn.jsdelivr.net/gh/9395362-gif/skillswap-commons@main/tool-library/tool_library` |
| `matcher` | Filters offers/requests and runs deterministic teacher ranking | `website_search_listings`, `website_propose_matches` |
| `scheduler` | Owns booking form prefill and irreversible booking/cancellation actions (safety boundary) | `website_get_state`, `website_fill_booking_form`, `website_book_session`, `website_cancel_session` |

### Main site actions (`site-actions.js`)

| Action | Effect | Wrapped operation | Notes |
| --- | --- | --- | --- |
| `get_state` | `read` | `App.page.readState()` | Public catalog, open/booked slots, today's date, booking draft, visitor's own `mySessions`, HTML facts & partner link. Shared via bridge *without* `mySessions`. |
| `search_listings` | `read` | `App.page.searchListings(args)` | Filters by query, kind, category, level, day, format. Shared via bridge. |
| `propose_matches` | `read` | `App.page.proposeMatches(args)` | Deterministic 0–100 scorer with match reasons. Shared via bridge. |
| `fill_booking_form` | `write` | `App.page.fillBookingForm(args)` | Prefills listing, open slot, and optional note on page; preserves visitor-typed name/contact. |
| `add_listing` | `write` | `App.page.addListing(args)` | Adds an offer or request to the grid (`localStorage`); visitor can remove it on the page. |
| `book_session` | `irreversible` | `App.page.bookSession(args)` | Read-only pre-check (`checkBookSession`), prevents double-booking, opens custom `site.js` confirmation dialog. |
| `cancel_session` | `irreversible` | `App.page.cancelSession(sessionId)` | Read-only pre-check (`checkCancelSession`), reopens slot, opens custom `site.js` confirmation dialog. |

### Partner network: `tool_library` (1 agent)

| Agent | Role | Tools |
| --- | --- | --- |
| `tool_librarian` (front) | Searches 12 tools, checks day-by-day copy availability, reads hours and pickup policy | `website_get_library_state`, `website_search_tools`, `website_check_availability` (all `read`, all shared via bridge) |

---

## Testing & Rebuilding

Do **not** hand-edit generated files (`*.network.json`, `agent-mcp.json`, `.well-known/*`, `bridge/action-bridge.html`, `bridge/agent-manifest.json`) or `runtime/`. Rebuild after any `.hocon` or `agent-manifest.json` edit:

```shell
# Rebuild / verify main network
node "$SKILL_DIR/scripts/build_network.mjs" site/skillswap_commons.hocon --manifest site/agent-manifest.json
node "$SKILL_DIR/scripts/build_network.mjs" site/skillswap_commons.hocon --manifest site/agent-manifest.json --check

# Rebuild / verify partner network
node "$SKILL_DIR/scripts/build_network.mjs" site/tool-library/tool_library.hocon --manifest site/tool-library/agent-manifest.json
node "$SKILL_DIR/scripts/build_network.mjs" site/tool-library/tool_library.hocon --manifest site/tool-library/agent-manifest.json --check

# Run Node integration tests (Node 22+; quote the glob)
node --test "site/tests/*.test.mjs"
node --test "site/tool-library/tests/*.test.mjs"
```

---

## Static Hosting Headers

Serve both sites over **HTTPS** in production with no third-party scripts. Send `Access-Control-Allow-Origin: *` on public agent files only, send the worker CSP on `runtime/sandbox-worker.js`, and **do not** send `X-Frame-Options` or a restrictive `frame-ancestors` policy on `bridge/` so calling sites can load `bridge/action-bridge.html` in a hidden frame. If you add a page-level `Content-Security-Policy`, allow the visitor's LLM router in `connect-src`, allow the partner origin (`https://cdn.jsdelivr.net` or your alternate partner host) in `connect-src` and `frame-src`, and if using Trusted Types include `trusted-types agentify-website`.

### Example Netlify / Cloudflare Pages `_headers` (adjust prefix if hosted under `/skillswap-commons/`)

```text
/agent-manifest.json
  Access-Control-Allow-Origin: *
/skillswap_commons.network.json
  Access-Control-Allow-Origin: *
/links.json
  Access-Control-Allow-Origin: *
/agent-mcp.json
  Access-Control-Allow-Origin: *
/.well-known/nsdeploy.json
  Access-Control-Allow-Origin: *
/.well-known/nsdeploy-agent.json
  Access-Control-Allow-Origin: *
/runtime/sandbox-worker.js
  Content-Security-Policy: default-src 'none'; script-src blob:; connect-src 'none'; worker-src 'none'

/tool-library/agent-manifest.json
  Access-Control-Allow-Origin: *
/tool-library/tool_library.network.json
  Access-Control-Allow-Origin: *
/tool-library/links.json
  Access-Control-Allow-Origin: *
/tool-library/agent-mcp.json
  Access-Control-Allow-Origin: *
/tool-library/.well-known/nsdeploy.json
  Access-Control-Allow-Origin: *
/tool-library/.well-known/nsdeploy-agent.json
  Access-Control-Allow-Origin: *
/tool-library/runtime/sandbox-worker.js
  Content-Security-Policy: default-src 'none'; script-src blob:; connect-src 'none'; worker-src 'none'
```

---

## File Layout

### Main site (`site/`)
- `LICENSE`, `.gitignore`, `.nojekyll`, `llms.txt`: MIT license for site code, Git ignore rules, root marker telling GitHub Pages not to strip `.well-known/` dot-directories, and concise `llms.txt` discovery index for AI agents.
- `index.html`, `styles.css`, `favicon.svg`, `og-card.svg`: Full SkillSwap Commons UI, hero SVG graphic, UTF-8 vector Open Graph/Twitter card, interactive sample-query chips, assistant mount, and Agent Network Inspector with live conformance self-check.
- `js/skill-data.js`: 12 seeded offers, 6 seeded requests, anonymous pre-occupied slots, and `CommonsCalendar`.
- `js/commons-store.js`: Shared deterministic match scorer, filter, validation, booking/double-booking prevention, cancellation, and `localStorage` persistence.
- `js/conformance-check.js`: Live in-browser MVP Profile 0.3 self-checker (fetches manifest, network, links, discovery, bridge, and partner bundle with no AI key).
- `js/commons-page.js`, `js/app.js`: DOM controller and exported `App.page` singleton.
- `site.js`, `site-actions.js`: Runtime mount, custom `book_session` / `cancel_session` confirmation dialogs, and 7 registered site actions.
- `skillswap_commons.hocon`: Source of truth for the 3-agent network.
- `skillswap_commons.network.json`, `agent-mcp.json`, `.well-known/nsdeploy.json`, `.well-known/nsdeploy-agent.json`: Generated by `build_network.mjs`.
- `agent-manifest.json`, `links.json`: Public bundle manifest and link map.
- `bridge/bridge-actions.js`: Shared public read actions (`get_state`, `search_listings`, `propose_matches`) with no access to personal `localStorage` sessions.
- `bridge/action-bridge.html`, `bridge/agent-manifest.json`: Generated by `build_network.mjs`.
- `runtime/`: Unchanged browser runtime copied from `skills/agentify-website/runtime/`.
- `tests/`: Node integration test suite with DOM stand-ins and scripted model.

### Partner site (`site/tool-library/`)
- `index.html`, `styles.css`, `favicon.svg`, `og-card.svg`: Community Tool Library catalog, schedule checker, UTF-8 vector Open Graph/Twitter card, sample-query chips, assistant mount, and Agent Network Inspector with live self-check.
- `js/tool-data.js`, `js/tool-catalog.js`, `js/conformance-check.js`, `js/library-page.js`, `js/app.js`: 12 tools, search/availability rules, live self-checker, and exported `App.page`.
- `site.js`, `site-actions.js`: Runtime mount and 3 read-only site actions.
- `tool_library.hocon`, `tool_library.network.json`, `agent-manifest.json`, `links.json`, `agent-mcp.json`, `.well-known/`: Partner network and discovery bundle.
- `bridge/bridge-actions.js`, `bridge/action-bridge.html`, `bridge/agent-manifest.json`: Shared read-only bridge (`callerOrigins: ["*"]`).
- `runtime/`: Unchanged browser runtime copy.
- `tests/`: Node integration test suite.

---

## Known Limits

- Static hosting only, using the skill's patched copy of nsdeploy's browser runtime (`runtime/README.md`).
- In the current runtime, `write` actions (`fill_booking_form`, `add_listing`) run immediately without a confirmation dialog (a known gap against MVP spec §3.1, which asks to show writes first). A prompt-injecting partner answer could trigger a `write` without asking; both writes are reversible on the page and `book_session` / `cancel_session` are marked `irreversible` with explicit confirmation dialogs.
- Partner sites receive only the actions explicitly exported by `bridge/bridge-actions.js`; interactive mutations stay on the site's own page. On `cdn.jsdelivr.net`, `bridge/action-bridge.html` is served as `text/plain` (see Deployment Notes §3 for fallbacks).
- Partner calls run on the visitor's LLM key after consent, capped at 4 partner calls per message and 1 per partner network, and cost more than the consent card's token estimate.
- A partner server that accepts a TCP connection but never answers leaves the chat waiting until the page is reloaded.
- The consent card previews only the first 140 characters of a partner request while the partner receives the entire string; **Always allow** covers the partner's host until page reload.
- Under a subpath or alternate hostname, a partner naming this site could trigger a consent card for this site (skipped under a subpath, or re-invoked without local tools under another hostname).
- The visitor's chosen LLM provider must permit browser CORS requests.
- Published `.network.json` and `.hocon` files, including all agent instructions, are public by design.
- Demo bookings and visitor-added listings live only in browser `localStorage`—no backend database, authentication, email notifications, or payment processing exist.

---

## License & Credits

- **SkillSwap Commons & Community Tool Library site code, data, SVGs, and tests:** [MIT License](./LICENSE) (Copyright © 2026 William).
- **Browser agent runtime (`runtime/` and `tool-library/runtime/`):** Licensed under the **Apache License 2.0**, copied unchanged from Cognizant's [`agentic-web`](https://github.com/cognizant-ai-labs/agentic-web) `agentify-website` skill (derived from [`nsdeploy`](https://github.com/cognizant-ai-lab/nsdeploy)). See `runtime/LICENSE.txt` and `runtime/README.md` for full notices and attribution.
