import { readFileSync } from "node:fs";
import { join } from "node:path";

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema";
import type { SignedIn } from "@/lib/session/account";
import { AccountProvider } from "@/lib/session/account-provider";
import { readStartRecord, writeStartRecord } from "@/lib/start-record";
import { ThemeProvider } from "@/lib/theme/theme-provider";
import { messages, renderIn, violations } from "@/test-utils";

import { AppShell } from "./app-shell";
import { PageSkeleton } from "./page-skeleton";

type S = components["schemas"];

const pathname = vi.hoisted(() => ({ current: "/now" }));
vi.mock("next/navigation", () => ({ usePathname: () => pathname.current }));

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

// Aleksi's seeded view: its drafts and deadline count are set per test.
const seeded = JSON.parse(
  readFileSync(
    join(import.meta.dirname, "../../../../docs/api/examples/now-seeded.json"),
    "utf8",
  ),
) as S["NowView"];

const draft = (id: string) =>
  ({
    id,
    type: "appeal",
    status: "ready",
    updated_at: "2026-10-01T09:00:00Z",
  }) satisfies S["DraftSummary"];

const documentItem = (
  id: string,
  status: S["DocumentStatus"],
): S["DocumentItem"] => ({
  id,
  type: "payslip",
  status,
  mime: "application/pdf",
  pages: 1,
  received_via: "upload",
  received_at: "2026-10-01T09:00:00Z",
  created_at: "2026-10-01T09:00:00Z",
  failure_reason: null,
  delayed: false,
  actions: [],
});

/** `GET /v1/now` and `GET /v1/documents` answer these, as the screens query them. */
function serve(now: S["NowView"], documents: S["DocumentItem"][]) {
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/now") return Response.json(now);
    if (path === "/api/v1/documents") return Response.json({ documents });
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
}

const quiet: S["NowView"] = {
  ...seeded,
  open_deadline_count: 0,
  drafts_needing_action: [],
};
const busy: S["NowView"] = {
  ...seeded,
  open_deadline_count: 3,
  drafts_needing_action: [draft("d1"), draft("d2")],
};
const someDocuments = [
  documentItem("a", "extracted"),
  documentItem("b", "reviewed"),
  documentItem("c", "parsing"),
  documentItem("e", "failed"),
];

function renderShell(
  locale: keyof typeof messages = "en",
  account: SignedIn | null = null,
) {
  return renderIn(
    locale,
    <AccountProvider account={account}>
      <ThemeProvider initial={null}>
        <AppShell>
          <h1>TEST</h1>
        </AppShell>
      </ThemeProvider>
    </AccountProvider>,
  );
}

const aino: SignedIn = {
  givenName: "Aino",
  name: "Aino Testi",
  email: "aino.testi@example.com",
};

const nav = (locale: keyof typeof messages = "en") =>
  screen.getByRole("navigation", { name: messages[locale].shell.navLabel });

beforeEach(() => {
  pathname.current = "/now";
  fetchMock.mockReset();
  serve(quiet, []);
});

afterEach(() => {
  document.cookie = "raindeer_theme=; path=/; max-age=0";
});

