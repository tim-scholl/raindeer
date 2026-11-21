import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { locales } from "@/i18n/locale";
import { expectOnlyValues, messages, renderIn, violations } from "@/test-utils";

import {
  allAssumptions,
  allReasons,
  ids,
  refused,
  trace,
  traceValuesEn,
} from "./fixtures";
import { Trace, TraceDisclosure } from "./trace";

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

const sectionVersion = {
  id: "019a3c10-0000-7000-8000-000000000601",
  statute_id: "48/2026",
  statute_title: "Laki yleistuesta",
  language: "fin",
  label: "15 §",
  chapter_heading: null,
  heading: "Yleistuen määrä",
  subsections: ["Yleistuki on täysi määrä."],
  valid_from: "2026-05-01",
  valid_to: null,
  superseded_at: null,
  temporary: false,
  repealed: false,
  validity_uncertain: false,
  finlex: null,
};

describe("Trace", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    fetchMock.mockImplementation(async (request) =>
      new URL(request.url).pathname ===
      `/api/v1/corpus/section-versions/${ids.sectionVersion}`
        ? Response.json(sectionVersion)
        : Response.json({ detail: "not_found" }, { status: 404 }),
    );
  });

  it("shows each step as inputs, rule and result, every value from the response", async () => {
    const { container } = renderIn("en", <Trace trace={trace} />);
    const steps = screen.getAllByRole("listitem", { name: /./ });
    expect(steps).toHaveLength(4);
    const daily = steps[1]!;
    expect(
      within(daily).getByRole("heading", { name: "General support a day" }),
    ).toBeTruthy();
    // Inputs name what they are; the badge says where the value comes from.
    expect(within(daily).getByText("Full amount a day")).toBeTruthy();
    expect(within(daily).getAllByText("€37.21").length).toBeGreaterThan(0);
    const wages = steps[0]!;
    expect(within(wages).getByText("Your earned income")).toBeTruthy();
    expect(within(wages).getByText("From a document")).toBeTruthy();
    expect(within(wages).getByText("Calculated")).toBeTruthy();
    expect(within(daily).getByText("Estimate")).toBeTruthy();
    // Codes and flags read as words.
    const group = steps[2]!;
    expect(within(group).getByText("Municipality code 837")).toBeTruthy();
    expect(within(group).getByText("Second group")).toBeTruthy();
    const net = steps[3]!;
    expect(within(net).getByText("Yes")).toBeTruthy();
    expectOnlyValues(container, traceValuesEn);
    expect(container.textContent).not.toMatch(/[a-z]+_[a-z_]+|\w+\.\w+_\w+/);
    expect(await violations(container)).toEqual([]);
  });

  it("opens a statute rule's section text, and shows an external source with its dates and link", async () => {
    renderIn("en", <Trace trace={trace} />);
    const [adjustment, daily] = screen.getAllByRole("listitem", { name: /./ });
    // A section the corpus holds no wording of is text, not a button.
    expect(within(daily!).getByText("48/2026, section 7 a")).toBeTruthy();
    expect(
      within(daily!).queryByRole("button", { name: /48\/2026/ }),
    ).toBeNull();
    const link = within(adjustment!).getAllByRole("link", {
      name: "Kela: General support",
    })[0]!;
    expect(link.getAttribute("href")).toBe("https://example.test/yleistuki");
    expect(link.getAttribute("rel")).toContain("noopener");
    expect(adjustment!.textContent).toContain("published July 9, 2026");
    expect(adjustment!.textContent).toContain("read November 10, 2026");
    await userEvent.setup().click(
      within(adjustment!).getByRole("button", {
        name: "48/2026, section 15, subsection 2",
      }),
    );
    expect(await screen.findByText("Yleistuen määrä")).toBeTruthy();
    expect(screen.getByText("Yleistuki on täysi määrä.")).toBeTruthy();
  });

  it("links an external source on Finlex's open data API to its page on finlex.fi", () => {
    const page = "https://www.finlex.fi/fi/lainsaadanto/2002/1290";
    const onFinlex = JSON.parse(
      JSON.stringify(trace).replaceAll(
        '"page_url":null',
        `"page_url":"${page}"`,
      ),
    ) as typeof trace;
    renderIn("en", <Trace trace={onFinlex} />);
    const adjustment = screen.getAllByRole("listitem", { name: /./ })[0]!;
    const link = within(adjustment).getAllByRole("link", {
      name: "Kela: General support",
    })[0]!;
    expect(link.getAttribute("href")).toBe(page);
  });

  it("says a parameter past its period is assumed unchanged, and lists the assumptions", () => {
    renderIn("en", <Trace trace={trace} />);
    const adjustment = screen.getAllByRole("listitem", { name: /./ })[0]!;
    expect(
      within(adjustment).getAllByText(/the last known value is used/),
    ).toHaveLength(1);
    const assumptions = screen.getByRole("list", { name: "What we assumed" });
    expect(
      within(assumptions)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual([
      "We assume you have no assets that would count.",
      "No income is recorded for this month, so the latest month with income is used.",
    ]);
  });

  it("gives the reason instead of steps when the rules refused", () => {
    renderIn("en", <Trace trace={refused("aland_municipality")} />);
    expect(screen.getByText(/Åland has its own rules/)).toBeTruthy();
    expect(
      screen.queryByRole("list", { name: "Calculation steps" }),
    ).toBeNull();
  });

  it.each(locales)(
    "has a plain-words text for every assumption and every reason in %s",
    (locale) => {
      const text = messages[locale].benefits.trace;
      const assumptions = Object.keys(
        allAssumptions,
      ) as (keyof typeof allAssumptions)[];
      const { unmount } = renderIn(
        locale,
        <Trace
          trace={{ ...trace, steps: [], assumptions: [...assumptions] }}
        />,
      );
      const shown = screen
        .getAllByRole("listitem")
        .map((item) => item.textContent);
      expect(shown).toEqual(assumptions.map((code) => text.assumption[code]));
      unmount();
      for (const reason of Object.keys(
        allReasons,
      ) as (keyof typeof allReasons)[]) {
        const view = renderIn(locale, <Trace trace={refused(reason)} />);
        expect(view.container.textContent).toContain(text.reason[reason]);
        view.unmount();
      }
    },
  );

  it("says plainly what the means test leaves in, and that the zero is the estimate's scope", () => {
    const first = renderIn(
      "en",
      <Trace
        trace={{
          ...trace,
          steps: [],
          assumptions: ["means_test_income_as_recorded"],
        }}
      />,
    );
    // The engine applies none of 48/2026 § 16 2 mom's exclusions (child benefit, housing allowance).
    expect(
      screen.getByText(
        "Your other income is counted as recorded, including income the law leaves out of this test, such as child benefit or housing allowance. If such income is part of your recorded income, the estimate may be too low.",
      ),
    ).toBeTruthy();
    first.unmount();
    renderIn("en", <Trace trace={refused("yleistuki_not_applicable")} />);
    expect(
      screen.getByText(
        "This estimate covers general support only for someone who receives it, is unemployed or works part time. The situation described is none of these, so it shows as zero.",
      ),
    ).toBeTruthy();
  });

  it("opens and closes from a button named for what it shows", async () => {
    renderIn("en", <TraceDisclosure trace={trace} />);
    const button = screen.getByRole("button", {
      name: "How this was calculated",
    });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(
      screen.queryByRole("list", { name: "Calculation steps" }),
    ).toBeNull();
    const user = userEvent.setup();
    await user.click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    const steps = screen.getByRole("list", { name: "Calculation steps" });
    // The steps unfold under the button (ADR-0032's reveal), the panel it controls.
    const panel = document.getElementById(
      button.getAttribute("aria-controls")!,
    )!;
    expect(panel.contains(steps)).toBe(true);
    expect(panel.classList.contains("motion-reveal")).toBe(true);
    await user.click(button);
    expect(
      screen.queryByRole("list", { name: "Calculation steps" }),
    ).toBeNull();
  });
});
