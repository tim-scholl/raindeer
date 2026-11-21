import { act, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  calculated,
  ids,
  lineage,
  noTrace,
} from "@/components/lineage/fixtures";
import { locales } from "@/i18n/locale";
import type { components } from "@/lib/api/schema";
import { messages, renderIn, violations } from "@/test-utils";

import { BenefitLineage } from "./lineage";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

function serve(view: S["LineageView"] | null) {
  fetchMock.mockImplementation(async (request) =>
    view &&
    new URL(request.url).pathname === `/api/v1/benefits/${ids.benefit}/lineage`
      ? Response.json(view)
      : Response.json({ detail: "not_found" }, { status: 404 }),
  );
}

/** jsdom has no matchMedia; one that follows `window.innerWidth` and hears `resize`. */
function followWidth() {
  window.matchMedia = (media: string) =>
    ({
      matches: window.innerWidth >= 768,
      media,
      onchange: null,
      addEventListener: (_: string, listener: () => void) =>
        window.addEventListener("resize", listener),
      removeEventListener: (_: string, listener: () => void) =>
        window.removeEventListener("resize", listener),
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    }) as unknown as MediaQueryList;
}

const graphName = "Where the amount comes from, column by column";

describe("BenefitLineage", () => {
  const { matchMedia, innerWidth } = window;
  beforeEach(() => {
    fetchMock.mockReset();
  });
  afterEach(() => {
    window.matchMedia = matchMedia;
    window.innerWidth = innerWidth;
  });

  it("shows the benefit's lineage under its name, with the trace's month and a way back to its card", async () => {
    serve(lineage);
    renderIn("en", <BenefitLineage id={ids.benefit} />);
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "How we know this",
      }),
    ).toBeTruthy();
    expect(screen.getByText("housing allowance")).toBeTruthy();
    expect(
      screen.getByText(
        "Calculated for September 2026. The rules did the arithmetic, not an AI.",
      ),
    ).toBeTruthy();
    expect(screen.getByRole("region", { name: graphName })).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "Back to Benefits" })
        .getAttribute("href"),
    ).toBe("/benefits#benefit-housing_allowance");
  });

  it("shows a benefit without a trace with its reason and no graph", async () => {
    serve(noTrace);
    renderIn("en", <BenefitLineage id={ids.benefit} />);
    expect(
      await screen.findByText(
        "There is no calculation of this benefit in your file yet, so there is nothing to trace.",
      ),
    ).toBeTruthy();
    expect(screen.queryByRole("region", { name: graphName })).toBeNull();
    expect(screen.queryByRole("heading", { level: 3 })).toBeNull();
    expect(screen.queryByText(/Calculated for/)).toBeNull();
  });

  it("says why the rules computed nothing, in the trace's own words where it gives a reason", async () => {
    serve({
      ...calculated,
      reason: "not_computed",
      trace_reason: "missing_fact",
    });
    const { unmount } = renderIn("en", <BenefitLineage id={ids.benefit} />);
    expect(
      await screen.findByText(
        /Something this calculation needs isn't in your file yet/,
      ),
    ).toBeTruthy();
    expect(screen.queryByRole("region", { name: graphName })).toBeNull();
    unmount();
    serve({ ...calculated, reason: "not_computed", trace_reason: null });
    renderIn("en", <BenefitLineage id={ids.benefit} />);
    expect(
      await screen.findByText(
        "The rules didn't calculate an amount for this benefit, so there is nothing to trace.",
      ),
    ).toBeTruthy();
  });

  it("says when the benefit can't be found", async () => {
    serve(null);
    renderIn("en", <BenefitLineage id={ids.benefit} />);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "Back to Benefits" })
        .getAttribute("href"),
    ).toBe("/benefits");
  });

  describe.each(locales)("in %s", (locale) => {
    it("renders the graph with no serious axe violation at 1280 and 360 px in both themes", async () => {
      serve(lineage);
      followWidth();
      const { container } = renderIn(
        locale,
        <BenefitLineage id={ids.benefit} />,
      );
      const graph = await screen.findByRole("region", {
        name: messages[locale].benefits.lineage.graph,
      });
      const width = window.innerWidth;
      try {
        for (const theme of ["light", "dark"]) {
          document.documentElement.dataset.theme = theme;
          for (const size of [1280, 360]) {
            window.innerWidth = size;
            await act(async () => {
              window.dispatchEvent(new Event("resize"));
            });
            expect(
              graph.querySelector("[data-layout]")!.getAttribute("data-layout"),
            ).toBe(size >= 768 ? "columns" : "stacked");
            expect(await violations(container)).toEqual([]);
          }
        }
      } finally {
        window.innerWidth = width;
        delete document.documentElement.dataset.theme;
      }
      // Every code has its text: none shows as itself.
      expect(container.textContent).not.toMatch(
        /[a-z]+_[a-z_]+|[a-z]+\.[a-z]+_/,
      );
      expect(within(graph).getAllByRole("listitem").length).toBe(
        lineage.nodes.length,
      );
    }, 30_000);
  });
});
