import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { sectionVersion } from "@/components/objects/fixtures";
import { renderIn, violations } from "@/test-utils";

import { SectionVersionSheet } from "./section-version-sheet";

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

async function open(section = sectionVersion, locale: "en" | "fi" = "en") {
  fetchMock.mockResolvedValue(Response.json(section));
  renderIn(
    locale,
    <SectionVersionSheet id={section.id} asOf="2026-11-01">
      <button type="button">34 §</button>
    </SectionVersionSheet>,
  );
  await userEvent.click(screen.getByRole("button", { name: "34 §" }));
  const dialog = await screen.findByRole("dialog", { name: /34 §, 938\/2014/ });
  await within(dialog).findByRole("heading", { name: "Muutoksenhaku" });
  return dialog;
}

describe("SectionVersionSheet", () => {
  beforeEach(() => fetchMock.mockReset());

  it("puts the statute above the title and the section's text on its own ground", async () => {
    const dialog = await open();
    const header = dialog.querySelector('[data-slot="sheet-header"]')!;
    const statute = within(header as HTMLElement).getByText(
      "Laki yleisestä asumistuesta (TEST)",
    );
    // The cited text is Finnish whatever the UI's language.
    expect(statute.closest("[lang]")?.getAttribute("lang")).toBe("fi");
    const text = dialog.querySelector('[data-slot="section-text"]')!;
    expect(text.getAttribute("lang")).toBe("fi");
    expect(text.textContent).toContain("Päätökseen saa hakea muutosta (TEST).");
    expect(dialog.textContent).toContain("In force from January 1, 2015");
    expect(dialog.querySelectorAll('[data-slot="status-chip"]')).toHaveLength(
      0,
    );
    expect(await violations(document.body)).toEqual([]);
  });

  it("links to the statute's page on finlex.fi, not to the open data API", async () => {
    const dialog = await open();
    const href = within(dialog)
      .getByRole("link", { name: "Open in Finlex" })
      .getAttribute("href");
    expect(href).toBe("https://www.finlex.fi/fi/lainsaadanto/2014/938#sec_34");
    expect(href).not.toContain("opendata.finlex.fi");
    // finlex.fi shows only today's text, which may differ from the cited wording.
    expect(dialog.textContent).toContain(
      "Finlex shows the law as in force today.",
    );
  });

  it("shows each of the version's flags as a chip", async () => {
    const dialog = await open({
      ...sectionVersion,
      temporary: true,
      repealed: true,
      validity_uncertain: true,
      superseded_at: "2026-01-01T00:00:00Z",
      valid_to: "2026-01-01",
    });
    const chips = [...dialog.querySelectorAll('[data-slot="status-chip"]')].map(
      (chip) => chip.textContent,
    );
    expect(chips).toEqual([
      "Temporary",
      "Repealed",
      "Validity not confirmed",
      "A newer version exists",
    ]);
    expect(dialog.textContent).toContain(
      "In force from January 1, 2015, no longer in force from January 1, 2026",
    );
    expect(await violations(document.body)).toEqual([]);
  });
});
