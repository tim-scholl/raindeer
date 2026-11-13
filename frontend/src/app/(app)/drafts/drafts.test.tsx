import { readFileSync } from "node:fs";
import { join } from "node:path";

import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema";
import { renderIn, violations } from "@/test-utils";

import { Drafts } from "./drafts";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});
const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

const example = JSON.parse(
  readFileSync(
    join(import.meta.dirname, "../../../../../docs/api/examples/draft.json"),
    "utf8",
  ),
) as S["DraftDetail"];

const item = (
  id: string,
  type: S["DraftType"],
  status: S["DraftStatus"],
  reply_due: S["DueDate"] | null = null,
): S["DraftItem"] => ({ ...example, id, type, status, reply_due });

// The API's order (most recently changed first), not the lifecycle's.
const view: S["DraftsView"] = {
  drafts: [
    item("0190a000-0000-7000-8000-0000000000e1", "change_report", "ready"),
    item(
      "0190a000-0000-7000-8000-0000000000e2",
      "reconsideration_request",
      "awaiting",
      { value: "2026-11-20", provenance: "calculated", days_remaining: 46 },
    ),
    item("0190a000-0000-7000-8000-0000000000e3", "data_request", "drafting"),
  ],
};
const spec = JSON.parse(
  readFileSync(
    join(
      import.meta.dirname,
      "../../../../../docs/api/examples/draft-spec.json",
    ),
    "utf8",
  ),
) as S["DraftSpecView"];
// Only a type with a spec and no sources starts here; the others start from their source.
const catalog = {
  draft_types: [
    { code: "reconsideration_request", spec },
    { code: "data_request", spec: { ...spec, sources: [] } },
    { code: "decision_grounds_request", spec: null },
  ],
} as unknown as S["CatalogView"];
const NEW = "0190a000-0000-7000-8000-0000000000e9";

function serve(drafts: S["DraftsView"] = view) {
  const commands: [string, unknown][] = [];
  fetchMock.mockImplementation(async (request) => {
    const url = new URL(request.url);
    if (url.pathname === "/api/v1/drafts") return Response.json(drafts);
    if (url.pathname === "/api/v1/catalog") return Response.json(catalog);
    if (url.pathname === "/api/v1/commands/create_draft") {
      commands.push(["create_draft", await request.json()]);
      return Response.json({
        event_id: "e",
        replayed: false,
        objects: [{ type: "draft", id: NEW, status: "drafting" }],
      });
    }
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return commands;
}

describe("Drafts", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    push.mockReset();
  });

  it("groups the drafts by status in lifecycle order, each linking to its detail", async () => {
    serve();
    const { container } = renderIn("en", <Drafts />);
    await screen.findByRole("heading", { name: "Change report" });
    expect(
      screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent),
    ).toEqual([
      "Draft",
      "Ready to submit",
      "Waiting for a reply",
      "Start a draft",
    ]);
    const awaiting = screen.getByRole("region", {
      name: "Waiting for a reply",
    });
    expect(
      within(awaiting)
        .getByRole("link", { name: "Reconsideration request" })
        .getAttribute("href"),
    ).toBe("/drafts/0190a000-0000-7000-8000-0000000000e2");
    expect(within(awaiting).getByText("Reply expected")).toBeTruthy();
    expect(within(awaiting).getByText("November 20, 2026")).toBeTruthy();
    // The letter's language and when it changed, on one line.
    expect(
      within(awaiting).getByText(/^Letter in Finnish · Updated /),
    ).toBeTruthy();
    expect(await violations(container)).toEqual([]);
  });

  it("shows each draft as a card in a list, one link to it, with its status as a chip", async () => {
    serve();
    renderIn("en", <Drafts />);
    await screen.findByRole("heading", { name: "Change report" });
    const ready = screen.getByRole("region", { name: "Ready to submit" });
    // The count beside the group's heading; the region keeps the heading's name.
    // Decoration: the list says how many items it has.
    const count = within(ready).getByText("1");
    expect(count.getAttribute("aria-hidden")).toBe("true");
    // The shared count badge, as on Documents (10.13b).
    expect(count.getAttribute("data-slot")).toBe("badge");
    const [card] = within(within(ready).getByRole("list")).getAllByRole(
      "listitem",
    );
    expect(within(card).getAllByRole("link")).toHaveLength(1);
    const chip = card.querySelector('[data-slot="status-chip"]');
    expect(chip?.textContent).toBe("Ready to submit");
    expect(chip?.getAttribute("data-tone")).toBe("info");
    expect(card.querySelector('[data-slot="card"]')).toBeTruthy();
    // The tones: a draft neutral, waiting info.
    expect(
      [...document.querySelectorAll('[data-slot="status-chip"]')].map((c) =>
        c.getAttribute("data-tone"),
      ),
    ).toEqual(["neutral", "info", "info"]);
    // The reply's origin stays a button of its own, not swallowed by the card's link.
    const awaiting = screen.getByRole("region", {
      name: "Waiting for a reply",
    });
    expect(
      within(awaiting).getByRole("button", { name: /calculated/i }),
    ).toBeTruthy();
  });

  it("says when there are no drafts, beside the new draft's card", async () => {
    serve({ drafts: [] });
    const { container } = renderIn("en", <Drafts />);
    expect(
      await screen.findByRole("heading", { name: "No drafts yet" }),
    ).toBeTruthy();
    expect(
      screen.getByText(/Start one here, or from a decision's appeal/),
    ).toBeTruthy();
    expect(screen.getByRole("region", { name: "Start a draft" })).toBeTruthy();
    expect(await violations(container)).toEqual([]);
  });

  it("starts a draft of a type without sources once and opens it", async () => {
    const user = userEvent.setup();
    const commands = serve();
    renderIn("en", <Drafts />);
    const type = screen.getByRole("combobox", { name: "Type" });
    await screen.findByRole("option", { name: "Data request" });
    expect(
      within(type)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["Choose", "Data request"]);
    const start = screen.getByRole("button", { name: "Start draft" });
    expect(start.hasAttribute("disabled")).toBe(true);
    await user.selectOptions(type, "data_request");
    await user.click(start);
    await user.click(start);
    expect(commands).toEqual([["create_draft", { type: "data_request" }]]);
    expect(push).toHaveBeenCalledWith(`/drafts/${NEW}`);
  });

  it("renders in Swedish", async () => {
    serve();
    const { container } = renderIn("sv", <Drafts />);
    await screen.findByRole("heading", {
      level: 1,
      name: "Utkast och begäranden",
    });
    expect(await violations(container)).toEqual([]);
  });
});
