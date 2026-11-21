import { readFileSync } from "node:fs";
import { join } from "node:path";

import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { trace, traceValuesEn } from "@/components/trace/fixtures";
import { locales } from "@/i18n/locale";
import type { components } from "@/lib/api/schema";
import { expectOnlyValues, messages, renderIn, violations } from "@/test-utils";

import { Benefits } from "./benefits";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

const DECISION = "0190a000-0000-7000-8000-0000000000d1";
const UNDATED = "0190a000-0000-7000-8000-0000000000d2";

// Aleksi's seeded file as `GET /v1/benefits` answers it: three benefits with their traces.
const seeded = JSON.parse(
  readFileSync(
    join(
      import.meta.dirname,
      "../../../../../docs/api/examples/benefits-seeded.json",
    ),
    "utf8",
  ),
) as S["BenefitsView"];

const money = (cents: number): S["Money"] => ({ cents, currency: "EUR" });

// Rows without a trace: a benefit the rules have said nothing about yet.
const filled: S["BenefitsView"] = {
  benefits: [
    {
      id: "0190a000-0000-7000-8000-0000000000b1",
      benefit_code: "housing_allowance",
      status: "paid",
      amount_monthly: {
        value: money(31245),
        provenance: "document",
      },
      period: {
        value: { start: "2026-09-01", end: "2027-08-31" },
        provenance: "document",
      },
      basis: [],
      rules_version: "2026-10-17",
      latest_decision: {
        id: DECISION,
        document_id: "0190a000-0000-7000-8000-0000000000c1",
        authority: "kela",
        benefit: "housing_allowance",
        decision_date: { value: "2026-09-12", provenance: "document" },
        status: "active",
      },
      trace: null,
      missing: [],
      reproduction: null,
      updated_at: "2026-10-01T09:00:00Z",
    },
    {
      id: "0190a000-0000-7000-8000-0000000000b2",
      benefit_code: "toimeentulotuki",
      status: "maybe_eligible",
      amount_monthly: null,
      period: null,
      basis: [],
      rules_version: "2026-10-17",
      latest_decision: null,
      trace: null,
      missing: [],
      reproduction: null,
      updated_at: "2026-10-01T09:00:00Z",
    },
    {
      id: "0190a000-0000-7000-8000-0000000000b3",
      benefit_code: "yleistuki",
      status: "changed",
      amount_monthly: null,
      period: null,
      basis: [],
      rules_version: "2026-10-17",
      latest_decision: {
        id: UNDATED,
        document_id: "0190a000-0000-7000-8000-0000000000c2",
        authority: "kela",
        benefit: "yleistuki",
        decision_date: null,
        status: "proposed",
      },
      trace: null,
      missing: [],
      reproduction: null,
      updated_at: "2026-10-01T09:00:00Z",
    },
  ],
};

const refusedTrace: S["TraceView"] = {
  ...trace,
  steps: [],
  assumptions: [],
  reason: "missing_fact",
};

// One benefit small enough to list every value it shows: a trace, and a decision that differs.
const decisionRef = { type: "decision", id: DECISION } as const;
const withTrace: S["BenefitsView"] = {
  benefits: [
    {
      ...filled.benefits[0]!,
      amount_monthly: { value: money(41_200), provenance: "document" },
      trace,
      reproduction: {
        decision: decisionRef,
        month: "2026-09-01",
        per_day: false,
        decision_amount: { value: money(41_200), provenance: "document" },
        calculated_amount: { value: money(0), provenance: "calculated" },
        differs: true,
        missing: [],
        trace: { ...trace, steps: [], assumptions: [] },
      },
    },
  ],
};

function serve(view: S["BenefitsView"]) {
  fetchMock.mockImplementation(async (request) =>
    new URL(request.url).pathname === "/api/v1/benefits"
      ? Response.json(view)
      : Response.json({ detail: "not_found" }, { status: 404 }),
  );
}

/** Opens every trace on the page, one after the other. */
async function openTraces(name: RegExp) {
  const user = userEvent.setup();
  for (const button of screen.getAllByRole("button", { name })) {
    await user.click(button);
  }
}

