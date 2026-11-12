import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LeavingList, mergeLeaving, type ListEntry } from "./leaving-list";

const entry = (key: string): ListEntry => ({ key, node: <p>{key}</p> });
const shown = (key: string, leaving = false) => ({ ...entry(key), leaving });
const keys = (list: { key: string; leaving: boolean }[]) =>
  list.map(({ key, leaving }) => (leaving ? `${key}-` : key));

describe("mergeLeaving", () => {
  it("keeps a removed entry where it was, marked as leaving", () => {
    const merged = mergeLeaving(
      [shown("a"), shown("b"), shown("c")],
      [entry("a"), entry("c")],
    );
    expect(keys(merged)).toEqual(["a", "b-", "c"]);
  });

  it("adds new entries in the order they come", () => {
    const merged = mergeLeaving(
      [shown("a"), shown("c")],
      [entry("a"), entry("b"), entry("c"), entry("d")],
    );
    expect(keys(merged)).toEqual(["a", "b", "c", "d"]);
  });

  it("brings an entry back that returns while it leaves", () => {
    const merged = mergeLeaving(
      [shown("a"), shown("b", true)],
      [entry("a"), entry("b")],
    );
    expect(keys(merged)).toEqual(["a", "b"]);
  });

  it("takes the new entry's content, and keeps the leaving one's last", () => {
    const merged = mergeLeaving(
      [{ key: "a", node: "old a", leaving: false }, shown("b")],
      [{ key: "a", node: "new a" }],
    );
    expect(merged.map((e) => e.node)).toEqual(["new a", shown("b").node]);
  });

  it("emits each entry once when the order changes", () => {
    const merged = mergeLeaving(
      [shown("a"), shown("b"), shown("c")],
      [entry("c"), entry("a")],
    );
    expect(keys(merged)).toEqual(["c", "a", "b-"]);
  });
});

describe("LeavingList", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  it("hides a removed row from the accessibility tree, then drops it when its animation ends", () => {
    const { rerender } = render(
      <LeavingList entries={[entry("a"), entry("b")]} />,
    );
    rerender(<LeavingList entries={[entry("a")]} />);
    const row = screen.getByText("b").closest("[data-slot=leaving-row]")!;
    expect(row.getAttribute("aria-hidden")).toBe("true");
    expect(row.hasAttribute("inert")).toBe(true);
    expect(row.getAttribute("data-leaving")).toBe("");
    fireEvent.animationEnd(row, { animationName: "leave" });
    expect(screen.queryByText("b")).toBeNull();
    expect(screen.getByText("a")).toBeTruthy();
  });

  it("drops a removed row after the animation's time where no animation runs", () => {
    vi.useFakeTimers();
    const { rerender } = render(
      <LeavingList entries={[entry("a"), entry("b")]} />,
    );
    rerender(<LeavingList entries={[entry("a")]} />);
    expect(screen.getByText("b")).toBeTruthy();
    act(() => vi.advanceTimersByTime(600));
    expect(screen.queryByText("b")).toBeNull();
  });

  it("ignores an animation ending inside the row", () => {
    const { rerender } = render(
      <LeavingList entries={[entry("a"), entry("b")]} />,
    );
    rerender(<LeavingList entries={[entry("a")]} />);
    fireEvent.animationEnd(screen.getByText("b"), { animationName: "rise" });
    expect(screen.getByText("b")).toBeTruthy();
  });

  it("shows its empty state only once no row is left, leaving ones included", () => {
    vi.useFakeTimers();
    const { rerender } = render(
      <LeavingList entries={[entry("a")]} empty={<p>Nothing</p>} />,
    );
    expect(screen.queryByText("Nothing")).toBeNull();
    rerender(<LeavingList entries={[]} empty={<p>Nothing</p>} />);
    expect(screen.queryByText("Nothing")).toBeNull();
    act(() => vi.advanceTimersByTime(600));
    expect(screen.getByText("Nothing")).toBeTruthy();
  });

  it("moves the focus to the fallback when the focused row leaves", () => {
    const fallback = document.createElement("h2");
    fallback.tabIndex = -1;
    document.body.append(fallback);
    const row = (key: string) => ({ key, node: <button>{key}</button> });
    const { rerender } = render(
      <LeavingList
        entries={[row("a"), row("b")]}
        focusFallback={() => fallback}
      />,
    );
    screen.getByRole("button", { name: "b" }).focus();
    rerender(
      <LeavingList entries={[row("a")]} focusFallback={() => fallback} />,
    );
    expect(document.activeElement).toBe(fallback);
    fallback.remove();
  });

  it("leaves the focus alone when another row leaves", () => {
    const row = (key: string) => ({ key, node: <button>{key}</button> });
    const fallback = vi.fn(() => null);
    const { rerender } = render(
      <LeavingList entries={[row("a"), row("b")]} focusFallback={fallback} />,
    );
    screen.getByRole("button", { name: "a" }).focus();
    rerender(<LeavingList entries={[row("a")]} focusFallback={fallback} />);
    expect(fallback).not.toHaveBeenCalled();
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "a" }),
    );
  });

  it("leaves rows that stay as they are", () => {
    render(<LeavingList entries={[entry("a")]} />);
    const row = screen.getByText("a").closest("[data-slot=leaving-row]")!;
    expect(row.hasAttribute("aria-hidden")).toBe(false);
    expect(row.hasAttribute("data-leaving")).toBe(false);
  });
});
