// Registers Community Tool Library operations with the agent runtime.
// agent-manifest.json loads this module through "actions.module". Only the names in
// "actions.agentTools" become model tools, called website_<name>.
// js/app.js is imported by the same URL index.html uses so there is one running page state.
import { App } from "./js/app.js";
import { ToolCatalog } from "./js/tool-catalog.js";
import { ToolData } from "./js/tool-data.js";

class SiteActions {
  /**
   * Register every Community Tool Library action with the runtime.
   *
   * :param actions: The runtime registry facade with a register(definition) method.
   */
  static registerActions(actions) {
    actions.register(SiteActions.readStateAction());
    actions.register(SiteActions.searchToolsAction());
    actions.register(SiteActions.checkAvailabilityAction());
  }

  static readStateAction() {
    return {
      name: "get_library_state",
      description: "Read the Community Tool Library catalog (tool ids, names, categories, descriptions, related skills, loan periods, deposits, pickup notes and weekly copy availability), today's date, and the page's borrowing hours, pickup address, policy and links. Changes nothing on the page. Call it before answering about hours, address, borrowing rules or general inventory, and again in each turn that needs it.",
      effect: "read",
      inputSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      execute: SiteActions.readState,
    };
  }

  static readState() {
    return App.page.readState();
  }

  static searchToolsAction() {
    return {
      name: "search_tools",
      description: "Search Community Tool Library equipment by optional keyword, category, and day of the week when at least one copy is free. Changes nothing on the page. Returns matching tools with their ids, loan days, pickup notes and weekly availability, or ok false with a reason.",
      effect: "read",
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
      execute: SiteActions.searchTools,
    };
  }

  static searchTools(args) {
    return App.page.searchTools(args);
  }

  static checkAvailabilityAction() {
    return {
      name: "check_availability",
      description: "Check copy availability, deposit, loan length and pickup notes for one tool by its toolId, for a specific weekday or across the whole week. Changes nothing on the page. Returns ok false if the toolId or day is invalid.",
      effect: "read",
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
      execute: SiteActions.checkAvailability,
    };
  }

  static checkAvailability(args) {
    return App.page.checkAvailability(args);
  }
}

export const registerActions = SiteActions.registerActions;
