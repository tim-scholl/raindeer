import { readFileSync } from "node:fs";
import { join } from "node:path";

import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema";
import { expectOnlyValues, renderIn, violations } from "@/test-utils";

import { Claims } from "./claims";
import { factFromDocument, ids, sectionVersion } from "./fixtures";

type S = components["schemas"];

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
) as S["ExplanationView"];
const modes = example.modes!;
const claims = [
  modes.headline,
  ...modes.plain_language.claims,
  ...modes.easy_language.claims,
  ...modes.legal_detail.claims,
];

const slot = (
  value: S["ResolvedSlot"]["value"],
  provenance: S["ProvenanceKind"] = "document",
  name = "x.y",
  ref: string | null = null,
): S["ResolvedSlot"] => ({
  type: "slot",
  slot: name,
  ref,
  value,
  unit: null,
  provenance,
});
const eur = (cents: number) =>
  ({ type: "money", value: { cents, currency: "EUR" } }) as const;
const legal = (
  overrides: Partial<S["LegalCitationView"]> = {},
): S["LegalCitationView"] => ({
  type: "section_version",
  citation_id: "c",
  section_version_id: sectionVersion.id,
  statute_id: "938/2014",
  section_key: "34",
  label: "34 §",
  heading: "Muutoksenhaku",
  language: "fin",
  as_of: "2026-11-01",
  ...overrides,
});
const path = (call: number) =>
  new URL(fetchMock.mock.calls[call][0]?.url ?? "http://x/").pathname;

