import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { violations } from "@/test-utils";

import Page from "./page";

describe("Offline page", () => {
  it("says it's offline in every locale, each marked with its language", async () => {
    const { container } = render(await Page());
    expect(
      screen.getAllByRole("heading").map((h) => h.closest("section")!.lang),
    ).toEqual(["fi", "sv", "en"]);
    expect(
      screen.getByRole("heading", { name: "You're offline" }),
    ).toBeTruthy();
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual([
      "Yritä uudelleen",
      "Försök igen",
      "Try again",
    ]);
    // The mark once, above the three; each language on a card of its own.
    expect(
      screen.getAllByText(
        (_, element) =>
          element?.textContent === "rAIndeer" &&
          element.firstElementChild?.textContent === "AI",
      ),
    ).toHaveLength(1);
    expect(
      screen
        .getAllByRole("heading")
        .map((h) => !!h.closest("[data-slot=card]")),
    ).toEqual([true, true, true]);
    // The mark and the three cards enter in order, as on the other standalone pages (10.13b).
    expect(screen.getByRole("main").classList).toContain("motion-stagger");
    expect(await violations(container)).toEqual([]);
  });
});
