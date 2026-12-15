// Page controller for the Community Tool Library catalog.
// Exports ToolLibraryPage so app.js, site-actions.js, and bridge/bridge-actions.js share one implementation.
import { LibraryCalendar, ToolData } from "./tool-data.js";
import { ToolCatalog } from "./tool-catalog.js";
import { LibraryConformanceChecker } from "./conformance-check.js";

export class ToolLibraryPage {
  /**
   * Read the page-only facts (hours, address, policy, demo notice, neighbor link) from a document.
   * Works on both the live page and a DOMParser document fetched by the bridge.
   *
   * :param doc: The page document or parsed document.
   * :return: Plain object of facts.
   */
  static factsIn(doc) {
    const readText = (id) => {
      const el = doc.getElementById(id);
      return el ? String(el.textContent || "").trim() : "";
    };
    const readLink = (id) => {
      const el = doc.getElementById(id);
      if (!el) {
        return { text: "", href: "" };
      }
      const rawHref = typeof el.href === "string" && el.href
        ? el.href
        : (el.getAttribute("href") || "");
      let resolved = rawHref;
      if (rawHref && doc.baseURI) {
        try {
          resolved = new URL(rawHref, doc.baseURI).href;
        } catch {
          resolved = rawHref;
        }
      }
      return {
        text: String(el.textContent || "").trim(),
        href: resolved,
      };
    };

    const commonsLink = readLink("lib-commons-link");
    return {
      hours: readText("lib-hours"),
      pickupAddress: readText("lib-address"),
      borrowingPolicy: readText("lib-policy"),
      demoNotice: readText("lib-demo-note"),
      partnerPage: commonsLink,
    };
  }

  /**
   * Build the public state that needs no live browser UI (used by both page and bridge).
   *
   * :return: Plain JSON state snapshot.
   */
  static siteState() {
    return {
      today: LibraryCalendar.today(),
      days: ToolData.DAYS.slice(),
      categories: ToolData.CATEGORIES.map((id) => ({
        id: id,
        label: ToolData.CATEGORY_LABELS[id],
      })),
      toolCount: ToolData.TOOLS.length,
      tools: ToolCatalog.listTools(),
    };
  }

  /**
   * Create the page controller bound to a document.
   *
   * :param doc: The DOM document.
   */
  constructor(doc) {
    this.doc = doc;
    this.el = {};
  }

  /**
   * Initialize controls, populate options, render the catalog, and attach listeners.
   */
  start() {
    this.el = {
      searchForm: this.doc.getElementById("tool-search-form"),
      queryInput: this.doc.getElementById("tool-search-query"),
      categorySelect: this.doc.getElementById("tool-filter-category"),
      daySelect: this.doc.getElementById("tool-filter-day"),
      resetBtn: this.doc.getElementById("tool-reset-btn"),
      countBadge: this.doc.getElementById("tool-count"),
      grid: this.doc.getElementById("tool-grid"),
      availForm: this.doc.getElementById("avail-check-form"),
      availToolSelect: this.doc.getElementById("avail-tool-select"),
      availDaySelect: this.doc.getElementById("avail-day-select"),
      availResult: this.doc.getElementById("avail-result"),
      sampleChips: this.doc.getElementById("sample-prompts-chips"),
      sampleChipStatus: this.doc.getElementById("sample-chip-status"),
      selfCheckBtn: this.doc.getElementById("self-check-btn"),
      selfCheckSummary: this.doc.getElementById("self-check-summary"),
      selfCheckResults: this.doc.getElementById("self-check-results"),
    };

    this.populateSelects();
    this.renderCatalog(ToolCatalog.searchTools({}));
    this.bindEvents();
  }

  /**
   * Fill category, day, and tool dropdowns from ToolData.
   */
  populateSelects() {
    const catSelect = this.el.categorySelect;
    catSelect.replaceChildren(new Option("All categories", ""));
    for (const id of ToolData.CATEGORIES) {
      catSelect.append(new Option(ToolData.CATEGORY_LABELS[id], id));
    }

    const daySelect = this.el.daySelect;
    daySelect.replaceChildren(new Option("Any day", ""));
    for (const day of ToolData.DAYS) {
      daySelect.append(new Option(ToolData.DAY_LABELS[day], day));
    }

    const availTool = this.el.availToolSelect;
    availTool.replaceChildren();
    for (const tool of ToolData.TOOLS) {
      availTool.append(new Option(tool.name, tool.id));
    }
    if (ToolData.TOOLS.length && !availTool.value) {
      availTool.value = ToolData.TOOLS[0].id;
    }

    const availDay = this.el.availDaySelect;
    availDay.replaceChildren(new Option("Full week", ""));
    for (const day of ToolData.DAYS) {
      availDay.append(new Option(ToolData.DAY_LABELS[day], day));
    }
  }

