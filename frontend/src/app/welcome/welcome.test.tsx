import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderIn, violations } from "@/test-utils";

import { Welcome } from "./welcome";

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

describe("Welcome", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockImplementation(async () =>
      Response.json({
        locale: "en",
        plain_language: false,
        email_reminders: false,
        onboarding: { catalog_version: 1, missing_required: [] },
      }),
    );
  });

  it("shows the mark, the first of the setup's steps, the deal and one action", async () => {
    const { container } = renderIn("en", <Welcome />);

    expect(
      screen.getByRole("heading", { level: 1, name: "Welcome to rAIndeer" }),
    ).toBeTruthy();
    // The wordmark: live text, its "AI" a span of its own.
    expect(
      screen.getByText(
        (_, element) =>
          element?.textContent === "rAIndeer" &&
          element.firstElementChild?.textContent === "AI",
      ),
    ).toBeTruthy();
    const steps = screen.getByRole("list", { name: "Getting started" });
    expect(
      within(steps)
        .getByText("Language and reading")
        .closest("li")
        ?.getAttribute("aria-current"),
    ).toBe("step");

    const deal = screen.getByRole("list", {
      name: "Before you start, here is the deal.",
    });
    expect(within(deal).getAllByRole("listitem")).toHaveLength(3);

    // The preferences on a card named by the step; its one button the page's one action.
    const card = screen.getByRole("region", { name: "Language and reading" });
    expect(within(card).getAllByRole("radio")).toHaveLength(3);
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual([
      "Continue",
    ]);
    expect(await violations(container)).toEqual([]);
  });
});
