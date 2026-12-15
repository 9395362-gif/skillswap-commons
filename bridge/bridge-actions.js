// The public read actions SkillSwap Commons shares with other agent sites through its bridge.
// Runs in a hidden frame on this site's origin using a fresh memory-only CommonsStore (null storage),
// so no visitor's localStorage sessions or personal details are ever exposed to other sites.
import { CommonsPage } from "../js/commons-page.js";
import { CommonsStore } from "../js/commons-store.js";
import { SkillData } from "../js/skill-data.js";
// Parsing a page needs the runtime's Trusted Types policy where the site turns them on.
import { trustedHtml } from "../runtime/trusted-types.js";

class BridgeActions {
  /**
   * Every site on the web may read the public seeded skill listings and guidelines
   * already published on index.html. No visitor sessions or personal data are read here.
   */
  static EVERY_SITE = ["*"];

  /**
   * The home page, next to this folder.
   */
  static PAGE = new URL("../index.html", import.meta.url).href;

  /**
   * Register the shared public read actions with the bridge's registry.
   *
   * :param actions: The runtime registry facade with a register(definition) method.
   */
  static registerActions(actions) {
    actions.register(BridgeActions.getStateAction());
    actions.register(BridgeActions.searchListingsAction());
    actions.register(BridgeActions.proposeMatchesAction());
  }

  static freshStore() {
    // Explicit null storage ensures the bridge never reads a visitor's localStorage sessions.
    return new CommonsStore(null);
  }

  static getStateAction() {
    return {
      name: "get_state",
      description: "Read the public SkillSwap Commons listings (offers and requests with open/booked slots and equipment hints), today's date, and the page's public guidelines, meeting spots, organizer contact and partner links. Changes nothing.",
      effect: "read",
      availability: "bridge",
      callerOrigins: BridgeActions.EVERY_SITE,
      inputSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      execute: BridgeActions.getState,
    };
  }

  static async getState() {
    const page = await BridgeActions.readPage(BridgeActions.PAGE);
    return Object.assign(CommonsPage.publicCatalogState(BridgeActions.freshStore()), {
      pageFacts: CommonsPage.factsIn(page),
    });
  }

  static searchListingsAction() {
    return {
      name: "search_listings",
      description: "Filter public neighborhood teaching offers and learning requests by optional keyword, kind, category, level, weekday, or format. Changes nothing.",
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
            description: "Optional keyword for a skill, teacher display name, or neighborhood.",
          },
          kind: {
            type: "string",
            enum: ["offer", "request"],
            description: "Optional listing type: 'offer' or 'request'.",
          },
          category: {
            type: "string",
            enum: SkillData.CATEGORIES.slice(),
            description: "Optional skill category.",
          },
          level: {
            type: "string",
            enum: SkillData.LEVELS.slice(),
            description: "Optional skill level.",
          },
          day: {
            type: "string",
            enum: SkillData.DAYS.slice(),
            description: "Optional 3-letter weekday (Mon..Sun).",
          },
          format: {
            type: "string",
            enum: SkillData.FORMATS.slice(),
            description: "Optional format: 'in-person', 'online', or 'both'.",
          },
        },
      },
      execute: BridgeActions.searchListings,
    };
  }

  static searchListings(args) {
    return BridgeActions.freshStore().searchListings(args);
  }

  static proposeMatchesAction() {
    return {
      name: "propose_matches",
      description: "Deterministically score and rank public neighborhood teaching offers for a wanted skill, optional level, preferred weekdays, and format. Changes nothing.",
      effect: "read",
      availability: "bridge",
      callerOrigins: BridgeActions.EVERY_SITE,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["skill"],
        properties: {
          skill: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "The skill the learner wants to learn.",
          },
          level: {
            type: "string",
            enum: SkillData.LEVELS.slice(),
            description: "Optional learner skill level.",
          },
          preferredDays: {
            type: "array",
            maxItems: 7,
            items: {
              type: "string",
              enum: SkillData.DAYS.slice(),
            },
            description: "Optional list of preferred weekdays (Mon..Sun).",
          },
          format: {
            type: "string",
            enum: ["any", "in-person", "online"],
            description: "Optional preferred format.",
          },
          limit: {
            type: "integer",
            minimum: 1,
            maximum: 10,
            description: "Optional maximum number of ranked matches to return.",
          },
        },
      },
      execute: BridgeActions.proposeMatches,
    };
  }

  static proposeMatches(args) {
    return BridgeActions.freshStore().proposeMatches(args);
  }

  /**
   * Fetch the home page and parse it so public HTML facts can be read as on the page.
   *
   * :param url: Page URL.
   * :return: Parsed document with resolved base URL.
   */
  static async readPage(url) {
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
