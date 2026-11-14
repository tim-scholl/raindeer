import { describe, expect, it } from "vitest";

import type { components } from "@/lib/api/schema";

import { fileRows, fileSummary } from "./file-rows";

type S = components["schemas"];

const id = (n: number) =>
  `019a3c10-0000-7000-8000-${String(n).padStart(12, "0")}`;

const fact = (
  n: number,
  overrides: Partial<S["FactItem"]> = {},
): S["FactItem"] => ({
  id: id(n),
  key: "housing.rent_monthly",
  category: "housing",
  value: { type: "money", value: { cents: 78000, currency: "EUR" } },
  unit: "eur_per_month",
  periodic: false,
  provenance: "user",
  source_id: null,
  valid_from: null,
  valid_to: null,
  status: "confirmed",
  supersedes_id: null,
  created_at: "2026-09-30T18:00:00Z",
  updated_at: "2026-09-30T18:00:00Z",
  actions: ["correct_fact"],
  ...overrides,
});

/** A month of earned income (TEST values). */
const earned = (
  n: number,
  month: string,
  overrides: Partial<S["FactItem"]> = {},
) =>
  fact(n, {
    key: "income.earned_monthly_gross",
    category: "income",
    periodic: true,
    provenance: "document",
    valid_from: `${month}-01`,
    valid_to: `${month}-28`,
    ...overrides,
  });

const proposed: Partial<S["FactItem"]> = {
  status: "proposed",
  actions: ["confirm_fact", "correct_fact", "dismiss_fact"],
};

const ids = (rows: ReturnType<typeof fileRows>) =>
  rows.map((row) =>
    row.kind === "value"
      ? row.fact.id
      : [row.shown.id, row.months.map((m) => m.id)],
  );

describe("fileRows", () => {
  it("gives a value a row of its own, in the API's order", () => {
    const rows = fileRows([
      fact(1, { key: "housing.type" }),
      fact(2),
      fact(3, { key: "housing.utilities_monthly" }),
    ]);
    expect(rows.map((row) => row.kind)).toEqual(["value", "value", "value"]);
    expect(ids(rows)).toEqual([id(1), id(2), id(3)]);
  });

  it("makes a key recorded month by month one row, its months newest first", () => {
    const rows = fileRows([
      earned(1, "2026-07"),
      earned(2, "2026-09"),
      earned(3, "2026-08"),
    ]);
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({
      kind: "series",
      key: "income.earned_monthly_gross",
      toCheck: false,
    });
    expect(ids(rows)).toEqual([[id(2), [id(2), id(3), id(1)]]]);
  });

  it("shows a key with one month on record as a value", () => {
    const rows = fileRows([earned(1, "2026-09", proposed)]);
    expect(rows).toEqual([
      expect.objectContaining({ kind: "value", toCheck: true }),
    ]);
  });

  it("keeps two keys recorded month by month apart", () => {
    const rows = fileRows([
      earned(1, "2026-09"),
      earned(2, "2026-09", { key: "income.other_monthly" }),
      earned(3, "2026-08"),
      earned(4, "2026-08", { key: "income.other_monthly" }),
    ]);
    expect(rows.map((row) => row.kind)).toEqual(["series", "series"]);
    expect(rows.map((row) => row.key)).toEqual([
      "income.earned_monthly_gross",
      "income.other_monthly",
    ]);
  });

  it("shows the newest month, its confirmed value over one to check", () => {
    const rows = fileRows([
      earned(1, "2026-08"),
      earned(2, "2026-09"),
      earned(3, "2026-09", proposed),
    ]);
    // The month's value to check comes first in the table, the file's value is shown.
    expect(ids(rows)).toEqual([[id(2), [id(3), id(2), id(1)]]]);
  });

  it("shows a newest month that has only a value to check", () => {
    const rows = fileRows([
      earned(1, "2026-08"),
      earned(2, "2026-09", proposed),
    ]);
    expect(ids(rows)).toEqual([[id(2), [id(2), id(1)]]]);
    expect(rows[0].toCheck).toBe(true);
  });

  it("puts the rows with a value to check first, the rest in the API's order", () => {
    const rows = fileRows([
      fact(1, { key: "housing.type" }),
      fact(2),
      fact(3, proposed),
      earned(4, "2026-08"),
      earned(5, "2026-09", proposed),
    ]);
    expect(rows.map((row) => row.toCheck)).toEqual([true, true, false, false]);
    expect(ids(rows)).toEqual([id(3), [id(5), [id(5), id(4)]], id(1), id(2)]);
  });

  it("keeps a confirmed rent and a new one to check as two rows", () => {
    // Not a series: rent holds from its start until changed.
    const rows = fileRows([
      fact(1),
      fact(2, { ...proposed, valid_from: "2026-10-01" }),
    ]);
    expect(rows.map((row) => row.kind)).toEqual(["value", "value"]);
    expect(ids(rows)).toEqual([id(2), id(1)]);
  });

  it("keys a series by its fact key, so a corrected month keeps the row", () => {
    const before = fileRows([earned(1, "2026-09"), earned(3, "2026-08")]);
    const after = fileRows([
      earned(2, "2026-09", { provenance: "user" }),
      earned(3, "2026-08"),
    ]);
    expect(before[0].id).toBe(after[0].id);
    expect(fileRows([fact(1)])[0].id).toBe(id(1));
  });
});

describe("fileSummary", () => {
  it("counts every value and month by origin, and those to check", () => {
    expect(
      fileSummary([
        fact(1),
        fact(2, { provenance: "document", ...proposed }),
        earned(3, "2026-08"),
        earned(4, "2026-09", proposed),
        fact(5, { provenance: "calculated" }),
      ]),
    ).toEqual({
      total: 5,
      toCheck: 2,
      // In the legend's order.
      origins: [
        { kind: "document", count: 3 },
        { kind: "calculated", count: 1 },
        { kind: "user", count: 1 },
      ],
    });
  });

  it("is empty for an empty file", () => {
    expect(fileSummary([])).toEqual({ total: 0, toCheck: 0, origins: [] });
  });
});
