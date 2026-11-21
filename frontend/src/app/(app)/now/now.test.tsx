import { readFileSync } from "node:fs";
import { join } from "node:path";

import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { POLL_MS } from "@/app/(app)/documents/document-status";
import { file as fileFixture } from "@/app/(app)/what-if/fixtures";
import { draftSummary, findings, ids } from "@/components/objects/fixtures";
import { locales } from "@/i18n/locale";
import type { components } from "@/lib/api/schema";
import { readStartRecord, writeStartRecord } from "@/lib/start-record";
import { expectOnlyValues, messages, renderIn, violations } from "@/test-utils";

import { startDisplay, type StartSteps } from "./guided-start";
import { Now } from "./now";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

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

const me = (missing: string[] = []): S["MeView"] => ({
  locale: "en",
  plain_language: false,
  email_reminders: false,
  onboarding: { catalog_version: 1, missing_required: missing },
  today: "2026-10-05",
});

function documentItem(
  overrides: Partial<S["DocumentItem"]> = {},
): S["DocumentItem"] {
  return {
    id: ids.document,
    type: "payslip",
    status: "reviewed",
    mime: "application/pdf",
    pages: 1,
    received_via: "upload",
    received_at: "2026-10-01T06:00:00Z",
    created_at: "2026-10-01T06:00:00Z",
    failure_reason: null,
    delayed: false,
    actions: [],
    ...overrides,
  };
}

// The file's three states for the guided start (task 10.3).
const newUser = me(["household_adults"]);
const answered = me();
const reviewed = [documentItem()];

/**
 * The API: `GET /v1/now` answers `view()`, `/v1/documents` `documents()`, `/v1/me` `profile`;
 * an upload answers `upload`, a command as the API does, and both are recorded. `study` and
 * `file` answer `/v1/study-aid` and `/v1/file` when given (404 as for a view not served, else).
 */
function serve({
  view = () => full,
  documents = () => reviewed,
  dismissed = () => [],
  profile = answered,
  upload,
  study,
  file,
}: {
  view?: () => S["NowView"];
  documents?: () => S["DocumentItem"][];
  dismissed?: () => string[];
  profile?: S["MeView"];
  upload?: () => Response;
  study?: S["StudyAidView"];
  file?: S["FileView"];
} = {}) {
  const commands: [string, unknown][] = [];
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/now") return Response.json(view());
    if (path === "/api/v1/documents")
      return Response.json({
        documents: documents(),
        attention_dismissed_ids: dismissed(),
      });
    if (path === "/api/v1/me") return Response.json(profile);
    if (path === "/api/v1/study-aid" && study) return Response.json(study);
    if (path === "/api/v1/file" && file) return Response.json(file);
    if (path === "/api/v1/uploads" && upload) {
      commands.push(["upload", null]);
      return upload();
    }
    const command = path.match(/^\/api\/v1\/commands\/(\w+)$/)?.[1];
    if (command && request.method === "POST") {
      commands.push([command, await request.json()]);
      return Response.json({ event_id: "e", replayed: false, objects: [] });
    }
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return commands;
}

const region = (name: string) =>
  screen.getByRole("region", { name: new RegExp(`^${name}`) });
const findRegion = (name: string) =>
  screen.findByRole("region", { name: new RegExp(`^${name}`) });

/** A step of the guided start, by its title, and its state in words. */
function step(title: string) {
  const item = within(region("Getting started"))
    .getByRole("heading", { name: title })
    .closest("li")!;
  return {
    item,
    state: item.querySelector("[data-slot=status-chip]")!.textContent,
  };
}

/** A step's numbered circle, which carries the step's moment (ADR-0032) when it has one. */
const circle = (title: string) =>
  step(title).item.querySelector("[data-slot=step-circle]")!;

