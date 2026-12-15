// Registers SkillSwap Commons operations with the agent runtime.
// agent-manifest.json loads this module through "actions.module". Only the names in
// "actions.agentTools" become model tools, called website_<name>.
// js/app.js is imported by the same URL index.html uses so there is one running page state.
import { App } from "./js/app.js";
import { SkillData } from "./js/skill-data.js";

class SiteActions {
  /**
   * Register every SkillSwap Commons site action with the runtime.
   *
   * :param actions: The runtime registry facade with a register(definition) method.
   */
  static registerActions(actions) {
    actions.register(SiteActions.getStateAction());
    actions.register(SiteActions.searchListingsAction());
    actions.register(SiteActions.proposeMatchesAction());
    actions.register(SiteActions.fillBookingFormAction());
    actions.register(SiteActions.addListingAction());
    actions.register(SiteActions.bookSessionAction());
    actions.register(SiteActions.cancelSessionAction());
  }

  static getStateAction() {
    return {
      name: "get_state",
      description: "Read SkillSwap Commons listings (offers and requests with open/booked slots and equipment hints), today's date, current booking form draft, the visitor's own booked sessions in My sessions, and the page's guidelines, meeting spots, organizer contact and Community Tool Library link. Changes nothing on the page. Call it again in each turn that needs live state or links.",
      effect: "read",
      inputSchema: {
        type: "object",
        properties: {},
        additionalProperties: false,
      },
      execute: SiteActions.getState,
    };
  }

  static getState() {
    return App.page.readState();
  }

  static searchListingsAction() {
    return {
      name: "search_listings",
      description: "Filter neighborhood teaching offers and learning requests by optional keyword, kind, category, level, weekday, or format. Changes nothing on the page. Returns matching listings with openSlots, bookedSlots and equipmentHint.",
      effect: "read",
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
            description: "Optional listing type: 'offer' (teaching) or 'request' (learning).",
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
      execute: SiteActions.searchListings,
    };
  }

  static searchListings(args) {
    return App.page.searchListings(args);
  }

