import { describe, expect, it } from "vitest";

import type { components } from "@/lib/api/schema";

import {
  checkInput,
  defaultDrafts,
  draftsOf,
  initialDrafts,
  monthChoices,
  requestOf,
  today,
} from "./inputs";

type S = components["schemas"];

const input = (
  rest: Partial<S["ScenarioInputView"]>,
): S["ScenarioInputView"] => ({
  name: "x",
  kind: "money",
  required: true,
  default_fact_key: null,
  minimum: null,
  maximum: null,
  min_offset: null,
  max_offset: null,
  codes: null,
  ...rest,
});

const fact = (
  key: string,
  value: S["FactItem"]["value"],
  rest: Partial<S["FactItem"]> = {},
): S["FactItem"] => ({
  id: "0190a000-0000-7000-8000-000000000001",
  key,
  category: "income",
  value,
  unit: null,
  periodic: key.startsWith("income."),
  provenance: "user",
  source_id: null,
  valid_from: null,
  valid_to: null,
  status: "confirmed",
  supersedes_id: null,
  created_at: "2026-10-01T00:00:00Z",
  updated_at: "2026-10-01T00:00:00Z",
  actions: [],
  ...rest,
});

const money = (cents: number): S["FactItem"]["value"] => ({
  type: "money",
  value: { cents, currency: "EUR" },
});

// 11 Nov 2026 in Helsinki.
const NOV = new Date("2026-11-11T12:00:00Z");

describe("the form's helpers", () => {
  it("reads today and the months on offer in Helsinki time", () => {
    // 22:30 UTC on 30 Nov is already 1 Dec in Helsinki.
    expect(today(new Date("2026-11-30T22:30:00Z"))).toBe("2026-12-01");
    expect(today(NOV)).toBe("2026-11-11");
    expect(
      monthChoices(input({ kind: "month", min_offset: 0, max_offset: 3 }), NOV),
    ).toEqual(["2026-11-01", "2026-12-01", "2027-01-01", "2027-02-01"]);
    expect(
      monthChoices(
        input({ kind: "month", min_offset: 1, max_offset: 2 }),
        new Date("2026-12-15T10:00:00Z"),
      ),
    ).toEqual(["2027-01-01", "2027-02-01"]);
  });

  it("fills defaults from the confirmed facts that apply today", () => {
    const inputs = [
      input({
        name: "rent",
        default_fact_key: "housing.rent_monthly",
        minimum: 0,
        maximum: 10000,
      }),
      input({
        name: "pay",
        default_fact_key: "income.earned_monthly_gross",
        minimum: 1,
        maximum: 20000,
      }),
      input({
        name: "adults",
        kind: "integer",
        default_fact_key: "household.adults",
        minimum: 1,
        maximum: 10,
      }),
      input({
        name: "municipality",
        kind: "municipality",
        default_fact_key: "housing.municipality",
      }),
      input({
        name: "other",
        default_fact_key: "income.other_monthly",
        minimum: 0,
        maximum: 100,
      }),
    ];
    const facts = [
      fact("housing.rent_monthly", money(78050)),
      // Not confirmed, then older ones, one that applies, and one that starts later: the newest
      // that applies wins.
      fact("income.earned_monthly_gross", money(99900), {
        status: "proposed",
        valid_from: "2026-10-01",
      }),
      fact("income.earned_monthly_gross", money(90000), {
        valid_from: "2026-09-01",
      }),
      fact("income.earned_monthly_gross", money(110000), {
        valid_from: "2026-10-01",
      }),
      fact("income.earned_monthly_gross", money(160000), {
        valid_from: "2026-12-01",
      }),
      fact("household.adults", { type: "integer", value: 2 }),
      fact("housing.municipality", { type: "code", value: "837" }),
      // 500 EUR is above the input's maximum: no default rather than an invalid one.
      fact("income.other_monthly", money(50000)),
    ];
    expect(defaultDrafts(inputs, facts, NOV)).toEqual({
      rent: "780,50",
      pay: "1100",
      adults: "2",
      municipality: "837",
    });
  });

  it("leaves a default below the input's minimum empty", () => {
    const pay = input({
      name: "pay",
      default_fact_key: "income.earned_monthly_gross",
      minimum: 1,
      maximum: 20000,
    });
    expect(
      defaultDrafts(
        [pay],
        [fact("income.earned_monthly_gross", money(0))],
        NOV,
      ),
    ).toEqual({});
  });

  it("checks each kind against the spec's limits", () => {
    const amount = input({ minimum: 1, maximum: 20000 });
    expect(checkInput(amount, "1 600,50", NOV)).toEqual({
      value: { cents: 160050, currency: "EUR" },
      error: null,
    });
    expect(checkInput(amount, "0", NOV).error).toBe("range");
    expect(checkInput(amount, "20000,01", NOV).error).toBe("range");
    expect(checkInput(amount, "abc", NOV).error).toBe("invalid");
    expect(checkInput(amount, " ", NOV).error).toBe("missing");
    expect(checkInput(input({ required: false }), "", NOV)).toEqual({
      value: null,
      error: null,
    });
    const count = input({ kind: "integer", minimum: 1, maximum: 10 });
    expect(checkInput(count, "3", NOV).value).toBe(3);
    expect(checkInput(count, "11", NOV).error).toBe("range");
    expect(checkInput(count, "2.5", NOV).error).toBe("invalid");
    const month = input({ kind: "month", min_offset: 0, max_offset: 3 });
    expect(checkInput(month, "2026-12-01", NOV).value).toBe("2026-12-01");
    expect(checkInput(month, "2027-05-01", NOV).error).toBe("invalid");
    const choice = input({ kind: "choice", codes: ["a", "b"] });
    expect(checkInput(choice, "b", NOV).value).toBe("b");
    expect(checkInput(choice, "c", NOV).error).toBe("invalid");
    const flag = input({ kind: "boolean" });
    expect(checkInput(flag, "yes", NOV).value).toBe(true);
    expect(checkInput(flag, "no", NOV).value).toBe(false);
    expect(checkInput(flag, "maybe", NOV).error).toBe("invalid");
    const place = input({ kind: "municipality" });
    expect(checkInput(place, "837", NOV).value).toBe("837");
    expect(checkInput(place, "Tampere", NOV).error).toBe("invalid");
  });

  it("builds a request only when every required input is valid", () => {
    const inputs = [
      input({ name: "pay", minimum: 1, maximum: 20000 }),
      input({ name: "moves", kind: "boolean" }),
    ];
    expect(requestOf(inputs, { pay: "1600" }, NOV)).toBeNull();
    expect(requestOf(inputs, { pay: "0", moves: "no" }, NOV)).toBeNull();
    expect(requestOf(inputs, { pay: "1600", moves: "no" }, NOV)).toEqual({
      pay: { cents: 160000, currency: "EUR" },
      moves: false,
    });
  });
});