describe("AppShell", () => {
  it.each(["fi", "sv", "en"] as const)(
    "renders every entry, the skip link and the main region in %s",
    async (locale) => {
      const { container } = renderShell(locale);
      const shell = messages[locale].shell;

      const links = within(nav(locale)).getAllByRole("link");
      expect(
        links.map((link) => [link.textContent, link.getAttribute("href")]),
      ).toEqual([
        [shell.nav.now, "/now"],
        [shell.nav.benefits, "/benefits"],
        [shell.nav.timeline, "/timeline"],
        [shell.nav.documents, "/documents"],
        [shell.nav.whatIf, "/what-if"],
        [shell.nav.drafts, "/drafts"],
      ]);
      expect(
        within(nav(locale)).getByRole("link", { current: "page" }).textContent,
      ).toBe(shell.nav.now);
      expect(
        screen
          .getByRole("link", { name: shell.skipToContent })
          .getAttribute("href"),
      ).toBe("#main");
      expect(screen.getByRole("main").id).toBe("main");
      expect(await violations(container)).toEqual([]);
    },
  );

  it("puts the skip link first, then the navigation, then the page", async () => {
    renderShell();
    const user = userEvent.setup();
    await user.tab();
    expect(document.activeElement).toBe(
      screen.getByRole("link", { name: "Skip to content" }),
    );
    await user.tab();
    expect(nav().contains(document.activeElement)).toBe(true);
    const skip = screen.getByRole("link", { name: "Skip to content" });
    expect(
      skip.compareDocumentPosition(nav()) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      nav().compareDocumentPosition(screen.getByRole("main")) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("counts what needs the user as the views serve it", async () => {
    serve(busy, someDocuments);
    const { container } = renderShell();
    const documents = within(nav()).getByRole("link", { name: "Documents" });
    await waitFor(() =>
      expect(documents.getAttribute("aria-describedby")).toBeTruthy(),
    );
    // Only the document waiting for the user's review counts.
    expect(documents.textContent).toBe("Documents1");
    expect(
      within(nav()).getByRole("link", {
        name: "Documents",
        description: "1 to review",
      }),
    ).toBeTruthy();
    expect(
      within(nav()).getByRole("link", {
        name: "Drafts",
        description: "2 need action",
      }),
    ).toBeTruthy();
    expect(
      within(nav()).getByRole("link", {
        name: "Timeline",
        description: "3 open deadlines",
      }),
    ).toBeTruthy();
    // No count on entries that have none to show.
    for (const name of ["Now", "Benefits", "What if"])
      expect(
        within(nav())
          .getByRole("link", { name })
          .getAttribute("aria-describedby"),
      ).toBeNull();
    expect(await violations(container)).toEqual([]);
  });

  it("shows nothing for a count of zero", async () => {
    // One document to review: once its count shows, both views have answered.
    serve(quiet, [
      documentItem("a", "extracted"),
      documentItem("b", "reviewed"),
    ]);
    renderShell();
    await waitFor(() =>
      expect(
        within(nav()).getByRole("link", {
          name: "Documents",
          description: "1 to review",
        }),
      ).toBeTruthy(),
    );
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    for (const name of ["Drafts", "Timeline"]) {
      const link = within(nav()).getByRole("link", { name });
      expect(link.getAttribute("aria-describedby")).toBeNull();
      expect(link.textContent).toBe(name);
    }
    expect(
      screen
        .getByRole("button", { name: "More" })
        .getAttribute("aria-describedby"),
    ).toBeNull();
  });

  it.each(["/settings", "/your-file"])(
    "marks Account and More as holding the current page on %s",
    (path) => {
      pathname.current = path;
      renderShell();
      expect(within(nav()).queryByRole("link", { current: "page" })).toBeNull();
      expect(
        within(nav())
          .getByRole("button", { name: "Account" })
          .getAttribute("aria-current"),
      ).toBe("page");
      expect(
        within(nav())
          .getByRole("button", { name: "More" })
          .getAttribute("aria-current"),
      ).toBe("page");
    },
  );

  it("marks neither on a page of the side bar", () => {
    renderShell();
    for (const name of ["Account", "More"])
      expect(
        within(nav())
          .getByRole("button", { name })
          .getAttribute("aria-current"),
      ).toBeNull();
  });

  it("opens the user menu with Your file, Settings, the theme and sign out", async () => {
    const { container } = renderShell();
    const account = within(nav()).getByRole("button", { name: "Account" });
    await userEvent.click(account);

    const menu = await screen.findByRole("dialog", { name: "Account" });
    expect(
      within(menu)
        .getAllByRole("link")
        .map((link) => [link.textContent, link.getAttribute("href")]),
    ).toEqual([
      ["Your file", "/your-file"],
      ["Settings", "/settings"],
    ]);
    expect(within(menu).getByRole("radiogroup", { name: "Appearance" }));
    // A form POST, so the logout route can check the Origin (ADR-0026).
    const form = within(menu)
      .getByRole("button", { name: "Sign out" })
      .closest("form");
    expect(form?.getAttribute("action")).toBe("/auth/logout");
    expect(form?.getAttribute("method")).toBe("post");
    expect(await violations(container.ownerDocument.body)).toEqual([]);

    await userEvent.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(account);
  });

  it("names the signed-in user on the menu's button and inside it (task L.2)", async () => {
    const { container } = renderShell("en", aino);
    // The visible first name is part of the button's name, after "Account".
    const account = within(nav()).getByRole("button", {
      name: "Account, Aino",
    });
    await userEvent.click(account);

    const menu = await screen.findByRole("dialog", { name: "Account" });
    expect(within(menu).getByText("Signed in as")).toBeTruthy();
    expect(within(menu).getByText("Aino Testi")).toBeTruthy();
    expect(within(menu).getByText("aino.testi@example.com")).toBeTruthy();
    expect(await violations(container.ownerDocument.body)).toEqual([]);
  });

  it("names the signed-in user in More as well", async () => {
    renderShell("fi", aino);
    await userEvent.click(
      screen.getByRole("button", { name: messages.fi.shell.more }),
    );
    const sheet = await screen.findByRole("dialog", {
      name: messages.fi.shell.more,
    });
    expect(within(sheet).getByText("Kirjautuneena")).toBeTruthy();
    expect(within(sheet).getByText("Aino Testi")).toBeTruthy();
  });

  it("forgets the guided start's record on sign-out, so the next user starts afresh", async () => {
    renderShell();
    await userEvent.click(
      within(nav()).getByRole("button", { name: "Account" }),
    );
    const menu = await screen.findByRole("dialog", { name: "Account" });
    writeStartRecord({ open: true, done: ["questions"] });
    // jsdom doesn't navigate; the form's submit handler runs before the POST would leave.
    fireEvent.submit(
      within(menu).getByRole("button", { name: "Sign out" }).closest("form")!,
    );
    expect(readStartRecord()).toBeNull();
  });

  it("opens More with the entries the mobile bar has no room for", async () => {
    serve(busy, []);
    const { container } = renderShell();
    const more = screen.getByRole("button", { name: "More" });
    expect(more.getAttribute("aria-expanded")).toBe("false");
    // The timeline's count is in the sheet, so More says so.
    await waitFor(() =>
      expect(
        screen.getByRole("button", {
          name: "More",
          description: "3 open deadlines",
        }),
      ).toBeTruthy(),
    );

    await userEvent.click(more);

    expect(more.getAttribute("aria-expanded")).toBe("true");
    const sheet = await screen.findByRole("dialog", { name: "More" });
    expect(
      within(sheet)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["Benefits", "Timeline3", "Your file", "Settings"]);
    expect(within(sheet).getByRole("radiogroup", { name: "Appearance" }));
    expect(
      within(sheet)
        .getByRole("button", { name: "Sign out" })
        .closest("form")
        ?.getAttribute("action"),
    ).toBe("/auth/logout");
    expect(await violations(container.ownerDocument.body)).toEqual([]);

    await userEvent.click(
      within(sheet).getByRole("link", { name: "Timeline" }),
    );
    await waitFor(() =>
      expect(more.getAttribute("aria-expanded")).toBe("false"),
    );
  });
});

describe("PageSkeleton", () => {
  it("announces the screen's loading text and hides its placeholders", () => {
    renderIn("en", <PageSkeleton label="Loading…" />);
    const status = screen.getByRole("status");
    expect(status.textContent).toBe("Loading…");
    expect(status.querySelectorAll('[aria-hidden="true"]')).toHaveLength(3);
  });
});
