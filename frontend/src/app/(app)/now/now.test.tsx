import { readFileSync } from "node:fs";
import { join } from "node:path";

import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { findings } from "@/components/objects/fixtures";
import type { components } from "@/lib/api/schema";
import { expectOnlyValues, messages, renderIn, violations } from "@/test-utils";

import { Now } from "./now";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

const read = (name: string) =>
  JSON.parse(
    readFileSync(
      join(import.meta.dirname, "../../../../../docs/api/examples", name),
      "utf8",
    ),
  ) as S["NowView"];

// Aleksi's seeded case file on the demo clock, before and after tracking his found deadline.
const seeded = read("now-seeded.json");
const tracked = read("now-tracked.json");
const [deadline] = tracked.coming_up as [S["DeadlineEntry"]];

const empty: S["NowView"] = {
  ...seeded,
  findings: [],
  open_deadline_count: 0,
  coming_up: [],
  benefits: [],
  expected_monthly_total: null,
  drafts_needing_action: [],
  reminders: [],
};

// The seed reviews every document, so a review card is added to its view.
const withReview: S["NowView"] = {
  ...seeded,
  findings: [...seeded.findings, findings.document_review],
};

const full: S["NowView"] = {
  ...tracked,
  benefits: [
    {
      id: "0190a000-0000-7000-8000-0000000000b1",
      benefit_code: "housing_allowance",
      status: "paid",
      amount_monthly: {
        value: { cents: 41_200, currency: "EUR" },
        provenance: "document",
      },
    },
  ],
  expected_monthly_total: {
    value: { cents: 41_200, currency: "EUR" },
    provenance: "calculated",
  },
  reminders: [
    {
      id: "0190a000-0000-7000-8000-0000000000c1",
      about: { type: "deadline", id: deadline.id },
      due: deadline.due,
      lead_days: 14,
      sent_at: "2026-10-09T06:00:00Z",
    },
  ],
};

const fact = { id: "0190a000-0000-7000-8000-0000000000f1" } as S["FactItem"];

/**
 * `GET /v1/now` answers `view()`, `GET /v1/file` `facts`; a command answers as the API does and
 * records its body.
 */
function serve(view: () => S["NowView"], facts: S["FactItem"][] = [fact]) {
  const commands: [string, unknown][] = [];
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/now") return Response.json(view());
    if (path === "/api/v1/file") return Response.json({ facts });
    const command = path.match(/^\/api\/v1\/commands\/(\w+)$/)?.[1];
    if (command && request.method === "POST") {
      commands.push([command, await request.json()]);
      return Response.json({ event_id: "e", replayed: false, objects: [] });
    }
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return commands;
}

const section = (name: string) =>
  screen.getByRole("region", { name: new RegExp(`^${name}`) });

