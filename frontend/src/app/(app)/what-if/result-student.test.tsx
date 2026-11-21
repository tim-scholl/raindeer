import { readFileSync } from "node:fs";
import { join } from "node:path";

import { act, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { locales } from "@/i18n/locale";
import type { components } from "@/lib/api/schema";
import { expectOnlyValues, messages, renderIn, violations } from "@/test-utils";

import { ResultView } from "./result";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

// Aleksi taking a job from November: the wages are 812,50 in October, 1 600,00 in November to
// January (the clock's month is October 2026).
const scenario = JSON.parse(
  readFileSync(
    join(
      import.meta.dirname,
      "../../../../../docs/api/examples/scenario-preview.json",
    ),
    "utf8",
  ),
) as S["ScenarioResultView"];

const eur = (cents: number): S["Money"] => ({ cents, currency: "EUR" });
const sourced = (
  cents: number,
  provenance: S["ProvenanceKind"] = "calculated",
): S["SourcedMoney"] => ({ value: eur(cents), provenance });

/** A month of the study aid view whose earned income is an estimate. */
const estimatedMonth = (month: string): S["StudyAidMonthView"] => ({
  month,
  earned: sourced(81250, "estimated"),
  earned_basis: "estimated",
  earned_fact: null,
  other: sourced(0),
  other_fact: null,
  aid: sourced(57538),
  aid_fact: null,
  aid_status: "planned",
  given_up: false,
  counted: sourced(81250, "estimated"),
});

/** The year's figures at 2026-10-01; `excessCents` over the limit of 22 364,00. */
function figures(
  excessCents: number,
  recovered: string[],
): S["StudyAidResultView"] {
  const limit = 2236400;
  const aid = eur(57538);
  return {
    month: "2026-10-01",
    months: [],
    aid_months: 8,
    counted_so_far: sourced(1840000),
    estimate: null,
    projection: sourced(limit + excessCents, "estimated"),
    limit: sourced(limit),
    tolerance: sourced(37400),
    headroom: sourced(0),
    excess: sourced(excessCents, "estimated"),
    recovery: {
      months: recovered,
      aid: sourced(57538 * recovered.length),
      surcharge: sourced(0),
      total: sourced(recovered.length === 0 ? 0 : 185560),
    },
    give_up:
      recovered.length === 0
        ? { months: [], aid: eur(0), limit_after: sourced(limit) }
        : {
            months: [
              { month: "2026-12-01", aid, action: "cancel" },
              { month: "2026-11-01", aid, action: "cancel" },
              { month: "2026-10-01", aid, action: "return" },
            ],
            aid: eur(172614),
            limit_after: sourced(2907500),
          },
    provenance: "estimated",
    trace: {
      year: 2026,
      month: "2026-10-01",
      rules_version: "2026-11-21",
      steps: [],
      assumptions: [],
      reason: null,
    },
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

// A student whose file stays within the limit, who would pass it with the job.
const now = view(figures(0, []));
const atRisk = view(
  figures(503600, ["2026-12-01", "2026-11-01", "2026-10-01"]),
);

function serve(
  study: S["StudyAidView"],
  preview: S["StudyAidView"] | number = atRisk,
) {
  const previews: unknown[] = [];
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/study-aid") return Response.json(study);
    if (path === "/api/v1/study-aid/preview") {
      previews.push(await request.json());
      return typeof preview === "number"
        ? Response.json({ detail: [] }, { status: preview })
        : Response.json(preview);
    }
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return previews;
}

const titleOf = (locale: (typeof locales)[number]) =>
  messages[locale].whatIf.result.student.title;

/** Waits for the study-grant block, which loads after the result. */
const block = (locale: (typeof locales)[number]) =>
  screen.findByRole("region", { name: titleOf(locale) });

// Every figure and date the block shows in Finnish, longer values first: a bare year goes last.
const FI_VALUES = [
  "joulukuu 2026",
  "marraskuu 2026",
  "lokakuu 2026",
  "1 600,00 € kuukaudessa",
  "22 364,00 €",
  "27 400,00 €",
  "5 036,00 €",
  "1 855,60 €",
  "0,00 €",
  "3 kuukaudelta",
  "3 kuukaudesta",
  "2026",
];

describe("the study grant block of a What if result", () => {
  // Braces: a returned mock would be run by vitest as the test's cleanup.
  beforeEach(() => {
    fetchMock.mockReset();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    delete document.documentElement.dataset.theme;
  });

  it("puts the scenario's wages into the preview and shows what Kela would recover, without and with the change", async () => {
    const previews = serve(now);
    renderIn("en", <ResultView result={scenario} spec={null} />);
    const region = await block("en");
    await within(region).findByText(/Kela would recover €1,855\.60/);

    // The result's own figure for the months it changes, no sum made here.
    expect(previews).toEqual([
      { expected_earned: { cents: 160000, currency: "EUR" } },
    ]);
    const text = region.textContent?.replace(/\s+/g, " ");
    expect(text).toContain(
      "With this change's pay, €1,600.00 a month, counted in every month of 2026 that isn't recorded yet:",
    );
    expect(text).toContain(
      "Kela would recover €1,855.60 for 3 months of grant.",
    );
    expect(text).toContain(
      "To avoid it, give up 3 months: December 2026 (cancel), November 2026 (cancel), and October 2026 (return).",
    );
    const rows = within(region)
      .getAllByRole("row")
      .map((row) =>
        [...row.querySelectorAll("th, td")].map((cell) =>
          cell.textContent?.replace(/\s+/g, " "),
        ),
      );
    expect(rows).toEqual([
      ["", "Without the change", "With the change"],
      ["Income counted for 2026", "€22,364.00Estimate", "€27,400.00Estimate"],
      ["Limit", "€22,364.00Calculated", "€22,364.00Calculated"],
      ["Over the limit", "€0.00Estimate", "€5,036.00Estimate"],
      ["Kela would recover", "Nothing", "€1,855.60Calculated"],
    ]);
    expect(
      within(region)
        .getByRole("link", { name: "Open the study grant on Benefits" })
        .getAttribute("href"),
    ).toBe("/benefits#study-aid");
  });

  it("says nothing would be recovered when the pay keeps the income within the limit", async () => {
    serve(now, now);
    renderIn("en", <ResultView result={scenario} spec={null} />);
    const region = await block("en");
    expect(
      await within(region).findByText(
        "Nothing would be recovered: the income counted stays within the limit, including Kela's tolerance.",
      ),
    ).toBeTruthy();
    expect(within(region).queryByText(/To avoid it/)).toBeNull();
  });

  it("shows nothing, and asks for no preview, for someone who isn't a student", async () => {
    const previews = serve(view(null));
    renderIn("en", <ResultView result={scenario} spec={null} />);
    await screen.findByRole("region", { name: "Result" });
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.map(([r]) => new URL(r.url).pathname),
      ).toContain("/api/v1/study-aid"),
    );
    await act(async () => {});
    expect(screen.queryByRole("region", { name: titleOf("en") })).toBeNull();
    expect(previews).toEqual([]);
  });

  it("shows nothing for a student's change that doesn't touch the wages", async () => {
    const previews = serve(now);
    const unchanged: S["ScenarioResultView"] = {
      ...scenario,
      months: scenario.months.map((m) => ({
        ...m,
        scenario_wages: m.baseline_wages,
      })),
    };
    renderIn("en", <ResultView result={unchanged} spec={null} />);
    await screen.findByRole("region", { name: "Result" });
    await act(async () => {});
    expect(screen.queryByRole("region", { name: titleOf("en") })).toBeNull();
    expect(previews).toEqual([]);
  });

  it("shows nothing for a result calculated in another month than the server's", async () => {
    const previews = serve(now);
    renderIn(
      "en",
      <ResultView
        result={{ ...scenario, current_month: "2026-08-01" }}
        spec={null}
      />,
    );
    await screen.findByRole("region", { name: "Result" });
    await act(async () => {});
    expect(screen.queryByRole("region", { name: titleOf("en") })).toBeNull();
    expect(previews).toEqual([]);
  });

  it("points to the Benefits page, with no preview, when the pay differs from month to month", async () => {
    const previews = serve(now);
    const varying: S["ScenarioResultView"] = {
      ...scenario,
      months: scenario.months.map((m) =>
        m.month === "2026-12-01"
          ? { ...m, scenario_wages: sourced(200000, "user") }
          : m,
      ),
    };
    renderIn("en", <ResultView result={varying} spec={null} />);
    const region = await block("en");
    expect(region.textContent).toContain(
      "The pay in this change differs from month to month",
    );
    expect(within(region).queryByRole("table")).toBeNull();
    expect(previews).toEqual([]);
  });

  it("puts the pay into the preview when the change covers every estimated month", async () => {
    // November and December are the months still estimated; the change sets both.
    const estimatedFrom = (months: string[]) =>
      view({ ...figures(0, []), months: months.map(estimatedMonth) });
    const previews = serve(estimatedFrom(["2026-11-01", "2026-12-01"]));
    renderIn("en", <ResultView result={scenario} spec={null} />);
    const region = await block("en");
    await within(region).findByText(/Kela would recover €1,855\.60/);
    expect(previews).toEqual([
      { expected_earned: { cents: 160000, currency: "EUR" } },
    ]);
  });

  it("points to the Benefits page, with no preview, when the change leaves an estimated month out", async () => {
    // A job starting in December, the clock in October: October and November are estimated
    // too, at a pay the change doesn't set.
    const previews = serve(
      view({
        ...figures(0, []),
        months: ["2026-10-01", "2026-11-01", "2026-12-01"].map(estimatedMonth),
      }),
    );
    const fromDecember: S["ScenarioResultView"] = {
      ...scenario,
      months: scenario.months.map((m) =>
        m.month === "2026-11-01"
          ? { ...m, scenario_wages: m.baseline_wages }
          : m,
      ),
    };
    renderIn("en", <ResultView result={fromDecember} spec={null} />);
    const region = await block("en");
    expect(region.textContent).toContain(
      "The pay in this change differs from month to month",
    );
    expect(within(region).queryByRole("table")).toBeNull();
    expect(previews).toEqual([]);
  });

  it("shows no block when the engine refuses the pay (422)", async () => {
    serve(now, 422);
    renderIn("en", <ResultView result={scenario} spec={null} />);
    await screen.findByRole("region", { name: "Result" });
    await waitFor(() =>
      expect(fetchMock.mock.calls.length).toBeGreaterThanOrEqual(2),
    );
    await act(async () => {});
    expect(screen.queryByRole("region", { name: titleOf("en") })).toBeNull();
  });

  it("in the assistant's panel is a group under the panel's title", async () => {
    serve(now);
    renderIn("en", <ResultView result={scenario} spec={null} embedded />);
    expect(
      await screen.findByRole("group", { name: titleOf("en") }),
    ).toBeTruthy();
  });

  describe.each(locales)("in %s", (locale) => {
    it("renders, with only the API's figures and no serious axe violation at 1280 and 360 px in both themes", async () => {
      serve(now);
      const { container } = renderIn(
        locale,
        <ResultView result={scenario} spec={null} />,
      );
      const region = await block(locale);
      await waitFor(() =>
        expect(within(region).getAllByRole("row")).toHaveLength(5),
      );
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
