// Page controller for SkillSwap Commons.
// Connects the manual UI and the assistant's site actions to one shared CommonsStore.
import { CommonsCalendar, SkillData } from "./skill-data.js";
import { CommonsStore } from "./commons-store.js";
import { ConformanceChecker } from "./conformance-check.js";

export class CommonsPage {
  /**
   * Read public page-only facts (demo notice, guidelines, location, contact, partner link)
   * from either the live page document or a DOMParser document fetched by the bridge.
   *
   * :param doc: Document or parsed document.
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

    const toolLibraryLink = readLink("commons-tool-library-link");
    return {
      demoNotice: readText("commons-demo-note"),
      communityGuidelines: readText("commons-guidelines"),
      meetingSpots: readText("commons-location"),
      organizerDesk: readText("commons-contact"),
      partnerSites: {
        communityToolLibrary: toolLibraryLink,
      },
    };
  }

  /**
   * Build the public catalog snapshot that needs no live browser page or personal sessions
   * (used by bridge/bridge-actions.js so other agent sites never see localStorage sessions).
   *
   * :param store: Fresh CommonsStore with null storage.
   * :return: Plain JSON catalog state.
   */
  static publicCatalogState(store) {
    const listings = store.allListings();
    const offerCount = listings.filter((item) => item.kind === "offer").length;
    const requestCount = listings.filter((item) => item.kind === "request").length;
    return {
      today: CommonsCalendar.today(),
      categories: SkillData.CATEGORIES.map((id) => ({ id, label: SkillData.CATEGORY_LABELS[id] })),
      levels: SkillData.LEVELS.map((id) => ({ id, label: SkillData.LEVEL_LABELS[id] })),
      formats: SkillData.FORMATS.map((id) => ({ id, label: SkillData.FORMAT_LABELS[id] })),
      days: SkillData.DAYS.slice(),
      listingCount: listings.length,
      offerCount: offerCount,
      requestCount: requestCount,
      listings: listings,
    };
  }

  /**
   * Create the page controller bound to a document and store.
   *
   * :param doc: The DOM document.
   * :param store: The CommonsStore instance.
   */
  constructor(doc, store) {
    this.doc = doc;
    this.store = store;
    this.el = {};
    this.bookingDraft = { listingId: "", slot: "", notes: "" };
    this.lastMatchResult = null;
  }

  /**
   * Initialize element references, populate selects, render initial views, and bind UI handlers.
   */
  start() {
    this.el = {
      // Browse & filter controls
      filterForm: this.doc.getElementById("listings-filter-form"),
      filterQuery: this.doc.getElementById("filter-query"),
      filterKind: this.doc.getElementById("filter-kind"),
      filterCategory: this.doc.getElementById("filter-category"),
      filterLevel: this.doc.getElementById("filter-level"),
      filterDay: this.doc.getElementById("filter-day"),
      filterReset: this.doc.getElementById("filter-reset"),
      listingsCount: this.doc.getElementById("listings-count"),
      listingsGrid: this.doc.getElementById("listings-grid"),

      // Find my match controls
      matchForm: this.doc.getElementById("match-form"),
      matchSkill: this.doc.getElementById("match-skill"),
      matchLevel: this.doc.getElementById("match-level"),
      matchFormat: this.doc.getElementById("match-format"),
      matchDaysBox: this.doc.getElementById("match-days"),
      matchError: this.doc.getElementById("match-error"),
      matchResults: this.doc.getElementById("match-results"),

      // Booking controls
      bookingForm: this.doc.getElementById("booking-form"),
      bookListing: this.doc.getElementById("book-listing"),
      bookSlot: this.doc.getElementById("book-slot"),
      bookName: this.doc.getElementById("book-name"),
      bookContact: this.doc.getElementById("book-contact"),
      bookNotes: this.doc.getElementById("book-notes"),
      bookingError: this.doc.getElementById("booking-error"),
      bookingStatus: this.doc.getElementById("booking-status"),

      // My sessions controls
      sessionsCount: this.doc.getElementById("sessions-count"),
      sessionsError: this.doc.getElementById("sessions-error"),
      sessionsStatus: this.doc.getElementById("sessions-status"),
      sessionsList: this.doc.getElementById("my-sessions-list"),

      // Add listing controls
      addForm: this.doc.getElementById("add-listing-form"),
      addKind: this.doc.getElementById("add-kind"),
      addTitle: this.doc.getElementById("add-title"),
      addCategory: this.doc.getElementById("add-category"),
      addLevel: this.doc.getElementById("add-level"),
      addFormat: this.doc.getElementById("add-format"),
      addHost: this.doc.getElementById("add-host"),
      addNeighborhood: this.doc.getElementById("add-neighborhood"),
      addSlots: this.doc.getElementById("add-slots"),
      addDescription: this.doc.getElementById("add-description"),
      addEquipment: this.doc.getElementById("add-equipment"),
      addError: this.doc.getElementById("add-error"),
      addStatus: this.doc.getElementById("add-status"),

      // Assistant sample chips & live conformance self-check
      sampleChips: this.doc.getElementById("sample-prompts-chips"),
      sampleChipStatus: this.doc.getElementById("sample-chip-status"),
      selfCheckBtn: this.doc.getElementById("self-check-btn"),
      selfCheckSummary: this.doc.getElementById("self-check-summary"),
      selfCheckResults: this.doc.getElementById("self-check-results"),
    };

    this.populateStaticSelects();
    this.populateMatchDays();
    this.refreshListingSelect();
    this.renderListings(this.store.searchListings({}));
    this.renderSessions();
    this.bindEvents();
  }

