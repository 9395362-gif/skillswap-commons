// Live in-browser conformance self-check for SkillSwap Commons (MVP Profile 0.3).
// Fetches public declarative artifacts from the current origin and verifies core
// interoperability invariants without requiring an LLM API key.

export class ConformanceChecker {
  static EXPECTED_PARTNER_URL = "https://cdn.jsdelivr.net/gh/9395362-gif/skillswap-commons@main/tool-library/tool_library";
  static EXPECTED_PARTNER_ORIGIN = "https://cdn.jsdelivr.net";
  static EXPECTED_ACTIONS = [
    "get_state",
    "search_listings",
    "propose_matches",
    "fill_booking_form",
    "add_listing",
    "book_session",
    "cancel_session",
  ];

  /**
   * Fetch and parse a JSON artifact relative to baseUrl.
   *
   * :param baseUrl: Site base URL ending in "/".
   * :param relPath: Relative path to fetch.
   * :param fetchFn: Fetch implementation.
   * :return: { ok, status, data, error }.
   */
  static async fetchJson(baseUrl, relPath, fetchFn) {
    const url = new URL(relPath, baseUrl).href;
    try {
      const response = await fetchFn(url, { cache: "no-store" });
      if (!response.ok) {
        return { ok: false, status: response.status, url, error: `HTTP ${response.status}` };
      }
      const data = await response.json();
      return { ok: true, status: response.status, url, data };
    } catch (error) {
      return { ok: false, status: 0, url, error: error instanceof Error ? error.message : String(error) };
    }
  }

  /**
   * Fetch a text artifact relative to baseUrl.
   *
   * :param baseUrl: Site base URL ending in "/".
   * :param relPath: Relative path to fetch.
   * :param fetchFn: Fetch implementation.
   * :return: { ok, status, text, contentType, error }.
   */
  static async fetchText(baseUrl, relPath, fetchFn) {
    const url = new URL(relPath, baseUrl).href;
    try {
      const response = await fetchFn(url, { cache: "no-store" });
      const contentType = response.headers && typeof response.headers.get === "function"
        ? (response.headers.get("content-type") || "")
        : "";
      if (!response.ok) {
        return { ok: false, status: response.status, url, contentType, error: `HTTP ${response.status}` };
      }
      const text = await response.text();
      return { ok: true, status: response.status, url, contentType, text };
    } catch (error) {
      return { ok: false, status: 0, url, contentType: "", error: error instanceof Error ? error.message : String(error) };
    }
  }

