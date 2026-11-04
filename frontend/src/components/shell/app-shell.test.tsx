import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { NextIntlClientProvider } from "next-intl";
import { describe, expect, it, vi } from "vitest";

import en from "@/messages/en";
import fi from "@/messages/fi";
import sv from "@/messages/sv";

import { AppShell } from "./app-shell";

vi.mock("next/navigation", () => ({ usePathname: () => "/now" }));

const messages = { fi, sv, en };

function renderShell(locale: keyof typeof messages) {
  return render(
    <NextIntlClientProvider locale={locale} messages={messages[locale]}>
      <AppShell>
        <h1>TEST</h1>
      </AppShell>
    </NextIntlClientProvider>,
  );
}

async function violations(container: HTMLElement) {
  const results = await axe.run(container);
  return results.violations.map(
    (v) => `${v.id}: ${v.nodes.map((n) => n.html).join(", ")}`,
  );
}

describe("AppShell", () => {
  it.each(["fi", "sv", "en"] as const)(
    "renders every navigation entry in %s",
    async (locale) => {
      const { container } = renderShell(locale);
      const shell = messages[locale].shell;
      const nav = screen.getByRole("navigation", { name: shell.navLabel });

      const links = within(nav).getAllByRole("link");
      expect(
        links.map((link) => [link.textContent, link.getAttribute("href")]),
      ).toEqual([
        [shell.nav.now, "/now"],
        [shell.nav.benefits, "/benefits"],
        [shell.nav.timeline, "/timeline"],
        [shell.nav.documents, "/documents"],
        [shell.nav.whatIf, "/what-if"],
        [shell.nav.drafts, "/drafts"],
        [shell.nav.yourFile, "/your-file"],
        [shell.nav.settings, "/settings"],
      ]);
      expect(
        within(nav).getByRole("link", { current: "page" }).textContent,
      ).toBe(shell.nav.now);
      expect(
        screen
          .getByRole("link", { name: shell.skipToContent })
          .getAttribute("href"),
      ).toBe("#main");
      expect(screen.getByRole("main").id).toBe("main");
      const signOut = within(nav).getByRole("button", {
        name: messages[locale].auth.signOut,
      });
      expect(signOut.closest("form")?.getAttribute("action")).toBe(
        "/auth/logout",
      );
      expect(await violations(container)).toEqual([]);
    },
  );

  it("opens More with the entries the mobile bar has no room for", async () => {
    const { container } = renderShell("en");
    const more = screen.getByRole("button", { name: "More" });
    expect(more.getAttribute("aria-expanded")).toBe("false");

    await userEvent.click(more);

    expect(more.getAttribute("aria-expanded")).toBe("true");
    const list = container.querySelector(
      `#${more.getAttribute("aria-controls")}`,
    ) as HTMLElement;
    // Tab goes from "More" on into the list.
    expect(
      more.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(
      within(list)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["Benefits", "Timeline", "Your file", "Settings"]);
    expect(await violations(container)).toEqual([]);

    await userEvent.click(within(list).getByRole("link", { name: "Timeline" }));
    expect(more.getAttribute("aria-expanded")).toBe("false");
  });
});
