import { describe, expect, it } from "vitest";

import { pickTheme, themeCookie } from "./theme";

describe("pickTheme", () => {
  it.each([
    ["light", "light"],
    ["dark", "dark"],
    [undefined, null],
    ["", null],
    ["system", null],
    ["blue", null],
  ])("%s → %s", (value, theme) => {
    expect(pickTheme(value)).toBe(theme);
  });
});

describe("themeCookie", () => {
  it("stores a theme for a year, for the whole site", () => {
    expect(themeCookie("dark")).toBe(
      "raindeer_theme=dark; path=/; max-age=31536000; samesite=lax",
    );
  });

  it("removes the cookie to follow the system", () => {
    expect(themeCookie("system")).toBe(
      "raindeer_theme=; path=/; max-age=0; samesite=lax",
    );
  });
});