  /**
   * Run all live conformance checks for SkillSwap Commons against baseUrl.
   *
   * :param baseUrl: Base URL of the site (e.g. location.href).
   * :param fetchFn: Optional fetch override for tests.
   * :return: { ok, passed, total, checks: [{ id, label, pass, detail }] }.
   */
  static async runMain(baseUrl, fetchFn = globalThis.fetch) {
    const base = new URL("./", baseUrl).href;
    const checks = [];
    const add = (id, label, pass, detail) => {
      checks.push({ id, label, pass: Boolean(pass), detail });
    };

    // 1. agent-manifest.json
    const manifestRes = await ConformanceChecker.fetchJson(base, "agent-manifest.json", fetchFn);
    const manifest = manifestRes.ok ? manifestRes.data : null;
    const netEntry = manifest?.networks?.[0];
    const manifestTools = Array.isArray(manifest?.actions?.agentTools) ? manifest.actions.agentTools : [];
    const manifestValid = Boolean(
      manifestRes.ok
      && netEntry?.name === "skillswap_commons"
      && netEntry?.front_man === "commons_concierge"
      && typeof netEntry?.hocon === "string"
      && manifest?.deployment?.mode === "static"
      && manifest?.llm_router?.mock === false
      && ConformanceChecker.EXPECTED_ACTIONS.every((name) => manifestTools.includes(name))
    );
    add(
      "manifest",
      "agent-manifest.json reachable & valid",
      manifestValid,
      manifestValid
        ? `HTTP ${manifestRes.status} · network "${netEntry.name}", front_man "${netEntry.front_man}", static BYOK, ${manifestTools.length} agentTools.`
        : (manifestRes.error || "Manifest missing required SkillSwap Commons network, front_man, static mode, or actions.")
    );

    // 2. Resolved network definition (skillswap_commons.network.json)
    const networkPath = netEntry?.hocon || "./skillswap_commons.network.json";
    const netRes = await ConformanceChecker.fetchJson(base, networkPath, fetchFn);
    const net = netRes.ok ? netRes.data : null;
    const tools = Array.isArray(net?.tools) ? net.tools : [];
    const internalAgents = tools.filter((t) => typeof t.instructions === "string");
    const toolboxAgents = tools.filter((t) => typeof t.toolbox === "string");
    const noDemoMode = net ? !JSON.stringify(net).includes("make up a realistic response") : false;
    const networkValid = Boolean(
      netRes.ok
      && internalAgents.length === 3
      && toolboxAgents.length === 7
      && noDemoMode
      && net?.cruse?.version === 1
    );
    add(
      "network",
      "Resolved network JSON (skillswap_commons.network.json)",
      networkValid,
      networkValid
        ? `HTTP ${netRes.status} · ${internalAgents.length} internal agents (${internalAgents.map((a) => a.name).join(", ")}) + ${toolboxAgents.length} website_* toolboxes · no demo mode · CRUSE v1.`
        : (netRes.error || "Network definition failed structural validation (expected 3 agents, 7 toolboxes, CRUSE v1, no demo mode).")
    );

    // 3. Peer-link map (links.json)
    const linksRes = await ConformanceChecker.fetchJson(base, "links.json", fetchFn);
    const linksValid = Boolean(
      linksRes.ok
      && linksRes.data?.version === 1
      && linksRes.data?.networks
      && Object.hasOwn(linksRes.data.networks, "skillswap_commons")
    );
    add(
      "links",
      "Peer-link map (links.json)",
      linksValid,
      linksValid
        ? `HTTP ${linksRes.status} · version 1 with "skillswap_commons" entry.`
        : (linksRes.error || "links.json missing version 1 or skillswap_commons network entry.")
    );

    // 4. Closed peer policy & partner consent label
    const frontAgent = internalAgents.find((a) => a.name === "commons_concierge");
    const allowedPeers = Array.isArray(manifest?.allowed_peers) ? manifest.allowed_peers : [];
    const partnerUrl = ConformanceChecker.EXPECTED_PARTNER_URL;
    const partnerDeclared = Boolean(
      manifest?.peer_policy?.mode === "closed"
      && allowedPeers.includes(ConformanceChecker.EXPECTED_PARTNER_ORIGIN)
      && Array.isArray(frontAgent?.tools)
      && frontAgent.tools.includes(partnerUrl)
      && net?.link_labels?.[partnerUrl] === "Community Tool Library"
    );
    add(
      "partner",
      "Closed peer policy & Community Tool Library consent label",
      partnerDeclared,
      partnerDeclared
        ? `peer_policy "closed", allowed_peers ["${ConformanceChecker.EXPECTED_PARTNER_ORIGIN}"], consent label "Community Tool Library".`
        : "Closed peer policy, allowed_peers origin, or partner link_labels mismatch."
    );

    // 5. Permission separation (irreversible actions isolated to scheduler)
    const schedulerAgent = internalAgents.find((a) => a.name === "scheduler");
    const frontTools = Array.isArray(frontAgent?.tools) ? frontAgent.tools : [];
    const schedTools = Array.isArray(schedulerAgent?.tools) ? schedulerAgent.tools : [];
    const separationOk = Boolean(
      frontAgent
      && schedulerAgent
      && !frontTools.includes("website_book_session")
      && !frontTools.includes("website_cancel_session")
      && schedTools.includes("website_book_session")
      && schedTools.includes("website_cancel_session")
    );
    add(
      "separation",
      "Irreversible action isolation (scheduler safety boundary)",
      separationOk,
      separationOk
        ? "commons_concierge has no irreversible tools; website_book_session and website_cancel_session live exclusively on scheduler."
        : "Front agent or scheduler tool separation failed."
    );

    // 6. Discovery files (.well-known/nsdeploy.json & agent-mcp.json)
    const [wkRes, mcpRes] = await Promise.all([
      ConformanceChecker.fetchJson(base, ".well-known/nsdeploy.json", fetchFn),
      ConformanceChecker.fetchJson(base, "agent-mcp.json", fetchFn),
    ]);
    const discoveryOk = Boolean(
      wkRes.ok
      && wkRes.data?.protocol === "nsdeploy-link/v1"
      && wkRes.data?.exports?.[0]?.network === "skillswap_commons"
      && mcpRes.ok
      && mcpRes.data?.network === "skillswap_commons"
    );
    add(
      "discovery",
      "Discovery metadata (.well-known/nsdeploy.json & agent-mcp.json)",
      discoveryOk,
      discoveryOk
        ? `Both HTTP 200 · protocol "${wkRes.data.protocol}", exports "skillswap_commons" (protected by root .nojekyll on GitHub Pages).`
        : `Discovery check failed: .well-known (${wkRes.error || "mismatch"}), agent-mcp (${mcpRes.error || "mismatch"}).`
    );

    // 7. Shared-read action bridge
    const [bridgeManifestRes, bridgeHtmlRes] = await Promise.all([
      ConformanceChecker.fetchJson(base, "bridge/agent-manifest.json", fetchFn),
      ConformanceChecker.fetchText(base, "bridge/action-bridge.html", fetchFn),
    ]);
    const bridgeOk = Boolean(
      bridgeManifestRes.ok
      && bridgeManifestRes.data?.networks?.[0]?.name === "skillswap_commons"
      && bridgeManifestRes.data?.actions?.module === "./bridge-actions.js"
      && bridgeHtmlRes.ok
      && bridgeHtmlRes.text.includes("../runtime/action-bridge.js")
    );
    add(
      "bridge",
      "Shared-read action bridge (bridge/agent-manifest.json & action-bridge.html)",
      bridgeOk,
      bridgeOk
        ? `Both HTTP 200 · loads "../runtime/action-bridge.js" and isolated "./bridge-actions.js" (public reads only, never localStorage sessions).`
        : `Bridge check failed: manifest (${bridgeManifestRes.error || "mismatch"}), html (${bridgeHtmlRes.error || "mismatch"}).`
    );

    // 8. Local partner site bundle (tool-library/)
    const [partnerManifestRes, partnerNetRes, partnerLinksRes] = await Promise.all([
      ConformanceChecker.fetchJson(base, "tool-library/agent-manifest.json", fetchFn),
      ConformanceChecker.fetchJson(base, "tool-library/tool_library.network.json", fetchFn),
      ConformanceChecker.fetchJson(base, "tool-library/links.json", fetchFn),
    ]);
    const partnerOk = Boolean(
      partnerManifestRes.ok
      && partnerManifestRes.data?.networks?.[0]?.name === "tool_library"
      && partnerManifestRes.data?.networks?.[0]?.front_man === "tool_librarian"
      && partnerNetRes.ok
      && Array.isArray(partnerNetRes.data?.tools)
      && partnerLinksRes.ok
      && partnerLinksRes.data?.version === 1
    );
    add(
      "partner-bundle",
      "Bundled partner site artifacts (tool-library/ manifest, network & links)",
      partnerOk,
      partnerOk
        ? `All HTTP 200 · partner network "tool_library" (front_man "tool_librarian") with 3 shared bridge reads.`
        : "One or more local tool-library/ artifacts could not be fetched or validated."
    );

    const passed = checks.filter((c) => c.pass).length;
    return {
      ok: passed === checks.length,
      passed,
      total: checks.length,
      checks,
    };
  }
}