describe("Now: the guided start", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    localStorage.clear();
  });

  it("leads an empty file to the questions first and shows nothing else", async () => {
    serve({ view: () => empty, documents: () => [], profile: newUser });
    const { container } = renderIn("en", <Now />);
    const start = await findRegion("Getting started");
    expect(start.textContent).toContain("0 of 3 done");
    expect(step("Tell us about your situation").state).toBe("Next");
    expect(step("Add your first document").state).toBe("Later");
    expect(step("Check what was read").state).toBe("Later");
    expect(
      within(start)
        .getByRole("link", { name: "Answer the questions" })
        .getAttribute("href"),
    ).toBe("/onboarding");
    // Sections without content stay away: the start is the only region.
    expect(screen.getAllByRole("region")).toEqual([start]);
    // The header's upload is there from the start.
    expect(screen.getByLabelText("Add a document")).toBeTruthy();
    expect(await violations(container)).toEqual([]);
  });

  it("shows a half-started file's remaining steps above the dashboard", async () => {
    serve({ view: () => tracked, documents: () => [], profile: answered });
    const { container } = renderIn("en", <Now />);
    const start = await findRegion("Getting started");
    expect(start.textContent).toContain("1 of 3 done");
    expect(step("Tell us about your situation").state).toBe("Done");
    expect(step("Add your first document").state).toBe("Next");
    expect(step("Check what was read").state).toBe("Later");
    expect(
      within(start).queryByRole("link", { name: "Answer the questions" }),
    ).toBeNull();
    // Above the dashboard's sections, which show what the view has.
    const comingUp = region("Coming up");
    expect(
      start.compareDocumentPosition(comingUp) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(await violations(container)).toEqual([]);
  });

  it("links the last step to a document that was read and waits for its review", async () => {
    const waiting = documentItem({ status: "extracted" });
    serve({
      view: () => ({ ...empty, findings: [findings.document_review] }),
      documents: () => [waiting],
    });
    renderIn("en", <Now />);
    const start = await findRegion("Getting started");
    expect(start.textContent).toContain("2 of 3 done");
    expect(step("Check what was read").state).toBe("Next");
    expect(
      within(start)
        .getByRole("link", { name: "Check the document" })
        .getAttribute("href"),
    ).toBe(`/documents/${waiting.id}`);
    // The review finding is the document's one entry in the list.
    const attention = region("Needs your attention");
    expect(within(attention).getAllByRole("article")).toHaveLength(1);
    within(attention).getByRole("article", {
      name: "Check what was read: payslip",
    });
  });

  it("says the document is being read while it is", async () => {
    serve({
      view: () => empty,
      documents: () => [
        documentItem({ status: "parsing", type: "unclassified" }),
      ],
    });
    renderIn("en", <Now />);
    const start = await findRegion("Getting started");
    expect(step("Add your first document").state).toBe("Done");
    expect(start.textContent).toContain(messages.en.now.start.review.reading);
    expect(
      within(start).queryByRole("link", { name: "Check the document" }),
    ).toBeNull();
  });

  it("says when nothing could be read, so the last step isn't left without a way on", async () => {
    serve({
      view: () => empty,
      documents: () => [
        documentItem({
          status: "failed",
          type: "receipt",
          failure_reason: "unsupported_type",
        }),
      ],
    });
    renderIn("en", <Now />);
    const start = await findRegion("Getting started");
    expect(step("Check what was read").state).toBe("Next");
    expect(start.textContent).toContain(
      "Nothing could be read from your documents yet. Add a decision, a payslip or a rental agreement.",
    );
    // Nothing to do on that document, so the list stays away.
    expect(
      screen.queryByRole("region", { name: /^Needs your attention/ }),
    ).toBeNull();
  });

  it("is gone once all three steps are done", async () => {
    serve({ view: () => empty });
    renderIn("en", <Now />);
    expect(
      await screen.findByText(messages.en.now.attention.empty),
    ).toBeTruthy();
    expect(
      screen.queryByRole("region", { name: /^Getting started/ }),
    ).toBeNull();
  });
});

describe("startDisplay", () => {
  const half: StartSteps = {
    questions: "done",
    document: "next",
    review: "later",
  };
  const all: StartSteps = {
    questions: "done",
    document: "done",
    review: "done",
  };

  it("shows an open start, with a moment for each done step this browser hasn't shown done", () => {
    expect(startDisplay(half, null)).toEqual({
      show: true,
      moments: ["questions"],
      record: { open: true, done: ["questions"] },
    });
    expect(
      startDisplay(half, { open: true, done: ["questions"] }).moments,
    ).toEqual([]);
  });

  it("shows a finished start once where this browser saw it open, by the steps' names", () => {
    expect(
      startDisplay(all, { open: true, done: ["questions", "document"] }),
    ).toEqual({
      show: true,
      moments: ["review"],
      record: { open: true, done: ["questions", "document", "review"] },
    });
    // Three entries, but not the three steps: not yet shown finished.
    expect(
      startDisplay(all, { open: true, done: ["questions", "x", "y"] }).show,
    ).toBe(true);
    expect(
      startDisplay(all, {
        open: true,
        done: ["questions", "document", "review"],
      }).show,
    ).toBe(false);
  });

  it("shows nothing of a finished start this browser never saw open", () => {
    expect(startDisplay(all, { open: false, done: [] })).toEqual({
      show: false,
      moments: [],
      record: { open: false, done: ["questions", "document", "review"] },
    });
  });

  it("follows a step that is open again (a deleted document) without a moment for it", () => {
    const back: StartSteps = {
      questions: "done",
      document: "done",
      review: "next",
    };
    const display = startDisplay(back, {
      open: true,
      done: ["questions", "document", "review"],
    });
    expect(display.show).toBe(true);
    expect(display.moments).toEqual([]);
    expect(display.record.done).toEqual(["questions", "document"]);
  });
});

