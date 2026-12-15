// Pure business logic, matching, booking, cancellation, and localStorage persistence
// for SkillSwap Commons. No DOM access so page UI, site-actions.js, and bridge share one engine.
import { CommonsCalendar, SkillData } from "./skill-data.js";

const LISTINGS_KEY = "skillswap_commons_listings_v1";
const SESSIONS_KEY = "skillswap_commons_sessions_v1";

export class CommonsStore {
  /**
   * Create a store backed by localStorage when available, or an in-memory fallback.
   *
   * :param storage: Optional Storage-like object (getItem/setItem), or null for memory-only.
   */
  constructor(storage = CommonsStore.defaultStorage()) {
    this.storage = storage;
    this.version = 0;
    this.userListings = this.loadListings();
    this.sessions = this.loadSessions();
  }

  /**
   * Detect browser localStorage safely without throwing in restricted contexts or Node.
   *
   * :return: localStorage or null.
   */
  static defaultStorage() {
    try {
      if (typeof globalThis.localStorage !== "undefined" && globalThis.localStorage !== null) {
        return globalThis.localStorage;
      }
    } catch {
      return null;
    }
    return null;
  }

  loadArray(key) {
    if (!this.storage) {
      return [];
    }
    try {
      const raw = this.storage.getItem(key);
      if (!raw) {
        return [];
      }
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch {
      return [];
    }
  }

  /**
   * Load and sanitize neighbor-added listings from storage, discarding any malformed
   * or colliding entries so corrupted localStorage can never crash the page.
   *
   * :return: Array of valid user listing records.
   */
  loadListings() {
    const raw = this.loadArray(LISTINGS_KEY);
    const seen = new Set(SkillData.LISTINGS.map((item) => item.id));
    const valid = [];
    for (const item of raw) {
      if (!item || typeof item !== "object" || Array.isArray(item)) {
        continue;
      }
      const id = typeof item.id === "string" ? item.id.trim() : "";
      if (!id || id.length > 60 || seen.has(id)) {
        continue;
      }
      const check = this.checkAddListing(item);
      if (!check.ok) {
        continue;
      }
      seen.add(id);
      valid.push({ id, ...check.normalized });
    }
    return valid;
  }

  /**
   * Load and sanitize booked sessions from storage, discarding any malformed entries
   * so corrupted localStorage can never crash booking, cancellation, or rendering.
   *
   * :return: Array of valid session records.
   */
  loadSessions() {
    const raw = this.loadArray(SESSIONS_KEY);
    const seen = new Set();
    const valid = [];
    for (const item of raw) {
      if (!item || typeof item !== "object" || Array.isArray(item)) {
        continue;
      }
      const id = typeof item.id === "string" ? item.id.trim() : "";
      const listingId = typeof item.listingId === "string" ? item.listingId.trim() : "";
      const listingTitle = typeof item.listingTitle === "string" ? item.listingTitle.trim() : "";
      const hostName = typeof item.hostName === "string" ? item.hostName.trim() : "";
      const slot = typeof item.slot === "string" ? item.slot.trim().replace(/\s+/g, " ") : "";
      const learnerName = typeof item.learnerName === "string" ? item.learnerName.trim() : "";
      const contact = typeof item.contact === "string" ? item.contact.trim() : "";
      const status = item.status === "confirmed" || item.status === "cancelled" ? item.status : "";
      if (!id || !listingId || !listingTitle || !hostName || !slot || !learnerName || !contact || !status) {
        continue;
      }
      const upperId = id.toUpperCase();
      if (seen.has(upperId)) {
        continue;
      }
      seen.add(upperId);
      const record = {
        id: id,
        listingId: listingId,
        listingTitle: listingTitle,
        hostName: hostName,
        neighborhood: typeof item.neighborhood === "string" ? item.neighborhood : "",
        format: typeof item.format === "string" ? item.format : "",
        slot: slot,
        learnerName: learnerName,
        contact: contact,
        notes: typeof item.notes === "string" && item.notes.trim() ? item.notes.trim() : "None",
        equipmentHint: typeof item.equipmentHint === "string" && item.equipmentHint.trim() ? item.equipmentHint.trim() : null,
        status: status,
        bookedOn: typeof item.bookedOn === "string" && item.bookedOn.trim() ? item.bookedOn.trim() : CommonsCalendar.today().iso,
      };
      if (typeof item.cancelledOn === "string" && item.cancelledOn.trim()) {
        record.cancelledOn = item.cancelledOn.trim();
      }
      valid.push(record);
    }
    return valid;
  }

  saveArray(key, list) {
    if (!this.storage) {
      return;
    }
    try {
      this.storage.setItem(key, JSON.stringify(list));
    } catch {
      // Ignore storage quota errors in demo mode; in-memory state stays authoritative.
    }
  }

  /**
   * Extract the 3-letter weekday prefix from a slot such as "Sat 10:00" or "Sat".
   *
   * :param slot: Slot string.
   * :return: Weekday string or "".
   */
  static slotDay(slot) {
    const first = String(slot || "").trim().split(/\s+/)[0] || "";
    return SkillData.DAYS.includes(first) ? first : "";
  }

  /**
   * Validate a slot string: "Day HH:MM" (24h) for offers, or "Day" / "Day HH:MM" for requests.
   *
   * :param slot: Raw slot string.
   * :param requireTime: True for offer slots, false for request preferred days.
   * :return: Normalized string or null when invalid.
   */
  static normalizeSlot(slot, requireTime) {
    const trimmed = String(slot || "").trim().replace(/\s+/g, " ");
    if (!trimmed) {
      return null;
    }
    const parts = trimmed.split(" ");
    const day = parts[0];
    if (!SkillData.DAYS.includes(day)) {
      return null;
    }
    if (parts.length === 1) {
      return requireTime ? null : day;
    }
    if (parts.length !== 2) {
      return null;
    }
    const timeMatch = /^([01]\d|2[0-3]):([0-5]\d)$/.exec(parts[1]);
    if (!timeMatch) {
      return null;
    }
    return `${day} ${timeMatch[1]}:${timeMatch[2]}`;
  }

  /**
   * Check whether a specific (listingId, slot) is currently occupied by a seeded slot
   * or an active confirmed session.
   *
   * :param listingId: Listing id.
   * :param slot: Exact slot string.
   * :return: True if taken.
   */
  isSlotOccupied(listingId, slot) {
    for (const entry of SkillData.SEEDED_OCCUPIED) {
      if (entry.listingId === listingId && entry.slot === slot) {
        return true;
      }
    }
    for (const session of this.sessions) {
      if (
        session.status === "confirmed"
        && session.listingId === listingId
        && session.slot === slot
      ) {
        return true;
      }
    }
    return false;
  }

  /**
   * Serialize one listing with live openSlots and bookedSlots computed.
   *
   * :param item: Raw listing record.
   * :return: Plain JSON copy.
   */
  serializeListing(item) {
    const slots = item.slots.slice();
    const days = [];
    for (const slot of slots) {
      const day = CommonsStore.slotDay(slot);
      if (day && !days.includes(day)) {
        days.push(day);
      }
    }
    const openSlots = item.kind === "offer"
      ? slots.filter((slot) => !this.isSlotOccupied(item.id, slot))
      : [];
    const bookedSlots = item.kind === "offer"
      ? slots.filter((slot) => this.isSlotOccupied(item.id, slot))
      : [];
    return {
      id: item.id,
      kind: item.kind,
      title: item.title,
      category: item.category,
      categoryLabel: SkillData.CATEGORY_LABELS[item.category] || item.category,
      level: item.level,
      levelLabel: SkillData.LEVEL_LABELS[item.level] || item.level,
      format: item.format,
      formatLabel: SkillData.FORMAT_LABELS[item.format] || item.format,
      hostName: item.hostName,
      neighborhood: item.neighborhood,
      slots: slots,
      days: days,
      openSlots: openSlots,
      bookedSlots: bookedSlots,
      description: item.description,
      tags: Array.isArray(item.tags) ? item.tags.slice() : [],
      equipmentHint: item.equipmentHint || null,
      demoSeed: Boolean(item.demoSeed),
    };
  }

  /**
   * Return plain JSON copies of all listings (seeded + neighbor-added).
   *
   * :return: Array of serialized listings.
   */
  allListings() {
    const combined = [...SkillData.LISTINGS, ...this.userListings];
    return combined.map((item) => this.serializeListing(item));
  }

  /**
   * Find one raw listing by id.
   *
   * :param listingId: Listing id.
   * :return: Raw listing or null.
   */
  findRawListing(listingId) {
    for (const item of SkillData.LISTINGS) {
      if (item.id === listingId) {
        return item;
      }
    }
    for (const item of this.userListings) {
      if (item.id === listingId) {
        return item;
      }
    }
    return null;
  }

  /**
   * Return plain JSON copies of the visitor's own sessions stored in this browser.
   *
   * :return: Array of sessions.
   */
  mySessions() {
    return this.sessions.map((session) => ({ ...session }));
  }

  /**
   * Search and filter listings. Changes nothing.
   *
   * :param args: Optional query, kind, category, level, day, format.
   * :return: { ok: true, filters, count, listings } or { ok: false, reason, field }.
   */
  searchListings(args = {}) {
    const query = typeof args.query === "string" ? args.query.trim() : "";
    const kind = typeof args.kind === "string" ? args.kind.trim().toLowerCase() : "";
    const category = typeof args.category === "string" ? args.category.trim().toLowerCase() : "";
    const level = typeof args.level === "string" ? args.level.trim().toLowerCase() : "";
    const day = typeof args.day === "string" ? args.day.trim() : "";
    const format = typeof args.format === "string" ? args.format.trim().toLowerCase() : "";

    if (kind && kind !== "offer" && kind !== "request") {
      return { ok: false, field: "kind", reason: 'Kind must be "offer" or "request".' };
    }
    if (category && !SkillData.CATEGORIES.includes(category)) {
      return { ok: false, field: "category", reason: `Unknown category "${category}".` };
    }
    if (level && !SkillData.LEVELS.includes(level)) {
      return { ok: false, field: "level", reason: `Unknown level "${level}".` };
    }
    if (day && !SkillData.DAYS.includes(day)) {
      return { ok: false, field: "day", reason: `Unknown day "${day}". Use Mon..Sun.` };
    }
    if (format && !SkillData.FORMATS.includes(format)) {
      return { ok: false, field: "format", reason: `Unknown format "${format}".` };
    }

    const tokens = query ? query.toLowerCase().split(/\s+/).filter(Boolean) : [];
    const results = [];

    for (const listing of this.allListings()) {
      if (kind && listing.kind !== kind) {
        continue;
      }
      if (category && listing.category !== category) {
        continue;
      }
      if (level && listing.level !== level) {
        continue;
      }
      if (day && !listing.days.includes(day)) {
        continue;
      }
      if (format) {
        const formatMatches = listing.format === format || listing.format === "both" || format === "both";
        if (!formatMatches) {
          continue;
        }
      }
      if (tokens.length) {
        const haystack = [
          listing.id,
          listing.title,
          listing.category,
          listing.categoryLabel,
          listing.hostName,
          listing.neighborhood,
          listing.description,
          listing.equipmentHint || "",
          ...listing.tags,
        ]
          .join(" ")
          .toLowerCase();
        if (!tokens.every((token) => haystack.includes(token))) {
          continue;
        }
      }
      results.push(listing);
    }

    return {
      ok: true,
      filters: {
        query: query,
        kind: kind || null,
        category: category || null,
        level: level || null,
        day: day || null,
        format: format || null,
      },
      count: results.length,
      listings: results,
    };
  }

  /**
   * Deterministically score and rank teacher offers for a learner's needs. Changes nothing.
   *
   * :param args: { skill, level, preferredDays, format, limit }.
   * :return: { ok: true, criteria, count, matches } or { ok: false, reason, field }.
   */
  proposeMatches(args = {}) {
    const skill = typeof args.skill === "string" ? args.skill.trim() : "";
    const level = typeof args.level === "string" ? args.level.trim().toLowerCase() : "";
    const format = typeof args.format === "string" ? args.format.trim().toLowerCase() : "any";
    const rawDays = Array.isArray(args.preferredDays) ? args.preferredDays : [];
    const limit = Number.isInteger(args.limit) ? Math.min(Math.max(args.limit, 1), 10) : 5;

    if (!skill) {
      return { ok: false, field: "skill", reason: "Tell us which skill you want to learn." };
    }
    if (level && !SkillData.LEVELS.includes(level)) {
      return { ok: false, field: "level", reason: `Level must be one of: ${SkillData.LEVELS.join(", ")}.` };
    }
    if (format && format !== "any" && !["in-person", "online"].includes(format)) {
      return { ok: false, field: "format", reason: 'Format must be "in-person", "online", or "any".' };
    }
    const preferredDays = [];
    for (const rawDay of rawDays) {
      const clean = String(rawDay || "").trim();
      if (!SkillData.DAYS.includes(clean)) {
        return { ok: false, field: "preferredDays", reason: `Unknown day "${clean}". Use Mon..Sun.` };
      }
      if (!preferredDays.includes(clean)) {
        preferredDays.push(clean);
      }
    }

    const queryLower = skill.toLowerCase();
    const stopWords = new Set(["a", "an", "and", "for", "how", "i", "in", "learn", "of", "on", "or", "the", "to", "with"]);
    const rawTokens = queryLower.split(/[^a-z0-9]+/).filter(Boolean);
    const tokens = rawTokens.filter((token) => !stopWords.has(token));
    const effectiveTokens = tokens.length ? tokens : rawTokens;
    const levelRank = { beginner: 0, intermediate: 1, advanced: 2 };

    const scored = [];
    for (const listing of this.allListings()) {
      if (listing.kind !== "offer") {
        continue;
      }

      let score = 0;
      const reasons = [];

      const titleLower = listing.title.toLowerCase();
      const tagsLower = listing.tags.map((tag) => tag.toLowerCase());
      const descLower = `${listing.category} ${listing.categoryLabel} ${listing.description}`.toLowerCase();

      let skillScore = 0;
      if (titleLower.includes(queryLower) || tagsLower.some((tag) => tag === queryLower || tag.includes(queryLower))) {
        skillScore = 50;
        reasons.push(`Direct skill match for "${skill}"`);
      } else {
        let tokenHits = 0;
        for (const token of effectiveTokens) {
          if (titleLower.includes(token) || tagsLower.some((tag) => tag.includes(token))) {
            tokenHits += 2;
          } else if (descLower.includes(token)) {
            tokenHits += 1;
          }
        }
        if (tokenHits > 0) {
          skillScore = Math.min(45, 20 + tokenHits * 8);
          reasons.push(`Covers topics related to "${skill}"`);
        }
      }

      // Skip completely unrelated listings so matches stay genuinely relevant.
      if (skillScore === 0) {
        continue;
      }
      score += skillScore;

      if (level) {
        const diff = Math.abs(levelRank[listing.level] - levelRank[level]);
        if (diff === 0) {
          score += 20;
          reasons.push(`Exact ${listing.levelLabel.toLowerCase()} level match`);
        } else if (diff === 1) {
          score += 10;
          reasons.push(`Close level fit (${listing.levelLabel})`);
        }
      } else {
        score += 10;
      }

      if (format === "any") {
        score += 10;
        reasons.push(`Format: ${listing.formatLabel}`);
      } else if (listing.format === format || listing.format === "both") {
        score += 15;
        reasons.push(`Available ${format}`);
      } else {
        reasons.push(`Offered ${listing.formatLabel.toLowerCase()} only`);
      }

      const openMatchingSlots = preferredDays.length
        ? listing.openSlots.filter((slot) => preferredDays.includes(CommonsStore.slotDay(slot)))
        : listing.openSlots.slice();

      if (preferredDays.length) {
        if (openMatchingSlots.length) {
          score += Math.min(20, 12 + (openMatchingSlots.length - 1) * 4);
          reasons.push(`Open on ${openMatchingSlots.join(", ")}`);
        } else if (listing.days.some((day) => preferredDays.includes(day))) {
          score += 4;
          reasons.push(`Meets on your preferred day, though those slots are currently booked`);
        } else if (listing.openSlots.length) {
          reasons.push(`Open on other days: ${listing.openSlots.join(", ")}`);
        }
      } else if (listing.openSlots.length) {
        score += 12;
        reasons.push(`${listing.openSlots.length} open ${listing.openSlots.length === 1 ? "slot" : "slots"}`);
      }

      if (!listing.openSlots.length) {
        score = Math.max(1, score - 15);
        reasons.push("All current slots are booked");
      }

      scored.push({
        listingId: listing.id,
        title: listing.title,
        hostName: listing.hostName,
        neighborhood: listing.neighborhood,
        category: listing.category,
        categoryLabel: listing.categoryLabel,
        level: listing.level,
        levelLabel: listing.levelLabel,
        format: listing.format,
        formatLabel: listing.formatLabel,
        score: Math.min(100, score),
        reasons: reasons,
        openSlots: listing.openSlots,
        matchingOpenSlots: openMatchingSlots,
        equipmentHint: listing.equipmentHint,
      });
    }

    scored.sort((a, b) => b.score - a.score || a.title.localeCompare(b.title));
    const top = scored.slice(0, limit);

    return {
      ok: true,
      criteria: {
        skill: skill,
        level: level || null,
        preferredDays: preferredDays,
        format: format,
      },
      count: top.length,
      matches: top,
    };
  }

  /**
   * Read-only validation for adding a new neighbor offer or learning request.
   *
   * :param args: Raw listing fields.
   * :return: { ok: true, normalized } or { ok: false, reason, field, errors }.
   */
  checkAddListing(args = {}) {
    const errors = {};
    const kind = typeof args.kind === "string" ? args.kind.trim().toLowerCase() : "offer";
    const title = typeof args.title === "string" ? args.title.trim() : "";
    const category = typeof args.category === "string" ? args.category.trim().toLowerCase() : "";
    const level = typeof args.level === "string" ? args.level.trim().toLowerCase() : "";
    const format = typeof args.format === "string" ? args.format.trim().toLowerCase() : "";
    const hostName = typeof args.hostName === "string" ? args.hostName.trim() : "";
    const neighborhood = typeof args.neighborhood === "string" ? args.neighborhood.trim() : "";
    const description = typeof args.description === "string" ? args.description.trim() : "";
    const equipmentHint = typeof args.equipmentHint === "string" ? args.equipmentHint.trim() : "";
    const rawSlots = Array.isArray(args.slots)
      ? args.slots
      : typeof args.slots === "string"
        ? args.slots.split(",")
        : [];

    if (kind !== "offer" && kind !== "request") {
      errors.kind = 'Choose "offer" or "request".';
    }
    if (title.length < 3 || title.length > 80) {
      errors.title = "Enter a skill title between 3 and 80 characters.";
    }
    if (!SkillData.CATEGORIES.includes(category)) {
      errors.category = `Choose a valid category (${SkillData.CATEGORIES.join(", ")}).`;
    }
    if (!SkillData.LEVELS.includes(level)) {
      errors.level = `Choose a valid level (${SkillData.LEVELS.join(", ")}).`;
    }
    if (!SkillData.FORMATS.includes(format)) {
      errors.format = `Choose a valid format (${SkillData.FORMATS.join(", ")}).`;
    }
    if (hostName.length < 2 || hostName.length > 50) {
      errors.hostName = "Enter a public display name between 2 and 50 characters.";
    }
    if (neighborhood.length < 2 || neighborhood.length > 60) {
      errors.neighborhood = "Enter a neighborhood or 'Online' (2–60 characters).";
    }
    if (description.length < 10 || description.length > 300) {
      errors.description = "Add a short description between 10 and 300 characters.";
    }
    if (equipmentHint.length > 100) {
      errors.equipmentHint = "Equipment note must be 100 characters or fewer.";
    }

    const requireTime = kind === "offer";
    const slots = [];
    for (const raw of rawSlots) {
      const text = String(raw || "").trim();
      if (!text) {
        continue;
      }
      const norm = CommonsStore.normalizeSlot(text, requireTime);
      if (!norm) {
        errors.slots = requireTime
          ? 'Each offer slot must look like "Sat 10:00" (Mon..Sun + 24-hour HH:MM).'
          : 'Each preferred day must use Mon..Sun (for example "Sat" or "Thu 18:00").';
        break;
      }
      if (!slots.includes(norm)) {
        slots.push(norm);
      }
    }
    if (!errors.slots && (slots.length < 1 || slots.length > 6)) {
      errors.slots = requireTime
        ? 'Provide between 1 and 6 time slots, such as "Thu 18:00".'
        : 'Provide between 1 and 6 preferred days, such as "Sat".';
    }

    const fields = Object.keys(errors);
    if (fields.length) {
      return {
        ok: false,
        field: fields[0],
        reason: Object.values(errors).join(" "),
        errors: errors,
      };
    }

    const tags = Array.from(
      new Set(
        `${title} ${category}`
          .toLowerCase()
          .split(/[^a-z0-9]+/)
          .filter((token) => token.length > 2)
      )
    );

    return {
      ok: true,
      normalized: {
        kind: kind,
        title: title,
        category: category,
        level: level,
        format: format,
        hostName: hostName,
        neighborhood: neighborhood,
        slots: slots,
        description: description,
        tags: tags,
        equipmentHint: equipmentHint || null,
        demoSeed: false,
      },
    };
  }

  /**
   * Add a neighbor offer or request listing and save to storage.
   *
   * :param args: Listing fields.
   * :return: { ok: true, listing, version } or { ok: false, reason, field, errors }.
   */
  addListing(args = {}) {
    const check = this.checkAddListing(args);
    if (!check.ok) {
      return check;
    }
    const prefix = check.normalized.kind === "offer" ? "user-offer" : "user-request";
    let seq = this.userListings.length + 1;
    let id = `${prefix}-${seq}`;
    while (this.findRawListing(id)) {
      seq += 1;
      id = `${prefix}-${seq}`;
    }
    const record = { id, ...check.normalized };
    this.userListings.push(record);
    this.version += 1;
    this.saveArray(LISTINGS_KEY, this.userListings);
    return {
      ok: true,
      listing: this.serializeListing(record),
      version: this.version,
    };
  }

  /**
   * Remove a visitor-added listing (lets the visitor undo add_listing on the page).
   *
   * :param listingId: User listing id.
   * :return: { ok: true, removedId, version } or { ok: false, reason }.
   */
  removeUserListing(listingId) {
    const index = this.userListings.findIndex((item) => item.id === listingId);
    if (index === -1) {
      return { ok: false, reason: "Only listings you added in this browser can be removed." };
    }
    const hasActiveSession = this.sessions.some(
      (session) => session.listingId === listingId && session.status === "confirmed"
    );
    if (hasActiveSession) {
      return { ok: false, reason: "Cancel any confirmed session for this listing before removing it." };
    }
    this.userListings.splice(index, 1);
    this.version += 1;
    this.saveArray(LISTINGS_KEY, this.userListings);
    return { ok: true, removedId: listingId, version: this.version };
  }

  /**
   * Read-only validation for filling the booking form draft.
   *
   * :param args: { listingId, slot, notes }.
   * :return: { ok: true, listing, slot, notes } or { ok: false, reason, field, errors }.
   */
  checkFillBookingForm(args = {}) {
    const errors = {};
    const listingId = typeof args.listingId === "string" ? args.listingId.trim() : "";
    const slot = typeof args.slot === "string" ? args.slot.trim().replace(/\s+/g, " ") : "";
    const notes = typeof args.notes === "string" ? args.notes.trim() : "";

    const raw = this.findRawListing(listingId);
    if (!raw) {
      errors.listingId = `No listing with id "${listingId}" exists.`;
    } else if (raw.kind !== "offer") {
      errors.listingId = `"${raw.title}" is a learning request, not a bookable teaching offer.`;
    }

    if (raw && raw.kind === "offer") {
      if (!slot || !raw.slots.includes(slot)) {
        errors.slot = `Choose one of the offered slots for "${raw.title}": ${raw.slots.join(", ")}.`;
      } else if (this.isSlotOccupied(raw.id, slot)) {
        errors.slot = `${slot} for "${raw.title}" is already booked. Choose another open slot.`;
      }
    }

    if (notes.length > 300) {
      errors.notes = "Session note must be 300 characters or fewer.";
    }

    const fields = Object.keys(errors);
    if (fields.length) {
      return {
        ok: false,
        field: fields[0],
        reason: Object.values(errors).join(" "),
        errors: errors,
      };
    }

    return {
      ok: true,
      listing: this.serializeListing(raw),
      slot: slot,
      notes: notes,
    };
  }

  /**
   * Read-only validation for booking a session. Called by BOTH bookSession() and site.js reviewDetails().
   *
   * :param args: { listingId, slot, learnerName, contact, notes }.
   * :return: { ok: true, listing, slot, learnerName, contact, notes } or { ok: false, reason, field, errors }.
   */
  checkBookSession(args = {}) {
    const draft = this.checkFillBookingForm(args);
    const errors = draft.ok ? {} : { ...draft.errors };

    const learnerName = typeof args.learnerName === "string" ? args.learnerName.trim() : "";
    const contact = typeof args.contact === "string" ? args.contact.trim() : "";
    const notes = typeof args.notes === "string" ? args.notes.trim() : "";

    if (learnerName.length < 2 || learnerName.length > 80) {
      errors.learnerName = "Enter your name (2 to 80 characters).";
    }

    const validEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(contact);
    const validHandle = /^@[A-Za-z0-9._-]{3,30}$/.test(contact);
    if (!contact || contact.length < 4 || contact.length > 120 || (!validEmail && !validHandle)) {
      errors.contact = "Enter a valid email address or neighborhood @handle (4 to 120 characters).";
    }

    if (notes.length > 300) {
      errors.notes = "Session note must be 300 characters or fewer.";
    }

    const fields = Object.keys(errors);
    if (fields.length) {
      return {
        ok: false,
        field: fields[0],
        reason: Object.values(errors).join(" "),
        errors: errors,
      };
    }

    return {
      ok: true,
      listing: draft.listing,
      slot: draft.slot,
      learnerName: learnerName,
      contact: contact,
      notes: notes,
    };
  }

  /**
   * Book a session after running checkBookSession(). Prevents double-booking the same slot.
   *
   * :param args: { listingId, slot, learnerName, contact, notes }.
   * :return: { ok: true, session, version } or { ok: false, reason, field, errors }.
   */
  bookSession(args = {}) {
    const check = this.checkBookSession(args);
    if (!check.ok) {
      return check;
    }

    let nextNum = 1001 + this.sessions.length;
    let id = `SC-${nextNum}`;
    while (this.sessions.some((existing) => existing.id.toUpperCase() === id)) {
      nextNum += 1;
      id = `SC-${nextNum}`;
    }
    const session = {
      id: id,
      listingId: check.listing.id,
      listingTitle: check.listing.title,
      hostName: check.listing.hostName,
      neighborhood: check.listing.neighborhood,
      format: check.listing.formatLabel,
      slot: check.slot,
      learnerName: check.learnerName,
      contact: check.contact,
      notes: check.notes || "None",
      equipmentHint: check.listing.equipmentHint,
      status: "confirmed",
      bookedOn: CommonsCalendar.today().iso,
    };

    this.sessions.push(session);
    this.version += 1;
    this.saveArray(SESSIONS_KEY, this.sessions);

    return {
      ok: true,
      session: { ...session },
      version: this.version,
    };
  }

  /**
   * Read-only validation for cancelling a session. Called by BOTH cancelSession() and site.js reviewDetails().
   *
   * :param sessionId: Session confirmation code (such as SC-1001).
   * :return: { ok: true, session } or { ok: false, reason, field }.
   */
  checkCancelSession(sessionId) {
    const clean = typeof sessionId === "string" ? sessionId.trim().toUpperCase() : "";
    if (!clean) {
      return { ok: false, field: "sessionId", reason: "Provide the session code to cancel (such as SC-1001)." };
    }
    const found = this.sessions.find((session) => session.id.toUpperCase() === clean);
    if (!found) {
      return { ok: false, field: "sessionId", reason: `No booked session with code "${clean}" was found in My sessions.` };
    }
    if (found.status === "cancelled") {
      return { ok: false, field: "sessionId", reason: `Session ${found.id} is already cancelled.` };
    }
    return {
      ok: true,
      session: { ...found },
    };
  }

  /**
   * Cancel a confirmed session after running checkCancelSession(), freeing its slot.
   *
   * :param sessionId: Session confirmation code.
   * :return: { ok: true, session, version } or { ok: false, reason, field }.
   */
  cancelSession(sessionId) {
    const check = this.checkCancelSession(sessionId);
    if (!check.ok) {
      return check;
    }
    const target = this.sessions.find((session) => session.id === check.session.id);
    target.status = "cancelled";
    target.cancelledOn = CommonsCalendar.today().iso;
    this.version += 1;
    this.saveArray(SESSIONS_KEY, this.sessions);
    return {
      ok: true,
      session: { ...target },
      version: this.version,
    };
  }
}
