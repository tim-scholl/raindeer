import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it } from "vitest";

import type { Locale } from "@/i18n/locale";
import { ThemeProvider } from "@/lib/theme/theme-provider";
import { renderIn, violations } from "@/test-utils";

import { ThemeSwitch } from "./theme-switch";

afterEach(() => {
  document.cookie = "raindeer_theme=; path=/; max-age=0";
  delete document.documentElement.dataset.theme;
});

describe("ThemeSwitch", () => {
  it("shows the theme the server rendered", () => {
    renderIn(
      "en",
      <ThemeProvider initial="dark">
        <ThemeSwitch />
      </ThemeProvider>,
    );
    expect(
      screen.getByRole("radio", { name: "Dark" }).getAttribute("aria-checked"),
    ).toBe("true");
  });

  it("follows the system without a cookie", () => {
    renderIn(
      "en",
      <ThemeProvider initial={null}>
        <ThemeSwitch />
      </ThemeProvider>,
    );
    expect(
      screen
        .getByRole("radio", { name: "System" })
        .getAttribute("aria-checked"),
    ).toBe("true");
  });

  it("sets the cookie and the page's theme, and clears both for the system", async () => {
    renderIn(
      "en",
      <ThemeProvider initial={null}>
        <ThemeSwitch />
      </ThemeProvider>,
    );
    await userEvent.click(screen.getByRole("radio", { name: "Dark" }));
    expect(document.cookie).toContain("raindeer_theme=dark");
    expect(document.documentElement.dataset.theme).toBe("dark");

    await userEvent.click(screen.getByRole("radio", { name: "System" }));
    expect(document.cookie).not.toContain("raindeer_theme");
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });

  it.each<[Locale, string]>([
    ["fi", "Ulkoasu"],
    ["sv", "Utseende"],
    ["en", "Appearance"],
  ])("is labelled in %s, with no axe violations", async (locale, label) => {
    const { container } = renderIn(
      locale,
      <ThemeProvider initial="light">
        <ThemeSwitch />
      </ThemeProvider>,
    );
    screen.getByRole("radiogroup", { name: label });
    expect(await violations(container)).toEqual([]);
  });
});
