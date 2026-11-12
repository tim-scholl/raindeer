import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema";
import { expectOnlyValues, renderIn, violations } from "@/test-utils";

import {
  DeadlineCard,
  DraftSummaryCard,
  TimelineEntryCard,
} from "./entry-cards";
import {
  deadlineEntry,
  draftReplyEntry,
  draftSummary,
  ids,
  obligationEntry,
} from "./fixtures";

type S = components["schemas"];

const commands = vi.hoisted(() => [] as [string, unknown][]);
vi.mock("@/lib/api/use-command", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/use-command")>()),
  useCommand: (name: string) => ({
    mutateAsync: (input: unknown) =>
      Promise.resolve(commands.push([name, input])),
    isPending: false,
    isError: false,
    error: null,
  }),
}));

describe("entry cards", () => {
  beforeEach(() => commands.splice(0));

  it("shows a deadline with its due date, provenance, assumptions and actions", async () => {
    const { container } = renderIn(
      "en",
      <TimelineEntryCard entry={deadlineEntry} />,
    );
    const article = screen.getByRole("article");
    expect(
      screen.getByRole("heading", { name: "Reconsideration request" }),
    ).toBeTruthy();
    expect(article.textContent).toContain("in 18 days");
    expect(article.textContent).toContain(
      "The letter has no sending date, so the decision date was used.",
    );
    expect(
      screen.getByRole("button", {
        name: "Calculated. Show where this comes from",
      }),
    ).toBeTruthy();
    // "Oct 23" is the date column; the number of days comes from `days_remaining`.
    expectOnlyValues(article, [
      "Oct 23",
      "October 23, 2026",
      "18 days",
      "October 16, 2026 at 9:00 AM",
    ]);

    expect(
      screen
        .getByRole("link", { name: "Open the decision" })
        .getAttribute("href"),
    ).toBe(`/decisions/${ids.decision}`);

    await userEvent.click(screen.getByRole("button", { name: "Mark done" }));
    expect(commands).toEqual([
      ["complete_deadline", { deadline_id: ids.deadline }],
    ]);
    expect(await violations(container)).toEqual([]);
  });

  it("links a deadline to its decision only from the timeline, and only with a source", () => {
    const { unmount } = renderIn("en", <DeadlineCard entry={deadlineEntry} />);
    expect(screen.queryByRole("link")).toBeNull();
    unmount();
    renderIn(
      "en",
      <TimelineEntryCard
        entry={{ ...deadlineEntry, source_decision_id: null }}
      />,
    );
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("shows an obligation in Swedish", async () => {
    const { container } = renderIn(
      "sv",
      <TimelineEntryCard entry={obligationEntry} />,
    );
    const article = screen.getByRole("article");
    expect(
      screen.getByRole("heading", { name: "Jobbansökningar" }),
    ).toBeTruthy();
    expectOnlyValues(article, ["31 okt.", "31 oktober 2026", "26 dagar"]);
    expect(article.textContent).toContain("Enligt dig");
    expect(screen.queryByRole("button", { name: /Följ/ })).toBeNull();
    expect(await violations(container)).toEqual([]);
  });

  it("shows a passed reply date calmly, in Finnish", async () => {
    const { container } = renderIn(
      "fi",
      <TimelineEntryCard entry={draftReplyEntry} />,
    );
    const article = screen.getByRole("article");
    expect(article.textContent).toContain("eilen");
    expectOnlyValues(article, ["4.10.", "4. lokakuuta 2026"]);
    expect(
      screen.getByRole("link", { name: "Avaa luonnos" }).getAttribute("href"),
    ).toBe(`/drafts/${ids.draft}`);
    expect(await violations(container)).toEqual([]);
  });

  it("says how close an entry is in a word and a tone, a finished deadline by its status", () => {
    const cases: [
      S["DeadlineEntry"] | S["ObligationEntry"] | S["DraftReplyEntry"],
      string,
      string,
    ][] = [
      [deadlineEntry, "in 18 days", "info"],
      [
        { ...deadlineEntry, due: { ...deadlineEntry.due, days_remaining: 3 } },
        "in 3 days",
        "warning",
      ],
      [
        { ...deadlineEntry, due: { ...deadlineEntry.due, days_remaining: 0 } },
        "today",
        "warning",
      ],
      [{ ...deadlineEntry, status: "done", actions: [] }, "Done", "success"],
      [{ ...deadlineEntry, status: "missed", actions: [] }, "Passed", "danger"],
      [obligationEntry, "in 26 days", "info"],
      [draftReplyEntry, "yesterday", "neutral"],
    ];
    for (const [entry, label, tone] of cases) {
      const { unmount } = renderIn("en", <TimelineEntryCard entry={entry} />);
      const chip = screen
        .getByRole("article")
        .querySelector("[data-slot='status-chip']")!;
      expect([chip.textContent, chip.getAttribute("data-tone")]).toEqual([
        label,
        tone,
      ]);
      unmount();
    }
  });

  it("shows a draft summary", async () => {
    const { container } = renderIn(
      "en",
      <DraftSummaryCard draft={draftSummary} />,
    );
    const article = screen.getByRole("article");
    expect(article.textContent).toContain("Draft · Updated");
    expectOnlyValues(article, ["October 4, 2026 at 3:30 PM"]);
    expect(await violations(container)).toEqual([]);
  });
});
