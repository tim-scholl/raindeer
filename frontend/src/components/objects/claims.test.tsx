import { readFileSync } from "node:fs";
import { join } from "node:path";

import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema";
import { expectOnlyValues, renderIn, violations } from "@/test-utils";

import { Claims } from "./claims";
import { factFromDocument, sectionVersion } from "./fixtures";

const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

const example = JSON.parse(
  readFileSync(
    join(
      import.meta.dirname,
      "../../../../docs/api/examples/explanation-ready.json",
    ),
    "utf8",
  ),
) as components["schemas"]["ExplanationView"];
const modes = example.modes!;
const claims = [
  modes.headline,
  ...modes.plain_language.claims,
  ...modes.easy_language.claims,
  ...modes.legal_detail.claims,
];

describe("Claims", () => {
  beforeEach(() => fetchMock.mockReset());

  it("renders the example explanation's slots from their values and no other number", async () => {
    const { container } = renderIn("fi", <Claims claims={claims} />);
    expect(screen.getAllByRole("paragraph")).toHaveLength(claims.length);
    expect(container.textContent?.replace(/\s+/g, " ")).toContain(
      "Kela myönsi sinulle yleistä asumistukea 452,00 € kuukaudessa",
    );
    expectOnlyValues(container, [
      // The slots, formatted: decision.amount, decision.period, decision.appeal.period_days.
      "452,00 €",
      "1. marraskuuta 2026 – 31. lokakuuta 2027",
      // The count bare, its badge, then the model's own unit.
      "30 Asiakirjasta päivää siitä",
      // The citations' statute and section labels, as the API gives them.
      "938/2014",
      "17 §",
      "34 §",
    ]);
    expect(screen.getAllByText("Asiakirjasta")).toHaveLength(4);
    expect(await violations(container)).toEqual([]);
  });

  it("opens a legal citation's section version", async () => {
    fetchMock.mockResolvedValue(Response.json(sectionVersion));
    renderIn("en", <Claims claims={modes.plain_language.claims} />);

    await userEvent.click(
      screen.getByRole("button", { name: "938/2014 34 §" }),
    );

    const dialog = await screen.findByRole("dialog", {
      name: "34 §, 938/2014",
    });
    expect(new URL(fetchMock.mock.calls[0][0].url).pathname).toBe(
      `/api/v1/corpus/section-versions/${sectionVersion.id}`,
    );
    await within(dialog).findByRole("heading", { name: "Muutoksenhaku" });
    expect(dialog.textContent).toContain("In force from January 1, 2015");
    // The citation's `as_of`: the day the claim reads the section on (ADR-0024).
    expect(dialog.textContent).toContain(
      "Cited as in force on November 1, 2026",
    );
    expect(
      within(dialog)
        .getByRole("link", { name: "Open in Finlex" })
        .getAttribute("href"),
    ).toBe(sectionVersion.finlex!.url);
    expect(await violations(document.body)).toEqual([]);
  });

  it("opens an object citation's origin", async () => {
    fetchMock.mockResolvedValue(Response.json(factFromDocument));
    renderIn("en", <Claims claims={[modes.headline]} />);

    await userEvent.click(screen.getByRole("button", { name: "Decision" }));

    const dialog = await screen.findByRole("dialog", {
      name: "Where this comes from",
    });
    expect(new URL(fetchMock.mock.calls[0][0].url).pathname).toBe(
      `/api/v1/provenance/decision/${example.decision_id}`,
    );
    await within(dialog).findAllByRole("list");
    expect(await violations(document.body)).toEqual([]);
  });

  it("says when a replaced section stopped applying, without moving the day", async () => {
    fetchMock.mockResolvedValue(
      Response.json({
        ...sectionVersion,
        valid_to: "2026-01-01",
        superseded_at: "2025-12-15T10:00:00Z",
      }),
    );
    renderIn("en", <Claims claims={modes.plain_language.claims} />);
    await userEvent.click(
      screen.getByRole("button", { name: "938/2014 34 §" }),
    );
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByRole("heading", { name: "Muutoksenhaku" });
    // `valid_to` is exclusive: shown as the day it no longer applies.
    expect(dialog.textContent).toContain(
      "In force from January 1, 2015, no longer in force from January 1, 2026 · A newer version exists",
    );
  });

  // The models write the word after a count of days in its case (7.14's recordings), as the
  // letter does (drafts/drafted.py): the slot goes bare, so the unit reads once.
  it.each([
    ["fi", " päivän kuluessa siitä, kun sait päätöksen."],
    ["sv", " dagar efter att du fick beslutet."],
    ["en", " days after you received the decision."],
  ] as const)(
    "shows a days slot in %s model text with the model's own unit, once",
    (locale, after) => {
      const { container } = renderIn(
        locale,
        <Claims
          claims={[
            {
              kind: "legal",
              parts: [
                {
                  type: "slot",
                  slot: "decision.appeal.period_days",
                  ref: null,
                  value: { type: "integer", value: 30 },
                  unit: "days",
                  provenance: "document",
                },
                { type: "text", text: after },
              ],
              citations: [],
            },
          ]}
        />,
      );
      const text = container.textContent!.replace(/\s+/g, " ");
      // The value, its provenance badge, then the model's own words.
      expect(text).toMatch(new RegExp(`^30 \\S.*${after}$`));
      expect(text.match(/päiv|dag|day/g)).toHaveLength(1);
    },
  );

  it.each([
    [{ type: "date", value: "2026-10-23" }, "October 23, 2026"],
    [{ type: "boolean", value: true }, "Yes"],
    [{ type: "code", value: "kela" }, "kela"],
  ] as const)("formats a %o slot", (value, shown) => {
    const { container } = renderIn(
      "en",
      <Claims
        claims={[
          {
            kind: "case",
            parts: [
              {
                type: "slot",
                slot: "x.y",
                ref: null,
                value,
                unit: null,
                provenance: "user",
              },
            ],
            citations: [],
          },
        ]}
      />,
    );
    expect(container.textContent?.replace(/\s+/g, " ")).toBe(
      `${shown} Told by you`,
    );
  });

  // Found in Chromium at 360 px (A.2): a period kept on one line is wider than the card.
  it("lets a period wrap and keeps an amount or a date on one line", () => {
    const slot = (value: components["schemas"]["ResolvedSlot"]["value"]) => ({
      type: "slot" as const,
      slot: "x.y",
      ref: null,
      value,
      unit: null,
      provenance: "document" as const,
    });
    renderIn(
      "en",
      <Claims
        claims={[
          {
            kind: "case",
            parts: [
              slot({
                type: "period",
                value: { start: "2026-09-01", end: "2027-04-30" },
              }),
              slot({ type: "date", value: "2026-10-23" }),
              slot({ type: "money", value: { cents: 41200, currency: "EUR" } }),
            ],
            citations: [],
          },
        ]}
      />,
    );
    const nowrap = (text: string | RegExp) =>
      screen.getByText(text).classList.contains("whitespace-nowrap");
    expect(nowrap(/September 1, 2026/)).toBe(false);
    expect(nowrap("October 23, 2026")).toBe(true);
    expect(nowrap("€412.00")).toBe(true);
  });

  // The contract serves a catalog citation as its entry's key only (ADR-0024): a referral's
  // label is its organisation (docs/catalog/referrals.yaml); an entry without one, the guide.
  it.each([
    ["fi", "referral.legal_aid", "Julkinen oikeusapu (oikeusaputoimisto)"],
    ["sv", "referral.tax", "Skatteförvaltningen"],
    ["en", "referral.kela_service", "Kela customer service"],
    ["en", "draft.appeal.recipient", "rAIndeer's guide"],
    ["fi", "referral.unknown_code", "rAIndeerin ohje"],
  ] as const)("labels a %s catalog citation of %s", (locale, entry, label) => {
    const { container } = renderIn(
      locale,
      <Claims
        claims={[
          {
            kind: "catalog",
            parts: [{ type: "text", text: "Ask them." }],
            citations: [{ type: "catalog", entry }],
          },
        ]}
      />,
    );
    expect(container.textContent?.replace(/\s+/g, " ")).toBe(
      `Ask them. ${label}`,
    );
  });
});
