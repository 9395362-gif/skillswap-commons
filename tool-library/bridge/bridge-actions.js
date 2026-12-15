// The read actions Community Tool Library shares with other agent sites through its bridge.
// bridge/agent-manifest.json loads this module in a hidden frame on this site's origin.
// Every shared read below returns purely public catalog, weekly schedule, and public page
// facts already shown on index.html (no personal data or borrower records).
import { ToolCatalog } from "../js/tool-catalog.js";
import { ToolData } from "../js/tool-data.js";
import { ToolLibraryPage } from "../js/library-page.js";
// Parsing a page needs the runtime's Trusted Types policy where the site turns them on.
import { trustedHtml } from "../runtime/trusted-types.js";

class BridgeActions {
  /**
   * Primary known caller origin (SkillSwap Commons on GitHub Pages).
   * Kept here as documentation; the public catalog reads below use EVERY_SITE ("*")
   * because they return only facts shown on the public catalog page.
   */
  static CALLERS = [
    "https://9395362-gif.github.io",
  ];

  /**
   * Every site on the web, used for reads that expose purely public catalog and schedule
   * facts shown on the page (approved in the build brief).
   */
  static EVERY_SITE = ["*"];

  /**
   * The catalog page, next to this folder.
   */
  static PAGE = new URL("../index.html", import.meta.url).href;

  /**
   * Register the shared reads with the bridge's registry.
   *
   * :param actions: The runtime registry facade with a register(definition) method.
   */
  static registerActions(actions) {
    actions.register(BridgeActions.readStateAction());
    actions.register(BridgeActions.searchToolsAction());
    actions.register(BridgeActions.checkAvailabilityAction());
  }

  static readStateAction() {
    return {
      name: "get_library_state",
      description: "Read the Community Tool Library catalog (tool ids, names, categories, descriptions, related skills, loan periods, deposits, pickup notes and weekly copy availability), today's date, and the page's borrowing hours, pickup address, policy and links. Changes nothing. Call it before answering about hours, address, borrowing rules or general inventory.",
      effect: "read",
      availability: "bridge",
      callerOrigins: BridgeActions.EVERY_SITE,
      inputSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      execute: BridgeActions.readState,
    };
  }

  static async readState() {
    const page = await BridgeActions.readPage(BridgeActions.PAGE);
    return Object.assign(ToolLibraryPage.siteState(), {
      pageFacts: ToolLibraryPage.factsIn(page),
    });
  }

  static searchToolsAction() {
    return {
      name: "search_tools",
      description: "Search Community Tool Library equipment by optional keyword, category, and day of the week when at least one copy is free. Changes nothing. Returns matching tools with their ids, loan days, pickup notes and weekly availability, or ok false with a reason.",
      effect: "read",
      availability: "bridge",
      callerOrigins: BridgeActions.EVERY_SITE,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        properties: {
          query: {
            type: "string",
            maxLength: 80,
            description: "Optional keyword for a tool or skill, such as 'sewing', 'bike stand', or 'projector'.",
          },
          category: {
            type: "string",
            enum: ToolData.CATEGORIES.slice(),
            description: "Optional category filter from website_get_library_state.",
          },
          day: {
            type: "string",
            enum: ToolData.DAYS.slice(),
            description: "Optional 3-letter weekday (Mon..Sun) to list only tools with a free copy that day.",
          },
        },
      },
      execute: BridgeActions.searchTools,
    };
  }

  static searchTools(args) {
    return ToolCatalog.searchTools(args);
  }

  static checkAvailabilityAction() {
    return {
      name: "check_availability",
      description: "Check copy availability, deposit, loan length and pickup notes for one tool by its toolId, for a specific weekday or across the whole week. Changes nothing. Returns ok false if the toolId or day is invalid.",
      effect: "read",
      availability: "bridge",
      callerOrigins: BridgeActions.EVERY_SITE,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["toolId"],
        properties: {
          toolId: {
            type: "string",
            enum: ToolCatalog.catalogIds(),
            description: "Tool id from website_search_tools or website_get_library_state.",
          },
          day: {
            type: "string",
            enum: ToolData.DAYS.slice(),
            description: "Optional 3-letter weekday (Mon..Sun). Omit to inspect the whole week.",
          },
        },
      },
      execute: BridgeActions.checkAvailability,
    };
  }

  static checkAvailability(args) {
    return ToolCatalog.checkAvailability(args);
  }

  /**
   * Fetch one of the site's pages and parse it so its public HTML facts can be read.
   *
   * :param url: The page's address.
   * :return: A promise of the parsed document, with links resolved against the page.
   */
  static async readPage(url) {
    // Check first: Node has fetch but no DOMParser, so a test never sends a real request.
    if (typeof DOMParser === "undefined") {
      throw new Error("Reading the site's page needs a browser.");
    }
    const response = await fetch(url);
    if (!response.ok) {
      throw new Error(`The site's page answered ${response.status}.`);
    }
    const page = new DOMParser().parseFromString(trustedHtml(await response.text()), "text/html");
    const base = page.createElement("base");
    base.href = url;
    page.head.prepend(base);
    return page;
  }
}

export const registerActions = BridgeActions.registerActions;
