import { readFileSync } from "node:fs";
import { join } from "node:path";

import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Locale } from "@/i18n/locale";
import type { components } from "@/lib/api/schema";
import { messages, renderIn, violations } from "@/test-utils";

import { catalog, changes, file, me, specs } from "./fixtures";
import { WhatIf } from "./what-if";

type S = components["schemas"];
type Type = S["ScenarioType"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

const example = (name: string) =>
  JSON.parse(
    readFileSync(
      join(import.meta.dirname, "../../../../../docs/api/examples", name),
      "utf8",
    ),
  );
// Aleksi taking a job, as the preview and the saved scenario answer.
const previewExample = example(
  "scenario-preview.json",
) as S["ScenarioResultView"];
const savedExample = example("scenario-saved.json") as S["ScenarioDetail"];

const ID = "0190a000-0000-7000-8000-0000000000f1";

/** The example's numbers under another type, with that type's changes and their sources. */
const resultOf = (
  type: Type,
  unresolved: string[] = [],
): S["ScenarioResultView"] => ({
  ...previewExample,
  type,
  current_month: "2026-11-01",
  changes: changes[type],
  what_changes: specs[type].what_changes.map((w) => w.code),
  what_changes_sources: specs[type].what_changes.flatMap((w) =>
    w.source
      ? [
          {
            code: w.code,
            statute_id: w.source.statute_id,
            section_key: w.source.section_key,
            section_version_id: unresolved.includes(w.code)
              ? null
              : sectionId(w.source.statute_id, w.source.section_key),
          },
        ]
      : [],
  ),
});

/** A section version id per section (synthetic). */
const sectionId = (statute: string, section: string) =>
  `0190a000-0000-7000-8000-${[...`${statute}|${section}`]
    .reduce((n, c) => (n * 31 + c.charCodeAt(0)) % 1_000_000_007, 7)
    .toString()
    .padStart(12, "0")}`;

type Server = {
  previews: unknown[];
  saves: unknown[];
  confirms: unknown[];
  status: S["ScenarioStatus"];
};

/** The API as these tests need it; each test may refuse a route by `refuse`. */
function serve(
  options: {
    type?: Type;
    saved?: S["ScenarioItem"][];
    refuse?: Record<string, { status: number; body: unknown }>;
    detail?: Partial<S["ScenarioDetail"]>;
    spec?: S["CatalogView"];
    // Codes whose source the corpus holds no wording of.
    unresolved?: string[];
  } = {},
): Server {
  const server: Server = {
    previews: [],
    saves: [],
    confirms: [],
    status: "saved",
  };
  let type: Type = options.type ?? "take_job";
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    const refused = options.refuse?.[`${request.method} ${path}`];
    if (refused) return Response.json(refused.body, { status: refused.status });
    const body =
      request.method === "POST" ? await request.clone().json() : null;
    if (path === "/api/v1/catalog")
      return Response.json(options.spec ?? catalog);
    if (path === "/api/v1/file") return Response.json(file);
    if (path === "/api/v1/me") return Response.json(me);
    if (path === "/api/v1/scenarios")
      return Response.json({ scenarios: options.saved ?? [] });
    if (path === "/api/v1/scenarios/preview") {
      server.previews.push(body);
      type = body.type;
      return Response.json(resultOf(body.type, options.unresolved));
    }
    if (path === "/api/v1/commands/save_scenario") {
      server.saves.push(body);
      type = body.type;
      return Response.json({
        event_id: "0190a000-0000-7000-8000-0000000000e1",
        replayed: false,
        objects: [{ type: "scenario", id: ID, status: "saved" }],
      });
    }
    if (path === "/api/v1/commands/confirm_life_event") {
      server.confirms.push(body);
      server.status = "confirmed";
      return Response.json({
        event_id: "0190a000-0000-7000-8000-0000000000e2",
        replayed: false,
        objects: [{ type: "scenario", id: ID, status: "confirmed" }],
      });
    }
    if (path === `/api/v1/scenarios/${ID}`) {
      const saved = server.saves.at(-1) as
        { inputs: S["ScenarioDetail"]["inputs"] } | undefined;
      return Response.json({
        ...savedExample,
        id: ID,
        type,
        status: server.status,
        inputs: saved?.inputs ?? savedExample.inputs,
        result: resultOf(type, options.unresolved),
        ...options.detail,
      });
    }
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return server;
}

/** Every amount, month and date of the payloads as `locale` formats them. */
function shown(locale: Locale, ...payloads: unknown[]): string[] {
  const out = new Set<string>();
  const money = new Intl.NumberFormat(locale, {
    style: "currency",
    currency: "EUR",
  });
  const signed = new Intl.NumberFormat(locale, {
    style: "currency",
    currency: "EUR",
    signDisplay: "exceptZero",
  });
  const month = new Intl.DateTimeFormat(locale, {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
  const day = new Intl.DateTimeFormat(locale, {
    dateStyle: "long",
    timeZone: "UTC",
  });
  const walk = (value: unknown, key = "") => {
    if (Array.isArray(value)) value.forEach((v) => walk(v, key));
    else if (value && typeof value === "object") {
      const o = value as Record<string, unknown>;
      if (typeof o.cents === "number") {
        out.add(money.format(o.cents / 100));
        out.add(signed.format(o.cents / 100));
      }
      for (const [k, v] of Object.entries(o)) walk(v, k);
    } else if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value)) {
      const date = new Date(`${value}T00:00:00Z`);
      out.add(month.format(date));
      if (key === "rules_version") out.add(day.format(date));
    }
  };
  payloads.forEach((p) => walk(p));
  return [...out];
}

/** The statute and section a what-changes item cites, as the page words them. */
function citations(locale: Locale, type: Type): string[] {
  return specs[type].what_changes.flatMap(({ source }) =>
    source
      ? [
          locale === "en"
            ? `${source.statute_id}, section ${source.section_key}`
            : `${source.statute_id}, ${source.section_key} §`,
        ]
      : [],
  );
}

/** Fails if the text has a digit that is none of `allowed` (every value comes from a response). */
function expectOnlyFrom(element: Element, allowed: string[]) {
  const plain = (text: string) => text.replace(/\s+/g, " ");
  let text = plain(element.textContent ?? "");
  for (const value of [...allowed].sort((a, b) => b.length - a.length))
    text = text.replaceAll(plain(value), "");
  // The tokens left with a digit in them name what no response holds.
  expect(text.match(/\S*\d\S*/g)).toBeNull();
}

/** The DOM rules at the two widths the phase names (jsdom has no layout; 6.14 checks that). */
async function axeAtBothWidths(element: Element) {
  const results: string[][] = [];
  const before = window.innerWidth;
  try {
    for (const width of [1280, 360]) {
      window.innerWidth = width;
      window.dispatchEvent(new Event("resize"));
      results.push(await violations(element));
    }
  } finally {
    window.innerWidth = before;
    window.dispatchEvent(new Event("resize"));
  }
  expect(results).toEqual([[], []]);
}

const en = messages.en.whatIf;
const user = () => userEvent.setup();

/** The group of the input named `name`, by its question as the spec's texts word it. */
const group = (locale: Locale, name: string) =>
  screen.getByRole("group", {
    name: (messages[locale].whatIf.inputs as Record<string, { label: string }>)[
      name
    ].label,
  });

describe("What if", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    // The browser's clock is months off the server's today (`me`, 11 Nov 2026): the form offers
    // its months from the server's.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2027-03-01T12:00:00Z"));
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("offers the four types, shows no form until one is picked and nothing saved yet", async () => {
    serve();
    const { container } = renderIn("en", <WhatIf />);
    const pick = (
      await screen.findByRole("heading", { name: en.pickTitle })
    ).closest("section")!;
    expect(
      within(pick)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual([
      "I take a jobHow pay would change your benefits, month by month.",
      "My job endsWhat you could receive and what to apply for.",
      "I move or my rent changesHow a new home or rent affects your housing allowance.",
      "My household changesMoving in together, separating or a child joining the household.",
    ]);
    expect(
      screen.queryByRole("heading", { name: "Saved scenarios" }),
    ).toBeNull();
    // No form on the page itself; the assistant's panel beside it has its question bar.
    expect(pick.parentElement!.querySelector("form, input")).toBeNull();
    expect(container.textContent).not.toMatch(/\d/);
    await axeAtBothWidths(container);
  });

  it("offers the months from the server's today, not the browser's", async () => {
    serve();
    const u = user();
    renderIn("en", <WhatIf />);
    await u.click(await screen.findByRole("button", { name: /^I take a job/ }));

    // The browser says March 2027; `me` says 11 Nov 2026, as the demo clock does.
    const months = within(group("en", "start_month")).getAllByRole("option");
    expect(
      months.map((o) => (o as HTMLOptionElement).value).filter(Boolean),
    ).toEqual(["2026-11-01", "2026-12-01", "2027-01-01", "2027-02-01"]);
  });

  it("shows the load error instead of the form when the server's today can't be read", async () => {
    serve({
      refuse: { "GET /api/v1/me": { status: 500, body: { detail: "x" } } },
    });
    const u = user();
    renderIn("en", <WhatIf />);
    await u.click(await screen.findByRole("button", { name: /^I take a job/ }));

    await screen.findAllByRole("alert");
    expect(screen.queryByRole("form", { name: "I take a job" })).toBeNull();
  });

  it("shows a type without a spec as coming, not as a choice", async () => {
    serve({
      spec: {
        ...catalog,
        scenario_types: [
          { code: "take_job", spec: null },
          ...catalog.scenario_types.slice(1),
        ],
      },
    });
    renderIn("en", <WhatIf />);
    const button = await screen.findByRole("button", { name: /^I take a job/ });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    expect(
      within(button)
        .getByText("Coming")
        .closest("[data-slot=status-chip]")
        ?.getAttribute("data-tone"),
    ).toBe("neutral");
  });

  it("fills the take job form from the file, previews as you type, and shows the result from the response", async () => {
    const server = serve();
    const u = user();
    const { container } = renderIn("en", <WhatIf />);
    await u.click(await screen.findByRole("button", { name: /^I take a job/ }));

    // Earned income in the file is 0, below the minimum pay of 1: the field starts empty.
    const pay = within(group("en", "gross_monthly_pay")).getByRole("textbox");
    expect((pay as HTMLInputElement).value).toBe("");
    expect(
      screen.getByText("Fill in all the details to see the result."),
    ).toBeTruthy();
    expect(screen.getByText("Between €1 and €20,000.")).toBeTruthy();
    await axeAtBothWidths(container);

    await u.type(pay, "1600");
    await u.click(
      within(group("en", "work_time")).getByRole("radio", {
        name: "Full time",
      }),
    );
    await u.selectOptions(
      within(group("en", "start_month")).getByRole("combobox"),
      "2026-12-01",
    );
    await u.click(
      within(group("en", "duration")).getByRole("radio", {
        name: "Three months",
      }),
    );
    expect(server.previews).toEqual([]); // not complete yet: nothing asked
    await u.click(
      within(group("en", "replaces_current_job")).getByRole("radio", {
        name: "Yes",
      }),
    );

    const result = (
      await screen.findByRole("heading", { name: "Result", level: 2 })
    ).closest("section")!;
    expect(server.previews.at(-1)).toEqual({
      type: "take_job",
      inputs: {
        gross_monthly_pay: { cents: 160000, currency: "EUR" },
        work_time: "full_time",
        start_month: "2026-12-01",
        duration: "three_months",
        replaces_current_job: true,
      },
    });

    // The headline is the response's total difference, signed, as the result's leading figure.
    const headline = result.querySelector<HTMLElement>(
      '[data-slot="stat-tile"]',
    )!;
    expect(headline.dataset.highlighted).toBe("true");
    expect(headline.querySelector("dt")!.textContent).toBe(
      "Change in your wages and benefits, before tax",
    );
    expect(within(headline).getByText("+€218.58")).toBeTruthy();
    // One block a benefit, then the wages and the total, each a table by month.
    const names = within(result)
      .getAllByRole("heading", { level: 3 })
      .map((h) => h.textContent);
    expect(names).toEqual([
      "general support",
      "housing allowance",
      "social assistance",
      "Your wages, before tax",
      "Your wages + benefits, before tax",
    ]);
    const housing = within(result)
      .getByRole("heading", { name: "housing allowance" })
      .closest("section")!;
    const table = within(housing).getByRole("table", {
      name: "housing allowance, month by month",
    });
    expect(
      within(table)
        .getAllByRole("columnheader")
        .map((c) => c.textContent),
    ).toEqual(["Month", "Without the change", "With the change", "Difference"]);
    const november = within(table).getByRole("row", { name: /November 2026/ });
    // The housing allowance is where a decision pays another amount than the calculation.
    expect(
      within(november).getByText("The decision pays €412.00"),
    ).toBeTruthy();
    expect(within(november).getByText("-€137.90")).toBeTruthy();
    // The totals have their bars too, hidden from assistive technology.
    const total = within(result)
      .getByRole("heading", { name: "Your wages + benefits, before tax" })
      .closest("section")!;
    expect(total.querySelector("[aria-hidden=true] .bg-primary")).toBeTruthy();

    // What changes, with the source of what the user does.
    const changesSection = screen
      .getByRole("heading", { name: "What changes", level: 2 })
      .closest("section")!;
    expect(
      within(changesSection).getByText(
        "Tell Kela without delay that the job starts, as a change that may affect your general support.",
      ),
    ).toBeTruthy();
    expect(within(changesSection).getAllByText("Your action")).toHaveLength(2);
    // Each item's kind as a chip, with an icon of its own.
    expect(
      within(changesSection)
        .getAllByText("Your action")
        .map((chip) =>
          chip.closest("[data-slot=status-chip]")?.getAttribute("data-tone"),
        ),
    ).toEqual(["warning", "warning"]);
    expect(
      within(changesSection).getByText("Source: 48/2026, section 22"),
    ).toBeTruthy();

    // Every digit on the page is a value of a response, the file's defaults of the form, or a
    // threshold that the law text in a what-changes item names.
    expectOnlyFrom(container, [
      ...shown("en", previewExample, changes.take_job),
      "€1",
      "€20,000",
      "December 2026",
      "January 2027",
      "February 2027",
      "400 euros",
      ...citations("en", "take_job"),
    ]);
    await axeAtBothWidths(container);

    // How it was calculated, with and without the change, in the shared trace.
    await u.click(
      within(housing).getByRole("button", {
        name: "How this was calculated with the change",
      }),
    );
    expect(
      within(housing).getAllByRole("heading", { level: 4 }).length,
    ).toBeGreaterThan(0);
    expect(
      within(housing).getByText(/The rules did the arithmetic/),
    ).toBeTruthy();
    expect(
      within(housing).getByRole("button", {
        name: "How this was calculated without the change",
      }),
    ).toBeTruthy();
    await axeAtBothWidths(container);
  });

  it("shows where a calculation was refused and that a benefit doesn't apply, instead of an amount", async () => {
    serve();
    const refusing: S["ScenarioResultView"] = {
      ...resultOf("take_job"),
      months: previewExample.months.map((m) => ({
        ...m,
        benefits: m.benefits.map((b) =>
          b.benefit === "toimeentulotuki"
            ? {
                ...b,
                scenario: {
                  amount: null,
                  reason: "missing_fact" as const,
                  missing: ["income.earned_monthly_gross"],
                  applies: true,
                },
                difference: null,
              }
            : b.benefit === "yleistuki"
              ? { ...b, scenario: { ...b.scenario, applies: false } }
              : b,
        ),
      })),
    };
    fetchMock.mockImplementation(async (request) => {
      const path = new URL(request.url).pathname;
      if (path === "/api/v1/scenarios/preview") return Response.json(refusing);
      if (path === "/api/v1/catalog") return Response.json(catalog);
      if (path === "/api/v1/file") return Response.json(file);
      if (path === "/api/v1/me") return Response.json(me);
      if (path === "/api/v1/chat/threads")
        return Response.json({ threads: [] });
      return Response.json({ scenarios: [] });
    });
    const u = user();
    renderIn("en", <WhatIf />);
    await u.click(await screen.findByRole("button", { name: /^I take a job/ }));
    await u.type(
      within(group("en", "gross_monthly_pay")).getByRole("textbox"),
      "1600",
    );
    await u.click(
      within(group("en", "work_time")).getByRole("radio", {
        name: "Full time",
      }),
    );
    await u.selectOptions(
      within(group("en", "start_month")).getByRole("combobox"),
      "2026-12-01",
    );
    await u.click(
      within(group("en", "duration")).getByRole("radio", {
        name: "Three months",
      }),
    );
    await u.click(
      within(group("en", "replaces_current_job")).getByRole("radio", {
        name: "No",
      }),
    );
    const social = (
      await screen.findByRole("heading", { name: "social assistance" })
    ).closest("section")!;
    expect(
      within(social).getAllByText(
        "Something this calculation needs isn't in your file yet, so no amount is calculated.",
      ).length,
    ).toBeGreaterThan(0);
    const general = screen
      .getByRole("heading", { name: "general support" })
      .closest("section")!;
    expect(
      within(general).getAllByText("Does not apply").length,
    ).toBeGreaterThan(0);
  });

  it.each<[Type, Record<string, string>, unknown, string[]]>([
    [
      "take_job",
      {
        gross_monthly_pay: "1600",
        work_time: "Full time",
        start_month: "2026-12-01",
        duration: "Three months",
        replaces_current_job: "Yes",
      },
      {
        gross_monthly_pay: { cents: 160000, currency: "EUR" },
        work_time: "full_time",
        start_month: "2026-12-01",
        duration: "three_months",
        replaces_current_job: true,
      },
      [
        "Earned income: €1,600.00 a month",
        "from December 2026, for 3 months",
        "Main situation: Working full time",
        "For March 2027, the income you had before the job is recorded again, if there was any.",
      ],
    ],
    [
      "job_ends",
      { last_pay_month: "2026-12-01" },
      { last_pay_month: "2026-12-01" },
      ["Earned income: €0.00 a month", "Main situation: Unemployed"],
    ],
    [
      "move_or_rent_change",
      {
        moves: "Yes",
        from_month: "2026-12-01",
        rent: "950",
        municipality: "Helsinki",
      },
      {
        moves: true,
        from_month: "2026-12-01",
        rent: { cents: 95000, currency: "EUR" },
        utilities: { cents: 6000, currency: "EUR" },
        municipality: "091",
      },
      [
        "Rent: €950.00 a month",
        "Water, heating and similar charges: €80.00 a month",
        "Municipality: Helsinki",
      ],
    ],
    [
      "household_change",
      { from_month: "2026-12-01", adults: "2", others_income: "2000" },
      {
        from_month: "2026-12-01",
        adults: 2,
        children: 0,
        others_income: { cents: 200000, currency: "EUR" },
      },
      [
        "Adults in the household: 2 persons",
        "Children in the household: 0 persons",
        "Gross income of the other adults, together: €2,000.00 a month",
      ],
    ],
  ])(
    "%s: renders its form from the spec, previews, saves and confirms",
    async (type, answers, expected, facts) => {
      const server = serve({ type });
      const u = user();
      renderIn("en", <WhatIf />);
      await u.click(
        await screen.findByRole("button", {
          name: new RegExp(`^${en.type[type].title}`),
        }),
      );
      // One field a spec input, in the spec's order.
      // The form is named by its card's heading.
      expect(
        screen.getByRole("heading", { name: en.type[type].title, level: 2 }),
      ).toBeTruthy();
      const form = screen.getByRole("form", { name: en.type[type].title });
      expect(
        within(form)
          .getAllByRole("group")
          .map((g) => g.querySelector("legend")?.textContent),
      ).toEqual(
        specs[type].inputs.map(
          (i) => (en.inputs as Record<string, { label: string }>)[i.name].label,
        ),
      );

      for (const input of specs[type].inputs) {
        const value = answers[input.name];
        if (value === undefined) continue;
        const field = within(group("en", input.name));
        if (input.kind === "month")
          await u.selectOptions(field.getByRole("combobox"), value);
        else if (input.kind === "choice" || input.kind === "boolean")
          await u.click(field.getByRole("radio", { name: value }));
        else {
          const box = field.getByRole(
            input.kind === "municipality" ? "combobox" : "textbox",
          );
          await u.clear(box);
          await u.type(box, value);
        }
      }

      await screen.findByRole("heading", { name: "Result", level: 2 });
      expect(server.previews.at(-1)).toEqual({ type, inputs: expected });

      await u.click(screen.getByRole("button", { name: "Save this scenario" }));
      expect(await screen.findByText(en.saved.justSaved)).toBeTruthy();
      expect(server.saves.at(-1)).toEqual({ type, inputs: expected });
      expect(screen.getByText("Saved", { selector: "span" })).toBeTruthy();
      // The form is gone and the saved result stays on screen.
      expect(
        screen.queryByRole("button", { name: "Save this scenario" }),
      ).toBeNull();
      expect(
        screen.getByRole("heading", { name: "Result", level: 2 }),
      ).toBeTruthy();

      await u.click(screen.getByRole("button", { name: en.confirm.button }));
      const dialog = await screen.findByRole("dialog", {
        name: en.confirm.title,
      });
      const listed = within(dialog)
        .getAllByRole("listitem")
        .map((li) => li.textContent);
      expect(listed).toHaveLength(changes[type].length);
      for (const text of facts) expect(dialog.textContent).toContain(text);
      expect(within(dialog).getByText(en.confirm.notSent)).toBeTruthy();
      // With the dialog open, the page and the dialog hold no digit that no response holds.
      expectOnlyFrom(document.body, [
        ...shown("en", previewExample, changes[type], expected),
        "October 5, 2026 at 9:00 AM",
        // How many months a change holds, as the dialog words it.
        ...changes[type].flatMap((c) =>
          c.months === null ? [] : [`${c.months} months`],
        ),
        // A count entered, which "What you entered" shows after its question.
        ...Object.entries(expected as Record<string, unknown>)
          .filter(([, value]) => typeof value === "number")
          .map(
            ([name, value]) =>
              `${(en.inputs as Record<string, { label: string }>)[name].label}${value}`,
          ),
        // The thresholds that the law text of a what-changes item names.
        "400 euros",
        "50 euros",
        ...[
          "2026-11-01",
          "2026-12-01",
          "2027-01-01",
          "2027-02-01",
          "2027-03-01",
        ].map((d) =>
          new Intl.DateTimeFormat("en", {
            month: "long",
            year: "numeric",
            timeZone: "UTC",
          }).format(new Date(`${d}T00:00:00Z`)),
        ),
        ...citations("en", type),
        ...facts,
      ]);

      await u.click(within(dialog).getByRole("button", { name: "Confirm" }));
      await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
      expect(server.confirms).toEqual([{ scenario_id: ID }]);
      expect(
        await screen.findByText(/^Confirmed\. The facts below/),
      ).toBeTruthy();
      expect(
        screen.queryByRole("button", { name: en.confirm.button }),
      ).toBeNull();
    },
  );

  it("says in the dialog that a change of home, household or situation is confirmed once it starts, only when it starts later", async () => {
    serve({ type: "household_change" });
    const u = user();
    renderIn("en", <WhatIf />);
    await u.click(
      await screen.findByRole("button", { name: /^My household changes/ }),
    );
    await u.selectOptions(
      within(group("en", "from_month")).getByRole("combobox"),
      "2026-12-01",
    );
    await u.type(
      within(group("en", "others_income")).getByRole("textbox"),
      "2000",
    );
    await screen.findByRole("heading", { name: "Result", level: 2 });
    await u.click(screen.getByRole("button", { name: "Save this scenario" }));
    await u.click(
      await screen.findByRole("button", { name: en.confirm.button }),
    );
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(en.confirm.starts)).toBeTruthy();
    expect(within(dialog).queryByText(/is recorded again/)).toBeNull();
    await axeAtBothWidths(document.body);
  });

  it.each([
    ["not_started", en.error.not_started],
    ["stale_result", en.error.stale_result],
    ["invalid_transition", "This can no longer be done. Refresh the view."],
  ])("explains a refused confirmation (%s)", async (code, text) => {
    serve({
      saved: [
        { ...savedExample, id: ID, status: "saved" } as S["ScenarioItem"],
      ],
      refuse: {
        "POST /api/v1/commands/confirm_life_event": {
          status: 409,
          body: { detail: code },
        },
      },
    });
    const u = user();
    renderIn("en", <WhatIf />);
    // The saved list's button names the scenario by its type, status and time.
    await u.click(
      await screen.findByRole("button", { name: /^I take a jobSaved/ }),
    );
    await u.click(
      await screen.findByRole("button", { name: en.confirm.button }),
    );
    const dialog = await screen.findByRole("dialog");
    await u.click(within(dialog).getByRole("button", { name: "Confirm" }));
    expect((await within(dialog).findByRole("alert")).textContent).toBe(text);
    // Still open and still confirmable.
    expect(
      within(dialog).getByRole("button", { name: "Confirm" }),
    ).toBeTruthy();
  });

  it("names an input the API refused and shows no result", async () => {
    serve({
      refuse: {
        "POST /api/v1/scenarios/preview": {
          status: 422,
          body: {
            detail: [
              { loc: ["inputs", "gross_monthly_pay"], type: "scenario_input" },
            ],
          },
        },
      },
    });
    const u = user();
    const { container } = renderIn("en", <WhatIf />);
    await u.click(await screen.findByRole("button", { name: /^I take a job/ }));
    await u.type(
      within(group("en", "gross_monthly_pay")).getByRole("textbox"),
      "1600",
    );
    await u.click(
      within(group("en", "work_time")).getByRole("radio", {
        name: "Full time",
      }),
    );
    await u.selectOptions(
      within(group("en", "start_month")).getByRole("combobox"),
      "2026-12-01",
    );
    await u.click(
      within(group("en", "duration")).getByRole("radio", { name: "One month" }),
    );
    await u.click(
      within(group("en", "replaces_current_job")).getByRole("radio", {
        name: "Yes",
      }),
    );
    const message = await screen.findByText(en.form.refused);
    const pay = within(group("en", "gross_monthly_pay")).getByRole("textbox");
    expect(pay.getAttribute("aria-invalid")).toBe("true");
    expect(pay.getAttribute("aria-describedby")).toContain(message.id);
    expect(screen.queryByRole("heading", { name: "Result" })).toBeNull();
    expect(
      (
        screen.getByRole("button", {
          name: "Save this scenario",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    await axeAtBothWidths(container);
  });

  it("flags an answer outside the spec's limits once the field is left, and asks nothing", async () => {
    const server = serve();
    const u = user();
    renderIn("en", <WhatIf />);
    await u.click(await screen.findByRole("button", { name: /^I take a job/ }));
    const pay = within(group("en", "gross_monthly_pay")).getByRole("textbox");
    await u.type(pay, "25000");
    expect(
      screen.queryByText("Enter a value between €1 and €20,000."),
    ).toBeNull();
    await u.tab();
    expect(
      screen.getByText("Enter a value between €1 and €20,000."),
    ).toBeTruthy();
    await u.clear(pay);
    await u.type(pay, "abc");
    await u.tab();
    expect(screen.getByText(/^Enter an amount in euros/)).toBeTruthy();
    expect(server.previews).toEqual([]);
  });

  it("starts the other forms from the file's values and says so", async () => {
    serve({ type: "move_or_rent_change" });
    const u = user();
    renderIn("en", <WhatIf />);
    await u.click(
      await screen.findByRole("button", { name: /^I move or my rent changes/ }),
    );
    const rent = within(group("en", "rent"));
    expect((rent.getByRole("textbox") as HTMLInputElement).value).toBe(
      "780,50",
    );
    expect(rent.getByText("Filled in from your file.")).toBeTruthy();
    expect(
      (
        within(group("en", "municipality")).getByRole(
          "combobox",
        ) as HTMLInputElement
      ).value,
    ).toBe("Tampere");
    await u.type(rent.getByRole("textbox"), "1");
    expect(rent.queryByText("Filled in from your file.")).toBeNull();
  });

  it("opens every what-changes source at the result's month, and cites one without a wording as text", async () => {
    const plain = "report_work_to_kela_yleistuki";
    const server = serve({ unresolved: [plain] });
    const base = fetchMock.getMockImplementation()!;
    const fetched: string[] = [];
    fetchMock.mockImplementation(async (request) => {
      const path = new URL(request.url).pathname;
      if (!path.startsWith("/api/v1/corpus/section-versions/"))
        return base(request);
      // A section with no other version: the sheet offers no comparison.
      if (path.endsWith("/versions"))
        return Response.json({
          statute_id: "938/2014",
          section_key: "20",
          label: "20 §",
          language: "fin",
          versions: [],
        } satisfies S["SectionVersions"]);
      const id = path.split("/").at(-1)!;
      fetched.push(id);
      return Response.json({
        id,
        statute_id: "938/2014",
        statute_title: "TEST laki",
        language: "fin",
        section_key: "20",
        label: "20 §",
        heading: null,
        chapter_heading: null,
        subsections: ["TEST momentti."],
        valid_from: "2025-01-01",
        valid_to: null,
        temporary: false,
        repealed: false,
        validity_uncertain: false,
        superseded_at: null,
        finlex: null,
      } satisfies S["SectionVersionDetail"]);
    });
    const u = user();
    renderIn("en", <WhatIf />);
    await u.click(await screen.findByRole("button", { name: /^I take a job/ }));
    await u.type(
      within(group("en", "gross_monthly_pay")).getByRole("textbox"),
      "1600",
    );
    await u.click(
      within(group("en", "work_time")).getByRole("radio", {
        name: "Full time",
      }),
    );
    await u.selectOptions(
      within(group("en", "start_month")).getByRole("combobox"),
      "2026-12-01",
    );
    await u.click(
      within(group("en", "duration")).getByRole("radio", {
        name: "Three months",
      }),
    );
    await u.click(
      within(group("en", "replaces_current_job")).getByRole("radio", {
        name: "No",
      }),
    );
    const changesSection = (
      await screen.findByRole("heading", { name: "What changes", level: 2 })
    ).closest("section")!;
    const cited = specs.take_job.what_changes.filter((w) => w.source);
    // Every source that has a wording is a button; the one without is text.
    expect(within(changesSection).getAllByRole("button")).toHaveLength(
      cited.length - 1,
    );
    expect(
      within(changesSection).getByText("Source: 48/2026, section 22").tagName,
    ).toBe("P");
    expect(server.previews).toHaveLength(1);

    await u.click(
      within(changesSection).getAllByRole("button", {
        name: "Source: 938/2014, section 20",
      })[0],
    );
    // The wording in force in the current month, as the response holds its id.
    expect(
      await screen.findByText("Cited as in force on November 1, 2026"),
    ).toBeTruthy();
    expect(fetched).toEqual([sectionId("938/2014", "20")]);
  });

  it("lists saved scenarios by type, status and when they were calculated, and opens one", async () => {
    serve({
      saved: [
        {
          ...savedExample,
          id: ID,
          status: "confirmed",
          computed_at: "2026-10-02T12:30:00Z",
        } as S["ScenarioItem"],
      ],
      detail: { status: "confirmed" },
    });
    const u = user();
    const { container } = renderIn("sv", <WhatIf />);
    const saved = (
      await screen.findByRole("heading", { name: "Sparade scenarier" })
    ).closest("section")!;
    // A card a scenario, in a list: its type, its status as a chip, when it was calculated and
    // its total as a signed figure, as the result's headline shows it.
    const open = within(within(saved).getByRole("list")).getByRole("button");
    expect(
      within(open)
        .getByText("Bekräftat")
        .closest("[data-slot=status-chip]")
        ?.getAttribute("data-tone"),
    ).toBe("success");
    expect(open.textContent!.replace(/\s+/g, " ")).toBe(
      "Jag tar emot ett jobbBekräftatBeräknat 2 oktober 2026 kl. 15:30Förändring i lön och förmåner, före skatt+218,58 €",
    );
    expectOnlyFrom(saved, ["2 oktober 2026 kl. 15:30", "218,58 €"]);
    await axeAtBothWidths(container);

    await u.click(open);
    const heading = await screen.findByRole("heading", {
      name: "Jag tar emot ett jobb",
      level: 2,
    });
    // Focus moves to the opened scenario.
    await waitFor(() => expect(document.activeElement).toBe(heading));
    expect(screen.getByText(/^Bekräftat\. Uppgifterna nedan/)).toBeTruthy();
    // What was entered, by the spec's words.
    const entered = screen.getByRole("heading", {
      name: "Det du angav",
    }).parentElement!;
    expect(within(entered).getByText("Heltid")).toBeTruthy();
    expect(within(entered).getByText("1 600,00 €")).toBeTruthy();
    expect(within(entered).getByText("november 2026")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /bekräfta/i })).toBeNull();
    // The snapshot's time and the rules' date are the response's too.
    expectOnlyFrom(container, [
      ...shown("sv", previewExample, savedExample, changes.take_job),
      "5 oktober 2026 kl. 09:00",
      "400 euro",
      ...citations("sv", "take_job"),
    ]);
    await axeAtBothWidths(container);

    await u.click(
      screen.getByRole("button", { name: "Tillbaka till Tänk om" }),
    );
    expect(
      await screen.findByRole("heading", { name: "Sparade scenarier" }),
    ).toBeTruthy();
  });

  it("says so when a saved scenario has no result", async () => {
    serve({
      saved: [{ ...savedExample, id: ID } as S["ScenarioItem"]],
      detail: { result: null },
    });
    const u = user();
    renderIn("en", <WhatIf />);
    await u.click(
      await screen.findByRole("button", { name: /^I take a jobSaved/ }),
    );
    expect(await screen.findByText(en.saved.noResult)).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it.each<Locale>(["fi", "sv"])(
    "shows the form, the result and the confirmation in %s with values only from the responses",
    async (locale) => {
      serve({ type: "move_or_rent_change" });
      const text = messages[locale].whatIf;
      const u = user();
      const { container } = renderIn(locale, <WhatIf />);
      await u.click(
        await screen.findByRole("button", {
          name: new RegExp(`^${text.type.move_or_rent_change.title}`),
        }),
      );
      await u.click(within(group(locale, "moves")).getAllByRole("radio")[0]);
      await u.selectOptions(
        within(group(locale, "from_month")).getByRole("combobox"),
        "2026-12-01",
      );
      await screen.findByRole("heading", { name: text.result.title, level: 2 });
      expectOnlyFrom(container, [
        ...shown(locale, previewExample, changes.move_or_rent_change),
        ...["2026-11-01", "2026-12-01", "2027-01-01", "2027-02-01"].map((d) =>
          new Intl.DateTimeFormat(locale, {
            month: "long",
            year: "numeric",
            timeZone: "UTC",
          }).format(new Date(`${d}T00:00:00Z`)),
        ),
        // The file's defaults, and the form's limits.
        "50 euroa",
        "50 euro",
        "10 000",
        "2 000",
        "10 000 €",
        "2 000 €",
        "0 €",
        ...citations(locale, "move_or_rent_change"),
      ]);
      await u.click(screen.getByRole("button", { name: text.form.save }));
      await u.click(
        await screen.findByRole("button", { name: text.confirm.button }),
      );
      const dialog = await screen.findByRole("dialog");
      expect(within(dialog).getByText(text.confirm.starts)).toBeTruthy();
      expect(
        within(dialog).getByText(
          new RegExp(text.confirm.fact.housing_municipality),
        ),
      ).toBeTruthy();
      await axeAtBothWidths(document.body);
    },
  );
});
