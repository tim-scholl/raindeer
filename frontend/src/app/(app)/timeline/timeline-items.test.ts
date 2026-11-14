import { describe, expect, it } from "vitest";

import type { components } from "@/lib/api/schema";

import {
  laneCounts,
  monthsAcross,
  position,
  splitAtToday,
  timelineItems,
} from "./timeline-items";

type S = components["schemas"];

const deadline = (
  id: string,
  due: string,
  days: number,
): S["DeadlineEntry"] => ({
  kind: "deadline",
  id,
  deadline_kind: "appeal",
  status: "tracked",
  due: { value: due, provenance: "calculated", days_remaining: days },
  source_decision_id: null,
  assumptions: [],
  next_reminder_at: null,
  actions: [],
});

const document = (id: string, received_on: string): S["DocumentEvent"] => ({
  kind: "document",
  id,
  document_type: "payslip",
  status: "reviewed",
  failure_reason: null,
  received_on,
});

const decision = (id: string, date: string): S["DecisionEvent"] => ({
  kind: "decision",
  id,
  document_id: "d",
  decision_date: { value: date, provenance: "document" },
  authority: "kela",
  benefit: "housing_allowance",
  status: "active",
});

const reply: S["DraftReplyEntry"] = {
  kind: "draft_reply",
  id: "reply",
  draft_type: "appeal",
  status: "awaiting",
  due: { value: "2026-10-05", provenance: "calculated", days_remaining: 0 },
};

const view: S["TimelineView"] = {
  today: "2026-10-05",
  entries: [
    deadline("past-deadline", "2026-09-15", -20),
    reply,
    deadline("next", "2026-10-23", 18),
  ],
  events: [decision("decision", "2026-09-15"), document("doc", "2026-10-05")],
};

describe("timeline items", () => {
  it("merges entries and events by date, an event before an entry on the same day", () => {
    expect(timelineItems(view).map((item) => item.id)).toEqual([
      "decision",
      "past-deadline",
      "doc",
      "reply",
      "next",
    ]);
  });

  it("gives each item its lane and the API's date", () => {
    expect(timelineItems(view).map((item) => [item.lane, item.date])).toEqual([
      ["decision", "2026-09-15"],
      ["deadline", "2026-09-15"],
      ["document", "2026-10-05"],
      ["reply", "2026-10-05"],
      ["deadline", "2026-10-23"],
    ]);
  });

  it("puts what is dated before today in the past, today's and later items coming", () => {
    const { past, coming } = splitAtToday(timelineItems(view), view.today);
    expect(past.map((item) => item.id)).toEqual(["decision", "past-deadline"]);
    expect(coming.map((item) => item.id)).toEqual(["doc", "reply", "next"]);
  });

  it("counts the items per lane, in the lanes' order, leaving out empty lanes", () => {
    expect(laneCounts(timelineItems(view))).toEqual([
      { lane: "deadline", count: 2 },
      { lane: "reply", count: 1 },
      { lane: "decision", count: 1 },
      { lane: "document", count: 1 },
    ]);
  });

  it("spans every month from the first item to the last, today's included", () => {
    expect(monthsAcross(timelineItems(view), "2026-10-05")).toEqual([
      "2026-09",
      "2026-10",
    ]);
    expect(monthsAcross(timelineItems(view), "2026-12-01")).toEqual([
      "2026-09",
      "2026-10",
      "2026-11",
      "2026-12",
    ]);
  });

  it("places a date across the months, the middle of its day", () => {
    const months = ["2026-09", "2026-10"];
    // 61 days in September and October.
    expect(position("2026-09-01", months)).toBeCloseTo(0.5 / 61);
    expect(position("2026-10-01", months)).toBeCloseTo(30.5 / 61);
    expect(position("2026-10-31", months)).toBeCloseTo(60.5 / 61);
  });
});