  populateStaticSelects() {
    this.el.filterKind.replaceChildren(
      new Option("Offers & requests", ""),
      new Option("Teaching offers", "offer"),
      new Option("Learning requests", "request")
    );

    this.el.filterCategory.replaceChildren(new Option("All categories", ""));
    this.el.addCategory.replaceChildren();
    for (const id of SkillData.CATEGORIES) {
      const label = SkillData.CATEGORY_LABELS[id];
      this.el.filterCategory.append(new Option(label, id));
      this.el.addCategory.append(new Option(label, id));
    }
    if (!this.el.addCategory.value) {
      this.el.addCategory.value = SkillData.CATEGORIES[0];
    }

    this.el.filterLevel.replaceChildren(new Option("All levels", ""));
    this.el.matchLevel.replaceChildren(new Option("Any level", ""));
    this.el.addLevel.replaceChildren();
    for (const id of SkillData.LEVELS) {
      const label = SkillData.LEVEL_LABELS[id];
      this.el.filterLevel.append(new Option(label, id));
      this.el.matchLevel.append(new Option(label, id));
      this.el.addLevel.append(new Option(label, id));
    }
    if (!this.el.addLevel.value) {
      this.el.addLevel.value = SkillData.LEVELS[0];
    }

    this.el.filterDay.replaceChildren(new Option("Any day", ""));
    for (const day of SkillData.DAYS) {
      this.el.filterDay.append(new Option(SkillData.DAY_LABELS[day], day));
    }

    this.el.matchFormat.replaceChildren(
      new Option("Any format", "any"),
      new Option("In-person", "in-person"),
      new Option("Online", "online")
    );
    this.el.matchFormat.value = "any";

    this.el.addKind.replaceChildren(
      new Option("Offer to teach", "offer"),
      new Option("Request to learn", "request")
    );
    this.el.addKind.value = "offer";

    this.el.addFormat.replaceChildren();
    for (const id of SkillData.FORMATS) {
      this.el.addFormat.append(new Option(SkillData.FORMAT_LABELS[id], id));
    }
    if (!this.el.addFormat.value) {
      this.el.addFormat.value = SkillData.FORMATS[0];
    }
  }

  populateMatchDays() {
    const items = [];
    for (const day of SkillData.DAYS) {
      const label = this.doc.createElement("label");
      label.className = "day-checkbox";
      const input = this.doc.createElement("input");
      input.type = "checkbox";
      input.name = "preferredDays";
      input.value = day;
      const span = this.doc.createElement("span");
      span.textContent = day;
      label.append(input, span);
      items.push(label);
    }
    this.el.matchDaysBox.replaceChildren(...items);
  }

