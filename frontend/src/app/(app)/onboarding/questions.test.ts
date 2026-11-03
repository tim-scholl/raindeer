import { describe, expect, it } from "vitest";

import { locales } from "@/i18n/locale";
import { messages } from "@/test-utils";

import {
  answerOf,
  draftOf,
  municipalities,
  parseCents,
  shown,
  visible,
  type Question,
} from "./questions";
import { catalog } from "./fixtures";

const questions = catalog.sections.flatMap((section) => section.questions);
const question = (id: string) => questions.find((q) => q.id === id)!;

describe("the catalog's texts", () => {
  it.each(locales)("has every question and code in %s", (locale) => {
    const texts: Record<
      string,
      { text?: string; codes?: Record<string, string> }
    > = messages[locale].onboarding.questions;
    const missing = questions.flatMap((q) => [
      ...(texts[q.id]?.text ? [] : [q.id]),
      ...(q.codes ?? [])
        .filter((code) => !texts[q.id]?.codes?.[code])
        .map((code) => `${q.id}.${code}`),
    ]);
    expect(missing).toEqual([]);
  });

  it("has no text for a question the catalog lacks", () => {
    expect(Object.keys(messages.en.onboarding.questions).sort()).toEqual(
      questions.map((q) => q.id).sort(),
    );
  });
});

describe("shown", () => {
  const rent = question("housing_rent");
  const expenseAmount = question("expenses_amount");

  it("asks a question without a rule", () => {
    expect(shown(question("household_adults"), {})).toBe(true);
  });

  it("asks an `in` question only for one of its codes", () => {
    expect(rent.show_if).toMatchObject({ fact_key: "housing.type" });
    expect(shown(rent, {})).toBe(false);
    const type = (value: string) => ({
      "housing.type": { type: "code" as const, value },
    });
    expect(shown(rent, type("rental"))).toBe(true);
    expect(shown(rent, type("subtenant"))).toBe(true);
    expect(shown(rent, type("owner_occupied"))).toBe(false);
  });

  it("asks an `answered` question once its key has any answer", () => {
    expect(expenseAmount.show_if).toMatchObject({ answered: true });
    expect(shown(expenseAmount, {})).toBe(false);
    expect(
      shown(expenseAmount, {
        "expenses.large_recent_kind": { type: "code", value: "dental" },
      }),
    ).toBe(true);
  });

  it("lists the asked questions in catalog order", () => {
    const ids = visible(catalog, {
      "housing.type": { type: "code", value: "owner_occupied" },
    }).map((q) => q.id);
    expect(ids).not.toContain("housing_rent");
    expect(ids).not.toContain("expenses_amount");
    expect(ids.slice(0, 4)).toEqual([
      "household_adults",
      "household_children",
      "housing_type",
      "housing_utilities",
    ]);
  });
});

describe("parseCents", () => {
  it.each([
    ["850", 85000],
    ["850,5", 85050],
    ["850,50", 85050],
    ["850.05", 85005],
    ["1 200", 120000],
    ["0", 0],
    ["0,10", 10],
  ])("reads %s as %i cents", (text, cents) => {
    expect(parseCents(text)).toBe(cents);
  });

  it.each(["", "-5", "8,505", "abc", "1e3", ",5", "9".repeat(20)])(
    "refuses %j",
    (text) => {
      expect(parseCents(text)).toBeNull();
    },
  );
});

describe("answerOf and draftOf", () => {
  const cases: [string, string, unknown][] = [
    ["household_adults", "2", { type: "integer", value: 2 }],
    [
      "housing_rent",
      "850,50",
      { type: "money", value: { cents: 85050, currency: "EUR" } },
    ],
    ["benefits_yleistuki", "no", { type: "boolean", value: false }],
    ["situation_since", "2026-03-01", { type: "date", value: "2026-03-01" }],
    ["housing_type", "rental", { type: "code", value: "rental" }],
    ["housing_municipality", "837", { type: "code", value: "837" }],
  ];

  it.each(cases)("%s: %s becomes the answer and back", (id, draft, answer) => {
    const q = question(id);
    expect(answerOf(q, draft)).toEqual(answer);
    expect(draftOf(answerOf(q, draft)!)).toBe(draft);
  });

  it.each([
    ["household_adults", "1,5"],
    ["household_adults", "-1"],
    ["housing_rent", "lots"],
    ["benefits_yleistuki", "maybe"],
    ["situation_since", "1.3.2026"],
    ["housing_type", "castle"],
    ["housing_municipality", "Tampere"],
    ["housing_municipality", "999"],
    ["household_adults", "  "],
  ])("%s refuses %j", (id, draft) => {
    expect(answerOf(question(id), draft)).toBeNull();
  });

  it("knows 2026's 308 municipalities, Tampere among them", () => {
    expect(municipalities).toHaveLength(308);
    expect(municipalities.find((m) => m.code === "837")).toEqual({
      code: "837",
      fi: "Tampere",
      sv: "Tammerfors",
    });
  });

  it("refuses a period until a question asks for one", () => {
    const period = { ...question("situation_since"), value_type: "period" };
    expect(answerOf(period as Question, "2026-03-01")).toBeNull();
  });
});
