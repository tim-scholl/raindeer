import { describe, expect, it } from "vitest";

import { centsText, parseCents } from "./money";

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

describe("centsText", () => {
  it.each([
    [85000, "850"],
    [85050, "850,50"],
    [85005, "850,05"],
    [10, "0,10"],
  ])("writes %i cents as %s", (cents, text) => {
    expect(centsText(cents)).toBe(text);
    expect(parseCents(text)).toBe(cents);
  });
});