  /**
   * Wire manual form interactions to the shared ToolCatalog functions.
   */
  bindEvents() {
    const runFilter = (event) => {
      if (event) {
        event.preventDefault();
      }
      const res = ToolCatalog.searchTools({
        query: this.el.queryInput.value,
        category: this.el.categorySelect.value,
        day: this.el.daySelect.value,
      });
      this.renderCatalog(res);
    };

    this.el.searchForm.addEventListener("submit", runFilter);
    this.el.queryInput.addEventListener("search", runFilter);
    this.el.categorySelect.addEventListener("change", runFilter);
    this.el.daySelect.addEventListener("change", runFilter);
    this.el.resetBtn.addEventListener("click", () => {
      this.el.queryInput.value = "";
      this.el.categorySelect.value = "";
      this.el.daySelect.value = "";
      this.renderCatalog(ToolCatalog.searchTools({}));
    });

    this.el.availForm.addEventListener("submit", (event) => {
      event.preventDefault();
      const res = ToolCatalog.checkAvailability({
        toolId: this.el.availToolSelect.value,
        day: this.el.availDaySelect.value,
      });
      this.renderAvailabilityResult(res);
    });

    this.el.sampleChips.addEventListener("click", (event) => {
      const target = event?.target;
      const btn = typeof target?.closest === "function"
        ? target.closest("button[data-query]")
        : target;
      const query = btn?.dataset?.query
        || (typeof btn?.getAttribute === "function" ? btn.getAttribute("data-query") : "");
      if (!query) {
        return;
      }
      this.fillAssistantPrompt(query);
    });

    this.el.selfCheckBtn.addEventListener("click", () => {
      void this.runConformanceCheck();
    });
  }

  /**
   * Populate the assistant chat input (#ns-input) from a sample-query chip without sending.
   *
   * :param query: Sample prompt text.
   * :return: True if #ns-input was found and populated.
   */
  fillAssistantPrompt(query) {
    let input = null;
    try {
      input = this.doc.querySelector("#ns-input");
    } catch {
      input = null;
    }
    if (!input) {
      this.el.sampleChipStatus.textContent = "Assistant chat input is not ready yet—wait a moment, or use the catalog and schedule controls above.";
      this.el.sampleChipStatus.hidden = false;
      return false;
    }
    input.value = query;
    if (typeof Event === "function" && typeof input.dispatchEvent === "function") {
      input.dispatchEvent(new Event("input", { bubbles: true }));
    }
    if (typeof input.scrollIntoView === "function") {
      input.scrollIntoView({ behavior: "smooth", block: "center" });
    }
    if (typeof input.focus === "function") {
      input.focus();
    }
    this.el.sampleChipStatus.textContent = "Prompt filled into the chat input below. Add your AI key in settings and press Send.";
    this.el.sampleChipStatus.hidden = false;
    return true;
  }

  /**
   * Run live conformance self-checks against this partner site's manifest, network, links,
   * discovery, and bridge files (no AI key needed).
   *
   * :param fetchFn: Optional fetch override for tests.
   * :return: Conformance report.
   */
  async runConformanceCheck(fetchFn = globalThis.fetch) {
    this.el.selfCheckBtn.disabled = true;
    this.el.selfCheckBtn.textContent = "Checking artifacts…";
    this.el.selfCheckSummary.textContent = "Fetching agent-manifest.json, tool_library.network.json, links.json, and bridge files…";
    this.el.selfCheckSummary.className = "self-check-summary";
    this.el.selfCheckSummary.hidden = false;

    try {
      const baseUrl = this.doc.URL || (typeof location !== "undefined" ? location.href : "http://localhost:8081/");
      const report = await LibraryConformanceChecker.runPartner(baseUrl, fetchFn);
      this.renderConformanceReport(report);
      return report;
    } finally {
      this.el.selfCheckBtn.disabled = false;
      this.el.selfCheckBtn.textContent = "Run conformance self-check";
    }
  }

  renderConformanceReport(report) {
    this.el.selfCheckSummary.className = report.ok ? "self-check-summary pass" : "self-check-summary fail";
    this.el.selfCheckSummary.textContent = report.ok
      ? `PASS: ${report.passed} of ${report.total} live partner checks succeeded from this origin.`
      : `ISSUES FOUND: ${report.passed} of ${report.total} checks passed. Review failed items below.`;
    this.el.selfCheckSummary.hidden = false;

    const rows = [];
    for (const item of report.checks) {
      const li = this.doc.createElement("li");
      li.className = item.pass ? "check-row pass" : "check-row fail";

      const badge = this.doc.createElement("span");
      badge.className = "check-badge";
      badge.textContent = item.pass ? "PASS" : "FAIL";

      const body = this.doc.createElement("div");
      body.className = "check-body";
      const title = this.doc.createElement("strong");
      title.textContent = item.label;
      const detail = this.doc.createElement("span");
      detail.className = "check-detail";
      detail.textContent = item.detail;
      body.append(title, detail);

      li.append(badge, body);
      rows.push(li);
    }
    this.el.selfCheckResults.replaceChildren(...rows);
  }

