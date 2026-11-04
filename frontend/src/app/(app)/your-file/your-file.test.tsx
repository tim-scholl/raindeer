import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { catalog } from "@/app/(app)/onboarding/fixtures";
import { factFromUser } from "@/components/objects/fixtures";
import type { components } from "@/lib/api/schema";
import { renderIn, violations } from "@/test-utils";

import { YourFile } from "./your-file";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

const id = (n: number) =>
  `019a3c10-0000-7000-8000-${String(n).padStart(12, "0")}`;
const RENT = id(11);
const CORRECTED = id(12);
const DOCUMENT = id(13);

const eur = (cents: number) => ({
  type: "money" as const,
  value: { cents, currency: "EUR" as const },
});

const fact = (overrides: Partial<S["FactItem"]>): S["FactItem"] => ({
  id: id(10),
  key: "household.adults",
  category: "household",
  value: { type: "integer", value: 1 },
  unit: "persons",
  provenance: "user",
  source_id: null,
  valid_from: null,
  valid_to: null,
  status: "confirmed",
  supersedes_id: null,
  created_at: "2026-09-30T18:00:00Z",
  updated_at: "2026-09-30T18:00:00Z",
  actions: ["correct_fact", "dismiss_fact"],
  ...overrides,
});

const rent = fact({
  id: RENT,
  key: "housing.rent_monthly",
  category: "housing",
  value: eur(78000),
  unit: "eur_per_month",
  provenance: "document",
  source_id: DOCUMENT,
});

// The API's order: registry order of the keys.
const view: S["FileView"] = {
  facts: [
    fact({}),
    fact({
      id: id(14),
      key: "housing.municipality",
      category: "housing",
      value: { type: "code", value: "091" },
      unit: null,
    }),
    rent,
    fact({
      id: id(15),
      key: "income.earned_monthly_gross",
      category: "income",
      value: eur(118000),
      unit: "eur_per_month",
      provenance: "document",
      source_id: DOCUMENT,
      valid_from: "2026-09-01",
      valid_to: "2026-09-30",
      status: "proposed",
      actions: ["confirm_fact", "correct_fact", "dismiss_fact"],
    }),
  ],
};

// After the correction: a new fact told by the user, replacing the old one.
const corrected: S["FileView"] = {
  facts: view.facts.map((f) =>
    f.id === RENT
      ? {
          ...f,
          id: CORRECTED,
          value: eur(80000),
          provenance: "user",
          source_id: null,
          supersedes_id: RENT,
        }
      : f,
  ),
};

const chain: S["ProvenanceView"] = {
  chain: [
    { ...factFromUser.chain[0], id: CORRECTED, value: eur(80000) },
    { ...factFromUser.chain[1], id: RENT, value: eur(78000) },
  ],
};

function serve() {
  const sent: [string, unknown][] = [];
  let file = view;
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/file") return Response.json(file);
    if (path === "/api/v1/catalog")
      return Response.json({ onboarding: catalog, draft_types: [] });
    if (path === `/api/v1/provenance/fact/${CORRECTED}`)
      return Response.json(chain);
    if (path.startsWith("/api/v1/commands/")) {
      sent.push([path.split("/").pop()!, await request.json()]);
      file = corrected;
      return Response.json({
        event_id: id(99),
        replayed: false,
        objects: [
          { type: "fact", id: RENT, status: "superseded" },
          { type: "fact", id: CORRECTED, status: "confirmed" },
        ],
      });
    }
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return sent;
}

const row = (name: string) => screen.getByRole("listitem", { name });
const text = (element: Element) =>
  element.textContent?.replace(/\s+/g, " ").trim();

describe("YourFile", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });

  it("lists the facts by category with their values, origins and actions", async () => {
    serve();
    const { container } = renderIn("en", <YourFile />);

    await screen.findByRole("heading", { level: 2, name: "Household" });
    expect(
      screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent),
    ).toEqual(["Household", "Housing", "Income"]);
    expect(text(row("Adults in the household"))).toContain("1 person");
    expect(text(row("Municipality"))).toContain("Helsinki");
    expect(text(row("Rent"))).toContain("€780.00 a month");

    const income = row("Earned income, gross");
    expect(text(income)).toContain("€1,180.00 a month");
    expect(text(income)).toContain("Waiting for you to check it");
    expect(
      within(income)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["From a document", "Correct", "Confirm", "Dismiss"]);
    expect(await violations(container)).toEqual([]);
  });

  it("corrects a value: the new one is told by you and the old one is replaced", async () => {
    const sent = serve();
    const user = userEvent.setup();
    renderIn("en", <YourFile />);

    // Read from a document, before the user corrects it.
    const before = await screen.findByRole("listitem", { name: "Rent" });
    within(before).getByRole("button", { name: /^From a document\./ });
    await user.click(within(before).getByRole("button", { name: "Correct" }));
    const input = screen.getByRole("textbox", {
      name: "Correct value for Rent",
    });
    expect(document.activeElement).toBe(input);
    await user.clear(input);
    await user.type(input, "800");
    await user.click(
      screen.getByRole("button", { name: "Save the correction" }),
    );

    expect(sent).toEqual([
      ["correct_fact", { fact_id: RENT, value: eur(80000) }],
    ]);
    await vi.waitFor(() =>
      expect(text(row("Rent"))).toContain("€800.00 a month"),
    );
    // The new row takes the focus the form had.
    await vi.waitFor(() =>
      expect(document.activeElement).toBe(
        within(row("Rent")).getByRole("button", { name: "Correct" }),
      ),
    );
    await user.click(
      within(row("Rent")).getByRole("button", { name: /^Told by you\./ }),
    );
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByText("Value: €800.00 a month");
    const earlier = within(dialog)
      .getByText("An earlier value, replaced by the one above")
      .closest("li")!;
    expect(text(earlier)).toContain("Fact · replaced");
    expect(text(earlier)).toContain("Value: €780.00 a month");
  });

  it("keeps a value that isn't one and says what to enter", async () => {
    const sent = serve();
    const user = userEvent.setup();
    renderIn("en", <YourFile />);

    const adults = await screen.findByRole("listitem", {
      name: "Adults in the household",
    });
    await user.click(within(adults).getByRole("button", { name: "Correct" }));
    const input = within(adults).getByRole("textbox");
    await user.clear(input);
    await user.type(input, "two{Enter}");

    expect(within(adults).getByRole("alert").textContent).toBe(
      "Enter a whole number, for example 2.",
    );
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(sent).toEqual([]);

    await user.click(within(adults).getByRole("button", { name: "Cancel" }));
    expect(document.activeElement).toBe(
      within(adults).getByRole("button", { name: "Correct" }),
    );
  });

  it("says so when the file is empty", async () => {
    fetchMock.mockImplementation(async (request) =>
      new URL(request.url).pathname === "/api/v1/file"
        ? Response.json({ facts: [] })
        : Response.json({ onboarding: catalog, draft_types: [] }),
    );
    renderIn("fi", <YourFile />);
    expect(
      (await screen.findByText(/^Tiedoissasi ei ole vielä mitään/)).tagName,
    ).toBe("P");
  });
});