describe("Now: the guided start's moments", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    localStorage.clear();
  });
  afterEach(() => {
    localStorage.clear();
  });

  it("marks a step shown done for the first time with its moment, once", async () => {
    serve({ view: () => tracked, documents: () => [], profile: answered });
    const first = renderIn("en", <Now />);
    await findRegion("Getting started");
    expect(
      circle("Tell us about your situation").hasAttribute("data-moment"),
    ).toBe(true);
    expect(circle("Add your first document").hasAttribute("data-moment")).toBe(
      false,
    );
    await vi.waitFor(() =>
      expect(readStartRecord()).toEqual({ open: true, done: ["questions"] }),
    );
    first.unmount();
    renderIn("en", <Now />);
    await findRegion("Getting started");
    expect(
      circle("Tell us about your situation").hasAttribute("data-moment"),
    ).toBe(false);
  });

  it("shows the finished start once more where this browser saw it open, then not again", async () => {
    writeStartRecord({ open: true, done: ["questions", "document"] });
    serve({ view: () => empty });
    const first = renderIn("en", <Now />);
    const start = await findRegion("Getting started");
    expect(start.textContent).toContain("3 of 3 done");
    expect(step("Check what was read").state).toBe("Done");
    expect(circle("Check what was read").hasAttribute("data-moment")).toBe(
      true,
    );
    expect(circle("Add your first document").hasAttribute("data-moment")).toBe(
      false,
    );
    // Finished, the start offers nothing more to do: no link.
    expect(within(start).queryAllByRole("link")).toEqual([]);
    await vi.waitFor(() => expect(readStartRecord()?.done).toHaveLength(3));
    first.unmount();
    renderIn("en", <Now />);
    expect(
      await screen.findByText(messages.en.now.attention.empty),
    ).toBeTruthy();
    expect(
      screen.queryByRole("region", { name: /^Getting started/ }),
    ).toBeNull();
  });

  it("shows nothing of a finished start this browser never saw open", async () => {
    serve({ view: () => empty });
    renderIn("en", <Now />);
    expect(
      await screen.findByText(messages.en.now.attention.empty),
    ).toBeTruthy();
    expect(
      screen.queryByRole("region", { name: /^Getting started/ }),
    ).toBeNull();
    await vi.waitFor(() =>
      expect(readStartRecord()).toEqual({
        open: false,
        done: ["questions", "document", "review"],
      }),
    );
  });
});

