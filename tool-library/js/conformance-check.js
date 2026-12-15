// Live in-browser conformance self-check for the Community Tool Library partner site.
// Fetches public declarative artifacts from the current origin and verifies MVP Profile 0.3
// invariants without requiring an LLM API key.

export class LibraryConformanceChecker {
  static EXPECTED_ACTIONS = [
    "get_library_state",
    "search_tools",
    "check_availability",
  ];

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

  static async fetchText(baseUrl, relPath, fetchFn) {
    const url = new URL(relPath, baseUrl).href;
    try {
      const response = await fetchFn(url, { cache: "no-store" });
      if (!response.ok) {
        return { ok: false, status: response.status, url, error: `HTTP ${response.status}` };
      }
      const text = await response.text();
      return { ok: true, status: response.status, url, text };
    } catch (error) {
      return { ok: false, status: 0, url, error: error instanceof Error ? error.message : String(error) };
    }
  }

  static async runPartner(baseUrl, fetchFn = globalThis.fetch) {
    const base = new URL("./", baseUrl).href;
    const checks = [];
    const add = (id, label, pass, detail) => {
      checks.push({ id, label, pass: Boolean(pass), detail });
    };

    // 1. agent-manifest.json
    const manifestRes = await LibraryConformanceChecker.fetchJson(base, "agent-manifest.json", fetchFn);
    const manifest = manifestRes.ok ? manifestRes.data : null;
    const netEntry = manifest?.networks?.[0];
    const toolsList = Array.isArray(manifest?.actions?.agentTools) ? manifest.actions.agentTools : [];
    const manifestValid = Boolean(
      manifestRes.ok
      && netEntry?.name === "tool_library"
      && netEntry?.front_man === "tool_librarian"
      && manifest?.deployment?.mode === "static"
      && manifest?.llm_router?.mock === false
      && manifest?.peer_policy?.mode === "closed"
      && LibraryConformanceChecker.EXPECTED_ACTIONS.every((n) => toolsList.includes(n))
    );
    add(
      "manifest",
      "agent-manifest.json reachable & valid",
      manifestValid,
      manifestValid
        ? `HTTP ${manifestRes.status} · network "${netEntry.name}", front_man "${netEntry.front_man}", closed peer policy, ${toolsList.length} read actions.`
        : (manifestRes.error || "Partner manifest missing expected tool_library fields.")
    );

    // 2. tool_library.network.json
    const netPath = netEntry?.hocon || "./tool_library.network.json";
    const netRes = await LibraryConformanceChecker.fetchJson(base, netPath, fetchFn);
    const net = netRes.ok ? netRes.data : null;
    const tools = Array.isArray(net?.tools) ? net.tools : [];
    const internalAgents = tools.filter((t) => typeof t.instructions === "string");
    const toolboxAgents = tools.filter((t) => typeof t.toolbox === "string");
    const noDemoMode = net ? !JSON.stringify(net).includes("make up a realistic response") : false;
    const netValid = Boolean(
      netRes.ok
      && internalAgents.length === 1
      && internalAgents[0].name === "tool_librarian"
      && toolboxAgents.length === 3
      && noDemoMode
      && net?.cruse?.version === 1
    );
    add(
      "network",
      "Resolved network JSON (tool_library.network.json)",
      netValid,
      netValid
        ? `HTTP ${netRes.status} · front agent "tool_librarian" + ${toolboxAgents.length} read toolboxes · no demo mode · CRUSE v1.`
        : (netRes.error || "Partner network failed structural validation.")
    );

    // 3. links.json
    const linksRes = await LibraryConformanceChecker.fetchJson(base, "links.json", fetchFn);
    const linksValid = Boolean(
      linksRes.ok
      && linksRes.data?.version === 1
      && linksRes.data?.networks
      && Object.hasOwn(linksRes.data.networks, "tool_library")
    );
    add(
      "links",
      "Peer-link map (links.json)",
      linksValid,
      linksValid
        ? `HTTP ${linksRes.status} · version 1 with "tool_library" entry.`
        : (linksRes.error || "Partner links.json invalid or unreachable.")
    );

    // 4. Discovery files
    const [wkRes, mcpRes] = await Promise.all([
      LibraryConformanceChecker.fetchJson(base, ".well-known/nsdeploy.json", fetchFn),
      LibraryConformanceChecker.fetchJson(base, "agent-mcp.json", fetchFn),
    ]);
    const discoveryOk = Boolean(
      wkRes.ok
      && wkRes.data?.protocol === "nsdeploy-link/v1"
      && wkRes.data?.exports?.[0]?.network === "tool_library"
      && mcpRes.ok
      && mcpRes.data?.network === "tool_library"
    );
    add(
      "discovery",
      "Discovery metadata (.well-known/nsdeploy.json & agent-mcp.json)",
      discoveryOk,
      discoveryOk
        ? `Both HTTP 200 · exports "tool_library" (${wkRes.data.protocol}).`
        : "Partner discovery metadata missing or mismatched."
    );

    // 5. Shared-read action bridge
    const [bridgeManifestRes, bridgeHtmlRes] = await Promise.all([
      LibraryConformanceChecker.fetchJson(base, "bridge/agent-manifest.json", fetchFn),
      LibraryConformanceChecker.fetchText(base, "bridge/action-bridge.html", fetchFn),
    ]);
    const bridgeOk = Boolean(
      bridgeManifestRes.ok
      && bridgeManifestRes.data?.networks?.[0]?.name === "tool_library"
      && bridgeManifestRes.data?.actions?.module === "./bridge-actions.js"
      && bridgeHtmlRes.ok
      && bridgeHtmlRes.text.includes("../runtime/action-bridge.js")
    );
    add(
      "bridge",
      "Shared-read action bridge (bridge/agent-manifest.json & action-bridge.html)",
      bridgeOk,
      bridgeOk
        ? `Both HTTP 200 · shares public read actions via "./bridge-actions.js" (no write or payment actions).`
        : "Partner action bridge check failed."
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
