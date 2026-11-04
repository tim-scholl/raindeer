import { readFileSync } from "node:fs";
import { join } from "node:path";

import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema";
import { expectOnlyValues, renderIn, violations } from "@/test-utils";

import { Timeline } from "./timeline";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

// Aleksi's seeded case file on the demo clock after tracking his found deadline.
const tracked = JSON.parse(
  readFileSync(
    join(
      import.meta.dirname,
      "../../../../../docs/api/examples/timeline-tracked.json",
    ),
    "utf8",
  ),
) as S["TimelineView"];
const [deadline] = tracked.entries as [S["DeadlineEntry"]];

const full: S["TimelineView"] = {
  ...tracked,
  entries: [
    ...tracked.entries,
    {
      kind: "obligation",
      id: "0190a000-0000-7000-8000-0000000000a1",
      obligation_kind: "income_reporting",
      recurrence: "FREQ=MONTHLY;BYMONTHDAY=5",
      source: null,
      due: {
        value: "2026-11-05",
        provenance: "calculated",
        days_remaining: 31,
      },
      next_reminder_at: null,
    },
    {
      kind: "draft_reply",
      id: "0190a000-0000-7000-8000-0000000000a2",
      draft_type: "reconsideration_request",
      status: "awaiting",
      due: {
        value: "2026-11-20",
        provenance: "calculated",
        days_remaining: 46,
      },
    },
  ],
};

function serve(view: () => S["TimelineView"]) {
  const commands: [string, unknown][] = [];
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/timeline") return Response.json(view());
    const command = path.match(/^\/api\/v1\/commands\/(\w+)$/)?.[1];
    if (command && request.method === "POST") {
      commands.push([command, await request.json()]);
      return Response.json({ event_id: "e", replayed: false, objects: [] });
    }
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return commands;
}

describe("Timeline", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });

  it("shows the tracked deadline under its month, with no other number", async () => {
    serve(() => tracked);
    const { container } = renderIn("en", <Timeline />);
    const october = await screen.findByRole("region", { name: "October 2026" });
    expect(
      within(october).getByRole("heading", { name: "Reconsideration request" }),
    ).toBeTruthy();
    expectOnlyValues(container, [
      "October 5, 2026",
      "October 2026",
      "Oct 23",
      "October 23, 2026",
      "in 18 days",
      "October 9, 2026 at 9:00 AM",
    ]);
    expect(await violations(container)).toEqual([]);
  });

  it("completes or dismisses a deadline as its actions allow", async () => {
    const commands = serve(() => tracked);
    renderIn("en", <Timeline />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Mark done" }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(commands).toEqual([
      ["complete_deadline", { deadline_id: deadline.id }],
      ["dismiss_deadline", { deadline_id: deadline.id }],
    ]);
  });

  it("groups deadlines, obligations and draft replies by month, in date order", async () => {
    serve(() => full);
    const { container } = renderIn("en", <Timeline />);
    await screen.findByRole("region", { name: "October 2026" });
    expect(
      screen
        .getAllByRole("heading", { level: 2 })
        .map((heading) => heading.textContent),
    ).toEqual(["October 2026", "November 2026"]);
    const november = screen.getByRole("region", { name: "November 2026" });
    expect(
      within(november)
        .getAllByRole("heading", { level: 3 })
        .map((heading) => heading.textContent),
    ).toEqual(["Report your income", "Reconsideration request"]);
    expect(await violations(container)).toEqual([]);
  });

  it("says when there is nothing on the timeline", async () => {
    serve(() => ({ ...tracked, entries: [] }));
    const { container } = renderIn("en", <Timeline />);
    expect(
      await screen.findByText(/Nothing on your timeline yet/),
    ).toBeTruthy();
    expect(screen.queryByRole("region")).toBeNull();
    expect(await violations(container)).toEqual([]);
  });

  it("renders in Finnish", async () => {
    serve(() => tracked);
    renderIn("fi", <Timeline />);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Aikajana" }),
    ).toBeTruthy();
    expect(
      await screen.findByRole("region", { name: "lokakuu 2026" }),
    ).toBeTruthy();
  });
});
