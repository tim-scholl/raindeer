import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import {
  expectOnlyValues,
  renderIn,
  textsOver,
  violations,
} from "@/test-utils";

import { Amount, DateValue, DueDate, Period, Timestamp } from "./values";

const text = (element: Element) => element.textContent?.replace(/\s+/g, " ");

describe("values", () => {
  it("formats money from cents per locale", () => {
    const money = { cents: 145050, currency: "EUR" } as const;
    const { container } = renderIn(
      "fi",
      <>
        <Amount value={money} />
        <Amount value={money} unit="eur_per_month" />
      </>,
    );
    expect(text(container)).toBe("1 450,50 €1 450,50 € kuukaudessa");
  });

  it("keeps a calendar date on its day whatever the zone", () => {
    renderIn(
      "en",
      <>
        <DateValue value="2026-01-01" />
        <Timestamp value="2025-12-31T22:30:00Z" />
      </>,
    );
    expect(screen.getByText("January 1, 2026").getAttribute("datetime")).toBe(
      "2026-01-01",
    );
    // 22:30 UTC is already the next day in Helsinki.
    expect(screen.getByText("January 1, 2026 at 12:30 AM")).toBeTruthy();
  });

  it("formats a period with and without an end", () => {
    const { container } = renderIn(
      "sv",
      <>
        <Period value={{ start: "2026-09-01", end: "2026-09-30" }} />|
        <Period value={{ start: "2026-09-01", end: null }} />
      </>,
    );
    expect(text(container)).toBe("1–30 september 2026|från 1 september 2026");
  });

  it.each([
    [0, "today"],
    [1, "tomorrow"],
    [12, "in 12 days"],
    [-1, "yesterday"],
    [-3, "3 days ago"],
  ])("words %i days remaining as %s", (days, words) => {
    const { container } = renderIn(
      "en",
      <DueDate
        due={{
          value: "2026-10-23",
          provenance: "calculated",
          days_remaining: days,
        }}
      />,
    );
    expect(text(container)).toBe(`October 23, 2026 · ${words}Calculated`);
  });

  it("shows a countdown's served days at once and never another number", async () => {
    const { container } = renderIn(
      "en",
      <div className="motion-enter">
        <DueDate
          due={{
            value: "2026-10-23",
            provenance: "calculated",
            days_remaining: 12,
          }}
        />
      </div>,
    );
    expect(await textsOver(container)).toEqual([
      "October 23, 2026 · in 12 daysCalculated",
    ]);
  });

  it("passes axe on every value component and a plain badge", async () => {
    const { container } = renderIn(
      "fi",
      <p>
        <Amount value={{ cents: 1000, currency: "EUR" }} />{" "}
        <DateValue value="2026-10-23" />{" "}
        <Timestamp value="2026-10-16T06:00:00Z" />{" "}
        <Period value={{ start: "2026-09-01", end: null }} />{" "}
        <DueDate
          due={{ value: "2026-10-23", provenance: "user", days_remaining: 3 }}
        />{" "}
        <ProvenanceBadge kind="unknown" />
      </p>,
    );
    expect(await violations(container)).toEqual([]);
  });

  it("guards cards: a number not among the given values fails", () => {
    const { container } = renderIn(
      "en",
      <p>
        <Amount value={{ cents: 1000, currency: "EUR" }} /> within 14 days
      </p>,
    );
    expect(() => expectOnlyValues(container, ["€10.00"])).toThrow(
      "not to match",
    );
    expectOnlyValues(container, ["€10.00", "14"]);
  });
});