  /**
   * Render filtered tool cards into #tool-grid using DOM nodes only.
   *
   * :param result: Result from ToolCatalog.searchTools().
   */
  renderCatalog(result) {
    if (!result.ok) {
      this.el.countBadge.textContent = result.reason;
      this.el.grid.replaceChildren();
      return;
    }
    const { count, tools } = result;
    this.el.countBadge.textContent = `${count} of ${ToolData.TOOLS.length} tools shown`;

    if (!tools.length) {
      const empty = this.doc.createElement("p");
      empty.className = "empty-state";
      empty.textContent = "No tools match those filters. Try clearing the day or category filter.";
      this.el.grid.replaceChildren(empty);
      return;
    }

    const cards = [];
    for (const tool of tools) {
      const card = this.doc.createElement("article");
      card.className = "tool-card";
      card.dataset.toolId = tool.id;

      const meta = this.doc.createElement("div");
      meta.className = "tool-card-meta";
      const cat = this.doc.createElement("span");
      cat.className = "pill";
      cat.textContent = tool.categoryLabel;
      const copies = this.doc.createElement("span");
      copies.className = "copies-tag";
      copies.textContent = `${tool.totalCopies} ${tool.totalCopies === 1 ? "copy" : "copies"} · ${tool.loanDays}-day loan`;
      meta.append(cat, copies);

      const title = this.doc.createElement("h3");
      title.textContent = tool.name;

      const desc = this.doc.createElement("p");
      desc.textContent = tool.description;

      const skills = this.doc.createElement("p");
      skills.className = "tool-skills";
      skills.textContent = `Useful for: ${tool.relatedSkills.join(", ")}`;

      const daysRow = this.doc.createElement("div");
      daysRow.className = "day-strip";
      for (const day of ToolData.DAYS) {
        const slot = tool.weeklyAvailability[day];
        const chip = this.doc.createElement("span");
        chip.className = slot.available ? "day-chip free" : "day-chip busy";
        chip.textContent = `${day}: ${slot.copiesFree}`;
        chip.setAttribute(
          "aria-label",
          `${ToolData.DAY_LABELS[day]}: ${slot.copiesFree} of ${slot.totalCopies} available`
        );
        daysRow.append(chip);
      }

      const pickup = this.doc.createElement("p");
      pickup.className = "tool-pickup";
      pickup.textContent = `${tool.deposit}. ${tool.pickupNotes}`;

      const checkBtn = this.doc.createElement("button");
      checkBtn.type = "button";
      checkBtn.className = "btn-secondary";
      checkBtn.textContent = "Check availability";
      checkBtn.addEventListener("click", () => {
        this.el.availToolSelect.value = tool.id;
        this.el.availDaySelect.value = this.el.daySelect.value || "";
        const res = ToolCatalog.checkAvailability({
          toolId: tool.id,
          day: this.el.availDaySelect.value,
        });
        this.renderAvailabilityResult(res);
        if (typeof this.el.availResult.scrollIntoView === "function") {
          this.el.availResult.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
      });

      card.append(meta, title, desc, skills, daysRow, pickup, checkBtn);
      cards.push(card);
    }
    this.el.grid.replaceChildren(...cards);
  }

  /**
   * Render one availability check result in #avail-result.
   *
   * :param res: Result from ToolCatalog.checkAvailability().
   */
  renderAvailabilityResult(res) {
    if (!res.ok) {
      const p = this.doc.createElement("p");
      p.className = "status-error";
      p.textContent = res.reason;
      this.el.availResult.replaceChildren(p);
      return;
    }
    const heading = this.doc.createElement("h3");
    heading.textContent = res.name;

    const status = this.doc.createElement("p");
    status.className = res.day && !res.available ? "avail-status busy" : "avail-status free";
    status.textContent = res.status;

    const details = this.doc.createElement("p");
    details.textContent = `${res.deposit} · ${res.loanDays}-day loan · ${res.pickupNotes}`;

    const list = this.doc.createElement("ul");
    list.className = "week-breakdown";
    for (const day of ToolData.DAYS) {
      const slot = res.weeklyAvailability[day];
      const item = this.doc.createElement("li");
      item.textContent = `${ToolData.DAY_LABELS[day]}: ${slot.copiesFree} of ${slot.totalCopies} free`;
      list.append(item);
    }

    this.el.availResult.replaceChildren(heading, status, details, list);
  }

  /**
   * Read the current public catalog state and page facts. Changes nothing.
   *
   * :return: Plain JSON object.
   */
  readState() {
    return Object.assign(ToolLibraryPage.siteState(), {
      pageFacts: ToolLibraryPage.factsIn(this.doc),
    });
  }

  /**
   * Search tools without changing the page's visible filter state.
   *
   * :param args: { query, category, day }.
   * :return: Plain JSON search result.
   */
  searchTools(args) {
    return ToolCatalog.searchTools(args);
  }

  /**
   * Check tool availability without changing the page's visible panel.
   *
   * :param args: { toolId, day }.
   * :return: Plain JSON availability result.
   */
  checkAvailability(args) {
    return ToolCatalog.checkAvailability(args);
  }
}