describe("Now: the dashboard", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    // A record of a start seen open would show the finished start once more.
    localStorage.clear();
  });
  afterEach(() => vi.useRealTimers());

  it("shows the seeded deadline card with Track and the income mismatch, and no other number", async () => {
    serve({ view: () => seeded });
    const { container } = renderIn("en", <Now />);
    const attention = await findRegion("Needs your attention");
    const card = within(attention).getByRole("article", {
      name: /October 23, 2026/,
    });
    expect(
      within(card).getByRole("button", { name: "Track deadline" }),
    ).toBeTruthy();
    within(attention).getByRole("article", { name: /income/i });
    // No expected total and no tracked deadline in the seed, so no tiles.
    expect(screen.queryByText("Expected each month")).toBeNull();
    expect(screen.queryByText("Open deadlines")).toBeNull();
    expectOnlyValues(container, [
      "October 5, 2026",
      "October 23, 2026",
      "September 1 – 30, 2026",
      "€1,650.00",
      "€1,410.10",
      // The upload's formats, then the latest document's receipt time.
      "20 MB",
      "October 1, 2026",
      "9:00 AM",
    ]);
    expect(await violations(container)).toEqual([]);
  });

  it("lists findings, documents in reading or failed with a retry, and drafts, in that order", async () => {
    serve({
      view: () => ({
        ...empty,
        findings: [findings.deadline_found],
        drafts_needing_action: [draftSummary],
      }),
      documents: () => [
        documentItem({
          id: "0190a000-0000-7000-8000-0000000000d1",
          status: "received",
          type: "unclassified",
        }),
        documentItem({
          id: "0190a000-0000-7000-8000-0000000000d2",
          status: "failed",
          type: "kela_decision",
          failure_reason: "models_unavailable",
          actions: ["retry_document"],
        }),
        // Read, but its review finding isn't in this view yet.
        documentItem({
          id: "0190a000-0000-7000-8000-0000000000d3",
          status: "extracted",
          type: "rental_agreement",
        }),
        // Nothing to do here: not in the list.
        documentItem({
          id: "0190a000-0000-7000-8000-0000000000d4",
          status: "failed",
          type: "receipt",
          failure_reason: "unsupported_type",
        }),
        documentItem(),
      ],
    });
    const { container } = renderIn("en", <Now />);
    const attention = await findRegion("Needs your attention");
    const titles = within(attention)
      .getAllByRole("heading", { level: 3 })
      .map((heading) => heading.textContent);
    expect(titles).toEqual([
      "Deadline found: October 23, 2026",
      "New document",
      "Kela decision",
      "rental agreement",
      "Reconsideration request",
    ]);
    const failed = within(attention).getByRole("article", {
      name: "Kela decision",
    });
    within(failed).getByText("Couldn't be read");
    within(failed).getByRole("button", { name: "Try again" });
    expect(
      within(failed)
        .getByRole("link", { name: "Open the document" })
        .getAttribute("href"),
    ).toBe("/documents/0190a000-0000-7000-8000-0000000000d2");
    within(attention).getByText("Waiting to be read");
    within(attention).getByText("Ready for your review");
    expect(await violations(container)).toEqual([]);
  });

  it("shows the open deadlines tile with the next one's countdown and origin", async () => {
    serve({ view: () => tracked });
    renderIn("en", <Now />);
    const tile = (await screen.findByText("Open deadlines")).closest("dl")!;
    expect(within(tile).getByText("1")).toBeTruthy();
    expect(tile.textContent).toContain("Next: Appeal");
    expect(within(tile).getByText("October 23, 2026")).toBeTruthy();
    expect(tile.textContent).toContain("in 18 days");
    within(tile).getByRole("button", { name: /Calculated/ });
  });

  it("moves the deadline from the attention list to coming up when tracked, without a reload", async () => {
    let view = seeded;
    const commands = serve({ view: () => view });
    renderIn("en", <Now />);
    const track = await screen.findByRole("button", { name: "Track deadline" });
    view = tracked;
    await userEvent.setup().click(track);
    await vi.waitFor(() =>
      expect(within(region("Coming up")).getByRole("article")).toBeTruthy(),
    );
    expect(commands).toEqual([
      ["track_deadline", { deadline_id: deadline.id }],
    ]);
    expect(
      within(region("Needs your attention")).queryByRole("article", {
        name: /October 23/,
      }),
    ).toBeNull();
    // Its row leaves the list (hidden from then on), and is gone once it has.
    expect(
      region("Needs your attention").querySelector("[data-leaving]"),
    ).not.toBeNull();
    await vi.waitFor(() =>
      expect(
        region("Needs your attention").querySelector("[data-leaving]"),
      ).toBeNull(),
    );
    const entry = within(region("Coming up")).getByRole("article");
    within(entry).getByRole("heading", { name: "Appeal" });
    // The entry's actions stay on Now.
    within(entry).getByRole("button", { name: "Mark done" });
    expect(
      (await screen.findByText("Open deadlines")).closest("dl")!.textContent,
    ).toContain("Next: Appeal");
  });

  it("shows a latest document of a type that isn't read as stored, not as a failure", async () => {
    serve({
      view: () => full,
      documents: () => [
        documentItem({
          status: "failed",
          type: "receipt",
          failure_reason: "unsupported_type",
        }),
      ],
    });
    renderIn("en", <Now />);
    await screen.findByText("Expected each month");
    const latest = region("Latest documents");
    within(latest).getByText("Stored, not read");
    expect(within(latest).queryByText("Couldn't be read")).toBeNull();
  });

  it("shows the expected total, benefits, latest documents and reminders when the views have them", async () => {
    serve({ view: () => full });
    const { container } = renderIn("en", <Now />);
    const total = (await screen.findByText("Expected each month")).closest(
      "dl",
    )!;
    expect(total.textContent).toContain("€412.00");
    expect(within(total).getByText("Calculated")).toBeTruthy();
    // A state takes the StatusChip, in the same tone as on Benefits.
    const paid = within(region("Your benefits")).getByText("Paid");
    expect(
      paid.closest("[data-slot=status-chip]")?.getAttribute("data-tone"),
    ).toBe("success");
    within(region("Reminders")).getByText("Sent 14 days before");
    const latest = region("Latest documents");
    expect(
      within(latest)
        .getByRole("link", { name: "payslip" })
        .getAttribute("href"),
    ).toBe(`/documents/${ids.document}`);
    // The document's state on the same chip as on Documents (10.13b).
    expect(
      within(latest)
        .getByText("Reviewed")
        .closest("[data-slot=status-chip]")
        ?.getAttribute("data-tone"),
    ).toBe("success");
    expect(
      within(latest)
        .getByRole("link", { name: "All documents" })
        .getAttribute("href"),
    ).toBe("/documents");
    expect(await violations(container)).toEqual([]);
  });

  it("shows the calculation and possible-entitlement cards, each linking to its benefit", async () => {
    serve({
      view: () => ({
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
      }),
      documents: () => [],
    });
    renderIn("en", <Now />);
    const attention = await findRegion("Needs your attention");
    const differs = within(attention).getByRole("article", {
      name: "Our calculation differs from the decision: housing allowance",
    });
    expect(differs.textContent).toContain("the decision gives €412.00 a month");
    expect(differs.textContent).toContain("gives €0.00 a month");
    expect(
      within(differs)
        .getByRole("link", { name: "See this benefit" })
        .getAttribute("href"),
    ).toBe("/benefits#benefit-housing_allowance");
    expect(
      within(differs).getByRole("link", { name: "Open the decision" }),
    ).toBeTruthy();
    const possible = within(attention).getByRole("article", {
      name: "You may be entitled to general support",
    });
    expect(possible.textContent).toContain("Estimated at €83.30 a month");
    expect(within(possible).getByText("Estimate")).toBeTruthy();
  });

  it("offers the upload and the ways into What if and Drafts in the header", async () => {
    serve();
    renderIn("en", <Now />);
    const header = (await screen.findByRole("heading", { level: 1 })).closest(
      "header",
    )!;
    within(header).getByLabelText("Add a document");
    expect(
      within(header)
        .getByRole("link", { name: "Try a change" })
        .getAttribute("href"),
    ).toBe("/what-if");
    expect(
      within(header)
        .getByRole("link", { name: "Write a letter" })
        .getAttribute("href"),
    ).toBe("/drafts");
  });

  it("uploads from Now and lists the new document while it is read, then its review", async () => {
    vi.useFakeTimers({
      toFake: ["setTimeout", "setInterval", "clearTimeout", "clearInterval"],
    });
    const added = documentItem({
      id: "0190a000-0000-7000-8000-0000000000d9",
      status: "received",
      type: "unclassified",
    });
    let documents = reviewed;
    let view = empty;
    const commands = serve({
      view: () => view,
      documents: () => documents,
      upload: () => {
        documents = [added, ...reviewed];
        return Response.json({
          event_id: "e",
          replayed: false,
          objects: [{ type: "document", id: added.id, status: "received" }],
          duplicate: false,
        });
      },
    });
    renderIn("en", <Now />);
    // Testing Library's `findBy` waits on the faked timers; `vi.waitFor` doesn't.
    const input = await vi.waitFor(() =>
      screen.getByLabelText("Add a document"),
    );
    // A change event: user-event's pointer waits on the faked timers too.
    fireEvent.change(input, {
      target: {
        files: [
          new File(["%PDF-1.7 TEST"], "test.pdf", { type: "application/pdf" }),
        ],
      },
    });
    await vi.waitFor(() => expect(commands).toEqual([["upload", null]]));
    await vi.waitFor(() =>
      expect(screen.getByRole("status").textContent).toBe(
        messages.en.documents.upload.added,
      ),
    );
    await vi.waitFor(() =>
      within(region("Needs your attention")).getByRole("article", {
        name: "New document",
      }),
    );

    // Read: the documents poll sees it, and Now's view is fetched again for its review.
    documents = [
      { ...added, status: "extracted", type: "kela_decision" },
      ...reviewed,
    ];
    view = {
      ...empty,
      findings: [
        {
          ...findings.document_review,
          payload: {
            ...findings.document_review.payload,
            document: { type: "document", id: added.id },
            document_type: "kela_decision",
          } as S["DocumentReviewPayload"],
        },
      ],
    };
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS));
    await vi.waitFor(() =>
      within(region("Needs your attention")).getByRole("article", {
        name: "Check what was read: Kela decision",
      }),
    );
    expect(
      within(region("Needs your attention")).getAllByRole("article"),
    ).toHaveLength(1);
  });

  it("renders in Finnish", async () => {
    serve({ view: () => empty, documents: () => [], profile: newUser });
    renderIn("fi", <Now />);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Tilanteesi nyt" }),
    ).toBeTruthy();
    expect((await findRegion("Näin pääset alkuun")).textContent).toContain(
      "0 / 3 valmiina",
    );
  });
});

