import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { renderIn, violations } from "@/test-utils";

import { PreferencesForm } from "./preferences-form";

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));

const me = {
  locale: "fi",
  plain_language: false,
  email_reminders: true,
  onboarding: { catalog_version: 1, missing_required: ["household_adults"] },
};

describe("PreferencesForm", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    document.cookie = "raindeer_locale=; max-age=0; path=/";
  });

  it("saves the language and plain language with the keyboard, then sets the locale", async () => {
    const sent: unknown[] = [];
    fetchMock.mockImplementation(async (request) => {
      if (new URL(request.url).pathname === "/api/v1/me")
        return Response.json(me);
      sent.push(await request.json());
      return Response.json({ event_id: "e", results: [] });
    });
    // jsdom can't navigate; the form's last step is a full load of /onboarding.
    vi.spyOn(console, "error").mockImplementation(() => {});
    const user = userEvent.setup();
    const { container } = renderIn("fi", <PreferencesForm />);

    // The current locale is chosen; each language is named in itself.
    expect(screen.getByRole("radio", { name: "Suomi" })).toHaveProperty(
      "checked",
      true,
    );
    expect(screen.getByText("Svenska").closest("label")?.lang).toBe("sv");
    expect(await violations(container)).toEqual([]);

    await user.tab(); // the chosen language
    await user.keyboard("{ArrowDown}"); // Svenska
    await user.tab();
    await user.keyboard(" "); // plain language on
    await user.tab();
    await user.keyboard("{Enter}");

    await vi.waitFor(() => expect(document.cookie).toBe("raindeer_locale=sv"));
    expect(sent).toEqual([{ locale: "sv", plain_language: true }]);
  });

  it("shows a refused save and keeps the locale", async () => {
    fetchMock.mockImplementation(async (request) =>
      new URL(request.url).pathname === "/api/v1/me"
        ? Response.json(me)
        : Response.json({ detail: "invalid_input" }, { status: 422 }),
    );
    const user = userEvent.setup();
    renderIn("en", <PreferencesForm />);

    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Check the details and try again.",
    );
    expect(document.cookie).toBe("");
  });
});
