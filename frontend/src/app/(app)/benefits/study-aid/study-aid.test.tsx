import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { locales } from "@/i18n/locale";
import type { components } from "@/lib/api/schema";
import { expectOnlyValues, messages, renderIn, violations } from "@/test-utils";

import { Benefits } from "../benefits";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

// jsdom has no ResizeObserver, which the slider measures its thumb with.
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
);

const eur = (cents: number): S["Money"] => ({ cents, currency: "EUR" });
const sourced = (
  cents: number,
  provenance: S["ProvenanceKind"] = "calculated",
): S["SourcedMoney"] => ({ value: eur(cents), provenance });
const FACT = "0190a000-0000-7000-8000-0000000000f1";
const fact = { type: "fact", id: FACT } as const;

// Iida's year at 2026-10-05 (TEST values): aid of 575,38 in January to April and September to
// December, pay 2 000,00 in January to September, estimated at 3 000,00 after.
const AID = new Set([1, 2, 3, 4, 9, 10, 11, 12]);

function month(
  n: number,
  aid: boolean[] | null = null,
): S["StudyAidMonthView"] {
  const first = `2026-${String(n).padStart(2, "0")}-01`;
  const hasAid = AID.has(n);
  const estimated = n >= 10;
  const pay = estimated ? 300000 : 200000;
  const aidCents = hasAid ? 57538 : 0;
  return {
    month: first,
    earned: sourced(n <= 2 ? 0 : pay, estimated ? "estimated" : "user"),
    earned_basis:
      n <= 2 ? "not_recorded" : estimated ? "estimated" : "confirmed",
    earned_fact: n <= 2 || estimated ? null : fact,
    other: sourced(0, "user"),
    other_fact: null,
    aid: sourced(aidCents, "user"),
    aid_fact: hasAid ? fact : null,
    aid_status: hasAid ? (n <= 10 ? "paid" : "planned") : null,
    given_up: aid?.[0] ?? false,
    counted: sourced(n <= 2 ? 0 : pay, estimated ? "estimated" : "calculated"),
  };
}
const months = Array.from({ length: 12 }, (_, i) => month(i + 1));

const trace: S["StudyAidTraceView"] = {
  year: 2026,
  month: "2026-10-01",
  rules_version: "2026-11-21",
  steps: [
    {
      code: "study_aid.limit",
      inputs: [
        {
          name: "aid_months",
          value: {
            value: { type: "integer", value: 8 },
            provenance: "calculated",
          },
          sources: [],
        },
      ],
      parameters: [
        {
          name: "study_aid.aid_month_limit",
          value: "1118",
          unit: "eur",
          valid_from: "2025-01-01",
          valid_to: "2027-01-01",
          source: {
            kind: "external",
            title: "Kela: Tulojen vaikutus korkeakoulussa",
            url: "https://example.test/kela",
            page_url: null,
            published: "2026-09-26",
            read_on: "2026-11-21",
          },
          assumed_unchanged: false,
        },
      ],
      rules: [
        {
          kind: "external",
          title: "Kela: Tulojen vaikutus korkeakoulussa",
          url: "https://example.test/kela",
          page_url: null,
          published: "2026-09-26",
          read_on: "2026-11-21",
        },
      ],
      result: {
        value: { type: "money", value: eur(2236400) },
        provenance: "calculated",
      },
    },
    {
      code: "study_aid.counted_so_far",
      inputs: [
        {
          name: "counted.2026_09",
          value: {
            value: { type: "money", value: eur(200000) },
            provenance: "calculated",
          },
          sources: [],
        },
      ],
      parameters: [],
      rules: [
        {
          kind: "external",
          title: "Kela: Tulojen vaikutus korkeakoulussa",
          url: "https://example.test/kela",
          page_url: null,
          published: "2026-09-26",
          read_on: "2026-11-21",
        },
      ],
      result: {
        value: { type: "money", value: eur(1840000) },
        provenance: "calculated",
      },
    },
  ],
  assumptions: [
    "earned_income_estimated",
    "no_income_from_abroad",
    "studies_all_year",
  ],
  reason: null,
};

