import { readFileSync } from "node:fs";
import { join } from "node:path";

import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema";
import { locales } from "@/i18n/locale";
import { expectOnlyValues, messages, renderIn, violations } from "@/test-utils";

import { Timeline } from "./timeline";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

// Aleksi's seeded case file on the demo clock after tracking his found deadline: one coming
// appeal and twelve past events (nine documents, three decisions).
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

const done: S["DeadlineEntry"] = {
  ...deadline,
  id: "0190a000-0000-7000-8000-0000000000a0",
  deadline_kind: "reconsideration_request",
  status: "done",
  due: { value: "2026-09-30", provenance: "calculated", days_remaining: -5 },
  next_reminder_at: null,
  actions: [],
};
const obligation: S["ObligationEntry"] = {
  kind: "obligation",
  id: "0190a000-0000-7000-8000-0000000000a1",
  obligation_kind: "income_reporting",
  recurrence: "FREQ=MONTHLY;BYMONTHDAY=5",
  source: null,
  due: { value: "2026-11-05", provenance: "calculated", days_remaining: 31 },
  next_reminder_at: null,
};
const reply: S["DraftReplyEntry"] = {
  kind: "draft_reply",
  id: "0190a000-0000-7000-8000-0000000000a2",
  draft_type: "reconsideration_request",
  status: "awaiting",
  due: { value: "2026-11-20", provenance: "calculated", days_remaining: 46 },
};