  static proposeMatchesAction() {
    return {
      name: "propose_matches",
      description: "Deterministically score and rank neighborhood teaching offers for a learner's wanted skill, optional level, preferred weekdays, and format. Changes nothing on the page. Returns ranked matches with scores, reasons, openSlots, and equipmentHint.",
      effect: "read",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["skill"],
        properties: {
          skill: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "The skill the learner wants to learn, such as 'bike repair' or 'sewing'.",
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
            description: "Optional preferred format. Defaults to 'any'.",
          },
          limit: {
            type: "integer",
            minimum: 1,
            maximum: 10,
            description: "Optional maximum number of ranked matches to return (default 5).",
          },
        },
      },
      execute: SiteActions.proposeMatches,
    };
  }

  static proposeMatches(args) {
    return App.page.proposeMatches(args);
  }

  static fillBookingFormAction() {
    return {
      name: "fill_booking_form",
      description: "Call it only when the visitor asks to fill the booking form. Prefills the visible booking form on the page with an offer listingId, an open slot, and optional practice note, without overwriting the visitor's name or contact and without booking. Returns the updated draft, or ok false with a reason.",
      effect: "write",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["listingId", "slot"],
        properties: {
          listingId: {
            type: "string",
            minLength: 1,
            maxLength: 60,
            description: "Offer listing id from website_get_state or website_search_listings.",
          },
          slot: {
            type: "string",
            minLength: 5,
            maxLength: 20,
            description: "Exact open slot from the offer, such as 'Sat 10:00'.",
          },
          notes: {
            type: "string",
            maxLength: 300,
            description: "Optional note on what the visitor wants to practice.",
          },
        },
      },
      execute: SiteActions.fillBookingForm,
    };
  }

  static fillBookingForm(args) {
    return App.page.fillBookingForm(args);
  }

  static addListingAction() {
    return {
      name: "add_listing",
      description: "Call it only when the visitor asks to post a new skill offer or learning request. Adds the listing to the visible grid in this browser (where the visitor can remove it). Never invent slots or details; ask for missing fields first. Returns the created listing, or ok false with a reason.",
      effect: "write",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["kind", "title", "category", "level", "format", "hostName", "neighborhood", "slots", "description"],
        properties: {
          kind: {
            type: "string",
            enum: ["offer", "request"],
            description: "'offer' to teach a skill or 'request' to learn one.",
          },
          title: {
            type: "string",
            minLength: 3,
            maxLength: 80,
            description: "Short skill title the visitor gave.",
          },
          category: {
            type: "string",
            enum: SkillData.CATEGORIES.slice(),
            description: "Skill category.",
          },
          level: {
            type: "string",
            enum: SkillData.LEVELS.slice(),
            description: "Skill level.",
          },
          format: {
            type: "string",
            enum: SkillData.FORMATS.slice(),
            description: "'in-person', 'online', or 'both'.",
          },
          hostName: {
            type: "string",
            minLength: 2,
            maxLength: 50,
            description: "Public display name the visitor gave (such as 'Samira N.').",
          },
          neighborhood: {
            type: "string",
            minLength: 2,
            maxLength: 60,
            description: "Neighborhood zone or 'Online'.",
          },
          slots: {
            type: "array",
            minItems: 1,
            maxItems: 6,
            items: {
              type: "string",
              maxLength: 20,
            },
            description: "For offers: 1–6 slots as 'Day HH:MM' (e.g. 'Thu 18:00'). For requests: preferred days ('Sat').",
          },
          description: {
            type: "string",
            minLength: 10,
            maxLength: 300,
            description: "Short description of what the 60-minute session covers.",
          },
          equipmentHint: {
            type: "string",
            maxLength: 100,
            description: "Optional note on helpful equipment.",
          },
        },
      },
      execute: SiteActions.addListing,
    };
  }

  static addListing(args) {
    return App.page.addListing(args);
  }

  static bookSessionAction() {
    return {
      name: "book_session",
      description: "Book a free skill session for an open offer slot. First ask for any missing listing, slot, learner name, or contact (email or @handle). In the turn you call it, first call website_get_state and wait for its result to verify the listingId and open slot: results from earlier turns are not kept. The browser asks the visitor to confirm before booking. Refuses double-booked slots. Returns the booked session with its confirmation code.",
      effect: "irreversible",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["listingId", "slot", "learnerName", "contact"],
        properties: {
          listingId: {
            type: "string",
            minLength: 1,
            maxLength: 60,
            description: "Offer listing id from website_get_state in this turn.",
          },
          slot: {
            type: "string",
            minLength: 5,
            maxLength: 20,
            description: "Exact open slot from that offer, such as 'Sat 10:00'.",
          },
          learnerName: {
            type: "string",
            minLength: 1,
            maxLength: 80,
            description: "Learner's name as the visitor gave it.",
          },
          contact: {
            type: "string",
            minLength: 1,
            maxLength: 120,
            description: "Email address or neighborhood @handle the visitor gave.",
          },
          notes: {
            type: "string",
            maxLength: 300,
            description: "Optional note on what the learner wants to practice.",
          },
        },
      },
      execute: SiteActions.bookSession,
    };
  }

  static bookSession(args) {
    return App.page.bookSession(args);
  }

  static cancelSessionAction() {
    return {
      name: "cancel_session",
      description: "Cancel an active session in My sessions and reopen its slot. In the turn you call it, first call website_get_state and wait for its result to verify the sessionId is confirmed: results from earlier turns are not kept. The browser asks the visitor to confirm before cancelling. Returns the cancelled session receipt.",
      effect: "irreversible",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["sessionId"],
        properties: {
          sessionId: {
            type: "string",
            minLength: 1,
            maxLength: 20,
            description: "Session confirmation code from website_get_state (such as 'SC-1001').",
          },
        },
      },
      execute: SiteActions.cancelSession,
    };
  }

  static cancelSession(args) {
    return App.page.cancelSession(args.sessionId);
  }
}

export const registerActions = SiteActions.registerActions;
