import { readFileSync } from "node:fs";
import { join } from "node:path";

import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  findings,
  factFromDocument,
  sectionVersion,
} from "@/components/objects/fixtures";
import type { components } from "@/lib/api/schema";
import { expectOnlyValues, renderIn } from "@/test-utils";

import { calculated, ids, lineage, lineageValuesEn, nodeIds } from "./fixtures";
import { LineageGraph } from "./lineage-graph";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

const now = JSON.parse(
  readFileSync(
    join(import.meta.dirname, "../../../../docs/api/examples/now-seeded.json"),
    "utf8",
  ),
) as S["NowView"];

function serve() {
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/now")
      return Response.json({
        ...now,
        findings: [{ ...findings.calculation_differs, id: ids.finding }],
      });
    if (path === `/api/v1/provenance/fact/${ids.rent}`)
      return Response.json(factFromDocument);
    if (path === `/api/v1/corpus/section-versions/${ids.groupSection}`)
      return Response.json({ ...sectionVersion, id: ids.groupSection });
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
}

/** A node's list item, by the name in its heading. */
const node = (name: string | RegExp) =>
  screen.getByRole("heading", { level: 3, name }).closest("li")!;

/** The "from" and "used by" lines of a node. */
const lines = (item: HTMLElement) =>
  [...item.querySelectorAll("p")]
    .map((p) => p.textContent!)
    .filter((text) => /^(From|Used by): /.test(text));

