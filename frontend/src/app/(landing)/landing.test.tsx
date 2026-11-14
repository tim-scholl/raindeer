import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { locales } from "@/i18n/locale";
import {
  expectOnlyValues,
  renderIn,
  textsOver,
  violations,
} from "@/test-utils";

import { Landing } from "./landing";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }));

// The page makes no API request (ADR-0030): any fetch fails the test.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn(() => {
    throw new Error("the landing page made a request");
  });
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

/** The example values as the en locale formats them: the only digits the examples may show. */
const enValues = [
  "September 15, 2026", // the decision's date
  "September 1, 2026", // the new amount's start
  "€412.00 a month",
  "€455.00 a month",
  "August 2026", // the earlier amount's month
  "October 23, 2026", // the appeal's due date
  "September 23, 2026", // the day the decision counts as received
  "30 days",
];

const examples = () =>
  screen.getByRole("region", { name: "An example case file" });

describe("Landing", () => {
  beforeEach(() => {
    refresh.mockReset();
    fetchMock.mockClear();
    document.cookie = "raindeer_locale=; max-age=0; path=/";
  });

  it("marks every pictured card as an example and shows the fixture's values only", () => {
    renderIn("en", <Landing />);
    const cards = within(examples()).getAllByRole("article");
    expect(cards).toHaveLength(3);
    for (const card of cards)
      expect(within(card).getByText("Example")).toBeDefined();
    expectOnlyValues(examples(), enValues);
  });

  it("has no number or date outside the examples but the steps' numbers", () => {
    const { container } = renderIn("en", <Landing />);
    const rest = container.cloneNode(true) as HTMLElement;
    rest
      .querySelectorAll("[data-example], [data-slot=step-circle]")
      .forEach((element) => element.remove());
    expect(rest.textContent).not.toMatch(/\d/);
  });

  it("pictures cards that do nothing: no link, no button", () => {
    renderIn("en", <Landing />);
    expect(within(examples()).queryAllByRole("link")).toEqual([]);
    expect(within(examples()).queryAllByRole("button")).toEqual([]);
  });

  it("shows each value's origin on it and in a legend", () => {
    renderIn("en", <Landing />);
    const legends = within(examples()).getAllByRole("list", {
      name: "Where the values come from",
    });
    expect(legends.map((legend) => legend.textContent)).toEqual([
      "From a document",
      "Calculated",
    ]);
  });

  it("leads to sign-in through the login route, at the top and in the hero", () => {
    renderIn("en", <Landing />);
    const links = screen.getAllByRole("link", { name: "Sign in" });
    expect(links.length).toBeGreaterThanOrEqual(2);
    for (const link of links)
      expect(link.getAttribute("href")).toBe("/auth/login");
  });

  it("leads to sign-up through the login route's registration start, in the hero and at the end", () => {
    renderIn("en", <Landing />);
    const links = screen.getAllByRole("link", { name: "Create an account" });
    expect(links.length).toBeGreaterThanOrEqual(2);
    for (const link of links)
      expect(link.getAttribute("href")).toBe("/auth/login?register=1");
  });

  it("states what it does, the deal and how it starts, under one h1", async () => {
    const { container } = renderIn("en", <Landing />);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expect(
      screen.getByRole("heading", {
        level: 1,
        name: "Know what you're entitled to.",
      }),
    ).toBeDefined();
    for (const name of ["What it does", "The deal", "How it starts"])
      expect(screen.getByRole("heading", { level: 2, name })).toBeDefined();
    // Each promise of the deal on the shared card (10.13b).
    const deal = within(
      screen.getByRole("region", { name: "The deal" }),
    ).getAllByRole("listitem");
    expect(deal.length).toBeGreaterThan(0);
    for (const item of deal)
      expect(item.querySelector("[data-slot=card]")).not.toBeNull();
    expect(
      screen.getByText(
        "It never sends anything on your behalf. You submit everything yourself.",
      ),
    ).toBeDefined();
    expect(await violations(container)).toEqual([]);
  });

  it("switches the language with a cookie and no request", async () => {
    renderIn("en", <Landing />);
    const svenska = screen.getByRole("radio", { name: "Svenska" });
    expect(svenska.lang).toBe("sv");
    expect(
      screen
        .getByRole("radio", { name: "English" })
        .getAttribute("aria-checked"),
    ).toBe("true");
    await userEvent.click(svenska);
    expect(document.cookie).toBe("raindeer_locale=sv");
    expect(refresh).toHaveBeenCalledOnce();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("keeps its figures as they are while it enters", async () => {
    renderIn("en", <Landing />);
    const figure = within(examples()).getByText("€412.00 a month");
    expect(await textsOver(figure)).toEqual(["€412.00 a month"]);
  });

  it.each(locales)("has every text in %s", (locale) => {
    renderIn(locale, <Landing />);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  });
});