describe("Claims", () => {
  beforeEach(() => fetchMock.mockReset());

  it("renders the example explanation's slots from their values and no other number", async () => {
    const { container } = renderIn("fi", <Claims claims={claims} />);
    expect(screen.getAllByRole("paragraph")).toHaveLength(claims.length);
    expect(container.textContent?.replace(/\s+/g, " ")).toContain(
      "Kela myönsi sinulle yleistä asumistukea 452,00 € kuukaudessa (Asiakirjasta).",
    );
    expectOnlyValues(container, [
      // The slots, formatted: decision.amount, decision.period, decision.appeal.period_days.
      "452,00 €",
      "1. marraskuuta 2026 – 31. lokakuuta 2027",
      // The count bare, its origin, then the model's own unit.
      "30 (Asiakirjasta) päivää siitä",
      // The citations' statute and section labels, as the API gives them.
      "938/2014",
      "17 §",
      "34 §",
      // The marks: the decision, 17 § and 34 §, each numbered once.
      "1",
      "2",
      "3",
    ]);
    const values = container.querySelectorAll("[data-origin]");
    expect(values).toHaveLength(4);
    for (const value of values)
      expect(value.textContent).toMatch(/\(Asiakirjasta\)$/);
    expect(
      within(screen.getByRole("list", { name: "Lähteet" }))
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["Päätös", "938/2014 17 §", "938/2014 34 §"]);
    expect(await violations(container)).toEqual([]);
  });

  it("names every value's origin in the accessibility tree", async () => {
    const kinds: S["ProvenanceKind"][] = [
      "document",
      "calculated",
      "estimated",
      "user",
      "unknown",
      "law",
    ];
    const { container } = renderIn(
      "en",
      <Claims
        claims={[
          {
            kind: "case",
            parts: [
              ...kinds.map((kind, n) => slot(eur(100 * (n + 1)), kind)),
              slot(eur(41200), "document", "decision.amount", ids.decision),
              slot(
                { type: "date", value: "2026-10-23" },
                "calculated",
                "deadline.due_date",
                ids.deadline,
              ),
            ],
            citations: [],
          },
        ]}
      />,
    );
    // Without the slot's object: the value, its icon hidden, its origin read out.
    const plain = [...container.querySelectorAll("span[data-origin]")].filter(
      (value) => value.getAttribute("role") !== "button",
    );
    expect(plain.map((value) => value.textContent)).toEqual([
      "€1.00 (From a document)",
      "€2.00 (Calculated)",
      "€3.00 (Estimate)",
      "€4.00 (Told by you)",
      "€5.00 (Origin unknown)",
      "€6.00 (From the law)",
    ]);
    for (const value of plain)
      expect(value.querySelector("svg")?.getAttribute("aria-hidden")).toBe(
        "true",
      );
    // With it: a button named by the value and its origin.
    expect(
      screen.getByRole("button", { name: "€412.00 (From a document)" }),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "October 23, 2026 (Calculated)" }),
    ).toBeTruthy();
    expect(await violations(container)).toEqual([]);
  });

  it("opens the origin of the object a value is read from, by mouse and by keyboard", async () => {
    fetchMock.mockResolvedValue(Response.json(factFromDocument));
    renderIn(
      "en",
      <Claims
        claims={[
          {
            kind: "case",
            parts: [
              slot(eur(41200), "document", "decision.amount", ids.decision),
              { type: "text", text: " until " },
              slot(
                { type: "date", value: "2026-10-23" },
                "calculated",
                "deadline.due_date",
                ids.deadline,
              ),
            ],
            citations: [],
          },
        ]}
      />,
    );
    const user = userEvent.setup();
    await user.click(
      screen.getByRole("button", { name: "€412.00 (From a document)" }),
    );
    await screen.findByRole("dialog", { name: "Where this comes from" });
    await vi.waitFor(() =>
      expect(path(0)).toBe(`/api/v1/provenance/decision/${ids.decision}`),
    );
    await user.keyboard("{Escape}");
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    screen
      .getByRole("button", { name: "October 23, 2026 (Calculated)" })
      .focus();
    await user.keyboard("{Enter}");
    await screen.findByRole("dialog", { name: "Where this comes from" });
    await vi.waitFor(() =>
      expect(path(fetchMock.mock.calls.length - 1)).toBe(
        `/api/v1/provenance/deadline/${ids.deadline}`,
      ),
    );
  });

  it("reaches every citation of a claim from its mark", async () => {
    // A call without a request (one comes after the origin drawer opens) answers nothing.
    fetchMock.mockImplementation(async (request) =>
      Response.json(
        new URL(request?.url ?? "http://x/").pathname.includes("/corpus/")
          ? sectionVersion
          : factFromDocument,
      ),
    );
    renderIn(
      "en",
      <Claims
        claims={[
          {
            kind: "legal",
            parts: [{ type: "text", text: "You can ask Kela to look again." }],
            citations: [
              legal(),
              {
                type: "object",
                object: { type: "decision", id: ids.decision },
              },
              { type: "catalog", entry: "referral.kela_service" },
            ],
          },
        ]}
      />,
    );
    const user = userEvent.setup();
    const sentence = screen.getByRole("paragraph");

    await user.click(
      within(sentence).getByRole("button", {
        name: "Source 1: 938/2014 34 §",
      }),
    );
    await screen.findByRole("dialog", { name: "34 §, 938/2014" });
    await vi.waitFor(() =>
      expect(path(0)).toBe(
        `/api/v1/corpus/section-versions/${sectionVersion.id}`,
      ),
    );
    await user.keyboard("{Escape}");
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    await user.click(
      within(sentence).getByRole("button", { name: "Source 2: Decision" }),
    );
    await screen.findByRole("dialog", { name: "Where this comes from" });
    await vi.waitFor(() =>
      // The section's other versions are fetched too, so the decision isn't the second call.
      expect(fetchMock.mock.calls.map((_, call) => path(call))).toContain(
        `/api/v1/provenance/decision/${ids.decision}`,
      ),
    );
    await user.keyboard("{Escape}");
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    // A catalog entry opens nothing: its mark leads to its entry at the foot.
    const mark = within(sentence).getByRole("link", {
      name: "Source 3: Kela customer service",
    });
    const entry = document.getElementById(mark.getAttribute("href")!.slice(1))!;
    expect(entry.textContent).toBe("Kela customer service");
    expect(
      within(screen.getByRole("list", { name: "Sources" })).getAllByRole(
        "listitem",
      )[2],
    ).toBe(entry);
  });

  it("lists a source once at the foot, however many sentences cite it", () => {
    renderIn(
      "en",
      <Claims
        claims={[
          {
            kind: "legal",
            parts: [{ type: "text", text: "First." }],
            citations: [legal()],
          },
          {
            kind: "legal",
            parts: [{ type: "text", text: "Second." }],
            citations: [
              legal({ citation_id: "other" }),
              legal({ label: "17 §", section_version_id: ids.decision }),
            ],
          },
        ]}
      />,
    );
    const [first, second] = screen.getAllByRole("paragraph");
    expect(
      within(first)
        .getAllByRole("button")
        .map((mark) => mark.textContent),
    ).toEqual(["1"]);
    expect(
      within(second)
        .getAllByRole("button")
        .map((mark) => mark.textContent),
    ).toEqual(["1", "2"]);
    expect(
      within(screen.getByRole("list", { name: "Sources" }))
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual([
      "938/2014 34 § · Muutoksenhaku",
      "938/2014 17 § · Muutoksenhaku",
    ]);
  });

  it("names in the legend only the origins the values have", () => {
    const { unmount } = renderIn(
      "en",
      <Claims
        claims={[
          {
            kind: "case",
            parts: [slot(eur(100), "user"), slot(eur(200), "document")],
            citations: [],
          },
        ]}
      />,
    );
    expect(
      within(screen.getByRole("list", { name: "Where the values come from" }))
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(["From a document", "Told by you"]);

    unmount();
    renderIn(
      "en",
      <Claims
        claims={[
          {
            kind: "case",
            parts: [slot(eur(100), "user")],
            citations: [],
          },
        ]}
        legend={false}
      />,
    );
    expect(
      screen.queryByRole("list", { name: "Where the values come from" }),
    ).toBeNull();
  });

  it("has no foot when the claims cite nothing and hold no value", () => {
    const { container } = renderIn(
      "en",
      <Claims
        claims={[
          {
            kind: "case",
            parts: [{ type: "text", text: "Hi." }],
            citations: [],
          },
        ]}
      />,
    );
    expect(container.textContent).toBe("Hi.");
  });

  it("sets the lead first, larger, its sources numbered first", () => {
    renderIn(
      "fi",
      <Claims lead={modes.headline} claims={modes.plain_language.claims} />,
    );
    const [lead, ...rest] = screen.getAllByRole("paragraph");
    expect(lead.textContent).toMatch(/^Kela myönsi sinulle/);
    expect(lead.className).toContain("type-section");
    expect(
      within(lead).getByRole("button", { name: "Lähde 1: Päätös" }),
    ).toBeTruthy();
    expect(rest).toHaveLength(modes.plain_language.claims.length);
    expect(rest[0].className).not.toContain("type-section");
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
    expect(path(0)).toBe(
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
    ).toBe(sectionVersion.finlex!.page_url);
    expect(await violations(document.body)).toEqual([]);
  });

  it("opens an object citation's origin", async () => {
    fetchMock.mockResolvedValue(Response.json(factFromDocument));
    renderIn("en", <Claims claims={[modes.headline]} />);

    await userEvent.click(screen.getByRole("button", { name: "Decision" }));

    const dialog = await screen.findByRole("dialog", {
      name: "Where this comes from",
    });
    expect(path(0)).toBe(`/api/v1/provenance/decision/${example.decision_id}`);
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
      "In force from January 1, 2015, no longer in force from January 1, 2026",
    );
    expect(dialog.querySelector('[data-slot="status-chip"]')?.textContent).toBe(
      "A newer version exists",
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
      renderIn(
        locale,
        <Claims
          claims={[
            {
              kind: "legal",
              parts: [
                {
                  ...slot({ type: "integer", value: 30 }),
                  slot: "decision.appeal.period_days",
                  unit: "days",
                },
                { type: "text", text: after },
              ],
              citations: [],
            },
          ]}
        />,
      );
      const text = screen
        .getByRole("paragraph")
        .textContent!.replace(/\s+/g, " ");
      // The value, its origin, then the model's own words.
      expect(text).toMatch(new RegExp(`^30 \\(\\S.*\\)${after}$`));
      expect(text.match(/päiv|dag|day/g)).toHaveLength(1);
    },
  );

  it.each([
    [{ type: "date", value: "2026-10-23" }, "October 23, 2026"],
    [{ type: "boolean", value: true }, "Yes"],
    [{ type: "code", value: "kela" }, "kela"],
  ] as const)("formats a %o slot", (value, shown) => {
    renderIn(
      "en",
      <Claims
        claims={[{ kind: "case", parts: [slot(value, "user")], citations: [] }]}
      />,
    );
    expect(
      screen.getByRole("paragraph").textContent?.replace(/\s+/g, " "),
    ).toBe(`${shown} (Told by you)`);
  });

  // Found in Chromium at 360 px (A.2): a period kept on one line is wider than the card.
  it("lets a period wrap and keeps an amount or a date on one line", () => {
    const { container } = renderIn(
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
              slot(eur(41200)),
              // With its object: the same, as a button that wraps like text.
              slot(
                {
                  type: "period",
                  value: { start: "2026-09-01", end: "2027-04-30" },
                },
                "document",
                "decision.period",
                ids.decision,
              ),
            ],
            citations: [],
          },
        ]}
      />,
    );
    // Every value holds its last word and icon together; a period's dates before it may break.
    const breaking = [...container.querySelectorAll("[data-origin]")].map(
      (value) =>
        value.querySelector(":scope > .whitespace-normal")?.textContent ?? null,
    );
    expect(breaking.map((text) => text?.replace(/\s+/g, " ") ?? null)).toEqual([
      "September 1, 2026 – April 30, ",
      null,
      null,
      "September 1, 2026 – April 30, ",
    ]);
    expect(
      container.querySelectorAll("button [data-origin], [data-origin] button"),
    ).toHaveLength(0);
  });

  // Found in the 10.5 screenshots: a mark after a period's icon broke onto a line of its own.
  it("keeps a sentence's marks on the line of its last word or value", () => {
    const cited = { kind: "legal" as const, citations: [legal()] };
    const { container } = renderIn(
      "en",
      <Claims
        claims={[
          {
            ...cited,
            parts: [{ type: "text", text: "Kela pays the allowance." }],
          },
          {
            ...cited,
            parts: [
              { type: "text", text: "It runs for " },
              slot({
                type: "period",
                value: { start: "2026-09-01", end: "2027-04-30" },
              }),
            ],
          },
        ]}
      />,
    );
    const held = [...container.querySelectorAll("p > .whitespace-nowrap")];
    expect(held.map((span) => span.textContent?.replace(/\s+/g, " "))).toEqual([
      "allowance.1",
      "September 1, 2026 – April 30, 2027 (From a document)1",
    ]);
    // The period itself still breaks between its dates.
    expect(
      held[1].querySelector("[data-origin] > .whitespace-normal"),
    ).toBeTruthy();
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
    renderIn(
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
    expect(screen.getByRole("paragraph").textContent).toBe("Ask them.1");
    expect(screen.getByRole("listitem").textContent).toBe(label);
  });
});

describe("Claims' spacing (task 9.4)", () => {
  it("shows a space between a value and the words around it when the model writes none", () => {
    renderIn(
      "en",
      <Claims
        claims={[
          {
            kind: "case",
            parts: [
              { type: "text", text: "Kela granted housing allowance of" },
              slot(eur(41200)),
              { type: "text", text: "for the period" },
              slot({ type: "date", value: "2026-10-23" }),
              { type: "text", text: "." },
            ],
            citations: [],
          },
        ]}
      />,
    );
    // What a sighted reader sees: the screen-reader names left out.
    const shown = screen.getByRole("paragraph").cloneNode(true) as HTMLElement;
    shown.querySelectorAll(".sr-only").forEach((name) => name.remove());
    expect(shown.textContent).toBe(
      "Kela granted housing allowance of €412.00 for the period October 23, 2026.",
    );
  });
});
