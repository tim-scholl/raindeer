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
const AUGUST = id(16);
const AUGUST_CORRECTED = id(18);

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
  periodic: false,
  provenance: "user",
  source_id: null,
  valid_from: null,
  valid_to: null,
  status: "confirmed",
  supersedes_id: null,
  created_at: "2026-09-30T18:00:00Z",
  updated_at: "2026-09-30T18:00:00Z",
  actions: ["correct_fact"],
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

/** A month of earned income read from a payslip (TEST values). */
const earned = (n: number, month: string, cents: number, proposed = false) =>
  fact({
    id: id(n),
    key: "income.earned_monthly_gross",
    category: "income",
    value: eur(cents),
    unit: "eur_per_month",
    periodic: true,
    provenance: "document",
    source_id: DOCUMENT,
    valid_from: `${month}-01`,
    valid_to: `${month}-28`,
    ...(proposed && {
      status: "proposed",
      actions: ["confirm_fact", "correct_fact", "dismiss_fact"],
    }),
  });

// The API's order: registry order of the keys, then age.
const household = [
  fact({}),
  fact({
    id: id(14),
    key: "housing.municipality",
    category: "housing",
    value: { type: "code", value: "091" },
    unit: null,
  }),
  rent,
];

/** Three months, September's still to check. */
const view: S["FileView"] = {
  facts: [
    ...household,
    earned(15, "2026-07", 99000),
    earned(16, "2026-08", 112000),
    earned(17, "2026-09", 118000, true),
  ],
};

/** Three months, all confirmed. */
const confirmed: S["FileView"] = {
  facts: [
    ...household,
    earned(15, "2026-07", 99000),
    earned(16, "2026-08", 112000),
    earned(17, "2026-09", 118000),
  ],
};

/** `file` with the fact `from` replaced by the user's `to`, valued `cents`. */
const correctedIn = (
  file: S["FileView"],
  from: string,
  to: string,
  cents: number,
): S["FileView"] => ({
  facts: file.facts.map((f) =>
    f.id === from
      ? {
          ...f,
          id: to,
          value: eur(cents),
          provenance: "user",
          source_id: null,
          supersedes_id: from,
        }
      : f,
  ),
});

const chain: S["ProvenanceView"] = {
  chain: [
    { ...factFromUser.chain[0], id: CORRECTED, value: eur(80000) },
    { ...factFromUser.chain[1], id: RENT, value: eur(78000) },
  ],
};