const calculated =
  /^(Our calculation for \w+ \d{4}, from your file|The decision recomputed for \w+ \d{4})$/;

/** The status chips in an element, as their tone and their word. */
const chips = (element: HTMLElement) =>
  [...element.querySelectorAll('[data-slot="status-chip"]')].map((chip) => [
    chip.getAttribute("data-tone"),
    chip.textContent,
  ]);

/** The stat tiles in an element, as their label and their value (a range's thin spaces as spaces). */
const tiles = (element: HTMLElement) =>
  [...element.querySelectorAll('[data-slot="stat-tile"]')].map((tile) => [
    tile.querySelector("dt")!.textContent,
    tile.querySelector("dd")!.textContent!.replace(/\s/g, " "),
  ]);

// Every value benefits-seeded.json shows in English with all traces open (money, counts, dates,
// periods, statute sections, parameter values), longest first.
const seededValuesEn = [
  // The external sources' titles, as the response gives them.
  "Valtioneuvoston asetus toimeentulotuen tarpeellisen suuruisten asumismenojen määrästä 144/2024 (Finlex, ajantasainen versio 965/2025)",
  "Työttömyysturvalaki 1290/2002 (Finlex, ajantasainen versio 629/2026)",
  "Kela: Toimeentulotuki, etuusohje 30.10.2026, 1.1.4 Perusosan määrä",
  "1412/1997, section 7 a, subsection 1",
  "1412/1997, section 7 a, subsection 2",
  "1412/1997, section 7 a, subsection 4",
  "1412/1997, section 11, subsection 1",
  "1412/1997, section 6, subsection 1",
  "1412/1997, section 7, subsection 1",
  "1412/1997, section 7, subsection 2",
  "1412/1997, section 9, subsection 1",
  "938/2014, section 10, subsection 1",
  "938/2014, section 10, subsection 2",
  "938/2014, section 10, subsection 3",
  "938/2014, section 12, subsection 1",
  "938/2014, section 16, subsection 1",
  "938/2014, section 24, subsection 3",
  "September 1, 2026 – April 30, 2027",
  "48/2026, section 15, subsection 1",
  "48/2026, section 15, subsection 2",
  "48/2026, section 16, subsection 1",
  "48/2026, section 17, subsection 1",
  "938/2014, section 8, subsection 1",
  "938/2014, section 9, subsection 1",
  "938/2014, section 52",
  "September 15, 2026",
  "September 26, 2026",
  "November 10, 2026",
  "November 3, 2026",
  "October 30, 2026",
  "from May 1, 2026",
  "August 27, 2026",
  "January 1, 2026",
  "September 2026",
  "March 1, 2026",
  "July 9, 2026",
  "October 2026",
  "May 8, 2026",
  "21.5 days",
  "€1,206.00",
  "€1,383.43",
  "€1,395.03",
  "€1,650.00",
  "May 2026",
  "€157.15",
  "€222.50",
  "€296.00",
  "€311.00",
  "€393.67",
  "€412.00",
  "€444.50",
  "€447.00",
  "€578.43",
  "€589.00",
  "€667.00",
  "€761.00",
  "€780.00",
  "€800.00",
  "€800.02",
  "€805.00",
  "€812.50",
  "€983.03",
  "€10.00",
  "€15.00",
  "€18.31",
  "€18.90",
  "€20.00",
  "€25.00",
  "€37.21",
  "€94.00",
  "18.5%",
  "€0.00",
  "€1.75",
  "50 %",
  "70 %",
  "837",
  "0",
  "1",
];

