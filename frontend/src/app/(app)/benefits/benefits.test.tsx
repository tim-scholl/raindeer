import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema";
import { expectOnlyValues, renderIn, violations } from "@/test-utils";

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

// No query writes benefits before phase 6's rules engine; these rows are the view's shape.
const filled: S["BenefitsView"] = {
  benefits: [
    {
      id: "0190a000-0000-7000-8000-0000000000b1",
      benefit_code: "housing_allowance",
      status: "paid",
      amount_monthly: {
        value: { cents: 31245, currency: "EUR" },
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

function serve(view: S["BenefitsView"]) {
  fetchMock.mockImplementation(async (request) =>
    new URL(request.url).pathname === "/api/v1/benefits"
      ? Response.json(view)
      : Response.json({ detail: "not_found" }, { status: 404 }),
  );
}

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
    expect(within(housing).getByText("Paid")).toBeTruthy();
    expect(within(housing).getAllByText("From a document")).toHaveLength(3);
    expect(
      within(housing)
        .getByRole("link", { name: "Decision of September 12, 2026" })
        .getAttribute("href"),
    ).toBe(`/decisions/${DECISION}`);
    const other = screen
      .getByRole("heading", { name: "social assistance" })
      .closest("li")!;
    expect(within(other).getByText("Maybe eligible")).toBeTruthy();
    expect(within(other).queryByText("Per month")).toBeNull();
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
    expect(within(undated).queryByText("From a document")).toBeNull();
    expectOnlyValues(container, [
      "€312.45",
      "September 1, 2026 – August 31, 2027",
      "September 12, 2026",
    ]);
    expect(await violations(container)).toEqual([]);
  });

  it("says benefits are calculated once the rules are in place when there are none", async () => {
    serve({ benefits: [] });
    const { container } = renderIn("fi", <Benefits />);
    expect(
      await screen.findByText(/lasketaan, kun etuuksien säännöt ovat käytössä/),
    ).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "Siirry asiakirjoihin" })
        .getAttribute("href"),
    ).toBe("/documents");
    expectOnlyValues(container, []);
    expect(await violations(container)).toEqual([]);
  });
});