/** The year's figures; `excess` over the limit of 22 364,00, three months recovered when above. */
function figures(excess: number): S["StudyAidResultView"] {
  const atRisk = excess > 37400;
  const aid = eur(57538);
  return {
    month: "2026-10-01",
    months,
    aid_months: 8,
    counted_so_far: sourced(1840000),
    estimate: sourced(300000, "estimated"),
    projection: sourced(2236400 + excess, "estimated"),
    limit: sourced(2236400),
    tolerance: sourced(37400),
    headroom: sourced(433800),
    excess: sourced(excess, "estimated"),
    recovery: {
      months: atRisk ? ["2026-12-01", "2026-11-01", "2026-10-01"] : [],
      aid: sourced(atRisk ? 172614 : 0, "estimated"),
      surcharge: sourced(atRisk ? 12946 : 0, "estimated"),
      total: sourced(atRisk ? 185560 : 0, "estimated"),
    },
    give_up: atRisk
      ? {
          months: [
            { month: "2026-12-01", aid, action: "cancel" },
            { month: "2026-11-01", aid, action: "cancel" },
            { month: "2026-10-01", aid, action: "return" },
          ],
          aid: eur(172614),
          limit_after: sourced(2907500, "estimated"),
        }
      : { months: [], aid: eur(0), limit_after: sourced(2236400) },
    provenance: "estimated",
    trace,
  };
}

const view = (
  result: S["StudyAidResultView"] | null,
  rest: Partial<S["StudyAidView"]> = {},
): S["StudyAidView"] => ({
  today: "2026-10-05",
  year: 2026,
  applies: result !== null,
  reason: result === null ? "not_a_student" : null,
  return_by: "2027-04-30",
  result,
  ...rest,
});

const atRisk = view(figures(503600));
const within_ = view(figures(0));
const noAid = view(
  {
    ...figures(0),
    months: months.map((m) => ({
      ...m,
      aid: sourced(0, "calculated"),
      aid_fact: null,
      aid_status: null,
    })),
    aid_months: 0,
    estimate: null,
    limit: null,
    tolerance: null,
    headroom: null,
    excess: null,
    recovery: null,
    give_up: null,
    trace: { ...trace, steps: [], assumptions: [], reason: "no_aid_months" },
  },
  { reason: "no_aid_months" },
);

const benefits: S["BenefitsView"] = { benefits: [] };

function serve(
  study: S["StudyAidView"],
  preview: S["StudyAidView"] | number = within_,
) {
  const sent = {
    previews: [] as unknown[],
    commands: [] as { body: unknown; key: string | null }[],
  };
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/benefits") return Response.json(benefits);
    if (path === "/api/v1/study-aid") return Response.json(study);
    if (path === "/api/v1/study-aid/preview") {
      sent.previews.push(await request.json());
      return typeof preview === "number"
        ? Response.json({ detail: [] }, { status: preview })
        : Response.json(preview);
    }
    if (path === "/api/v1/commands/record_study_aid") {
      sent.commands.push({
        body: await request.json(),
        key: request.headers.get("idempotency-key"),
      });
      return Response.json({
        event_id: "0190a000-0000-7000-8000-0000000000e1",
        replayed: false,
        objects: [],
      });
    }
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return sent;
}

const titleOf = (locale: (typeof locales)[number]) =>
  messages[locale].benefits.studyAid.title;
const card = (locale: (typeof locales)[number]) =>
  screen.findByRole("region", { name: titleOf(locale) });

// Every figure and date the card shows in Finnish, longest first, a bare year last.
const FI_VALUES = [
  "joulukuu 2026",
  "marraskuu 2026",
  "lokakuu 2026",
  "syyskuu 2026",
  "tammikuu 2026",
  "helmikuu 2026",
  "maaliskuu 2026",
  "huhtikuu 2026",
  "toukokuu 2026",
  "kesäkuu 2026",
  "heinäkuu 2026",
  "elokuu 2026",
  "3 000,00 € kuukaudessa",
  "3 000,00 €",
  "27 400,00 €",
  "22 364,00 €",
  "18 400,00 €",
  "4 338,00 €",
  "1 855,60 €",
  "2 000,00 €",
  "575,38 €",
  "0,00 €",
  "3 kuukaudelta",
  "3 kuukaudesta",
  "8 tukikuukautta",
  "30. huhtikuuta 2027",
  "2026",
];