/** Serves `before`, then `after` once a command ran; the commands sent are returned. */
function serve(before: S["FileView"], after = before, created = CORRECTED) {
  const sent: [string, unknown][] = [];
  let file = before;
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/file") return Response.json(file);
    if (path === "/api/v1/catalog")
      return Response.json({ onboarding: catalog, draft_types: [] });
    if (path === `/api/v1/provenance/fact/${CORRECTED}`)
      return Response.json(chain);
    if (path.startsWith("/api/v1/commands/")) {
      const body = (await request.json()) as { fact_id: string };
      sent.push([path.split("/").pop()!, body]);
      file = after;
      return Response.json({
        event_id: id(99),
        replayed: false,
        objects: [
          { type: "fact", id: body.fact_id, status: "superseded" },
          { type: "fact", id: created, status: "confirmed" },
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
/** An element's text nodes joined by spaces: a cell's month and chip, its value and buttons. */
function words(element: Element) {
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  const parts: string[] = [];
  while (walker.nextNode()) parts.push(walker.currentNode.textContent ?? "");
  return parts.join(" ").replace(/\s+/g, " ").trim();
}
const cells = (table: HTMLElement) =>
  within(table)
    .getAllByRole("row")
    .slice(1)
    .map((tr) => [...tr.querySelectorAll("th, td")].map(words));

describe("YourFile", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });

  it("says what the file holds and lists the values by category", async () => {
    serve(view);
    const { container } = renderIn("en", <YourFile />);

    await screen.findByRole("heading", { level: 2, name: "Household" });
    expect(
      screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent),
    ).toEqual(["Household", "Housing", "Income"]);

    // Every value and month, by origin, and what waits for the user.
    const values = screen.getByText("Values in your file").closest("dl")!;
    expect(text(values)).toContain("6");
    expect(
      within(
        within(values).getByRole("list", {
          name: "Where the values come from",
        }),
      )
        .getAllByRole("listitem")
        .map(text),
    ).toEqual(["From a document: 4", "Told by you: 2"]);
    const toCheck = screen.getByText("To check", { selector: "dt *" });
    expect(text(toCheck.closest("dl")!)).toContain("1");

    expect(text(row("Adults in the household"))).toContain("1 person");
    expect(text(row("Municipality"))).toContain("Helsinki");
    expect(text(row("Rent"))).toContain("€780.00 a month");
    expect(await violations(container)).toEqual([]);
  });

  it("names every value's origin and every edit control after its value", async () => {
    serve(view);
    renderIn("en", <YourFile />);

    const rentRow = await screen.findByRole("listitem", { name: "Rent" });
    expect(
      within(rentRow)
        .getAllByRole("button")
        .map((b) => b.getAttribute("aria-label") ?? b.textContent),
    ).toEqual([
      "€780.00 a month (From a document). Show where this comes from",
      "Correct Rent",
    ]);
    expect(
      within(row("Adults in the household")).getByRole("button", {
        name: "1 person (Told by you). Show where this comes from",
      }),
    ).toBeTruthy();
  });

  it("shows a monthly series as one row, its months in a table behind it", async () => {
    serve(confirmed);
    const user = userEvent.setup();
    renderIn("en", <YourFile />);

    const income = await screen.findByRole("listitem", {
      name: "Earned income, gross",
    });
    expect(
      screen.getAllByRole("listitem", { name: "Earned income, gross" }),
    ).toHaveLength(1);
    // The newest month, named.
    expect(text(income)).toContain("€1,180.00 a month");
    expect(text(income)).toContain("September 2026");
    expect(within(income).queryByRole("table")).toBeNull();

    const toggle = within(income).getByRole("button", {
      name: "Show the months (3)",
    });
    expect(toggle.getAttribute("aria-expanded")).toBe("false");
    toggle.focus();
    await user.keyboard("{Enter}");
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    const table = within(income).getByRole("table", {
      name: "Earned income, gross by month",
    });
    expect(cells(table)).toEqual([
      ["September 2026", "€1,180.00 a month Correct"],
      ["August 2026", "€1,120.00 a month Correct"],
      ["July 2026", "€990.00 a month Correct"],
    ]);
    within(table).getByRole("button", {
      name: "Correct Earned income, gross, August 2026",
    });
    within(table).getByRole("button", {
      name: "€1,120.00 a month (From a document). Show where this comes from",
    });

    await user.click(
      within(income).getByRole("button", { name: "Hide the months" }),
    );
    expect(within(income).queryByRole("table")).toBeNull();
  });

  it("puts a series with a month to check first, its months open", async () => {
    serve(view);
    renderIn("en", <YourFile />);

    const income = await screen.findByRole("listitem", {
      name: "Earned income, gross",
    });
    expect(text(income)).toContain("To check");
    // September has only the value to check, so it is the one shown.
    expect(text(income)).toContain("€1,180.00 a month");
    const table = within(income).getByRole("table");
    expect(cells(table)[0]).toEqual([
      "September 2026 To check",
      "€1,180.00 a month Confirm Dismiss Correct",
    ]);
    expect(
      within(income)
        .getByRole("button", { name: /^Hide the months/ })
        .getAttribute("aria-expanded"),
    ).toBe("true");
  });

  it("corrects a value: the new one is told by you and the old one is replaced", async () => {
    const sent = serve(view, correctedIn(view, RENT, CORRECTED, 80000));
    const user = userEvent.setup();
    renderIn("en", <YourFile />);

    // Read from a document, before the user corrects it.
    const before = await screen.findByRole("listitem", { name: "Rent" });
    await user.click(
      within(before).getByRole("button", { name: "Correct Rent" }),
    );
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
        within(row("Rent")).getByRole("button", { name: "Correct Rent" }),
      ),
    );
    await user.click(
      within(row("Rent")).getByRole("button", { name: /\(Told by you\)\./ }),
    );
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByText("Value: €800.00 a month");
    const earlier = within(dialog)
      .getByText("An earlier value, replaced by the one above")
      .closest("li")!;
    expect(text(earlier)).toContain("Fact · replaced");
    expect(text(earlier)).toContain("Value: €780.00 a month");
  });

  it("corrects a month in its table, and the new month takes the focus", async () => {
    const sent = serve(
      confirmed,
      correctedIn(confirmed, AUGUST, AUGUST_CORRECTED, 115000),
      AUGUST_CORRECTED,
    );
    const user = userEvent.setup();
    renderIn("en", <YourFile />);

    const income = await screen.findByRole("listitem", {
      name: "Earned income, gross",
    });
    await user.click(
      within(income).getByRole("button", { name: "Show the months (3)" }),
    );
    await user.click(
      within(income).getByRole("button", {
        name: "Correct Earned income, gross, August 2026",
      }),
    );
    const input = within(income).getByRole("textbox", {
      name: "Correct value for Earned income, gross, August 2026",
    });
    expect(document.activeElement).toBe(input);
    await user.clear(input);
    await user.type(input, "1150{Enter}");

    expect(sent).toEqual([
      ["correct_fact", { fact_id: AUGUST, value: eur(115000) }],
    ]);
    // The table stays open with the new month, which takes the focus.
    await vi.waitFor(() =>
      expect(document.activeElement).toBe(
        within(row("Earned income, gross")).getByRole("button", {
          name: "Correct Earned income, gross, August 2026",
        }),
      ),
    );
    expect(
      cells(within(row("Earned income, gross")).getByRole("table"))[1],
    ).toEqual(["August 2026", "€1,150.00 a month Correct"]);
    within(row("Earned income, gross")).getByRole("button", {
      name: "€1,150.00 a month (Told by you). Show where this comes from",
    });
  });

  it("takes the focus once after a correction: a reopened table leaves it on the toggle", async () => {
    serve(
      confirmed,
      correctedIn(confirmed, AUGUST, AUGUST_CORRECTED, 115000),
      AUGUST_CORRECTED,
    );
    const user = userEvent.setup();
    renderIn("en", <YourFile />);

    const income = await screen.findByRole("listitem", {
      name: "Earned income, gross",
    });
    await user.click(
      within(income).getByRole("button", { name: "Show the months (3)" }),
    );
    await user.click(
      within(income).getByRole("button", {
        name: "Correct Earned income, gross, August 2026",
      }),
    );
    await user.type(within(income).getByRole("textbox"), "{Enter}");
    await vi.waitFor(() =>
      expect(document.activeElement?.getAttribute("aria-label")).toBe(
        "Correct Earned income, gross, August 2026",
      ),
    );

    const toggle = within(row("Earned income, gross")).getByRole("button", {
      name: "Hide the months",
    });
    await user.click(toggle);
    await user.keyboard("{Enter}");
    expect(toggle.getAttribute("aria-expanded")).toBe("true");
    expect(document.activeElement).toBe(toggle);
  });

  it("gives the focus to the toggle when a month to check is dismissed", async () => {
    const sent = serve(view, {
      facts: view.facts.filter((f) => f.id !== id(17)),
    });
    const user = userEvent.setup();
    renderIn("en", <YourFile />);

    const income = await screen.findByRole("listitem", {
      name: "Earned income, gross",
    });
    const september = within(within(income).getByRole("table")).getAllByRole(
      "row",
    )[1];
    await user.click(
      within(september).getByRole("button", { name: "Dismiss" }),
    );

    expect(sent).toEqual([["dismiss_fact", { fact_id: id(17) }]]);
    await vi.waitFor(() =>
      expect(document.activeElement).toBe(
        within(row("Earned income, gross")).getByRole("button", {
          name: /^(Hide|Show) the months/,
        }),
      ),
    );
  });

  it("offers a value to check its confirm and dismiss; once dismissed it leaves its card", async () => {
    const proposedRent = {
      ...rent,
      id: id(20),
      value: eur(81000),
      valid_from: "2026-10-01",
      status: "proposed" as const,
      actions: [
        "confirm_fact",
        "correct_fact",
        "dismiss_fact",
      ] as S["UserAction"][],
    };
    const file: S["FileView"] = { facts: [...household, proposedRent] };
    const sent = serve(file, { facts: household });
    const user = userEvent.setup();
    renderIn("en", <YourFile />);

    await screen.findByRole("heading", { level: 2, name: "Housing" });
    const housing = screen.getByRole("region", { name: "Housing" });
    const rows = within(housing).getAllByRole("listitem");
    // The value to check first in its card.
    expect(text(rows[0])).toContain("€810.00 a month");
    expect(text(rows[0])).toContain("To check");
    expect(
      within(rows[0])
        .getAllByRole("button")
        .map((b) => b.getAttribute("aria-label") ?? b.textContent),
    ).toEqual([
      "€810.00 a month (From a document). Show where this comes from",
      "Confirm",
      "Dismiss",
      "Correct Rent",
    ]);

    await user.click(within(rows[0]).getByRole("button", { name: "Dismiss" }));
    expect(sent).toEqual([["dismiss_fact", { fact_id: id(20) }]]);
    // The row leaves; the focus goes to the card's title, not to the page's start.
    await vi.waitFor(() =>
      expect(document.activeElement).toBe(
        within(housing).getByRole("heading", { name: "Housing" }),
      ),
    );
    await vi.waitFor(() =>
      expect(screen.queryByText("€810.00 a month")).toBeNull(),
    );
  });

  it("keeps a value that isn't one and says what to enter", async () => {
    const sent = serve(view);
    const user = userEvent.setup();
    renderIn("en", <YourFile />);

    const adults = await screen.findByRole("listitem", {
      name: "Adults in the household",
    });
    await user.click(
      within(adults).getByRole("button", {
        name: "Correct Adults in the household",
      }),
    );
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
      within(adults).getByRole("button", {
        name: "Correct Adults in the household",
      }),
    );
  });

  it("says so when the file is empty", async () => {
    fetchMock.mockImplementation(async (request) =>
      new URL(request.url).pathname === "/api/v1/file"
        ? Response.json({ facts: [] })
        : Response.json({ onboarding: catalog, draft_types: [] }),
    );
    const { container } = renderIn("fi", <YourFile />);
    await screen.findByRole("heading", {
      level: 2,
      name: "Tiedoissasi ei ole vielä mitään",
    });
    expect(
      screen.getByText(/^Tiedot näkyvät täällä, kun vastaat/).tagName,
    ).toBe("P");
    expect(screen.queryByText("Arvot tiedoissasi")).toBeNull();
    expect(await violations(container)).toEqual([]);
  });
});
