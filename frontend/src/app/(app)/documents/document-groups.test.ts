import { describe, expect, it } from "vitest";

import type { components } from "@/lib/api/schema";

import {
  arrange,
  kindCounts,
  kindOf,
  needsYou,
  notRead,
} from "./document-groups";

type S = components["schemas"];

let next = 0;
function doc(overrides: Partial<S["DocumentItem"]> = {}): S["DocumentItem"] {
  next += 1;
  return {
    id: `0190a000-0000-7000-8000-${String(next).padStart(12, "0")}`,
    type: "kela_decision",
    status: "reviewed",
    mime: "application/pdf",
    pages: 2,
    received_via: "upload",
    received_at: "2026-10-05T06:00:00Z",
    created_at: "2026-10-05T06:00:00Z",
    failure_reason: null,
    delayed: false,
    actions: [],
    ...overrides,
  };
}

describe("kindOf", () => {
  it.each([
    ["kela_decision", "letters"],
    ["employment_services_letter", "letters"],
    ["incomes_register_extract", "income"],
    ["payslip", "income"],
    ["rental_agreement", "housing"],
    ["invoice", "expenses"],
    ["receipt", "expenses"],
    ["unclassified", "other"],
  ] as const)("puts a %s under %s", (type, kind) => {
    expect(kindOf(doc({ type }))).toBe(kind);
  });

  it("knows no kind for a document still being read without a type", () => {
    expect(kindOf(doc({ type: "unclassified", status: "parsing" }))).toBeNull();
    expect(kindOf(doc({ type: "payslip", status: "parsing" }))).toBe("income");
  });
});

describe("needsYou", () => {
  it("takes the documents being read, ready for review, or failed with a retry", () => {
    expect(needsYou(doc({ status: "received" }))).toBe(true);
    expect(needsYou(doc({ status: "parsing" }))).toBe(true);
    expect(needsYou(doc({ status: "extracted" }))).toBe(true);
    expect(
      needsYou(
        doc({
          status: "failed",
          failure_reason: "models_unavailable",
          actions: ["retry_document"],
        }),
      ),
    ).toBe(true);
  });

  it("leaves a reviewed document and one of a type that isn't read", () => {
    const stored = doc({
      type: "receipt",
      status: "failed",
      failure_reason: "unsupported_type",
    });
    expect(needsYou(doc({ status: "reviewed" }))).toBe(false);
    expect(needsYou(stored)).toBe(false);
    expect(notRead(stored)).toBe(true);
    expect(
      notRead(doc({ status: "failed", failure_reason: "unreadable" })),
    ).toBe(false);
  });
});

describe("arrange", () => {
  const reading = doc({ type: "unclassified", status: "parsing" });
  const review = doc({ type: "payslip", status: "extracted" });
  const decision = doc({ received_at: "2026-09-01T06:00:00Z" });
  const newerDecision = doc({ received_at: "2026-10-01T06:00:00Z" });
  const letter = doc({
    type: "employment_services_letter",
    status: "failed",
    failure_reason: "unsupported_type",
    received_at: "2026-09-15T06:00:00Z",
  });
  const payslip = doc({ type: "payslip" });
  const receipt = doc({
    type: "receipt",
    status: "failed",
    failure_reason: "unsupported_type",
  });
  const all = [
    decision,
    reading,
    receipt,
    payslip,
    newerDecision,
    review,
    letter,
  ];

  it("puts what needs the user on top and the rest in groups, each document once", () => {
    const { top, groups } = arrange(all, "all");
    expect(top).toEqual([reading, review]);
    expect(groups.map((group) => group.kind)).toEqual([
      "letters",
      "income",
      "expenses",
    ]);
    const shown = [...top, ...groups.flatMap((group) => group.documents)];
    expect(new Set(shown.map((d) => d.id)).size).toBe(all.length);
    expect(shown).toHaveLength(all.length);
  });

  it("orders newest first", () => {
    const { groups } = arrange(all, "all");
    expect(groups[0].documents).toEqual([newerDecision, letter, decision]);
  });

  it("shows no group without documents", () => {
    const { groups } = arrange([decision], "all");
    expect(groups.map((group) => group.kind)).toEqual(["letters"]);
  });

  it("shows a document being read without a type under every filter", () => {
    expect(arrange(all, "income").top).toEqual([reading, review]);
    expect(arrange(all, "letters").top).toEqual([reading]);
  });

  it("narrows both the top and the groups to one kind", () => {
    const known = all.filter((document) => document !== reading);
    expect(arrange(known, "income")).toEqual({
      top: [review],
      groups: [{ kind: "income", documents: [payslip] }],
    });
    expect(arrange(known, "housing")).toEqual({ top: [], groups: [] });
  });
});

describe("kindCounts", () => {
  it("counts each kind's documents, the ones on top included, in the groups' order", () => {
    const counts = kindCounts([
      doc({ type: "unclassified", status: "received" }),
      doc({ type: "receipt" }),
      doc({ type: "payslip", status: "extracted" }),
      doc({ type: "payslip" }),
      doc({ type: "kela_decision" }),
    ]);
    expect(counts).toEqual([
      { kind: "letters", count: 1 },
      { kind: "income", count: 2 },
      { kind: "expenses", count: 1 },
    ]);
  });
});