  refreshListingSelect(preferredListingId = null, preferredSlot = null) {
    const offers = this.store.allListings().filter((item) => item.kind === "offer");
    const currentId = preferredListingId || this.el.bookListing.value || (offers[0] ? offers[0].id : "");
    this.el.bookListing.replaceChildren();
    for (const offer of offers) {
      const openText = offer.openSlots.length
        ? `${offer.openSlots.length} open`
        : "fully booked";
      this.el.bookListing.append(
        new Option(`${offer.title} — ${offer.hostName} (${openText})`, offer.id)
      );
    }
    const validId = offers.some((offer) => offer.id === currentId)
      ? currentId
      : (offers[0] ? offers[0].id : "");
    this.el.bookListing.value = validId;
    this.refreshSlotSelect(validId, preferredSlot);
  }

  refreshSlotSelect(listingId, preferredSlot = null) {
    const listing = this.store.allListings().find((item) => item.id === listingId);
    this.el.bookSlot.replaceChildren();
    if (!listing) {
      this.el.bookSlot.value = "";
      return;
    }
    for (const slot of listing.slots) {
      const taken = listing.bookedSlots.includes(slot);
      const opt = new Option(taken ? `${slot} (booked)` : `${slot} (open)`, slot);
      opt.disabled = taken;
      this.el.bookSlot.append(opt);
    }
    if (preferredSlot && listing.openSlots.includes(preferredSlot)) {
      this.el.bookSlot.value = preferredSlot;
    } else if (listing.openSlots.length) {
      this.el.bookSlot.value = listing.openSlots[0];
    } else {
      this.el.bookSlot.value = listing.slots[0] || "";
    }
  }