// Thirteen past items (the twelve events and a finished deadline), three coming.
const full: S["TimelineView"] = {
  ...tracked,
  entries: [done, ...tracked.entries, obligation, reply],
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

/** The axis's rows top to bottom: each item's id, and "today" where the today line is. */
function axisOrder() {
  const axis = screen.getByRole("list", { name: "Your timeline" });
  return [
    ...axis.querySelectorAll("[data-timeline-item], [aria-current='date']"),
  ].map((row) =>
    row.getAttribute("aria-current") === "date"
      ? "today"
      : row.getAttribute("data-timeline-item"),
  );
}

const strip = () =>
  screen.getByRole("navigation", { name: "The months at a glance" });

/** The strip's dots, by the item each leads to. */
const dotTargets = () =>
  within(strip())
    .getAllByRole("link")
    .map((dot) => dot.getAttribute("href")!.replace(/^#entry-/, ""));

describe("Timeline", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });

  it("puts the past above today and what is coming below it, in date order", async () => {
    serve(() => full);
    renderIn("en", <Timeline />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Show 8 earlier entries" }),
    );
    const events = tracked.events.map((event) => event.id);
    expect(axisOrder()).toEqual([
      ...events.slice(0, 9),
      // September 30, after the invoice of September 24.
      done.id,
      ...events.slice(9),
      "today",
      deadline.id,
      obligation.id,
      reply.id,
    ]);
    // Months as marks, today's month among them.
    const axis = screen.getByRole("list", { name: "Your timeline" });
    expect(
      within(axis)
        .getAllByRole("heading", { level: 2 })
        .map((heading) => heading.textContent),
    ).toEqual([
      "April 2026",
      "May 2026",
      "August 2026",
      "September 2026",
      "October 2026",
      "November 2026",
    ]);
  });

  it("shows the latest five past entries, and the earlier ones on request, the focus on the first", async () => {
    serve(() => full);
    const { container } = renderIn("en", <Timeline />);
    const earlier = await screen.findByRole("button", {
      name: "Show 8 earlier entries",
    });
    const events = tracked.events.map((event) => event.id);
    expect(axisOrder()).toEqual([
      events[8],
      done.id,
      ...events.slice(9),
      "today",
      deadline.id,
      obligation.id,
      reply.id,
    ]);
    expect(await violations(container)).toEqual([]);
    await userEvent.click(earlier);
    expect(
      screen.queryByRole("button", { name: /earlier entries/ }),
    ).toBeNull();
    expect(document.activeElement?.closest("[data-timeline-item]")).toBe(
      container.querySelector(`[data-timeline-item="${events[0]}"]`),
    );
  });

  it("filters the list and the strip by lane, today staying on the axis", async () => {
    serve(() => full);
    const { container } = renderIn("en", <Timeline />);
    const lanes = await screen.findByRole("radiogroup", {
      name: "Show on the timeline",
    });
    expect(
      within(lanes)
        .getAllByRole("radio")
        .map((chip) => chip.textContent),
    ).toEqual([
      "All 16",
      "Your deadlines 2",
      "Obligations 1",
      "Replies you wait for 1",
      "Decisions 3",
      "Documents 9",
    ]);
    await userEvent.click(
      within(lanes).getByRole("radio", { name: "Decisions 3" }),
    );
    const decisions = tracked.events
      .filter((event) => event.kind === "decision")
      .map((event) => event.id);
    expect(axisOrder()).toEqual([...decisions, "today"]);
    expect(dotTargets()).toEqual(decisions);
    expect(within(strip()).getAllByText(/^Decisions$/)).toHaveLength(1);
    expect(within(strip()).queryByText("Documents")).toBeNull();
    expect(await violations(container)).toEqual([]);

    await userEvent.click(
      within(lanes).getByRole("radio", { name: "Your deadlines 2" }),
    );
    expect(axisOrder()).toEqual([done.id, "today", deadline.id]);
  });

  it("has a dot in the strip for every item in the list, in its lane, named by its date", async () => {
    serve(() => full);
    renderIn("en", <Timeline />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Show 8 earlier entries" }),
    );
    const listed = axisOrder().filter((row) => row !== "today");
    expect([...dotTargets()].sort()).toEqual([...listed].sort());
    expect(
      within(strip()).getByRole("link", {
        name: "Your deadlines: Appeal, October 23, 2026",
      }),
    ).toBeTruthy();
    expect(
      within(strip()).getAllByRole("link", {
        name: "Decisions: Decision on housing allowance, September 15, 2026",
      }),
    ).toHaveLength(2);
    // Today is marked on the strip too.
    expect(within(strip()).getByText("Today")).toBeTruthy();
  });

  it("leads from a dot to its entry, showing the earlier entries when it is one of them", async () => {
    serve(() => full);
    const { container } = renderIn("en", <Timeline />);
    const [rental] = tracked.events;
    await screen.findByRole("navigation", { name: "The months at a glance" });
    await userEvent.click(
      within(strip()).getByRole("link", {
        name: "Documents: Rental agreement, April 20, 2026",
      }),
    );
    expect(
      screen.queryByRole("button", { name: /earlier entries/ }),
    ).toBeNull();
    expect(document.activeElement?.closest("[data-timeline-item]")).toBe(
      container.querySelector(`[data-timeline-item="${rental.id}"]`),
    );
  });

  it("shows a deadline with how close it is, its status and actions, and no other number", async () => {
    serve(() => tracked);
    const { container } = renderIn("en", <Timeline />);
    const row = (
      await screen.findByRole("heading", { name: "Appeal" })
    ).closest("article")!;
    within(row).getByText("in 18 days");
    within(row).getByText("Tracked");
    within(row).getByRole("button", {
      name: "Calculated. Show where this comes from",
    });
    expect(
      within(row)
        .getByRole("link", { name: "Open the decision" })
        .getAttribute("href"),
    ).toBe(`/decisions/${deadline.source_decision_id}`);
    expectOnlyValues(row, [
      "Oct 23",
      "October 23, 2026",
      "18 days",
      "October 9, 2026 at 9:00 AM",
    ]);
    expect(await violations(container)).toEqual([]);
  });

  it("tracks, completes or dismisses a deadline as its actions allow", async () => {
    const proposed: S["TimelineView"] = {
      ...tracked,
      entries: [
        {
          ...deadline,
          status: "proposed",
          actions: ["track_deadline", "dismiss_deadline"],
        },
      ],
    };
    let view = proposed;
    const commands = serve(() => view);
    renderIn("en", <Timeline />);
    view = tracked;
    await userEvent.click(
      await screen.findByRole("button", { name: "Track deadline" }),
    );
    await userEvent.click(
      await screen.findByRole("button", { name: "Mark done" }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(commands).toEqual([
      ["track_deadline", { deadline_id: deadline.id }],
      ["complete_deadline", { deadline_id: deadline.id }],
      ["dismiss_deadline", { deadline_id: deadline.id }],
    ]);
  });

  it("shows a finished deadline in the past with its status, without actions", async () => {
    serve(() => full);
    const { container } = renderIn("en", <Timeline />);
    await screen.findByRole("list", { name: "Your timeline" });
    // The reply to a reconsideration request has the same title; the finished one is the deadline.
    const row = container
      .querySelector(`[data-timeline-item="${done.id}"]`)!
      .querySelector("article")!;
    within(row).getByRole("heading", { name: "Reconsideration request" });
    within(row).getByText("Done");
    expect(
      within(row).queryByRole("button", { name: /Mark done|Dismiss/ }),
    ).toBeNull();
  });

  it("shows a decision with its authority, its status, its date's origin and its link", async () => {
    serve(() => full);
    const { container } = renderIn("en", <Timeline />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Show 8 earlier entries" }),
    );
    const decision = tracked.events.find(
      (event): event is S["DecisionEvent"] => event.kind === "decision",
    )!;
    const row = container
      .querySelector(`[data-timeline-item="${decision.id}"]`)!
      .querySelector("article")!;
    within(row).getByRole("heading", { name: "Decision on general support" });
    expect(row.textContent).toContain("Kela · In force");
    within(row).getByRole("button", {
      name: "From a document. Show where this comes from",
    });
    expect(
      within(row)
        .getByRole("link", { name: "Open the decision" })
        .getAttribute("href"),
    ).toBe(`/decisions/${decision.id}`);
    // The long date first: the short one is part of it.
    expectOnlyValues(row, ["May 8, 2026", "May 8"]);
  });

  it("shows a replaced decision as replaced", async () => {
    const [first, ...rest] = tracked.events.filter(
      (event) => event.kind === "decision",
    );
    serve(() => ({
      ...tracked,
      events: [
        { ...(first as S["DecisionEvent"]), status: "superseded" },
        ...rest,
      ],
    }));
    renderIn("en", <Timeline />);
    const row = (
      await screen.findByRole("heading", {
        name: "Decision on general support",
      })
    ).closest("article")!;
    expect(row.textContent).toContain("Kela · Replaced by a newer decision");
  });

  it("shows a received document with its state and its link, a type that isn't read as stored", async () => {
    serve(() => tracked);
    renderIn("en", <Timeline />);
    const receipt = tracked.events.at(-1)!;
    const row = (
      await screen.findByRole("heading", { name: "Receipt" })
    ).closest("article")!;
    within(row).getByText("Stored, not read");
    expect(row.textContent).toContain("Received October 3, 2026");
    expect(
      within(row)
        .getByRole("link", { name: "Open the document" })
        .getAttribute("href"),
    ).toBe(`/documents/${receipt.id}`);
  });

  it("lets a dismissed entry alone in its month leave, its month with it, the focus on today", async () => {
    const later: S["DeadlineEntry"] = {
      ...deadline,
      due: {
        value: "2026-12-10",
        provenance: "calculated",
        days_remaining: 66,
      },
    };
    let view: S["TimelineView"] = { ...tracked, entries: [later] };
    serve(() => view);
    renderIn("en", <Timeline />);
    const axis = await screen.findByRole("list", { name: "Your timeline" });
    await within(axis).findByRole("heading", {
      level: 2,
      name: "December 2026",
    });
    view = { ...tracked, entries: [] };
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await vi.waitFor(() =>
      expect(
        axis.querySelector(`[data-timeline-item="${later.id}"]`),
      ).toBeNull(),
    );
    expect(
      within(axis).queryByRole("heading", { name: "December 2026" }),
    ).toBeNull();
    expect(document.activeElement?.getAttribute("aria-current")).toBe("date");
  });

  it("shows all again once the chosen lane has nothing left, the focus on today", async () => {
    let view = tracked;
    serve(() => view);
    renderIn("en", <Timeline />);
    const lanes = await screen.findByRole("radiogroup", {
      name: "Show on the timeline",
    });
    await userEvent.click(
      within(lanes).getByRole("radio", { name: "Your deadlines 1" }),
    );
    view = { ...tracked, entries: [] };
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await vi.waitFor(() =>
      expect(within(lanes).getByRole("radio", { name: "All 12" })).toBeTruthy(),
    );
    expect(
      within(lanes)
        .getByRole("radio", { name: "All 12" })
        .getAttribute("aria-checked"),
    ).toBe("true");
    expect(document.activeElement?.getAttribute("aria-current")).toBe("date");
  });

  it("says when there is nothing on the timeline, without a filter or a strip", async () => {
    serve(() => ({ ...tracked, entries: [], events: [] }));
    const { container } = renderIn("en", <Timeline />);
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Nothing on your timeline yet",
      }),
    ).toBeTruthy();
    expect(screen.queryByRole("list", { name: "Your timeline" })).toBeNull();
    expect(screen.queryByRole("radiogroup")).toBeNull();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(await violations(container)).toEqual([]);
  });

  it("renders in Finnish", async () => {
    serve(() => tracked);
    renderIn("fi", <Timeline />);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Aikajana" }),
    ).toBeTruthy();
    const axis = await screen.findByRole("list", { name: "Aikajanasi" });
    within(axis).getByRole("heading", { level: 2, name: "lokakuu 2026" });
  });
});

