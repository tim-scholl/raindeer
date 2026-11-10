import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { locales } from "@/i18n/locale";
import { expectOnlyValues, messages, renderIn, violations } from "@/test-utils";

import { FindingCard } from "./finding-card";
import { findings, ids } from "./fixtures";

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

const kinds = Object.keys(findings) as (keyof typeof findings)[];

const english: Record<keyof typeof findings, [string, string]> = {
  new_decision: [
    "New decision: housing allowance",
    "Changes from €452.00 to €412.00 a month.",
  ],
  income_mismatch: [
    "Your income doesn't match the decision",
    "For September 1 – 30, 2026, the decision assumes €1,450.00. Your documents show €1,180.00.",
  ],
  deadline_found: [
    "Deadline found: October 23, 2026",
    "Computed by rule from your decision, not read by the AI.",
  ],
  possible_entitlement: [
    "You may be entitled to general support",
    "Estimated at €83.30 a month. This is an estimate, not a decision.",
  ],
  rule_change: [
    "A rule changes on January 1, 2027",
    "It affects one item in your file.",
  ],
  agent_proposal: [
    "A suggested change to your file",
    "An assistant suggests tracking a deadline. Nothing changes until you accept it.",
  ],
  document_review: [
    "Check what was read: payslip",
    "3 values to check, one missing.",
  ],
  calculation_differs: [
    "Our calculation differs from the decision: housing allowance",
    "For September 2026, the decision gives €412.00 a month. Our calculation from the decision's own basis gives €0.00 a month. The decision is what applies; our calculation is an estimate.",
  ],
};

// Every number each Finnish card may show, as literals: its payload's values, formatted.
const finnishValues: Record<keyof typeof findings, string[]> = {
  new_decision: ["452,00 €", "412,00 €"],
  income_mismatch: ["1.–30. syyskuuta 2026", "1 450,00 €", "1 180,00 €"],
  deadline_found: ["23. lokakuuta 2026"],
  possible_entitlement: ["83,30 €"],
  rule_change: ["1. tammikuuta 2027"],
  agent_proposal: [],
  document_review: ["3 tietoa"],
  calculation_differs: ["syyskuu 2026", "412,00 €", "0,00 €"],
};

function body(article: HTMLElement) {
  return article.querySelector("p")?.textContent?.replace(/\s+/g, " ");
}

describe("FindingCard", () => {
  beforeEach(() => commands.splice(0));

  describe.each(locales)("in %s", (locale) => {
    it.each(kinds)("renders a title and body for %s", async (kind) => {
      const { container } = renderIn(
        locale,
        <FindingCard finding={findings[kind]} />,
      );
      const article = screen.getByRole("article");
      const title = within(article).getByRole("heading", { level: 3 });
      expect(article.getAttribute("aria-labelledby")).toBe(title.id);
      expect(title.textContent).not.toBe("");
      expect(body(article)).toBeTruthy();
      if (locale === "en") {
        expect([title.textContent, body(article)]).toEqual(english[kind]);
      }
      if (locale === "fi") expectOnlyValues(article, finnishValues[kind]);
      expect(await violations(container)).toEqual([]);
    });
  });

  it("runs the command each listed action names on the object the view gives", async () => {
    renderIn("en", <FindingCard finding={findings.deadline_found} />);
    const buttons = screen.getAllByRole("button", { name: /Track|Dismiss/ });
    expect(buttons.map((b) => b.textContent)).toEqual([
      "Track deadline",
      "Dismiss",
    ]);

    await userEvent.click(buttons[0]);
    await userEvent.click(buttons[1]);

    expect(commands).toEqual([
      ["track_deadline", { deadline_id: ids.deadline }],
      ["dismiss_deadline", { deadline_id: ids.deadline }],
    ]);
    expect(
      screen
        .getByRole("link", { name: "Open the decision" })
        .getAttribute("href"),
    ).toBe(`/decisions/${ids.decision}`);
  });

  it("states both amounts of a daily decision as daily", () => {
    const base = findings.calculation_differs;
    const payload = { ...base.payload, per_day: true };
    renderIn("en", <FindingCard finding={{ ...base, payload }} />);
    expect(body(screen.getByRole("article"))).toBe(
      "For September 2026, the decision gives €412.00 a day. Our calculation from the decision's own basis gives €0.00 a day. The decision is what applies; our calculation is an estimate.",
    );
  });

  it("accepts or dismisses the finding itself", async () => {
    renderIn("en", <FindingCard finding={findings.new_decision} />);
    await userEvent.click(screen.getByRole("button", { name: "Accept" }));
    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(commands).toEqual([
      ["accept_finding", { finding_id: ids.finding }],
      ["dismiss_finding", { finding_id: ids.finding }],
    ]);
    expect(
      screen
        .getByRole("link", { name: "Review decision" })
        .getAttribute("href"),
    ).toBe(`/decisions/${ids.decision}`);
  });

  it("shows no button for an action not listed or needing more than an id", () => {
    renderIn(
      "en",
      <FindingCard
        finding={{
          ...findings.agent_proposal,
          actions: ["update_draft_fields"],
        }}
      />,
    );
    expect(screen.queryAllByRole("button")).toEqual([]);
  });

  it("links a document review to the document instead of buttons", () => {
    renderIn("fi", <FindingCard finding={findings.document_review} />);
    expect(screen.queryAllByRole("button")).toEqual([]);
    expect(
      screen
        .getByRole("link", {
          name: messages.fi.objects.finding.document_review.link,
        })
        .getAttribute("href"),
    ).toBe(`/documents/${ids.document}`);
  });
});