  bindEvents() {
    const applyFilter = (event) => {
      if (event) {
        event.preventDefault();
      }
      const res = this.store.searchListings({
        query: this.el.filterQuery.value,
        kind: this.el.filterKind.value,
        category: this.el.filterCategory.value,
        level: this.el.filterLevel.value,
        day: this.el.filterDay.value,
      });
      this.renderListings(res);
    };

    this.el.filterForm.addEventListener("submit", applyFilter);
    this.el.filterQuery.addEventListener("search", applyFilter);
    this.el.filterKind.addEventListener("change", applyFilter);
    this.el.filterCategory.addEventListener("change", applyFilter);
    this.el.filterLevel.addEventListener("change", applyFilter);
    this.el.filterDay.addEventListener("change", applyFilter);
    this.el.filterReset.addEventListener("click", () => {
      this.el.filterQuery.value = "";
      this.el.filterKind.value = "";
      this.el.filterCategory.value = "";
      this.el.filterLevel.value = "";
      this.el.filterDay.value = "";
      this.renderListings(this.store.searchListings({}));
    });

    this.el.matchForm.addEventListener("submit", (event) => {
      event.preventDefault();
      this.el.matchError.textContent = "";
      this.el.matchError.hidden = true;
      const checked = this.el.matchDaysBox.querySelectorAll("input:checked");
      const preferredDays = Array.from(checked, (box) => box.value);
      const res = this.store.proposeMatches({
        skill: this.el.matchSkill.value,
        level: this.el.matchLevel.value,
        preferredDays: preferredDays,
        format: this.el.matchFormat.value || "any",
      });
      if (!res.ok) {
        this.el.matchError.textContent = res.reason;
        this.el.matchError.hidden = false;
        this.el.matchSkill.focus();
        return;
      }
      this.lastMatchResult = res;
      this.renderMatches(res);
    });

    const bookingFields = [
      this.el.bookListing,
      this.el.bookSlot,
      this.el.bookName,
      this.el.bookContact,
      this.el.bookNotes,
    ];
    const clearBookingValidity = () => {
      for (const field of bookingFields) {
        if (field && typeof field.setCustomValidity === "function") {
          field.setCustomValidity("");
        }
      }
    };
    this.clearBookingValidity = clearBookingValidity;
    for (const field of bookingFields) {
      field.addEventListener("input", clearBookingValidity);
      field.addEventListener("change", clearBookingValidity);
    }

    this.el.bookListing.addEventListener("change", () => {
      this.refreshSlotSelect(this.el.bookListing.value);
      this.bookingDraft = {
        listingId: this.el.bookListing.value,
        slot: this.el.bookSlot.value,
        notes: this.el.bookNotes.value,
      };
    });

    this.el.bookSlot.addEventListener("change", () => {
      this.bookingDraft.slot = this.el.bookSlot.value;
    });

    this.el.bookingForm.addEventListener("submit", (event) => {
      event.preventDefault();
      clearBookingValidity();
      const res = this.bookSession({
        listingId: this.el.bookListing.value,
        slot: this.el.bookSlot.value,
        learnerName: this.el.bookName.value,
        contact: this.el.bookContact.value,
        notes: this.el.bookNotes.value,
      });
      if (!res.ok) {
        this.el.bookingError.textContent = res.reason;
        this.el.bookingError.hidden = false;
        const fieldMap = {
          listingId: this.el.bookListing,
          slot: this.el.bookSlot,
          learnerName: this.el.bookName,
          contact: this.el.bookContact,
          notes: this.el.bookNotes,
        };
        const target = fieldMap[res.field];
        if (target) {
          target.setCustomValidity(res.reason);
          target.focus();
        }
        return;
      }
      // Only manual form handlers reset fields and move focus.
      clearBookingValidity();
      this.el.bookNotes.value = "";
      this.el.bookingStatus.focus();
    });

    const addFields = [
      this.el.addKind,
      this.el.addTitle,
      this.el.addCategory,
      this.el.addLevel,
      this.el.addFormat,
      this.el.addHost,
      this.el.addNeighborhood,
      this.el.addSlots,
      this.el.addDescription,
      this.el.addEquipment,
    ];
    const clearAddValidity = () => {
      for (const field of addFields) {
        if (field && typeof field.setCustomValidity === "function") {
          field.setCustomValidity("");
        }
      }
    };
    for (const field of addFields) {
      field.addEventListener("input", clearAddValidity);
      field.addEventListener("change", clearAddValidity);
    }

    this.el.addForm.addEventListener("submit", (event) => {
      event.preventDefault();
      clearAddValidity();
      const res = this.addListing({
        kind: this.el.addKind.value,
        title: this.el.addTitle.value,
        category: this.el.addCategory.value,
        level: this.el.addLevel.value,
        format: this.el.addFormat.value,
        hostName: this.el.addHost.value,
        neighborhood: this.el.addNeighborhood.value,
        slots: this.el.addSlots.value,
        description: this.el.addDescription.value,
        equipmentHint: this.el.addEquipment.value,
      });
      if (!res.ok) {
        this.el.addError.textContent = res.reason;
        this.el.addError.hidden = false;
        const fieldMap = {
          kind: this.el.addKind,
          title: this.el.addTitle,
          category: this.el.addCategory,
          level: this.el.addLevel,
          format: this.el.addFormat,
          hostName: this.el.addHost,
          neighborhood: this.el.addNeighborhood,
          slots: this.el.addSlots,
          description: this.el.addDescription,
          equipmentHint: this.el.addEquipment,
        };
        const target = fieldMap[res.field];
        if (target) {
          target.setCustomValidity(res.reason);
          target.focus();
        }
        return;
      }
      clearAddValidity();
      this.el.addForm.reset();
      this.el.addKind.value = "offer";
      this.el.addCategory.value = SkillData.CATEGORIES[0];
      this.el.addLevel.value = SkillData.LEVELS[0];
      this.el.addFormat.value = SkillData.FORMATS[0];
      this.el.addStatus.focus();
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
   * :param query: Sample prompt text to insert.
   * :return: True if the runtime chat input was found and filled.
   */
  fillAssistantPrompt(query) {
    let input = null;
    try {
      input = this.doc.querySelector("#ns-input");
    } catch {
      input = null;
    }
    if (!input) {
      this.el.sampleChipStatus.textContent = "Assistant chat input is not ready yet—wait a moment, or use the page forms above.";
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
   * Run live in-browser conformance checks against public manifest, network, links,
   * discovery, and bridge files (no LLM key required) and render PASS/FAIL rows.
   *
   * :param fetchFn: Optional fetch override for tests.
   * :return: Conformance result summary.
   */
  async runConformanceCheck(fetchFn = globalThis.fetch) {
    this.el.selfCheckBtn.disabled = true;
    this.el.selfCheckBtn.textContent = "Checking artifacts…";
    this.el.selfCheckSummary.textContent = "Fetching agent-manifest.json, network JSON, links.json, and bridge files…";
    this.el.selfCheckSummary.className = "self-check-summary";
    this.el.selfCheckSummary.hidden = false;

    try {
      const baseUrl = this.doc.URL || (typeof location !== "undefined" ? location.href : "http://127.0.0.1:8080/");
      const report = await ConformanceChecker.runMain(baseUrl, fetchFn);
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
      ? `PASS: ${report.passed} of ${report.total} live MVP Profile 0.3 checks succeeded from this origin.`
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

  renderListings(result) {
    if (!result.ok) {
      this.el.listingsCount.textContent = result.reason;
      this.el.listingsGrid.replaceChildren();
      return;
    }
    const allCount = this.store.allListings().length;
    const offersShown = result.listings.filter((item) => item.kind === "offer").length;
    const reqsShown = result.listings.filter((item) => item.kind === "request").length;
    this.el.listingsCount.textContent = `${result.count} of ${allCount} listings (${offersShown} offers, ${reqsShown} requests)`;

    if (!result.listings.length) {
      const empty = this.doc.createElement("p");
      empty.className = "empty-state";
      empty.textContent = "No neighborhood listings match those filters yet. Try resetting filters or posting your own skill below.";
      this.el.listingsGrid.replaceChildren(empty);
      return;
    }

    const cards = [];
    for (const listing of result.listings) {
      const card = this.doc.createElement("article");
      card.className = `listing-card ${listing.kind}`;
      card.dataset.listingId = listing.id;

      const topRow = this.doc.createElement("div");
      topRow.className = "card-badges";
      const kindBadge = this.doc.createElement("span");
      kindBadge.className = listing.kind === "offer" ? "badge offer-badge" : "badge request-badge";
      kindBadge.textContent = listing.kind === "offer" ? "Teaching offer" : "Learning request";
      const levelBadge = this.doc.createElement("span");
      levelBadge.className = "badge neutral-badge";
      levelBadge.textContent = listing.levelLabel;
      const catBadge = this.doc.createElement("span");
      catBadge.className = "badge neutral-badge";
      catBadge.textContent = listing.categoryLabel;
      topRow.append(kindBadge, catBadge, levelBadge);

      const title = this.doc.createElement("h3");
      title.textContent = listing.title;

      const byline = this.doc.createElement("p");
      byline.className = "card-byline";
      byline.textContent = `${listing.hostName} · ${listing.neighborhood} · ${listing.formatLabel}`;

      const desc = this.doc.createElement("p");
      desc.className = "card-desc";
      desc.textContent = listing.description;

      const slotsWrap = this.doc.createElement("div");
      slotsWrap.className = "slot-chips";
      for (const slot of listing.slots) {
        const chip = this.doc.createElement("span");
        const booked = listing.kind === "offer" && listing.bookedSlots.includes(slot);
        chip.className = booked ? "slot-chip booked" : "slot-chip open";
        chip.textContent = booked ? `${slot} (booked)` : slot;
        slotsWrap.append(chip);
      }

      card.append(topRow, title, byline, desc, slotsWrap);

      if (listing.equipmentHint) {
        const gear = this.doc.createElement("p");
        gear.className = "gear-hint";
        gear.textContent = `Gear tip: ${listing.equipmentHint}`;
        card.append(gear);
      }

      const actionsRow = this.doc.createElement("div");
      actionsRow.className = "card-actions";
      if (listing.kind === "offer") {
        const bookBtn = this.doc.createElement("button");
        bookBtn.type = "button";
        bookBtn.className = "btn-secondary";
        bookBtn.disabled = listing.openSlots.length === 0;
        bookBtn.textContent = listing.openSlots.length ? "Select to book" : "All slots booked";
        bookBtn.addEventListener("click", () => {
          this.fillBookingForm({
            listingId: listing.id,
            slot: listing.openSlots[0],
          });
          if (typeof this.el.bookingForm.scrollIntoView === "function") {
            this.el.bookingForm.scrollIntoView({ behavior: "smooth", block: "nearest" });
          }
          this.el.bookName.focus();
        });
        actionsRow.append(bookBtn);
      }
      if (!listing.demoSeed) {
        const removeBtn = this.doc.createElement("button");
        removeBtn.type = "button";
        removeBtn.className = "btn-danger-ghost";
        removeBtn.textContent = "Remove my listing";
        removeBtn.addEventListener("click", () => {
          const res = this.store.removeUserListing(listing.id);
          if (!res.ok) {
            this.el.addError.textContent = res.reason;
            this.el.addError.hidden = false;
            return;
          }
          this.renderListings(this.store.searchListings({}));
          this.refreshListingSelect();
        });
        actionsRow.append(removeBtn);
      }
      if (actionsRow.children.length) {
        card.append(actionsRow);
      }

      cards.push(card);
    }

    this.el.listingsGrid.replaceChildren(...cards);
  }

  renderMatches(res) {
    if (!res.matches.length) {
      const empty = this.doc.createElement("p");
      empty.className = "empty-state";
      empty.textContent = `No teacher offers matched "${res.criteria.skill}". Try broader keywords or post a learning request below.`;
      this.el.matchResults.replaceChildren(empty);
      return;
    }

    const cards = [];
    for (const match of res.matches) {
      const item = this.doc.createElement("article");
      item.className = "match-card";

      const head = this.doc.createElement("div");
      head.className = "match-head";
      const h3 = this.doc.createElement("h3");
      h3.textContent = match.title;
      const score = this.doc.createElement("span");
      score.className = "score-pill";
      score.textContent = `Match ${match.score}/100`;
      head.append(h3, score);

      const meta = this.doc.createElement("p");
      meta.className = "card-byline";
      meta.textContent = `${match.hostName} · ${match.neighborhood} · ${match.levelLabel} · ${match.formatLabel}`;

      const reasonsList = this.doc.createElement("ul");
      reasonsList.className = "match-reasons";
      for (const reason of match.reasons) {
        const li = this.doc.createElement("li");
        li.textContent = reason;
        reasonsList.append(li);
      }

      item.append(head, meta, reasonsList);

      if (match.equipmentHint) {
        const gear = this.doc.createElement("p");
        gear.className = "gear-hint";
        gear.textContent = `Equipment: ${match.equipmentHint}`;
        item.append(gear);
      }

      if (match.openSlots.length) {
        const preferredSlot = match.matchingOpenSlots[0] || match.openSlots[0];
        const btn = this.doc.createElement("button");
        btn.type = "button";
        btn.className = "btn-secondary";
        btn.textContent = `Fill booking form (${preferredSlot})`;
        btn.addEventListener("click", () => {
          const fillRes = this.fillBookingForm({
            listingId: match.listingId,
            slot: preferredSlot,
          });
          if (!fillRes.ok) {
            this.el.bookingError.textContent = fillRes.reason;
            this.el.bookingError.hidden = false;
          }
          if (typeof this.el.bookingForm.scrollIntoView === "function") {
            this.el.bookingForm.scrollIntoView({ behavior: "smooth", block: "nearest" });
          }
          this.el.bookName.focus();
        });
        item.append(btn);
      }

      cards.push(item);
    }

    this.el.matchResults.replaceChildren(...cards);
  }

  renderSessions() {
    const sessions = this.store.mySessions();
    const activeCount = sessions.filter((session) => session.status === "confirmed").length;
    this.el.sessionsCount.textContent = `${activeCount} active ${activeCount === 1 ? "session" : "sessions"}`;

    if (!sessions.length) {
      const empty = this.doc.createElement("p");
      empty.className = "empty-state";
      empty.textContent = "No sessions booked yet in this browser. Pick an open offer above or ask the assistant to schedule one.";
      this.el.sessionsList.replaceChildren(empty);
      return;
    }

    const cards = [];
    for (const session of sessions) {
      const card = this.doc.createElement("article");
      card.className = `session-card ${session.status}`;
      card.dataset.sessionId = session.id;

      const top = this.doc.createElement("div");
      top.className = "session-top";
      const code = this.doc.createElement("strong");
      code.textContent = `${session.id} · ${session.listingTitle}`;
      const statusPill = this.doc.createElement("span");
      statusPill.className = session.status === "confirmed" ? "badge offer-badge" : "badge cancelled-badge";
      statusPill.textContent = session.status === "confirmed" ? "Confirmed" : "Cancelled";
      top.append(code, statusPill);

      const details = this.doc.createElement("p");
      details.className = "card-byline";
      details.textContent = `Teacher: ${session.hostName} · Slot: ${session.slot} · ${session.format} · ${session.neighborhood}`;

      const learner = this.doc.createElement("p");
      learner.className = "card-desc";
      learner.textContent = `Learner: ${session.learnerName} (${session.contact}) · Note: ${session.notes}`;

      card.append(top, details, learner);

      if (session.status === "confirmed") {
        const cancelBtn = this.doc.createElement("button");
        cancelBtn.type = "button";
        cancelBtn.className = "btn-danger-ghost";
        cancelBtn.textContent = `Cancel ${session.id}`;
        cancelBtn.addEventListener("click", () => {
          const res = this.cancelSession(session.id);
          if (!res.ok) {
            this.el.sessionsError.textContent = res.reason;
            this.el.sessionsError.hidden = false;
            return;
          }
          this.el.sessionsStatus.focus();
        });
        card.append(cancelBtn);
      }

      cards.push(card);
    }

    this.el.sessionsList.replaceChildren(...cards);
  }

  // --- Shared operations used by BOTH page handlers and site-actions.js ---

  /**
   * Read a fresh JSON copy of the page state, catalog, current booking draft, visitor's own sessions,
   * and public HTML facts. Changes nothing.
   *
   * :return: Plain JSON state snapshot.
   */
  readState() {
    const publicPart = CommonsPage.publicCatalogState(this.store);
    return Object.assign(publicPart, {
      version: this.store.version,
      bookingDraft: {
        listingId: this.el.bookListing.value || this.bookingDraft.listingId,
        slot: this.el.bookSlot.value || this.bookingDraft.slot,
        notes: this.el.bookNotes.value || this.bookingDraft.notes,
      },
      mySessions: this.store.mySessions(),
      pageFacts: CommonsPage.factsIn(this.doc),
    });
  }

  /**
   * Filter listings without changing the page.
   *
   * :param args: Filter criteria.
   * :return: Plain JSON search result.
   */
  searchListings(args) {
    return this.store.searchListings(args);
  }

  /**
   * Score and rank teacher matches without changing the page.
   *
   * :param args: Match criteria.
   * :return: Plain JSON match result.
   */
  proposeMatches(args) {
    return this.store.proposeMatches(args);
  }

  /**
   * Prefill the booking form on the page (listing, slot, optional note) without overwriting
   * the visitor's name/contact or moving focus. Clears any old booking error.
   *
   * :param args: { listingId, slot, notes }.
   * :return: Updated draft summary or { ok: false, reason, field, errors }.
   */
  fillBookingForm(args) {
    const check = this.store.checkFillBookingForm(args);
    if (!check.ok) {
      return check;
    }
    if (typeof this.clearBookingValidity === "function") {
      this.clearBookingValidity();
    }
    this.el.bookingError.textContent = "";
    this.el.bookingError.hidden = true;
    this.refreshListingSelect(check.listing.id, check.slot);
    if (typeof args.notes === "string") {
      this.el.bookNotes.value = check.notes;
    }
    this.bookingDraft = {
      listingId: check.listing.id,
      slot: check.slot,
      notes: this.el.bookNotes.value,
    };
    this.el.bookingStatus.textContent = `Draft ready: ${check.listing.title} with ${check.listing.hostName} on ${check.slot}. Enter your name and contact to book.`;
    this.el.bookingStatus.hidden = false;
    return {
      ok: true,
      draft: {
        listingId: check.listing.id,
        title: check.listing.title,
        hostName: check.listing.hostName,
        neighborhood: check.listing.neighborhood,
        format: check.listing.formatLabel,
        slot: check.slot,
        notes: this.el.bookNotes.value,
      },
    };
  }

  /**
   * Add a new neighbor offer or request listing and update the grid & booking dropdown.
   * Does not move focus or reset user-typed form fields.
   *
   * :param args: Listing fields.
   * :return: { ok: true, listing, version } or { ok: false, reason, field, errors }.
   */
  addListing(args) {
    const res = this.store.addListing(args);
    if (!res.ok) {
      return res;
    }
    this.el.addError.textContent = "";
    this.el.addError.hidden = true;
    this.el.addStatus.textContent = `Added ${res.listing.kind}: "${res.listing.title}" by ${res.listing.hostName} (${res.listing.id}).`;
    this.el.addStatus.hidden = false;
    this.renderListings(this.store.searchListings({
      query: this.el.filterQuery.value,
      kind: this.el.filterKind.value,
      category: this.el.filterCategory.value,
      level: this.el.filterLevel.value,
      day: this.el.filterDay.value,
    }));
    this.refreshListingSelect();
    return res;
  }

  /**
   * Read-only pre-check for booking a session (used by site.js reviewDetails).
   *
   * :param args: Booking arguments.
   * :return: Validation result.
   */
  checkBookSession(args) {
    return this.store.checkBookSession(args);
  }

  /**
   * Book a session, persist it, update all visible lists, and show a confirmation banner.
   * Moves no focus and clears any earlier booking error.
   *
   * :param args: { listingId, slot, learnerName, contact, notes }.
   * :return: { ok: true, session, version } or { ok: false, reason, field, errors }.
   */
  bookSession(args) {
    const res = this.store.bookSession(args);
    if (!res.ok) {
      return res;
    }
    this.el.bookingError.textContent = "";
    this.el.bookingError.hidden = true;
    this.el.bookingStatus.textContent = `Booked ${res.session.id}: ${res.session.listingTitle} with ${res.session.hostName} on ${res.session.slot} for ${res.session.learnerName}.`;
    this.el.bookingStatus.hidden = false;
    this.renderListings(this.store.searchListings({
      query: this.el.filterQuery.value,
      kind: this.el.filterKind.value,
      category: this.el.filterCategory.value,
      level: this.el.filterLevel.value,
      day: this.el.filterDay.value,
    }));
    this.refreshListingSelect(res.session.listingId);
    this.renderSessions();
    return res;
  }

  /**
   * Read-only pre-check for cancelling a session (used by site.js reviewDetails).
   *
   * :param sessionId: Session confirmation code.
   * :return: Validation result.
   */
  checkCancelSession(sessionId) {
    return this.store.checkCancelSession(sessionId);
  }

  /**
   * Cancel a confirmed session, free its slot, update all visible lists, and show a banner.
   * Moves no focus and clears any earlier sessions error.
   *
   * :param sessionId: Session confirmation code.
   * :return: { ok: true, session, version } or { ok: false, reason, field }.
   */
  cancelSession(sessionId) {
    const res = this.store.cancelSession(sessionId);
    if (!res.ok) {
      return res;
    }
    this.el.sessionsError.textContent = "";
    this.el.sessionsError.hidden = true;
    this.el.sessionsStatus.textContent = `Cancelled ${res.session.id} (${res.session.listingTitle} on ${res.session.slot}). The slot is open again.`;
    this.el.sessionsStatus.hidden = false;
    this.renderListings(this.store.searchListings({
      query: this.el.filterQuery.value,
      kind: this.el.filterKind.value,
      category: this.el.filterCategory.value,
      level: this.el.filterLevel.value,
      day: this.el.filterDay.value,
    }));
    this.refreshListingSelect(res.session.listingId);
    this.renderSessions();
    return res;
  }
}