/** The calendar download: the blob handed to the link, read as text, and the file name. */
function captureDownload() {
  const blobs: Blob[] = [];
  const names: string[] = [];
  URL.createObjectURL = vi.fn((blob: Blob) => {
    blobs.push(blob);
    return "blob:test";
  });
  URL.revokeObjectURL = vi.fn();
  const click = vi
    .spyOn(HTMLAnchorElement.prototype, "click")
    .mockImplementation(function (this: HTMLAnchorElement) {
      names.push(this.download);
    });
  return { blobs, names, click };
}

const asText = (blob: Blob) =>
  new Promise<string>((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.readAsText(blob);
  });

describe("Timeline's calendar file", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    vi.useFakeTimers({
      toFake: ["Date"],
      now: new Date("2026-10-05T07:08:09Z"),
    });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("saves raindeer-calendar.ics with an event for each confirmed date", async () => {
    serve(() => full);
    const { blobs, names, click } = captureDownload();
    renderIn("en", <Timeline />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Download calendar (.ics)" }),
    );
    await waitFor(() => expect(click).toHaveBeenCalledOnce());
    expect(names).toEqual(["raindeer-calendar.ics"]);
    expect(blobs[0].type).toMatch(/^text\/calendar/);
    const text = await asText(blobs[0]);
    expect(text.startsWith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n")).toBe(true);
    // The finished deadline stays out: the tracked one, the obligation and the awaited reply go in.
    const lines = text.split("\r\n");
    expect(lines.filter((line) => line === "BEGIN:VEVENT")).toHaveLength(3);
    expect(lines).toContain(`UID:deadline-${deadline.id}@raindeer`);
    expect(lines).not.toContain(`UID:deadline-${done.id}@raindeer`);
    expect(lines).toContain(`UID:obligation-${obligation.id}@raindeer`);
    expect(lines).toContain(`UID:draft-${reply.id}@raindeer`);
    expect(lines).toContain("DTSTART;VALUE=DATE:20261023");
    expect(lines).toContain("DTSTAMP:20261005T070809Z");
    expect(lines.filter((line) => line.startsWith("SUMMARY:"))).toEqual([
      "SUMMARY:Appeal",
      "SUMMARY:Report your income",
      "SUMMARY:Reconsideration request",
    ]);
    expect(URL.createObjectURL).toHaveBeenCalledOnce();
  });

  it.each([
    [
      "fi",
      "Lataa kalenteri (.ics)",
      ["Valitus", "Tulojen ilmoittaminen", "Oikaisuvaatimus"],
    ],
    [
      "sv",
      "Ladda ner kalender (.ics)",
      ["Besvär", "Anmäl dina inkomster", "Begäran om omprövning"],
    ],
  ] as const)("titles the events in %s", async (locale, label, titles) => {
    serve(() => full);
    const { blobs, click } = captureDownload();
    renderIn(locale, <Timeline />);
    await userEvent.click(await screen.findByRole("button", { name: label }));
    await waitFor(() => expect(click).toHaveBeenCalledOnce());
    const lines = (await asText(blobs[0])).split("\r\n");
    expect(lines.filter((line) => line.startsWith("SUMMARY:"))).toEqual(
      titles.map((title) => `SUMMARY:${title}`),
    );
  });

  it("says there is nothing to export instead of the button when no entry has a confirmed date", async () => {
    serve(() => ({
      ...tracked,
      entries: [{ ...deadline, status: "proposed" as const }, done],
    }));
    const { container } = renderIn("en", <Timeline />);
    await screen.findByRole("list", { name: "Your timeline" });
    expect(
      screen.queryByRole("button", { name: /Download calendar/ }),
    ).toBeNull();
    screen.getByText(messages.en.timeline.calendar.empty);
    expect(await violations(container)).toEqual([]);
  });

  it("offers neither on an empty timeline", async () => {
    serve(() => ({ ...tracked, entries: [], events: [] }));
    renderIn("en", <Timeline />);
    await screen.findByRole("heading", {
      level: 2,
      name: "Nothing on your timeline yet",
    });
    expect(
      screen.queryByRole("button", { name: /Download calendar/ }),
    ).toBeNull();
    expect(screen.queryByText(messages.en.timeline.calendar.empty)).toBeNull();
  });

  describe.each(locales)("in %s", (locale) => {
    it("renders the button with no serious axe violation at 1280 and 360 px in both themes", async () => {
      vi.useRealTimers();
      serve(() => full);
      const { container } = renderIn(locale, <Timeline />);
      await screen.findByRole("button", {
        name: messages[locale].timeline.calendar.download,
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
            expect(await violations(container)).toEqual([]);
          }
        }
      } finally {
        window.innerWidth = width;
        delete document.documentElement.dataset.theme;
      }
    }, 30_000);
  });
});