describe("the study grant card on Benefits", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });
  afterEach(() => {
    delete document.documentElement.dataset.theme;
    window.location.hash = "";
    window.history.replaceState(null, "", "/");
  });

  const studyAidUrls = () =>
    fetchMock.mock.calls
      .map(([r]) => new URL(r.url))
      .filter((url) => url.pathname === "/api/v1/study-aid")
      .map((url) => url.search);

  it("fetches the current year, or the year a link carries when it is an integer", async () => {
    serve(atRisk);
    const first = renderIn("en", <Benefits />);
    await card("en");
    expect(new Set(studyAidUrls())).toEqual(new Set([""]));
    first.unmount();

    fetchMock.mockClear();
    window.history.replaceState(null, "", "/benefits?year=2025#study-aid");
    // jsdom has no scrollIntoView, which the card calls for a link to it.
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    serve(atRisk);
    const second = renderIn("en", <Benefits />);
    await card("en");
    await waitFor(() => expect(scroll).toHaveBeenCalled());
    expect(new Set(studyAidUrls())).toEqual(new Set(["?year=2025"]));
    second.unmount();

    for (const bad of ["abc", "2025.5", "20x5", ""]) {
      fetchMock.mockClear();
      window.history.replaceState(null, "", `/benefits?year=${bad}`);
      serve(atRisk);
      const again = renderIn("en", <Benefits />);
      await card("en");
      expect(new Set(studyAidUrls())).toEqual(new Set([""]));
      again.unmount();
    }
  });

  it("at risk: the limit as a bar and figures, what Kela would recover, the months to cancel and return by the return date", async () => {
    serve(atRisk);
    renderIn("en", <Benefits />);
    const region = await card("en");
    expect(region.id).toBe("study-aid");

    // The bar says it in words, and the figures are the response's own.
    expect(within(region).getByRole("img").getAttribute("aria-label")).toBe(
      "Income counted so far €18,400.00, projected €27,400.00 for the year, against a limit of €22,364.00",
    );
    const tiles = [...region.querySelectorAll('[data-slot="stat-tile"]')].map(
      (tile) => tile.textContent?.replace(/\s+/g, " "),
    );
    expect(tiles).toEqual([
      "Income counted so far€18,400.00Calculated",
      "Limit for 8 months of aid€22,364.00Calculated",
      "Room left to earn, tolerance included€4,338.00Calculated",
      "Income counted for 2026, projected€27,400.00Estimate",
    ]);
    expect(
      within(region).getByText(/counted at €3,000.00 a month/),
    ).toBeTruthy();
    expect(
      within(region)
        .getAllByText("May pass the limit")
        .map((e) =>
          e.closest('[data-slot="status-chip"]')?.getAttribute("data-tone"),
        ),
    ).toEqual(["warning"]);

    const text = region.textContent?.replace(/\s+/g, " ");
    expect(text).toContain(
      "Kela would recover €1,855.60 for 3 months of grant.",
    );
    expect(text).toContain("To avoid it, give up 3 months.");
    expect(text).toContain(
      "Cancel December 2026 and November 2026, which aren't paid yet.",
    );
    expect(text).toContain(
      "Return October 2026, already paid, by April 30, 2027.",
    );
    expect(within(region).getByText("April 30, 2027").tagName).toBe("TIME");
    expect(text).toContain("Not included: income from abroad");
  });

  it("lists the twelve months with each value's provenance and the estimate's label", async () => {
    serve(atRisk);
    renderIn("en", <Benefits />);
    const region = await card("en");
    const table = within(region).getByRole("table", {
      name: "Study grant and income by month, 2026",
    });
    const rows = within(table)
      .getAllByRole("row")
      .map((row) =>
        [...row.querySelectorAll("th, td")].map((cell) =>
          cell.textContent?.replace(/\s+/g, " "),
        ),
      );
    expect(rows).toHaveLength(13);
    expect(rows[0]).toEqual([
      "Month",
      "Grant",
      "Earned income",
      "Other income",
      "Counted",
    ]);
    // January: paid aid, no pay recorded (counted as none).
    expect(rows[1]).toEqual([
      "January 2026",
      "€575.38Told by youPaid",
      "€0.00Not recorded, counted as none",
      "€0.00",
      "€0.00Calculated",
    ]);
    // May: no aid that month.
    expect(rows[5]).toEqual([
      "May 2026",
      "No aid",
      "€2,000.00Told by you",
      "€0.00",
      "€2,000.00Calculated",
    ]);
    // September: paid aid and recorded pay, each from the fact it was read from.
    expect(rows[9]).toEqual([
      "September 2026",
      "€575.38Told by youPaid",
      "€2,000.00Told by you",
      "€0.00",
      "€2,000.00Calculated",
    ]);
    // November: planned aid and an estimated pay.
    expect(rows[11]).toEqual([
      "November 2026",
      "€575.38Told by youPlanned",
      "€3,000.00Estimate",
      "€0.00",
      "€3,000.00Estimate",
    ]);
    // A badge with a fact opens where the value comes from.
    expect(
      within(table).getAllByRole("button", {
        name: "Told by you. Show where this comes from",
      }).length,
    ).toBeGreaterThan(0);
  });

  it("within the limit: says nothing would be recovered and gives no months to give up", async () => {
    serve(within_);
    renderIn("en", <Benefits />);
    const region = await card("en");
    expect(
      within(region).getByText(
        "Nothing would be recovered: the income counted stays within the limit, including Kela's tolerance.",
      ),
    ).toBeTruthy();
    expect(within(region).queryByText(/To avoid it/)).toBeNull();
    expect(
      within(region)
        .getByText("Within the limit")
        .closest('[data-slot="status-chip"]')
        ?.getAttribute("data-tone"),
    ).toBe("success");
  });

  it("opens the calculation: the engine's steps in words, month inputs by their month", async () => {
    serve(atRisk);
    renderIn("en", <Benefits />);
    const region = await card("en");
    const user = userEvent.setup();
    await user.click(
      within(region).getByRole("button", {
        name: "How the limit for 2026 was calculated",
      }),
    );
    expect(
      within(region).getByRole("heading", {
        name: "Income limit for the year",
      }),
    ).toBeTruthy();
    expect(
      within(region).getByText("Limit for each month with aid"),
    ).toBeTruthy();
    expect(
      within(region).getByText("Income counted, September 2026"),
    ).toBeTruthy();
    expect(
      within(region).getByText(
        "Income from abroad is not added, though Kela adds it.",
      ),
    ).toBeTruthy();
  });

  it("without aid months: says so, starts at the editor and has no figures or controls", async () => {
    serve(noAid);
    renderIn("en", <Benefits />);
    const region = await card("en");
    expect(
      within(region).getByText(
        /No months with study grant are recorded for 2026/,
      ),
    ).toBeTruthy();
    expect(
      within(region)
        .getByText("Not calculated")
        .closest('[data-slot="status-chip"]')
        ?.getAttribute("data-tone"),
    ).toBe("neutral");
    expect(within(region).queryByRole("table")).toBeNull();
    expect(within(region).queryByRole("slider")).toBeNull();
    expect(
      within(region).getByRole("form", {
        name: "Months with study grant in 2026",
      }),
    ).toBeTruthy();
    expect(
      within(region)
        .getAllByRole("checkbox")
        .every((box) => !(box as HTMLInputElement).checked),
    ).toBe(true);
    // The page starts with the editor open: nothing takes focus from the reader.
    expect(region.contains(document.activeElement)).toBe(false);
  });

  it("is not shown to someone who isn't a student, or when the view fails", async () => {
    serve(view(null));
    const { unmount } = renderIn("en", <Benefits />);
    await screen.findByRole("heading", { name: "No benefits to show yet" });
    await act(async () => {});
    expect(screen.queryByRole("region", { name: titleOf("en") })).toBeNull();
    unmount();

    fetchMock.mockImplementation(async (request) =>
      new URL(request.url).pathname === "/api/v1/benefits"
        ? Response.json(benefits)
        : Response.json({ detail: "unknown" }, { status: 500 }),
    );
    renderIn("en", <Benefits />);
    await screen.findByRole("heading", { name: "No benefits to show yet" });
    await act(async () => {});
    expect(screen.queryByRole("region", { name: titleOf("en") })).toBeNull();
  });

  describe("the months editor", () => {
    async function open() {
      const sent = serve(atRisk);
      renderIn("en", <Benefits />);
      const region = await card("en");
      const user = userEvent.setup();
      await user.click(
        within(region).getByRole("button", {
          name: "Edit the months with study grant",
        }),
      );
      return { sent, region, user };
    }

    it("starts from the recorded months and sends all twelve, an unchecked month as zero", async () => {
      const { sent, region, user } = await open();
      const box = (label: string) =>
        within(region).getByRole("checkbox", { name: label });
      expect((box("September 2026") as HTMLInputElement).checked).toBe(true);
      expect((box("May 2026") as HTMLInputElement).checked).toBe(false);
      const amount = (month: string) =>
        within(region).getByRole("textbox", {
          name: `Amount for ${month}, in euros`,
        }) as HTMLInputElement;
      expect(amount("September 2026").value).toBe("575,38");
      expect(amount("May 2026").disabled).toBe(true);

      // Change December, drop November, add May.
      await user.clear(amount("December 2026"));
      await user.type(amount("December 2026"), "600");
      await user.click(box("November 2026"));
      await user.click(box("May 2026"));
      await user.type(amount("May 2026"), "575.38");
      await user.click(
        within(region).getByRole("button", { name: "Save the months" }),
      );

      await waitFor(() => expect(sent.commands).toHaveLength(1));
      const body = sent.commands[0].body as {
        year: number;
        months: { month: string; amount: S["Money"] }[];
      };
      expect(sent.commands[0].key).toBeTruthy();
      expect(body.year).toBe(2026);
      expect(body.months).toHaveLength(12);
      const cents = Object.fromEntries(
        body.months.map((m) => [m.month, m.amount.cents]),
      );
      expect(cents["2026-12-01"]).toBe(60000);
      expect(cents["2026-11-01"]).toBe(0);
      expect(cents["2026-05-01"]).toBe(57538);
      expect(cents["2026-09-01"]).toBe(57538);
      expect(cents["2026-06-01"]).toBe(0);
      expect(body.months.every((m) => m.amount.currency === "EUR")).toBe(true);
      // The view is read again, and the editor closes with a note.
      expect(
        await within(region).findByText("The months are saved."),
      ).toBeTruthy();
      expect(
        fetchMock.mock.calls.filter(
          ([r]) => new URL(r.url).pathname === "/api/v1/study-aid",
        ).length,
      ).toBeGreaterThanOrEqual(2);
    });

    it("moves focus into the editor when it opens, back to the Edit button after Cancel and after saving, and Cancel sends nothing", async () => {
      const { sent, region, user } = await open();
      // Opened: the Edit button is gone and focus is on the editor's heading.
      const heading = within(region).getByRole("heading", {
        name: "Months with study grant in 2026",
      });
      expect(document.activeElement).toBe(heading);
      expect(
        within(region).queryByRole("button", {
          name: "Edit the months with study grant",
        }),
      ).toBeNull();

      await user.click(within(region).getByRole("button", { name: "Cancel" }));
      const edit = within(region).getByRole("button", {
        name: "Edit the months with study grant",
      });
      expect(edit.hasAttribute("aria-expanded")).toBe(false);
      expect(document.activeElement).toBe(edit);
      expect(within(region).queryByRole("form")).toBeNull();
      expect(within(region).queryByText("The months are saved.")).toBeNull();
      expect(sent.commands).toEqual([]);

      // Opened again, changed and saved: the Edit button gets focus back.
      await user.click(edit);
      expect(document.activeElement).toBe(
        within(region).getByRole("heading", {
          name: "Months with study grant in 2026",
        }),
      );
      await user.click(
        within(region).getByRole("checkbox", { name: "September 2026" }),
      );
      await user.click(
        within(region).getByRole("button", { name: "Save the months" }),
      );
      await within(region).findByText("The months are saved.");
      expect(document.activeElement).toBe(
        within(region).getByRole("button", {
          name: "Edit the months with study grant",
        }),
      );
      expect(sent.commands).toHaveLength(1);
    });

    it("puts one amount into every month", async () => {
      const { sent, region, user } = await open();
      await user.type(
        within(region).getByRole("textbox", {
          name: "One amount for every month",
        }),
        "500",
      );
      await user.click(
        within(region).getByRole("button", { name: "Use for every month" }),
      );
      expect(
        within(
          within(region).getByRole("form", {
            name: "Months with study grant in 2026",
          }),
        )
          .getAllByRole("checkbox")
          .every((box) => (box as HTMLInputElement).checked),
      ).toBe(true);
      await user.click(
        within(region).getByRole("button", { name: "Save the months" }),
      );
      await waitFor(() => expect(sent.commands).toHaveLength(1));
      const body = sent.commands[0].body as {
        months: { amount: S["Money"] }[];
      };
      expect(body.months.map((m) => m.amount.cents)).toEqual(
        Array(12).fill(50000),
      );
    });

    it("refuses a checked month without an amount and sends nothing", async () => {
      const { sent, region, user } = await open();
      await user.click(
        within(region).getByRole("checkbox", { name: "May 2026" }),
      );
      await user.click(
        within(region).getByRole("button", { name: "Save the months" }),
      );
      const error = await within(region).findByText(
        "Enter an amount above zero for May 2026, or uncheck the month.",
      );
      const input = within(region).getByRole("textbox", {
        name: "Amount for May 2026, in euros",
      });
      expect(input.getAttribute("aria-invalid")).toBe("true");
      expect(input.getAttribute("aria-describedby")).toBe(error.id);
      expect(sent.commands).toEqual([]);
    });

    it("shows the API's refusal", async () => {
      const { region, user } = await open();
      fetchMock.mockImplementation(async (request) =>
        new URL(request.url).pathname === "/api/v1/commands/record_study_aid"
          ? Response.json({ detail: "actor_not_permitted" }, { status: 403 })
          : Response.json(atRisk),
      );
      await user.click(
        within(region).getByRole("checkbox", { name: "September 2026" }),
      );
      await user.click(
        within(region).getByRole("button", { name: "Save the months" }),
      );
      expect(await within(region).findByRole("alert")).toBeTruthy();
    });
  });

  describe("the What if controls", () => {
    // The preview comes back after the 300 ms the controls wait.
    const wait = { timeout: 3000 };

    it("asks nothing until a control changes; the suggested months are the engine's and are previewed", async () => {
      const sent = serve(atRisk, within_);
      renderIn("en", <Benefits />);
      const region = await card("en");
      expect(sent.previews).toEqual([]);
      const user = userEvent.setup();
      await user.click(
        within(region).getByRole("button", {
          name: "Try the suggested months",
        }),
      );
      expect(
        (
          within(region).getByRole("checkbox", {
            name: /^December 2026/,
          }) as HTMLInputElement
        ).checked,
      ).toBe(true);
      await waitFor(
        () =>
          expect(sent.previews).toEqual([
            {
              year: 2026,
              given_up: ["2026-10-01", "2026-11-01", "2026-12-01"],
            },
          ]),
        wait,
      );
      expect(
        await within(region).findByText(
          "Nothing would be recovered: the income counted stays within the limit, including Kela's tolerance.",
          undefined,
          wait,
        ),
      ).toBeTruthy();
    });

    it("moves the pay with the keyboard and previews the pay it lands on", async () => {
      const sent = serve(within_, atRisk);
      renderIn("en", <Benefits />);
      const region = await card("en");
      const slider = within(region).getByRole("slider", {
        name: "Expected monthly pay for the months not yet recorded",
      });
      // Starts on the estimate, as the API gives it.
      expect(slider.getAttribute("aria-valuenow")).toBe("3000");
      expect(slider.getAttribute("aria-valuetext")).toBe("€3,000.00 a month");
      expect(
        within(region).getByText("Estimate from your file: €3,000.00 a month"),
      ).toBeTruthy();

      await act(async () => slider.focus());
      const user = userEvent.setup();
      await user.keyboard("{ArrowRight}{ArrowRight}");
      expect(slider.getAttribute("aria-valuenow")).toBe("3100");
      expect(slider.getAttribute("aria-valuetext")).toBe("€3,100.00 a month");
      expect(
        within(region).getByText("Pay tried: €3,100.00 a month"),
      ).toBeTruthy();
      await user.keyboard("{ArrowLeft}");
      expect(slider.getAttribute("aria-valuenow")).toBe("3050");
      await user.keyboard("{Home}");
      expect(slider.getAttribute("aria-valuenow")).toBe("0");
      await user.keyboard("{End}");
      expect(slider.getAttribute("aria-valuenow")).toBe("6000");
      await user.keyboard("{Home}{ArrowRight}");

      const result = await within(region).findByText(
        /Kela would recover €1,855\.60/,
        undefined,
        wait,
      );
      expect(result).toBeTruthy();
      // Debounced: only the pay it settled on was asked for.
      expect(sent.previews).toEqual([
        {
          year: 2026,
          expected_earned: { cents: 5000, currency: "EUR" },
          given_up: [],
        },
      ]);
    });

    it("shows the preview's answer next to the file's, with the months to cancel and return", async () => {
      const sent = serve(within_, atRisk);
      renderIn("en", <Benefits />);
      const region = await card("en");
      const user = userEvent.setup();
      await user.click(
        within(region).getByRole("checkbox", { name: /^September 2026/ }),
      );
      await within(region).findByRole(
        "table",
        {
          name: "Study grant income limit for 2026, now and with your changes",
        },
        wait,
      );
      expect(sent.previews).toEqual([{ year: 2026, given_up: ["2026-09-01"] }]);
      const table = within(region).getByRole("table", {
        name: "Study grant income limit for 2026, now and with your changes",
      });
      const rows = within(table)
        .getAllByRole("row")
        .map((row) =>
          [...row.querySelectorAll("th, td")].map((cell) =>
            cell.textContent?.replace(/\s+/g, " "),
          ),
        );
      expect(rows).toEqual([
        ["", "Now", "With your changes"],
        ["Income counted for 2026", "€22,364.00Estimate", "€27,400.00Estimate"],
        ["Limit", "€22,364.00Calculated", "€22,364.00Calculated"],
        ["Over the limit", "€0.00Estimate", "€5,036.00Estimate"],
        ["Kela would recover", "Nothing", "€1,855.60Estimate"],
      ]);
      const text = region.textContent?.replace(/\s+/g, " ");
      expect(text).toContain(
        "Return October 2026, already paid, by April 30, 2027.",
      );
    });

    it("clears the choices", async () => {
      serve(within_, atRisk);
      renderIn("en", <Benefits />);
      const region = await card("en");
      const user = userEvent.setup();
      const reset = within(region).getByRole("button", { name: "Start over" });
      expect((reset as HTMLButtonElement).disabled).toBe(true);
      await user.click(
        within(region).getByRole("checkbox", { name: /^September 2026/ }),
      );
      expect((reset as HTMLButtonElement).disabled).toBe(false);
      await within(region).findByText(
        /Kela would recover €1,855\.60/,
        undefined,
        wait,
      );
      await user.click(reset);
      await waitFor(
        () =>
          expect(
            within(region).queryByText(/Kela would recover €1,855\.60/),
          ).toBeNull(),
        wait,
      );
    });

    it("says so when the engine refuses the choices (422)", async () => {
      serve(within_, 422);
      renderIn("en", <Benefits />);
      const region = await card("en");
      const user = userEvent.setup();
      await user.click(
        within(region).getByRole("checkbox", { name: /^September 2026/ }),
      );
      expect(
        await within(region).findByText(
          "These choices can't be calculated. Change the pay or the months.",
          undefined,
          wait,
        ),
      ).toBeTruthy();
    });

    it("has no pay slider when every month has its own pay", async () => {
      serve(view({ ...figures(0), estimate: null }));
      renderIn("en", <Benefits />);
      const region = await card("en");
      expect(within(region).queryByRole("slider")).toBeNull();
      expect(
        within(region).getByRole("group", {
          name: "Months of grant to give up",
        }),
      ).toBeTruthy();
    });
  });

  describe.each(locales)("in %s", (locale) => {
    it("renders, with only the API's figures and no serious axe violation at 1280 and 360 px in both themes", async () => {
      serve(atRisk);
      const { container } = renderIn(locale, <Benefits />);
      const region = await card(locale);
      await act(async () => {});
      const width = window.innerWidth;
      try {
        for (const theme of ["light", "dark"]) {
          document.documentElement.dataset.theme = theme;
          for (const size of [1280, 360]) {
            window.innerWidth = size;
            await act(async () => {
              window.dispatchEvent(new Event("resize"));
            });
            expect(await violations(container)).toEqual([]);
          }
        }
      } finally {
        window.innerWidth = width;
      }
      if (locale === "fi") expectOnlyValues(region, FI_VALUES);
    }, 30_000);
  });
});