const eur = (cents: number): S["Money"] => ({ cents, currency: "EUR" });
const sourced = (
  cents: number,
  provenance: S["ProvenanceKind"] = "calculated",
): S["SourcedMoney"] => ({ value: eur(cents), provenance });

/**
 * The study aid view at the demo clock: the limit 22 364,00 for eight months of aid, 18 400,00
 * counted so far. `headroom` and `excess` are the engine's figures, here set per case; the card
 * must show them and compute nothing.
 */
function studyView(
  headroomCents: number,
  excessCents: number,
  recoveredMonths: string[],
  rest: Partial<S["StudyAidView"]> = {},
): S["StudyAidView"] {
  const result: S["StudyAidResultView"] = {
    month: "2026-10-01",
    months: [],
    aid_months: 8,
    counted_so_far: sourced(1840000),
    estimate: null,
    projection: sourced(2236400 + excessCents, "estimated"),
    limit: sourced(2236400),
    tolerance: sourced(37400),
    headroom: sourced(headroomCents),
    excess: sourced(excessCents, "estimated"),
    recovery: {
      months: recoveredMonths,
      aid: sourced(0),
      surcharge: sourced(0),
      total: sourced(0),
    },
    give_up: { months: [], aid: eur(0), limit_after: sourced(2236400) },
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
  return {
    today: "2026-10-05",
    year: 2026,
    applies: true,
    reason: null,
    return_by: "2027-04-30",
    result,
    ...rest,
  };
}

// Iida: 4 338,00 left, 5 036,00 over on her expected income, three months recovered.
const overOnProjection = studyView(433800, 503600, [
  "2026-12-01",
  "2026-11-01",
  "2026-10-01",
]);
const underLimit = studyView(433800, 0, []);
const alreadyOver = studyView(-120000, 503600, ["2026-12-01"]);
const insideTolerance = studyView(433800, 20000, []);
const notAStudent: S["StudyAidView"] = {
  today: "2026-10-05",
  year: 2026,
  applies: false,
  reason: "not_a_student",
  return_by: "2027-04-30",
  result: null,
};
const noAidMonths = studyView(0, 0, [], { reason: "no_aid_months" });

/** `GET /v1/file` with the municipality fact set to `code`, or without one. */
const fileIn = (code: string | null): S["FileView"] => ({
  facts: fileFixture.facts
    .filter((fact) => fact.key !== "housing.municipality")
    .concat(
      code === null
        ? []
        : [
            {
              ...fileFixture.facts.find(
                (f) => f.key === "housing.municipality",
              )!,
              value: { type: "code", value: code },
            },
          ],
    ),
});

const card = (locale: (typeof locales)[number] = "en") =>
  screen.findByRole("region", {
    name: new RegExp(`^${messages[locale].now.studyAid.title.split("{")[0]}`),
  });

describe("Now: the study grant card", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    localStorage.clear();
  });

  it("leads with the engine's room left and the projection over the limit, and links to Benefits", async () => {
    serve({ study: overOnProjection, file: fileIn("091") });
    const { container } = renderIn("en", <Now />);
    const region = await card();
    expect(
      within(region).getByRole("heading", {
        name: "Room left for your study grant in 2026",
      }),
    ).toBeTruthy();
    expect(region.textContent).toContain("€4,338.00");
    expect(region.textContent).toContain(
      "On your expected income you would end 2026 €5,036.00 over the limit.",
    );
    expect(region.textContent).not.toContain("is over the limit, even with");
    expect(
      within(region)
        .getByRole("link", { name: "See the calculation on Benefits" })
        .getAttribute("href"),
    ).toBe("/benefits#study-aid");
    expectOnlyValues(region, ["€4,338.00", "€5,036.00", "2026"]);
    expect(await violations(container)).toEqual([]);
  });

  it("says the student stays within the limit when the engine's excess is zero", async () => {
    serve({ study: underLimit, file: fileIn("091") });
    renderIn("en", <Now />);
    const region = await card();
    expect(region.textContent).toContain("€4,338.00");
    expect(region.textContent).toContain(
      "On your expected income you would stay within the limit in 2026.",
    );
    expect(region.textContent).not.toContain("over the limit.");
  });

  it("says an excess inside Kela's tolerance recovers nothing", async () => {
    serve({ study: insideTolerance, file: fileIn("091") });
    renderIn("en", <Now />);
    const region = await card();
    expect(region.textContent).toContain(
      "€200.00 over the limit, within Kela's tolerance, so nothing would be recovered.",
    );
  });

  it("words a negative room left as over the limit", async () => {
    serve({ study: alreadyOver, file: fileIn("091") });
    renderIn("en", <Now />);
    const region = await card();
    expect(region.textContent).toContain("-€1,200.00");
    expect(region.textContent).toContain("Room left, tolerance included");
    expect(region.textContent).not.toContain("You can still earn");
    expect(region.textContent).toContain(
      "The income counted so far is over the limit, even with Kela's tolerance.",
    );
  });

  it.each([
    ["someone who isn't a student", notAStudent],
    ["a student without months of aid", noAidMonths],
  ])("shows no card for %s", async (_name, study) => {
    serve({ study, file: fileIn("091") });
    renderIn("en", <Now />);
    await screen.findByRole("heading", {
      level: 1,
      name: "Your situation now",
    });
    await screen.findByText("Needs your attention");
    expect(screen.queryByText(/Room left for your study grant/)).toBeNull();
    expect(screen.queryByText("Jobs near you")).toBeNull();
  });

  it("shows no card when the study aid view isn't served", async () => {
    serve({ file: fileIn("091") });
    renderIn("en", <Now />);
    await screen.findByText("Needs your attention");
    expect(screen.queryByText(/Room left for your study grant/)).toBeNull();
  });

  describe("Jobs near you", () => {
    const links = async (locale: (typeof locales)[number]) => {
      const region = await card(locale);
      // The links wait for the file, which is fetched once the card is up.
      const external = await waitFor(() => {
        const found = within(region)
          .getAllByRole("link")
          .filter((link) => link.getAttribute("target") === "_blank");
        expect(found).toHaveLength(2);
        return found;
      });
      const [tori, linkedin] = external as [HTMLElement, HTMLElement];
      return { region, tori, linkedin };
    };

    it.each([
      [
        "en",
        "https://tyomarkkinatori.fi/en/personal-customers/vacancies?m=091&wt=02",
      ],
      [
        "fi",
        "https://tyomarkkinatori.fi/henkiloasiakkaat/avoimet-tyopaikat?m=091&wt=02",
      ],
      [
        "sv",
        "https://tyomarkkinatori.fi/sv/personkunder/lediga-arbetsplatser?m=091&wt=02",
      ],
    ] as const)(
      "opens each site's search for her municipality in %s, in a new tab",
      async (locale, tyomarkkinatori) => {
        serve({ study: overOnProjection, file: fileIn("091") });
        renderIn(locale, <Now />);
        const { region, tori, linkedin } = await links(locale);
        expect(tori.getAttribute("href")).toBe(tyomarkkinatori);
        // LinkedIn takes the Finnish name in every language.
        expect(linkedin.getAttribute("href")).toBe(
          "https://www.linkedin.com/jobs/search/?location=Helsinki%2C%20Finland",
        );
        for (const link of [tori, linkedin]) {
          expect(link.getAttribute("rel")).toBe("noopener noreferrer");
        }
        expect(tori.textContent).toContain("Työmarkkinatori");
        expect(linkedin.textContent).toContain("LinkedIn");
        const jobs = messages[locale].now.studyAid.jobs;
        expect(
          within(region).getByRole("heading", { name: jobs.title }),
        ).toBeTruthy();
        expect(region.textContent).toContain(jobs.intro);
      },
    );

    it("names the place in the language of the page and sends LinkedIn the Finnish name", async () => {
      serve({ study: overOnProjection, file: fileIn("091") });
      renderIn("sv", <Now />);
      const { tori, linkedin } = await links("sv");
      expect(tori.textContent).toContain("Helsingfors");
      expect(linkedin.textContent).toContain("Helsingfors");
      expect(linkedin.getAttribute("href")).toContain("location=Helsinki%2C");
    });

    it("says in words that each link opens a new tab", async () => {
      serve({ study: overOnProjection, file: fileIn("837") });
      renderIn("en", <Now />);
      const { tori, linkedin } = await links("en");
      expect(tori.textContent).toContain(
        "Työmarkkinatori: part-time jobs in Tampere",
      );
      expect(tori.textContent).toContain("opens in a new tab");
      expect(linkedin.textContent).toContain("LinkedIn: jobs in Tampere");
      expect(linkedin.textContent).toContain("opens in a new tab");
    });

    it("searches the whole country without a municipality, Työmarkkinatori still part-time", async () => {
      serve({ study: overOnProjection, file: fileIn(null) });
      renderIn("en", <Now />);
      const { tori, linkedin } = await links("en");
      expect(tori.getAttribute("href")).toBe(
        "https://tyomarkkinatori.fi/en/personal-customers/vacancies?wt=02",
      );
      expect(linkedin.getAttribute("href")).toBe(
        "https://www.linkedin.com/jobs/search/?location=Finland",
      );
      expect(tori.textContent).toContain("Työmarkkinatori: part-time jobs");
      expect(linkedin.textContent).toContain("LinkedIn: jobs in Finland");
    });

    it("treats a code that isn't a municipality as none", async () => {
      serve({ study: overOnProjection, file: fileIn("999") });
      renderIn("en", <Now />);
      const { tori, linkedin } = await links("en");
      expect(tori.getAttribute("href")).not.toContain("m=");
      expect(linkedin.getAttribute("href")).toContain("location=Finland");
    });

    it("uses only the confirmed municipality", async () => {
      const unconfirmed = fileIn("091");
      serve({
        study: overOnProjection,
        file: {
          facts: unconfirmed.facts.map((fact) =>
            fact.key === "housing.municipality"
              ? { ...fact, status: "proposed" as const }
              : fact,
          ),
        },
      });
      renderIn("en", <Now />);
      const { tori } = await links("en");
      expect(tori.getAttribute("href")).not.toContain("m=");
    });
  });

  describe.each(locales)("in %s", (locale) => {
    it("renders with only the API's figures and no serious axe violation at 1280 and 360 px in both themes", async () => {
      serve({ study: overOnProjection, file: fileIn("091") });
      const { container } = renderIn(locale, <Now />);
      const region = await card(locale);
      await waitFor(() =>
        expect(
          within(region)
            .getAllByRole("link")
            .filter((link) => link.getAttribute("target") === "_blank"),
        ).toHaveLength(2),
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
        delete document.documentElement.dataset.theme;
      }
      if (locale === "fi")
        expectOnlyValues(region, ["4 338,00 €", "5 036,00 €", "2026"]);
    }, 30_000);
  });
});

