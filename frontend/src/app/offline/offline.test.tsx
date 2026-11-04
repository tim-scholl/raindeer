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
    expect(await violations(container)).toEqual([]);
  });
});
