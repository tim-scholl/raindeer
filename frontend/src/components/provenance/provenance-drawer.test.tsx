import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  deadlineFromRule,
  factFromDocument,
  factFromUser,
  ids,
} from "@/components/objects/fixtures";
import { messages, renderIn, violations } from "@/test-utils";

import { ProvenanceBadge } from "./provenance-badge";

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

async function openFor(
  kind: "document" | "user" | "calculated",
  label: RegExp,
  of: { type: "fact" | "deadline"; id: string } = {
    type: "fact",
    id: ids.fact,
  },
) {
  renderIn("en", <ProvenanceBadge kind={kind} of={of} />);
  await userEvent.click(screen.getByRole("button", { name: label }));
  const dialog = await screen.findByRole("dialog", {
    name: "Where this comes from",
  });
  await within(dialog).findAllByRole("list");
  return dialog;
}

const steps = (dialog: HTMLElement) =>
  within(dialog)
    .getAllByRole("listitem")
    .filter((li) => li.parentElement?.tagName === "OL")
    .map((li) => li.textContent?.replace(/\s+/g, " "));

describe("ProvenanceBadge", () => {
  beforeEach(() => fetchMock.mockReset());

  it("is plain text without an object to explain", () => {
    renderIn("fi", <ProvenanceBadge kind="estimated" />);
    expect(screen.getByText("Arvio").tagName).toBe("SPAN");
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("shows the chain of a fact read from a document", async () => {
    fetchMock.mockResolvedValue(Response.json(factFromDocument));
    const dialog = await openFor("document", /^From a document\./);

    const request = fetchMock.mock.calls[0][0];
    expect(new URL(request.url).pathname).toBe(
      `/api/v1/provenance/fact/${ids.fact}`,
    );
    expect(steps(dialog)).toEqual([
      "Fact · confirmed" +
        "Read from a document" +
        "Open the document" +
        "Values read by rAIndeer, October 1, 2026 at 10:00 AM" +
        "Confirmed by you, October 2, 2026 at 6:45 PM",
    ]);
    expect(
      within(dialog)
        .getByRole("link", { name: "Open the document" })
        .getAttribute("href"),
    ).toBe(`/documents/${ids.document}`);
    expect(await violations(document.body)).toEqual([]);
  });

  it("shows the chain of a fact the user told, back to the answer it replaced", async () => {
    fetchMock.mockResolvedValue(Response.json(factFromUser));
    const dialog = await openFor("user", /^Told by you\./);

    expect(steps(dialog)).toEqual([
      "Fact · confirmed" +
        "You corrected this" +
        "Corrected by you, October 3, 2026 at 12:10 PM",
      "An earlier value, replaced by the one above" +
        "Fact · replaced" +
        "You gave this when setting up" +
        "Answered when setting up by you, September 30, 2026 at 9:00 PM" +
        "Corrected by you, October 3, 2026 at 12:10 PM",
    ]);
    expect(await violations(document.body)).toEqual([]);
  });

  it("names the rule that computed a deadline, and says once who checked it", async () => {
    fetchMock.mockResolvedValue(
      Response.json(deadlineFromRule("appeal.kela.housing_allowance.appeal")),
    );
    const dialog = await openFor("calculated", /^Calculated\./, {
      type: "deadline",
      id: ids.deadline,
    });
    expect(new URL(fetchMock.mock.calls[0][0].url).pathname).toBe(
      `/api/v1/provenance/deadline/${ids.deadline}`,
    );
    expect(steps(dialog)).toEqual([
      "Deadline · proposed" +
        "Open the decision" +
        "Computed by rule: the appeal period for a Kela housing allowance decision, rules table 2026-10-17" +
        "Checked by you, October 5, 2026 at 9:00 AM",
    ]);
    expect(await violations(document.body)).toEqual([]);
  });

  // The ids a deadline can carry (backend `engines/deadlines/rules.py`: APPEAL_WINDOWS,
  // LETTER_PERIOD_RULE_ID, REPLY_RULES); a new one shows its id until it gets a name here.
  it.each([
    "appeal.kela.housing_allowance.appeal",
    "appeal.kela.yleistuki.appeal",
    "appeal.kela.toimeentulotuki.reconsideration",
    "appeal.letter_period",
    "reply.data_request",
  ])("names %s in every language", async (ruleId) => {
    for (const locale of ["fi", "sv", "en"] as const) {
      const key = ruleId.replaceAll(".", "_");
      expect(Object.keys(messages[locale].provenance.ruleName)).toContain(key);
    }
    fetchMock.mockResolvedValue(Response.json(deadlineFromRule(ruleId)));
    const dialog = await openFor("calculated", /^Calculated\./, {
      type: "deadline",
      id: ids.deadline,
    });
    expect(steps(dialog)[0]).not.toContain(ruleId);
  });

  it("shows a rule it has no name for by its id", async () => {
    fetchMock.mockResolvedValue(
      Response.json(deadlineFromRule("appeal.some_new_rule")),
    );
    const dialog = await openFor("calculated", /^Calculated\./, {
      type: "deadline",
      id: ids.deadline,
    });
    expect(steps(dialog)[0]).toContain(
      "Computed by rule: appeal.some_new_rule, rules table 2026-10-17",
    );
  });

  it("draws the chain as steps, each with its object's icon", async () => {
    fetchMock.mockResolvedValue(Response.json(factFromUser));
    const dialog = await openFor("user", /^Told by you\./);
    const chain = within(dialog)
      .getAllByRole("list")
      .find((list) => list.tagName === "OL")!;
    const items = within(chain)
      .getAllByRole("listitem")
      .filter((li) => li.parentElement === chain);
    expect(items).toHaveLength(2);
    for (const item of items)
      expect(item.querySelector('[data-slot="icon-tile"]')).toBeTruthy();
    // The sheet's head has an icon of its own beside the title.
    expect(
      dialog.querySelector(
        '[data-slot="sheet-header"] [data-slot="icon-tile"]',
      ),
    ).toBeTruthy();
  });

  it("says so when the chain can't be loaded", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ detail: "not_found" }, { status: 404 }),
    );
    renderIn(
      "en",
      <ProvenanceBadge kind="user" of={{ type: "fact", id: ids.fact }} />,
    );
    await userEvent.click(screen.getByRole("button"));
    expect((await screen.findByRole("alert")).textContent).toBe(
      "This couldn't be loaded. Try again later.",
    );
  });
});