describe("Now: dismissing a failed document (task 13.1)", () => {
  const failedId = "0190a000-0000-7000-8000-0000000000e1";
  const failed = documentItem({
    id: failedId,
    status: "failed",
    type: "kela_decision",
    failure_reason: "models_unavailable",
    actions: ["retry_document"],
  });

  beforeEach(() => {
    fetchMock.mockReset();
    localStorage.clear();
  });

  it("offers Dismiss beside Try again on a failed row", async () => {
    serve({ view: () => empty, documents: () => [failed] });
    renderIn("en", <Now />);
    const attention = await findRegion("Needs your attention");
    const row = within(attention).getByRole("article", {
      name: "Kela decision",
    });
    const retry = within(row).getByRole("button", { name: "Try again" });
    const dismiss = within(row).getByRole("button", { name: "Dismiss" });
    expect(dismiss.parentElement).toBe(retry.parentElement);
  });

  it("leaves a dismissed failed document out of the list, and out of nothing else", async () => {
    serve({
      view: () => empty,
      documents: () => [failed, documentItem()],
      dismissed: () => [failedId],
    });
    renderIn("en", <Now />);
    await screen.findByText(messages.en.now.attention.empty);
    expect(screen.queryByRole("button", { name: "Dismiss" })).toBeNull();
    // Still on the dashboard's latest documents, which link to Documents.
    expect(
      within(region("Latest documents")).getByRole("link", {
        name: "Kela decision",
      }),
    ).toBeTruthy();
  });

  it("runs dismiss_document and the row leaves once the view says so", async () => {
    let dismissed: string[] = [];
    const commands = serve({
      view: () => ({ ...empty, drafts_needing_action: [draftSummary] }),
      documents: () => [failed],
      dismissed: () => dismissed,
    });
    renderIn("en", <Now />);
    const button = await screen.findByRole("button", { name: "Dismiss" });
    dismissed = [failedId];
    await userEvent.setup().click(button);
    await waitFor(() =>
      expect(
        within(region("Needs your attention")).queryByRole("article", {
          name: "Kela decision",
        }),
      ).toBeNull(),
    );
    expect(commands).toEqual([["dismiss_document", { document_id: failedId }]]);
  });

  describe.each(locales)("in %s", (locale) => {
    it("renders the row with Dismiss with no serious axe violation at 1280 and 360 px in both themes", async () => {
      serve({ view: () => empty, documents: () => [failed] });
      const { container } = renderIn(locale, <Now />);
      const dismiss = messages[locale].now.attention.dismiss;
      await screen.findByRole("button", { name: dismiss });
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
