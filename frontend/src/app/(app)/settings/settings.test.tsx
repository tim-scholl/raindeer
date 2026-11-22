import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { PreferencesForm } from "@/app/welcome/preferences-form";
import { AccountProvider } from "@/lib/session/account-provider";
import { readStartRecord, writeStartRecord } from "@/lib/start-record";
import { ThemeProvider } from "@/lib/theme/theme-provider";
import { renderIn, violations } from "@/test-utils";

import { Account } from "./account";
import { Settings } from "./settings";

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});
const refresh = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

const me = {
  locale: "en",
  plain_language: false,
  email_reminders: true,
  onboarding: { catalog_version: 1, missing_required: [] },
};
const CONSOLE = "http://localhost:8080/realms/raindeer/account";

function serve(
  body: unknown = { event_id: "e", replayed: false, objects: [] },
) {
  const sent: [string, unknown][] = [];
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/me") return Response.json(me);
    sent.push([path.split("/").pop()!, await request.json()]);
    return Response.json(body);
  });
  return sent;
}

describe("Settings", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    refresh.mockReset();
    document.cookie = "raindeer_locale=; max-age=0; path=/";
    document.cookie = "raindeer_theme=; max-age=0; path=/";
    delete document.documentElement.dataset.theme;
  });

  it("shows Appearance, Language and reading and the account as cards, the theme switch in the first", async () => {
    serve();
    const user = userEvent.setup();
    const { container } = renderIn(
      "en",
      <ThemeProvider initial={null}>
        <Settings consoleUrl={CONSOLE} />
      </ThemeProvider>,
    );
    expect(
      screen.getByRole("heading", { level: 1, name: "Settings" }),
    ).toBeTruthy();
    const regions = screen.getAllByRole("region");
    expect(regions.map((region) => region.getAttribute("data-slot"))).toEqual([
      "card",
      "card",
      "card",
    ]);
    const appearance = screen.getByRole("region", { name: "Appearance" });
    expect(
      screen.getByRole("region", { name: "Language and reading" }),
    ).toBeTruthy();
    expect(screen.getByRole("region", { name: "Your account" })).toBeTruthy();
    await screen.findByRole("checkbox", { name: /Email reminders/ });
    expect(await violations(container)).toEqual([]);

    // The theme is chosen in place, for this page and, by its cookie, the next.
    await user.click(within(appearance).getByRole("radio", { name: "Dark" }));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(document.cookie).toContain("raindeer_theme=dark");
  });

  it("saves the language, plain language and reminders, then re-renders in place", async () => {
    const sent = serve();
    const user = userEvent.setup();
    const { container } = renderIn("en", <PreferencesForm settings />);

    const reminders = await screen.findByRole("checkbox", {
      name: /Email reminders/,
    });
    await vi.waitFor(() => expect(reminders).toHaveProperty("checked", true));
    expect(await violations(container)).toEqual([]);

    await user.click(screen.getByRole("radio", { name: "Suomi" }));
    await user.click(reminders);
    await user.click(screen.getByRole("button", { name: "Save" }));

    await vi.waitFor(() => expect(refresh).toHaveBeenCalledOnce());
    expect(sent).toEqual([
      [
        "update_preferences",
        { locale: "fi", plain_language: false, email_reminders: false },
      ],
    ]);
    expect(document.cookie).toBe("raindeer_locale=fi");
    expect(screen.getByRole("status").textContent).toBe("Saved.");
  });

  it("downloads the case file as JSON", async () => {
    const bundle = { format_version: 1, user: { locale: "en" } };
    const sent = serve({ event_id: "e", replayed: false, bundle });
    const blobs: Blob[] = [];
    URL.createObjectURL = (blob: Blob) => (blobs.push(blob), "blob:export");
    URL.revokeObjectURL = () => {};
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        expect(this.download).toBe("raindeer-case-file.json");
        expect(this.href).toBe("blob:export");
      });
    const user = userEvent.setup();
    const { container } = renderIn("en", <Account consoleUrl={CONSOLE} />);
    expect(await violations(container)).toEqual([]);

    await user.click(
      screen.getByRole("button", { name: "Download your file" }),
    );

    await vi.waitFor(() => expect(click).toHaveBeenCalledOnce());
    expect(sent).toEqual([["export_case_file", {}]]);
    expect(blobs[0].type).toBe("application/json");
    expect(JSON.parse(await blobs[0].text())).toEqual(bundle);
  });

  it("says who is signed in, from the session (task L.2)", async () => {
    const { container } = renderIn(
      "sv",
      <AccountProvider
        account={{
          givenName: "Aino",
          name: "Aino Testi",
          email: "aino.testi@example.com",
        }}
      >
        <Account consoleUrl={CONSOLE} />
      </AccountProvider>,
    );
    expect(screen.getByText("Inloggad som Aino Testi")).toBeTruthy();
    expect(screen.getByText("aino.testi@example.com")).toBeTruthy();
    expect(await violations(container)).toEqual([]);
  });

  it("deletes the file only after the typed confirmation, then signs out", async () => {
    const sent = serve();
    const signOut = vi
      .spyOn(HTMLFormElement.prototype, "requestSubmit")
      .mockImplementation(function (this: HTMLFormElement) {
        expect(this.getAttribute("action")).toBe("/auth/logout");
        // What requestSubmit does first; jsdom doesn't navigate on a dispatched event.
        this.dispatchEvent(
          new Event("submit", { bubbles: true, cancelable: true }),
        );
      });
    // The guided start's record goes with the session, as on the menu's sign-out.
    writeStartRecord({ open: true, done: ["questions"] });
    const user = userEvent.setup();
    // As on the page: `me` is in view, and a refetch after the deletion would register again.
    renderIn(
      "fi",
      <>
        <PreferencesForm settings />
        <Account consoleUrl={CONSOLE} />
      </>,
    );
    await screen.findByRole("checkbox", { name: /Muistutukset/ });

    const remove = screen.getByRole("button", { name: "Poista tietoni" });
    const confirm = screen.getByRole("textbox", {
      name: "Vahvista kirjoittamalla POISTA",
    });
    expect(remove).toHaveProperty("disabled", true);
    await user.type(confirm, "poist");
    expect(remove).toHaveProperty("disabled", true);
    await user.type(confirm, "a");
    const meRequests = () =>
      fetchMock.mock.calls.filter(
        ([request]) => new URL(request.url).pathname === "/api/v1/me",
      ).length;
    const before = meRequests();
    await user.click(remove);
    await vi.waitFor(() => expect(signOut).toHaveBeenCalledOnce());
    expect(readStartRecord()).toBeNull();
    expect(sent).toEqual([["delete_account", { confirm: true }]]);
    expect(meRequests()).toBe(before);
    expect(
      screen
        .getByRole("link", { name: "Avaa tilinhallinta" })
        .getAttribute("href"),
    ).toBe(CONSOLE);
  });
});