/** jsdom has no matchMedia; one that follows `window.innerWidth` and hears `resize`. */
function screenOf(width: number) {
  window.innerWidth = width;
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

describe("LineageGraph", () => {
  const { matchMedia, innerWidth } = window;
  beforeEach(() => {
    fetchMock.mockReset();
    serve();
  });
  afterEach(() => {
    window.matchMedia = matchMedia;
    window.innerWidth = innerWidth;
    vi.restoreAllMocks();
  });

  it("follows a document-sourced amount from the decision's document, with the steps beside it for comparison", () => {
    const { container } = renderIn("en", <LineageGraph view={lineage} />);
    expect(
      screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent),
    ).toEqual([
      "Sources",
      "Facts and decisions",
      "Law and rule values",
      "Calculation steps",
      "The amount",
      "The decision checked",
    ]);
    const amount = node("Amount");
    expect(within(amount).getByText("€412.00 a month")).toBeTruthy();
    expect(
      within(amount).getByText(
        "This is the decision's amount. Our calculation is shown for comparison only.",
      ),
    ).toBeTruthy();
    expect(lines(amount)).toEqual([
      "From: Housing allowance for the month (for comparison) and Decision on housing allowance",
    ]);
    const document = node("Kela decision");
    expect(lines(document)).toEqual(["Used by: Decision on housing allowance"]);
    expect(lines(node("Decision on housing allowance"))).toEqual([
      "From: Kela decision",
      "Used by: Amount and Decision check",
    ]);
    // The confirmed rent with the event that confirmed it, the replaced one before it.
    const [rent, oldRent] = screen
      .getAllByRole("heading", { level: 3, name: "Rent" })
      .map((h) => h.closest("li")!);
    expect(within(rent!).getByText("Fact · confirmed")).toBeTruthy();
    expect(within(rent!).getByText("€780.00")).toBeTruthy();
    expect(
      within(rent!).getByText("Corrected by you, September 2, 2026 at 3:00 PM"),
    ).toBeTruthy();
    expect(lines(rent!)).toEqual([
      "From: rental agreement and Rent (earlier value)",
      "Used by: Housing allowance for the month and Decision check",
    ]);
    expect(within(oldRent!).getByText("Fact · replaced")).toBeTruthy();
    expect(lines(oldRent!)).toEqual([
      "From: rental agreement",
      "Used by: Rent (the value that replaced it)",
    ]);
    // A step: its inputs and its result, and what fed it.
    const payable = node("Housing allowance for the month");
    expect(within(payable).getByText("Step 3")).toBeTruthy();
    expect(within(payable).getByText("€157.15")).toBeTruthy();
    expect(lines(payable)).toEqual([
      "From: Rent, Highest housing costs allowed, 938/2014, section 52, and Kela: Housing allowance, benefit guideline",
      "Used by: Amount (for comparison)",
    ]);
    expect(screen.getByText("What we assumed")).toBeTruthy();
    expectOnlyValues(container, lineageValuesEn);
  });

  it("shows an onboarding answer as the fact's source, and a calculated amount as the last step's result", () => {
    renderIn("en", <LineageGraph view={calculated} />);
    const answer = node("Your answer when setting up");
    expect(within(answer).getByText("Source")).toBeTruthy();
    expect(
      within(answer).getByText(
        "Answered when setting up by you, August 20, 2026 at 12:30 PM",
      ),
    ).toBeTruthy();
    expect(lines(answer)).toEqual(["Used by: Municipality"]);
    const municipality = node("Municipality");
    expect(within(municipality).getByText("Tampere")).toBeTruthy();
    expect(lines(municipality)).toEqual([
      "From: Your answer when setting up",
      "Used by: Your municipality's group",
    ]);
    const amount = node("Amount");
    expect(within(amount).getByText("€393.67 a month")).toBeTruthy();
    expect(lines(amount)).toEqual(["From: Your municipality's group"]);
    expect(within(amount).queryByText(/shown for comparison only/)).toBeNull();
    expect(screen.queryByText("What we assumed")).toBeNull();
  });

  it("shows a reproduction that differs and opens the finding it raised as its card", async () => {
    const user = userEvent.setup();
    renderIn("en", <LineageGraph view={lineage} />);
    const check = node("Decision check");
    expect(check.querySelector('[data-slot="status-chip"]')!.textContent).toBe(
      "Differs",
    );
    expect(
      [...check.querySelectorAll("dl > div")].map((row) =>
        row.textContent!.replace(/\s/g, " "),
      ),
    ).toEqual([
      "Month checkedSeptember 2026",
      "The decision says€412.00 a month",
      "Our calculation€157.15 a month",
    ]);
    expect(lines(check)).toEqual([
      "From: Decision on housing allowance and Rent",
      "Used by: Our calculation differs from the decision: housing allowance",
    ]);
    const finding = node(
      "Our calculation differs from the decision: housing allowance",
    );
    expect(within(finding).getByText("Finding · new")).toBeTruthy();
    expect(lines(finding)).toEqual(["From: Decision check"]);
    await user.click(
      within(finding).getByRole("button", { name: "Show the finding" }),
    );
    const sheet = await screen.findByRole("dialog", { name: "Finding" });
    expect(
      await within(sheet).findByRole("heading", {
        name: "Our calculation differs from the decision: housing allowance",
      }),
    ).toBeTruthy();
    expect(within(sheet).getByRole("button", { name: "Accept" })).toBeTruthy();
  });

  it("says a finding handled meanwhile is no longer on Now", async () => {
    fetchMock.mockImplementation(async () =>
      Response.json({ ...now, findings: [] }),
    );
    const user = userEvent.setup();
    renderIn("en", <LineageGraph view={lineage} />);
    await user.click(screen.getByRole("button", { name: "Show the finding" }));
    const sheet = await screen.findByRole("dialog", { name: "Finding" });
    expect(
      await within(sheet).findByText("This finding is no longer open on Now."),
    ).toBeTruthy();
  });

  it("opens what each node stands for", async () => {
    const user = userEvent.setup();
    renderIn("en", <LineageGraph view={lineage} />);
    const href = (item: HTMLElement, name: string | RegExp) =>
      within(item).getByRole("link", { name }).getAttribute("href");
    expect(href(node("Kela decision"), "Open the document")).toBe(
      `/documents/${ids.decisionDocument}`,
    );
    expect(href(node("rental agreement"), "Open the document")).toBe(
      `/documents/${ids.leaseDocument}`,
    );
    expect(
      href(node("Decision on housing allowance"), "Open the decision"),
    ).toBe(`/decisions/${ids.decision}`);
    expect(href(node("Amount"), "See it on Benefits")).toBe(
      "/benefits#benefit-housing_allowance",
    );
    expect(href(node("Decision check"), "See it on Benefits")).toBe(
      "/benefits#benefit-housing_allowance",
    );
    const external = screen.getByRole("link", {
      name: "Kela: Housing allowance, benefit guideline",
    });
    expect(external.getAttribute("href")).toBe(
      "https://example.test/kela-housing",
    );
    expect(external.getAttribute("target")).toBe("_blank");
    // A section the corpus holds no wording of is named only.
    expect(
      within(node("938/2014, section 52")).queryByRole("button"),
    ).toBeNull();
    // A rule value and a section open the section sheet, for the trace's month.
    expect(
      within(node(/Highest housing costs allowed, second group/)).getByRole(
        "button",
        { name: "Read the law text" },
      ),
    ).toBeTruthy();
    await user.click(
      within(node("938/2014, section 10")).getByRole("button", {
        name: "Read the law text",
      }),
    );
    expect(await screen.findByRole("dialog")).toBeTruthy();
    expect(
      fetchMock.mock.calls.some(
        ([request]) =>
          new URL(request.url).pathname ===
          `/api/v1/corpus/section-versions/${ids.groupSection}`,
      ),
    ).toBe(true);
    await user.keyboard("{Escape}");
    // A fact opens its provenance drawer.
    const [rent] = screen
      .getAllByRole("heading", { level: 3, name: "Rent" })
      .map((h) => h.closest("li")!);
    await user.click(
      within(rent!).getByRole("button", {
        name: "Show where this comes from",
      }),
    );
    const drawer = await screen.findByRole("dialog", {
      name: "Where this comes from",
    });
    expect(
      await within(drawer).findByText("Read from a document"),
    ).toBeTruthy();
    await user.keyboard("{Escape}");
    // An onboarding answer has no page: the fact's drawer tells it.
    expect(
      within(node("Your answer when setting up")).getByRole("button", {
        name: "Show where this comes from",
      }),
    ).toBeTruthy();
  });

  it("stacks the columns below 768 px, each node saying in text what it comes from, with no connectors", () => {
    screenOf(360);
    const { container } = renderIn("en", <LineageGraph view={lineage} />);
    const graph = container.querySelector("[data-layout]")!;
    expect(graph.getAttribute("data-layout")).toBe("stacked");
    expect(container.querySelector("svg[data-connectors] path")).toBeNull();
    expect(container.querySelector("g[data-connector]")).toBeNull();
    expect(lines(node("Amount"))[0]).toMatch(/^From: /);
    // Each column is a labelled list in reading order.
    expect(
      screen
        .getAllByRole("region")
        .map((region) => region.getAttribute("aria-label") ?? "")
        .filter(Boolean),
    ).toEqual(["Where the amount comes from, column by column"]);
    const sources = screen.getByRole("region", { name: "Sources" });
    expect(
      within(sources)
        .getAllByRole("listitem")
        .map((item) => item.getAttribute("data-node")),
    ).toEqual([
      nodeIds.decisionDocument,
      nodeIds.leaseDocument,
      nodeIds.answer,
    ]);
  });

  it("says nothing of a link to a node that isn't in the graph, not even an empty From or Used by", () => {
    const answer = lineage.nodes.find((n) => n.id === nodeIds.answer)!;
    const view: S["LineageView"] = {
      ...calculated,
      nodes: [answer],
      edges: [
        { ...calculated.edges[0]!, from_id: "missing-1", to_id: answer.id },
        { ...calculated.edges[0]!, from_id: answer.id, to_id: "missing-2" },
      ],
    };
    renderIn("en", <LineageGraph view={view} />);
    const item = document.querySelector(`[data-node="${answer.id}"]`)!;
    expect(lines(item as HTMLElement)).toEqual([]);
    expect(item.textContent).not.toMatch(/From:|Used by:/);
  });

  it("draws the connectors from 768 px, hidden from screen readers, and none while no box has a size", async () => {
    screenOf(1280);
    const { container } = renderIn("en", <LineageGraph view={lineage} />);
    const graph = container.querySelector("[data-layout]")!;
    expect(graph.getAttribute("data-layout")).toBe("columns");
    const svg = container.querySelector("svg[data-connectors]")!;
    expect(svg.getAttribute("aria-hidden")).toBe("true");
    // jsdom lays nothing out: every box is empty, so nothing is drawn and nothing breaks.
    await act(() => new Promise((resolve) => requestAnimationFrame(resolve)));
    expect(svg.querySelectorAll("path")).toHaveLength(0);
  });

  it("draws one connector per linked pair from the nodes' measured boxes, and redraws on resize", async () => {
    screenOf(1280);
    // Each node 200 × 80 in its column, 120 px apart; the graph's own box at the origin.
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(
      function (this: Element) {
        const column = Number(this.getAttribute("data-column") ?? 0);
        const row = this.parentElement
          ? [...this.parentElement.children].indexOf(this)
          : 0;
        const box = this.hasAttribute("data-node")
          ? { x: column * 300, y: row * 120, width: 200, height: 80 }
          : { x: 0, y: 0, width: window.innerWidth, height: 2000 };
        return {
          ...box,
          left: box.x,
          top: box.y,
          right: box.x + box.width,
          bottom: box.y + box.height,
          toJSON: () => box,
        } as DOMRect;
      },
    );
    const { container } = renderIn("en", <LineageGraph view={lineage} />);
    const connectors = () => container.querySelectorAll("g[data-connector]");
    await waitFor(() => expect(connectors()).toHaveLength(20));
    // The decision (facts, first) to the amount (fifth column): right edge to left edge.
    const decided = container.querySelector(
      `g[data-connector="${nodeIds.decision}>amount>decided"] path`,
    )!;
    expect(decided.getAttribute("d")).toBe(
      "M 500 40 C 850 40, 850 40, 1200 40",
    );
    expect(decided.getAttribute("stroke-dasharray")).toBeNull();
    expect(
      container
        .querySelector(
          `g[data-connector="${nodeIds.payable}>amount>estimate_of"] path`,
        )!
        .getAttribute("stroke-dasharray"),
    ).toBe("5 4");
    // Hovering a node brings its connectors forward and dims the rest.
    await userEvent.setup().hover(node("Amount"));
    expect(
      container
        .querySelector(
          `g[data-connector="${nodeIds.decision}>amount>decided"]`,
        )!
        .getAttribute("class"),
    ).toContain("text-primary");
    expect(
      container
        .querySelector(
          `g[data-connector="${nodeIds.answer}>${nodeIds.municipality}>source_of"]`,
        )!
        .getAttribute("class"),
    ).toContain("opacity-25");
    await act(async () => {
      window.dispatchEvent(new Event("resize"));
    });
    await waitFor(() => expect(connectors()).toHaveLength(20));
  });
});
