import { describe, expect, it } from "vitest";

import { pickLocale } from "./locale";

describe("pickLocale", () => {
  it.each([
    [null, "fi"],
    ["", "fi"],
    ["de-DE,de;q=0.9", "fi"],
    ["sv-FI,sv;q=0.9,en;q=0.8", "sv"],
    ["de-DE,en-GB;q=0.8,fi;q=0.5", "en"],
    ["fi;q=0.3,en;q=0.7", "en"],
    ["en;q=0,sv;q=0.1", "sv"],
  ])("%s → %s", (header, locale) => {
    expect(pickLocale(header)).toBe(locale);
  });
});