describe("Benefits", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });

  it("lists each benefit with its status, sourced values and latest decision", async () => {
    serve(filled);
    const { container } = renderIn("en", <Benefits />);
    const housing = (
      await screen.findByRole("heading", { name: "housing allowance" })
    ).closest("li")!;
    // The status as a chip: its tone has an icon of its own, so it isn't told by colour alone.
    expect(chips(housing)).toEqual([["success", "Paid"]]);
    // The amount and the period lead the card as figures, each the response's value.
    expect(tiles(housing)).toEqual([
      ["Per month", "€312.45"],
      ["Period", "September 1, 2026 – August 31, 2027"],
    ]);
    expect(within(housing).getAllByText("From a document")).toHaveLength(3);
    expect(
      within(housing)
        .getByRole("link", { name: "Decision of September 12, 2026" })
        .getAttribute("href"),
    ).toBe(`/decisions/${DECISION}`);
    // Findings on Now link here by the benefit's code.
    expect(housing.id).toBe("benefit-housing_allowance");
    const other = screen
      .getByRole("heading", { name: "social assistance" })
      .closest("li")!;
    expect(chips(other)).toEqual([["warning", "Maybe eligible"]]);
    expect(tiles(other)).toEqual([]);
    expect(within(other).queryByRole("link")).toBeNull();
    // A decision without a date links without one, and without a badge.
    const undated = screen
      .getByRole("heading", { name: "general support" })
      .closest("li")!;
    expect(
      within(undated)
        .getByRole("link", { name: "Open the decision" })
        .getAttribute("href"),
    ).toBe(`/decisions/${UNDATED}`);
    expect(chips(undated)).toEqual([["info", "Changed"]]);
    expect(within(undated).queryByText("From a document")).toBeNull();
    // Without a trace there is nothing to open.
    expect(screen.queryByRole("button", { name: calculated })).toBeNull();
    expectOnlyValues(container, [
      "€312.45",
      "September 1, 2026 – August 31, 2027",
      "September 12, 2026",
    ]);
    expect(await violations(container)).toEqual([]);
  });

  it("says there is nothing to show yet when there are no benefits", async () => {
    serve({ benefits: [] });
    const { container } = renderIn("fi", <Benefits />);
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Näytettäviä etuuksia ei vielä ole",
      }),
    ).toBeTruthy();
    expect(
      screen.getByText(/^Ne lasketaan vahvistamistasi tiedoista/),
    ).toBeTruthy();
    const toDocuments = screen.getByRole("link", {
      name: "Siirry asiakirjoihin",
    });
    expect(toDocuments.getAttribute("href")).toBe("/documents");
    // The empty state's one next step looks like one: the primary button (10.13b).
    expect(toDocuments.classList).toContain("rounded-full");
    expect(toDocuments.classList).toContain("bg-primary");
    expectOnlyValues(container, []);
    expect(await violations(container)).toEqual([]);
  });

  it("links each card with a calculation to how we know its amount, and no other", async () => {
    serve({
      benefits: [
        withTrace.benefits[0]!,
        // No trace, and one the rules refused: nothing to trace.
        filled.benefits[1]!,
        { ...filled.benefits[2]!, trace: refusedTrace },
      ],
    });
    renderIn("en", <Benefits />);
    const card = (name: string) =>
      screen.getByRole("heading", { name }).closest("li")!;
    await screen.findByRole("heading", { name: "housing allowance" });
    const link = within(card("housing allowance")).getByRole("link", {
      name: "How we know this: housing allowance",
    });
    expect(link.textContent).toBe("How we know this");
    expect(link.getAttribute("href")).toBe(
      `/benefits/${withTrace.benefits[0]!.id}/lineage`,
    );
    for (const name of ["social assistance", "general support"])
      expect(
        within(card(name)).queryByRole("link", { name: /How we know this/ }),
      ).toBeNull();
  });

  it("opens how a benefit was calculated and checks the decision against it, every value from the response", async () => {
    serve(withTrace);
    const { container } = renderIn("en", <Benefits />);
    const card = (
      await screen.findByRole("heading", { name: "housing allowance" })
    ).closest("li")!;
    const check = within(card).getByRole("group", {
      name: "Does the decision match our calculation?",
    });
    expect(chips(check)).toEqual([["warning", "Differs"]]);
    expect(within(check).getByText("The decision says")).toBeTruthy();
    expect(check.textContent).toContain("€412.00 a month");
    expect(check.textContent).toContain("€0.00 a month");
    expect(check.textContent).toContain(
      "gives a different amount. The decision is what applies; our calculation is based on the rules and your file.",
    );
    expect(
      within(check)
        .getByRole("link", { name: "Open the decision" })
        .getAttribute("href"),
    ).toBe(`/decisions/${DECISION}`);
    expect(
      screen.queryByRole("list", { name: "Calculation steps" }),
    ).toBeNull();
    await openTraces(/^Our calculation for September 2026, from your file$/);
    expect(
      within(card).getByRole("list", { name: "Calculation steps" }),
    ).toBeTruthy();
    expectOnlyValues(container, [
      "September 1, 2026 – August 31, 2027",
      "September 12, 2026",
      "€412.00",
      "€0.00",
      ...traceValuesEn,
    ]);
    expect(await violations(container)).toEqual([]);
  });

  it("shows a daily decision per day, and one that matches", async () => {
    serve(seeded);
    renderIn("en", <Benefits />);
    const card = (
      await screen.findByRole("heading", { name: "general support" })
    ).closest("li")!;
    const check = within(card).getByRole("group", {
      name: "Does the decision match our calculation?",
    });
    expect(chips(check)).toEqual([["success", "Matches"]]);
    expect(check.textContent).toContain("€37.21 a day");
    expect(check.textContent).toContain(
      "Our calculation, from the decision's own basis, gives the same amount.",
    );
    expect(check.textContent).not.toContain("a month");
  });

  it("shows only the response's values on the three seeded benefits with every trace open", async () => {
    serve(seeded);
    const { container } = renderIn("en", <Benefits />);
    await screen.findAllByRole("heading", { level: 2 });
    await openTraces(calculated);
    // Listed from benefits-seeded.json, longest first: each is taken out of the text once found,
    // so a short one (a count, a municipality code) comes after the longer ones containing it.
    expectOnlyValues(container, seededValuesEn);
  });

  it("names the card's calculation and the decision's apart, each with its month (owner, 9.6)", async () => {
    serve(seeded);
    renderIn("en", <Benefits />);
    const card = (
      await screen.findByRole("heading", { name: "general support" })
    ).closest("li")!;
    // The rules' calculation for the current month from the file, and the decision recomputed
    // for its first month: two calculations, not one shown twice.
    expect(
      within(card)
        .getAllByRole("button", { name: calculated })
        .map((button) => button.textContent),
    ).toEqual([
      "The decision recomputed for May 2026",
      "Our calculation for October 2026, from your file",
    ]);
    for (const locale of locales) {
      serve(seeded);
      const { unmount } = renderIn(locale, <Benefits />);
      const names = (await screen.findAllByRole("button", { expanded: false }))
        .map((button) => button.textContent ?? "")
        .filter((name) => /2026/.test(name));
      expect(names.length).toBeGreaterThanOrEqual(5);
      expect(new Set(names).size).toBeGreaterThan(1);
      expect(
        names.some((name) =>
          name.includes(messages[locale].benefits.trace.show),
        ),
      ).toBe(false);
      unmount();
    }
  });

  it("puts a reproduction's steps one heading level under its own title", async () => {
    serve(seeded);
    renderIn("en", <Benefits />);
    const card = (
      await screen.findByRole("heading", { name: "housing allowance" })
    ).closest("li")!;
    const check = within(card).getByRole("group", {
      name: "Does the decision match our calculation?",
    });
    await userEvent.setup().click(
      within(check).getByRole("button", {
        name: "The decision recomputed for September 2026",
      }),
    );
    expect(within(check).getAllByRole("heading", { level: 4 }).length).toBe(
      within(check).getAllByRole("listitem", { name: /./ }).length,
    );
    expect(within(check).getAllByRole("heading", { level: 3 })).toHaveLength(1);
  });

  describe("a link from Now (/benefits#benefit-<code>)", () => {
    const scrolled = vi.fn();

    beforeEach(() => {
      Element.prototype.scrollIntoView = scrolled;
      scrolled.mockClear();
    });
    afterEach(() => {
      window.location.hash = "";
    });

    it("scrolls to the card and focuses it once the benefits have loaded", async () => {
      window.location.hash = "#benefit-yleistuki";
      serve(seeded);
      renderIn("en", <Benefits />);
      const card = (
        await screen.findByRole("heading", { name: "general support" })
      ).closest("li")!;
      await vi.waitFor(() => expect(document.activeElement).toBe(card));
      expect(scrolled).toHaveBeenCalledTimes(1);
      expect(scrolled.mock.contexts[0]).toBe(card);
    });

    it("leaves focus alone without a matching hash", async () => {
      window.location.hash = "#somewhere-else";
      serve(seeded);
      renderIn("en", <Benefits />);
      await screen.findByRole("heading", { name: "general support" });
      expect(scrolled).not.toHaveBeenCalled();
      expect(document.activeElement).toBe(document.body);
    });
  });

  it("opens the three seeded benefits' traces in every language with a text for each code, and no number of its own", async () => {
    for (const locale of locales) {
      serve(seeded);
      const { container, unmount } = renderIn(locale, <Benefits />);
      await screen.findAllByRole("heading", { level: 2 });
      // Each label with its month filled in: a word or two, then the year.
      const label = (text: string) =>
        text
          .replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
          .replace("\\{month\\}", ".+");
      await openTraces(
        new RegExp(
          `^(${label(messages[locale].benefits.cardTrace)}|${label(messages[locale].benefits.reproduction.trace)})$`,
        ),
      );
      expect(
        screen.getAllByRole("list", {
          name: messages[locale].benefits.trace.steps,
        }).length,
      ).toBeGreaterThanOrEqual(3);
      // A code with no text would show as itself: `housing_allowance.max_costs`, `income_...`.
      expect(container.textContent).not.toMatch(
        /[a-z]+_[a-z_]+|[a-z]+\.[a-z]+_/,
      );
      expect(await violations(container)).toEqual([]);
      unmount();
    }
    // Three renders with an axe run each: about 1.5 s alone, near the 5 s default when the whole
    // suite runs in parallel (task 10.4).
  }, 15_000);

  it("says why there is no amount when the rules could not compute one, and what is missing", async () => {
    const view: S["BenefitsView"] = {
      benefits: [
        {
          ...filled.benefits[1]!,
          status: "not_relevant",
          trace: refusedTrace,
          missing: ["housing.rent_monthly", "yleistuki.full_daily"],
        },
      ],
    };
    serve(view);
    const { container } = renderIn("en", <Benefits />);
    const card = (
      await screen.findByRole("heading", { name: "social assistance" })
    ).closest("li")!;
    expect(
      within(card).getByText(
        /Something this calculation needs isn't in your file yet/,
      ),
    ).toBeTruthy();
    const missing = within(card).getByRole("list", {
      name: "Still needed to work this out",
    });
    expect(
      within(missing)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["Your monthly rent", "Full general support a day"]);
    expect(screen.queryByRole("button", { name: calculated })).toBeNull();
    expectOnlyValues(container, []);
    expect(await violations(container)).toEqual([]);
  });

  it("shows a decision the rules could not recompute without an amount of ours", async () => {
    const base = withTrace.benefits[0]!;
    serve({
      benefits: [
        {
          ...base,
          reproduction: {
            ...base.reproduction!,
            calculated_amount: null,
            differs: false,
            missing: ["housing.rent_monthly"],
            trace: refusedTrace,
          },
        },
      ],
    });
    renderIn("en", <Benefits />);
    const check = await screen.findByRole("group", {
      name: "Does the decision match our calculation?",
    });
    expect(chips(check)).toEqual([["neutral", "Not recomputed"]]);
    expect(within(check).getByText("Not calculated")).toBeTruthy();
    expect(
      within(check).getByText(
        "We couldn't recompute this decision from what is in your file.",
      ),
    ).toBeTruthy();
    expect(within(check).getByText("Your monthly rent")).toBeTruthy();
  });
});
