import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { renderIn, violations } from "@/test-utils";

import Page from "./page";

describe("Sign-in error page", () => {
  it("shows the mark and, on a card, what happened and the way back to sign-in", async () => {
    const { container } = renderIn("en", <Page />);
    // The wordmark: live text, its "AI" a span of its own.
    expect(
      screen.getByText(
        (_, element) =>
          element?.textContent === "rAIndeer" &&
          element.firstElementChild?.textContent === "AI",
      ),
    ).toBeTruthy();
    const title = screen.getByRole("heading", {
      level: 1,
      name: "Sign-in failed",
    });
    expect(title.closest("[data-slot=card]")).not.toBeNull();
    // A plain link: the login route answers with a redirect to Keycloak.
    const retry = screen.getByRole("link", { name: "Sign in again" });
    expect(retry.getAttribute("href")).toBe("/auth/login");
    expect(retry.getAttribute("data-slot")).toBe("button");
    expect(await violations(container)).toEqual([]);
  });
});
