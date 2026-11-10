import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema";
import { expectOnlyValues, renderIn, violations } from "@/test-utils";

import { WhatIf } from "./what-if";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

function serve(view: S["ScenariosView"]) {
  fetchMock.mockImplementation(async (request) =>
    new URL(request.url).pathname === "/api/v1/scenarios"
      ? Response.json(view)
      : Response.json({ detail: "not_found" }, { status: 404 }),
  );
}

describe("What if", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });

  it("lists every scenario type as coming, with no form and no numbers", async () => {
    serve({ scenarios: [] });
    const { container } = renderIn("en", <WhatIf />);
    const coming = (
      await screen.findByRole("heading", { name: "Coming soon" })
    ).closest("section")!;
    expect(
      within(coming)
        .getAllByRole("heading", { level: 3 })
        .map((h) => h.textContent),
    ).toEqual([
      "I take a job",
      "My job ends",
      "I move or my rent changes",
      "My household changes",
    ]);
    expect(within(coming).getAllByText("Coming")).toHaveLength(4);
    expect(
      screen.queryByRole("heading", { name: "Saved scenarios" }),
    ).toBeNull();
    expect(container.querySelector("form, input, button")).toBeNull();
    expectOnlyValues(container, []);
    expect(await violations(container)).toEqual([]);
  });

  it("lists saved scenarios by type, status and when they were saved", async () => {
    serve({
      scenarios: [
        {
          id: "0190a000-0000-7000-8000-0000000000f1",
          type: "take_job",
          status: "saved",
          inputs: {},
          total_difference: null,
          rules_version: "2026-10-17",
          computed_at: "2026-10-02T12:30:00Z",
          created_at: "2026-10-02T12:30:00Z",
          updated_at: "2026-10-02T12:30:00Z",
        },
      ],
    });
    const { container } = renderIn("sv", <WhatIf />);
    const saved = (
      await screen.findByRole("heading", { name: "Sparade scenarier" })
    ).closest("section")!;
    expect(within(saved).getByText("Jag tar emot ett jobb")).toBeTruthy();
    expect(within(saved).getByText(/^Sparat ·/)).toBeTruthy();
    expectOnlyValues(container, ["2 oktober 2026 kl. 15:30"]);
    expect(await violations(container)).toEqual([]);
  });
});
