// Pure search and availability rules for Community Tool Library.
// No DOM access so the page UI, site-actions.js, and bridge/bridge-actions.js share one source of truth.
import { ToolData } from "./tool-data.js";

export class ToolCatalog {
  /**
   * Return all real tool ids for inputSchema enums.
   *
   * :return: List of tool id strings.
   */
  static catalogIds() {
    return ToolData.TOOLS.map((tool) => tool.id);
  }

  /**
   * Build the weekly availability map for one tool.
   *
   * :param tool: A ToolData.TOOLS entry.
   * :return: Plain object mapping Mon..Sun to { totalCopies, reserved, copiesFree, available }.
   */
  static weeklyAvailability(tool) {
    const schedule = {};
    for (const day of ToolData.DAYS) {
      const reserved = Number((tool.reservedByDay || {})[day] || 0);
      const copiesFree = Math.max(0, tool.totalCopies - reserved);
      schedule[day] = {
        totalCopies: tool.totalCopies,
        reserved: reserved,
        copiesFree: copiesFree,
        available: copiesFree > 0,
      };
    }
    return schedule;
  }

  /**
   * Convert one tool into plain JSON summary data.
   *
   * :param tool: A ToolData.TOOLS entry.
   * :return: Plain JSON copy.
   */
  static serializeTool(tool) {
    const weekly = ToolCatalog.weeklyAvailability(tool);
    const availableDays = ToolData.DAYS.filter((day) => weekly[day].available);
    return {
      id: tool.id,
      name: tool.name,
      category: tool.category,
      categoryLabel: ToolData.CATEGORY_LABELS[tool.category] || tool.category,
      description: tool.description,
      relatedSkills: tool.relatedSkills.slice(),
      deposit: tool.deposit,
      loanDays: tool.loanDays,
      pickupNotes: tool.pickupNotes,
      totalCopies: tool.totalCopies,
      availableDays: availableDays,
      weeklyAvailability: weekly,
    };
  }

  /**
   * Return plain JSON copies of every tool in the catalog.
   *
   * :return: Array of serialized tools.
   */
  static listTools() {
    return ToolData.TOOLS.map((tool) => ToolCatalog.serializeTool(tool));
  }

  /**
   * Search tools by optional text query, category, and day availability.
   *
   * :param args: Object with optional query, category and day.
   * :return: { ok: true, filters, count, tools } or { ok: false, reason, field }.
   */
  static searchTools(args = {}) {
    const rawQuery = typeof args.query === "string" ? args.query.trim() : "";
    const rawCategory = typeof args.category === "string" ? args.category.trim().toLowerCase() : "";
    const rawDay = typeof args.day === "string" ? args.day.trim() : "";

    if (rawCategory && !ToolData.CATEGORIES.includes(rawCategory)) {
      return {
        ok: false,
        field: "category",
        reason: `Unknown category "${rawCategory}". Choose one of: ${ToolData.CATEGORIES.join(", ")}.`,
      };
    }
    if (rawDay && !ToolData.DAYS.includes(rawDay)) {
      return {
        ok: false,
        field: "day",
        reason: `Unknown day "${rawDay}". Use one of: ${ToolData.DAYS.join(", ")}.`,
      };
    }

    const tokens = rawQuery
      ? rawQuery.toLowerCase().split(/\s+/).filter(Boolean)
      : [];

    const matches = [];
    for (const tool of ToolData.TOOLS) {
      if (rawCategory && tool.category !== rawCategory) {
        continue;
      }
      const serialized = ToolCatalog.serializeTool(tool);
      if (rawDay && !serialized.weeklyAvailability[rawDay].available) {
        continue;
      }
      if (tokens.length) {
        const haystack = [
          tool.id,
          tool.name,
          tool.category,
          ToolData.CATEGORY_LABELS[tool.category] || "",
          tool.description,
          ...tool.relatedSkills,
        ]
          .join(" ")
          .toLowerCase();
        const allMatch = tokens.every((token) => haystack.includes(token));
        if (!allMatch) {
          continue;
        }
      }
      if (rawDay) {
        serialized.selectedDay = rawDay;
        serialized.copiesFreeOnSelectedDay = serialized.weeklyAvailability[rawDay].copiesFree;
      }
      matches.push(serialized);
    }

    return {
      ok: true,
      filters: {
        query: rawQuery,
        category: rawCategory || null,
        day: rawDay || null,
      },
      count: matches.length,
      tools: matches,
    };
  }

  /**
   * Check availability for one tool across the week or on a specific day.
   *
   * :param args: Object with toolId and optional day.
   * :return: Availability object or { ok: false, reason, field }.
   */
  static checkAvailability(args = {}) {
    const toolId = typeof args.toolId === "string" ? args.toolId.trim() : "";
    const rawDay = typeof args.day === "string" ? args.day.trim() : "";

    const tool = ToolData.TOOLS.find((item) => item.id === toolId);
    if (!tool) {
      return {
        ok: false,
        field: "toolId",
        reason: `No tool with id "${toolId}" is in the catalog.`,
      };
    }
    if (rawDay && !ToolData.DAYS.includes(rawDay)) {
      return {
        ok: false,
        field: "day",
        reason: `Unknown day "${rawDay}". Use one of: ${ToolData.DAYS.join(", ")}.`,
      };
    }

    const weekly = ToolCatalog.weeklyAvailability(tool);
    const availableDays = ToolData.DAYS.filter((day) => weekly[day].available);

    if (rawDay) {
      const slot = weekly[rawDay];
      return {
        ok: true,
        toolId: tool.id,
        name: tool.name,
        category: tool.category,
        totalCopies: tool.totalCopies,
        loanDays: tool.loanDays,
        deposit: tool.deposit,
        pickupNotes: tool.pickupNotes,
        day: rawDay,
        dayLabel: ToolData.DAY_LABELS[rawDay],
        copiesFree: slot.copiesFree,
        reserved: slot.reserved,
        available: slot.available,
        status: slot.available
          ? `${slot.copiesFree} of ${tool.totalCopies} available on ${ToolData.DAY_LABELS[rawDay]}`
          : `All ${tool.totalCopies} reserved on ${ToolData.DAY_LABELS[rawDay]}`,
        availableDays: availableDays,
        weeklyAvailability: weekly,
      };
    }

    return {
      ok: true,
      toolId: tool.id,
      name: tool.name,
      category: tool.category,
      totalCopies: tool.totalCopies,
      loanDays: tool.loanDays,
      deposit: tool.deposit,
      pickupNotes: tool.pickupNotes,
      day: null,
      availableDays: availableDays,
      status: availableDays.length
        ? `Available on ${availableDays.join(", ")}`
        : "Currently reserved all week",
      weeklyAvailability: weekly,
    };
  }
}