describe("Now", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });

  it("shows the seeded deadline card with Track and the income mismatch, and no other number", async () => {
    serve(() => seeded);
    const { container } = renderIn("en", <Now />);
    const inbox = await screen.findByRole("region", {
      name: /^Findings to review/,
    });
    const card = within(inbox).getByRole("article", {
      name: /October 23, 2026/,
    });
    expect(
      within(card).getByRole("button", { name: "Track deadline" }),
    ).toBeTruthy();
    within(inbox).getByRole("article", { name: /income/i });
    expect(within(inbox).getByText("2 new")).toBeTruthy();
    // No expected total in the seed (no rules engine before phase 6), so no card for it.
    expect(screen.queryByText("Expected each month")).toBeNull();
    expectOnlyValues(container, [
      "October 5, 2026",
      "October 23, 2026",
      "September 1 – 30, 2026",
      "€1,650.00",
      "€1,410.10",
      "2 new",
      "0",
    ]);
    expect(await violations(container)).toEqual([]);
  });

  it("shows a document review card linking to its document", async () => {
    serve(() => withReview);
    renderIn("en", <Now />);
    const inbox = await screen.findByRole("region", {
      name: /^Findings to review/,
    });
    const link = within(inbox).getByRole("link", { name: /review/i });
    expect(link.getAttribute("href")).toBe(
      `/documents/${findings.document_review.payload.kind === "document_review" && findings.document_review.payload.document.id}`,
    );
    expect(within(inbox).getByText("3 new")).toBeTruthy();
  });

  it("moves the deadline from the inbox to coming up when tracked, without a reload", async () => {
    let view = seeded;
    const commands = serve(() => view);
    renderIn("en", <Now />);
    const track = await screen.findByRole("button", { name: "Track deadline" });
    view = tracked;
    await userEvent.setup().click(track);
    await vi.waitFor(() =>
      expect(within(section("Coming up")).getByRole("article")).toBeTruthy(),
    );
    expect(commands).toEqual([
      ["track_deadline", { deadline_id: deadline.id }],
    ]);
    expect(
      within(section("Findings to review")).queryByRole("article", {
        name: /October 23/,
      }),
    ).toBeNull();
    expect(
      within(section("Coming up")).getByRole("heading", {
        name: "Reconsideration request",
      }),
    ).toBeTruthy();
    const deadlines = section("Open deadlines");
    expect(within(deadlines).getByText("1")).toBeTruthy();
    expect(deadlines.textContent).toContain("Next: Reconsideration request");
    expect(within(deadlines).getByText("October 23, 2026")).toBeTruthy();
  });

  it("shows the onboarding prompt for an empty case file, not empty boxes", async () => {
    serve(() => empty, []);
    const { container } = renderIn("en", <Now />);
    const link = await screen.findByRole("link", {
      name: "Answer the questions",
    });
    expect(link.getAttribute("href")).toBe("/onboarding");
    expect(screen.queryAllByRole("heading", { level: 2 })).toHaveLength(1);
    expect(screen.queryByRole("region")).toBeNull();
    expect(await violations(container)).toEqual([]);
  });

  it("shows the sections, not the prompt, for a file with facts and nothing new", async () => {
    serve(() => empty);
    renderIn("en", <Now />);
    expect(
      await screen.findByText(messages.en.now.findings.empty),
    ).toBeTruthy();
    expect(screen.queryByText(messages.en.now.empty.title)).toBeNull();
  });

  it("shows the expected total, benefits and reminders when the view has them", async () => {
    serve(() => full);
    const { container } = renderIn("en", <Now />);
    const total = await screen.findByRole("region", {
      name: /^Expected each month/,
    });
    expect(total.textContent).toContain("€412.00");
    expect(within(total).getByText("Calculated")).toBeTruthy();
    within(section("Your benefits")).getByText("Paid");
    within(section("Reminders")).getByText("Sent 14 days before");
    expect(await violations(container)).toEqual([]);
  });

  it("shows the calculation and possible-entitlement cards, each linking to its benefit", async () => {
    serve(() => ({
      ...seeded,
      // The fixtures share one id; a view gives each finding its own.
      findings: [
        {
          ...findings.calculation_differs,
          id: "0190a000-0000-7000-8000-0000000000e1",
        },
        {
          ...findings.possible_entitlement,
          id: "0190a000-0000-7000-8000-0000000000e2",
        },
      ],
    }));
    const { container } = renderIn("en", <Now />);
    const inbox = await screen.findByRole("region", {
      name: /^Findings to review/,
    });
    const differs = within(inbox).getByRole("article", {
      name: "Our calculation differs from the decision: housing allowance",
    });
    expect(differs.textContent).toContain("the decision gives €412.00 a month");
    expect(differs.textContent).toContain("gives €0.00 a month");
    expect(
      within(differs)
        .getByRole("link", { name: "See this benefit" })
        .getAttribute("href"),
    ).toBe("/benefits#benefit-housing_allowance");
    // The card still links to the decision itself.
    expect(
      within(differs).getByRole("link", { name: "Open the decision" }),
    ).toBeTruthy();
    const possible = within(inbox).getByRole("article", {
      name: "You may be entitled to general support",
    });
    expect(possible.textContent).toContain("Estimated at €83.30 a month");
    expect(within(possible).getByText("Estimate")).toBeTruthy();
    expect(
      within(possible)
        .getByRole("link", { name: "See this benefit" })
        .getAttribute("href"),
    ).toBe("/benefits#benefit-yleistuki");
    expectOnlyValues(container, [
      "October 5, 2026",
      "September 2026",
      "€412.00",
      "€0.00",
      "€83.30",
      "2 new",
      "0",
    ]);
    expect(await violations(container)).toEqual([]);
  });

  it("renders in Finnish", async () => {
    serve(() => seeded);
    renderIn("fi", <Now />);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Tilanteesi nyt" }),
    ).toBeTruthy();
    expect(await screen.findByText("2 uutta")).toBeTruthy();
  });

  it("says one new finding in the singular", async () => {
    serve(() => ({ ...seeded, findings: seeded.findings.slice(0, 1) }));
    renderIn("fi", <Now />);
    expect(await screen.findByText("1 uusi")).toBeTruthy();
  });
});
