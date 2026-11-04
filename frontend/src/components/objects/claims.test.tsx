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
      "30 päivää",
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
});