describe("draftsOf", () => {
  const inputs = [
    input({ name: "pay", minimum: 1, maximum: 20000 }),
    input({ name: "hours", kind: "integer" }),
    input({ name: "moves", kind: "boolean" }),
    input({ name: "start", kind: "month", min_offset: 0, max_offset: 3 }),
    input({ name: "kind", kind: "choice", codes: ["a", "b"] }),
    input({ name: "place", kind: "municipality" }),
  ];

  it("writes the values of a simulation's inputs as the form's fields show them", () => {
    const taken = {
      pay: { cents: 160050, currency: "EUR" },
      hours: 3,
      moves: true,
      start: "2026-12-01",
      kind: "b",
      place: "837",
    } as const;
    const drafts = draftsOf(inputs, taken);
    expect(drafts).toEqual({
      pay: "1600,50",
      hours: "3",
      moves: "yes",
      start: "2026-12-01",
      kind: "b",
      place: "837",
    });
    // And back: what the form sends is what the simulation had.
    expect(requestOf(inputs, drafts, NOV)).toEqual(taken);
  });

  it("leaves out an input the form doesn't ask and one the simulation lacks", () => {
    expect(draftsOf(inputs, { moves: false, unknown: "x" })).toEqual({
      moves: "no",
    });
  });
});

describe("initialDrafts", () => {
  const inputs = [
    input({
      name: "pay",
      required: false,
      default_fact_key: "income.earned_monthly_gross",
      minimum: 1,
      maximum: 20000,
    }),
    input({ name: "moves", kind: "boolean" }),
  ];
  const facts = [fact("income.earned_monthly_gross", money(120000))];

  it("starts from the case file without a simulation", () => {
    expect(initialDrafts(inputs, facts, NOV)).toEqual({ pay: "1200" });
  });

  it("starts from a simulation's inputs alone, an optional one it lacks stays empty", () => {
    expect(initialDrafts(inputs, facts, NOV, { moves: "yes" })).toEqual({
      moves: "yes",
    });
  });
});
