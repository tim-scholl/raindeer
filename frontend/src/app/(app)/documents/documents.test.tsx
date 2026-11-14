import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema";
import { messages, renderIn, violations } from "@/test-utils";

import { DocumentDetail } from "./[id]/document-detail";
import { POLL_MS } from "./document-status";
import { Documents } from "./documents";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});
const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

const DOC = "0190a000-0000-7000-8000-000000000001";
const OTHER = "0190a000-0000-7000-8000-000000000002";
const THIRD = "0190a000-0000-7000-8000-000000000003";

function documentItem(
  overrides: Partial<S["DocumentItem"]> = {},
): S["DocumentItem"] {
  return {
    id: DOC,
    type: "kela_decision",
    status: "extracted",
    mime: "application/pdf",
    pages: 2,
    received_via: "upload",
    received_at: "2026-10-05T06:00:00Z",
    created_at: "2026-10-05T06:00:00Z",
    failure_reason: null,
    delayed: false,
    actions: [],
    ...overrides,
  };
}

/** The API: `list()` for each `GET /v1/documents`, `upload` for `POST /v1/uploads`. */
function serve({
  list = () => [documentItem()],
  upload = () => new Response(null, { status: 500 }),
  detail,
}: {
  list?: () => S["DocumentItem"][];
  upload?: (request: Request) => Response | Promise<Response>;
  detail?: S["DocumentDetail"];
} = {}) {
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/documents")
      return Response.json({ documents: list() });
    if (path === "/api/v1/uploads" && request.method === "POST")
      return upload(request);
    if (detail && path === `/api/v1/documents/${detail.document.id}`)
      return Response.json(detail);
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
}

const listCalls = () =>
  fetchMock.mock.calls.filter(
    ([request]) => new URL(request.url).pathname === "/api/v1/documents",
  ).length;

const pdf = () =>
  new File(["%PDF-1.7 TEST"], "test.pdf", { type: "application/pdf" });

// The header's upload, there whether or not the list is empty.
async function choose(file: File) {
  const user = userEvent.setup();
  await user.upload(await screen.findByLabelText("Add a document"), file);
}

describe("Upload", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    push.mockReset();
  });

  it("sends the file as the multipart field `file`", async () => {
    let sent: string | null = null;
    serve({
      upload: async (request) => {
        expect(request.headers.get("content-type")).toMatch(
          /^multipart\/form-data; boundary=/,
        );
        sent = await request.text();
        return Response.json({
          event_id: "e",
          replayed: false,
          objects: [{ type: "document", id: OTHER, status: "received" }],
          duplicate: false,
        });
      },
    });
    renderIn("en", <Documents />);
    await choose(pdf());
    await vi.waitFor(() => expect(sent).not.toBeNull());
    expect((await screen.findByRole("status")).textContent).toBe(
      messages.en.documents.upload.added,
    );
    expect(sent).toMatch(
      /name="file"; filename="test\.pdf"\r\nContent-Type: application\/pdf\r\n\r\n%PDF-1\.7 TEST\r\n/,
    );
    expect(push).not.toHaveBeenCalled();
  });

  it.each([
    [413, "file_too_large", "The file is larger than 20 MB."],
    [415, "unsupported_type", "This file type can't be read."],
    [422, "encrypted_pdf", "The PDF is password protected."],
  ])("shows a %i (%s) as a readable message", async (status, code, text) => {
    serve({
      upload: () => Response.json({ detail: code }, { status }),
    });
    renderIn("en", <Documents />);
    await choose(pdf());
    expect((await screen.findByRole("alert")).textContent).toContain(text);
  });

  it("shows the refusal in Finnish too", async () => {
    serve({
      upload: () =>
        Response.json({ detail: "unsupported_type" }, { status: 415 }),
    });
    renderIn("fi", <Documents />);
    const user = userEvent.setup();
    await user.upload(await screen.findByLabelText("Lisää asiakirja"), pdf());
    expect((await screen.findByRole("alert")).textContent).toContain(
      messages.fi.documents.upload.error.unsupported_type,
    );
  });

  it("opens the document already there for a duplicate", async () => {
    serve({
      upload: () =>
        Response.json({
          event_id: "e",
          replayed: false,
          objects: [{ type: "document", id: OTHER, status: "reviewed" }],
          duplicate: true,
        }),
    });
    renderIn("en", <Documents />);
    await choose(pdf());
    await vi.waitFor(() =>
      expect(push).toHaveBeenCalledWith(`/documents/${OTHER}`),
    );
  });

  it("asks for one file at a time when several are dropped", async () => {
    serve();
    renderIn("en", <Documents />);
    await screen.findByRole("link", { name: "Kela decision" });
    fireEvent.drop(document.body, {
      dataTransfer: { types: ["Files"], files: [pdf(), pdf()] },
    });
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Add one file at a time.",
    );
    expect(fetchMock.mock.calls.map(([r]) => r.method)).not.toContain("POST");
  });
});

describe("Documents list", () => {
  // A block: Vitest would call a returned function (the mock) as the cleanup.
  beforeEach(() => {
    fetchMock.mockReset();
  });
  afterEach(() => vi.useRealTimers());

  it("polls while a document is being read and stops after", async () => {
    vi.useFakeTimers({
      toFake: ["setTimeout", "setInterval", "clearTimeout", "clearInterval"],
    });
    let status: S["DocumentStatus"] = "parsing";
    serve({ list: () => [documentItem({ status, type: "unclassified" })] });
    renderIn("en", <Documents />);
    await vi.waitFor(() => screen.getByText("Being read"));
    expect(screen.getByRole("link", { name: "New document" })).toBeTruthy();

    status = "extracted";
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS));
    await vi.waitFor(() => screen.getByText("Ready for your review"));
    const calls = listCalls();
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS * 3));
    expect(listCalls()).toBe(calls);
  });

  it("shows a delay, a failure reason and the retry", async () => {
    serve({
      list: () => [
        documentItem({ status: "parsing", delayed: true }),
        documentItem({
          id: OTHER,
          type: "unclassified",
          status: "failed",
          failure_reason: "not_recognized",
          actions: ["retry_document"],
        }),
      ],
    });
    const { container } = renderIn("en", <Documents />);
    expect(await screen.findByText(messages.en.documents.delayed)).toBeTruthy();
    expect(
      screen.getByText("The document type wasn't recognised."),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "unrecognised document" })
        .getAttribute("href"),
    ).toBe(`/documents/${OTHER}`);
    expect(await violations(container)).toEqual([]);
  });

  it("shows what needs the user on top, then the documents in groups", async () => {
    serve({
      list: () => [
        documentItem({ id: DOC, type: "payslip", status: "extracted" }),
        documentItem({
          id: OTHER,
          status: "reviewed",
          received_at: "2026-09-12T06:00:00Z",
        }),
        documentItem({
          id: THIRD,
          type: "receipt",
          status: "failed",
          failure_reason: "unsupported_type",
          received_at: "2026-09-20T06:00:00Z",
        }),
      ],
    });
    const { container } = renderIn("en", <Documents />);
    const top = await screen.findByRole("region", { name: "Needs you" });
    expect(within(top).getByRole("link", { name: "payslip" })).toBeTruthy();
    expect(within(top).getByText("Ready for your review")).toBeTruthy();
    // Income has its one document on top: no group without documents.
    expect(regionNames()).toEqual([
      "Needs you",
      "Decisions and letters",
      "Expenses",
    ]);
    const letters = screen.getByRole("region", {
      name: "Decisions and letters",
    });
    expect(
      within(letters)
        .getByRole("link", { name: "Kela decision" })
        .getAttribute("href"),
    ).toBe(`/documents/${OTHER}`);
    expect(within(letters).getByText("Reviewed")).toBeTruthy();
    expect(within(letters).getByText("Sep 12, 2026")).toBeTruthy();
    // The group's count is the shared count badge, as on Drafts (10.13b).
    const count = within(letters).getByText("1");
    expect(count.getAttribute("data-slot")).toBe("badge");
    expect(count.getAttribute("aria-hidden")).toBe("true");
    expect(await violations(container)).toEqual([]);
  });

  it("shows a type that isn't read as stored, without a retry", async () => {
    serve({
      list: () => [
        documentItem({
          type: "receipt",
          status: "failed",
          failure_reason: "unsupported_type",
        }),
      ],
    });
    renderIn("en", <Documents />);
    const expenses = await screen.findByRole("region", { name: "Expenses" });
    expect(within(expenses).getByText("Stored, not read")).toBeTruthy();
    expect(
      within(expenses)
        .getByText("Stored, not read")
        .closest("[data-slot=status-chip]")
        ?.getAttribute("data-tone"),
    ).toBe("neutral");
    expect(screen.queryByText("Couldn't be read")).toBeNull();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Needs you" })).toBeNull();
  });

  it("filters by kind with counts, the documents on top included", async () => {
    serve({
      list: () => [
        documentItem({ id: DOC, type: "payslip", status: "extracted" }),
        documentItem({ id: OTHER, status: "reviewed" }),
        documentItem({ id: THIRD, type: "payslip", status: "reviewed" }),
      ],
    });
    renderIn("en", <Documents />);
    const filter = await screen.findByRole("radiogroup", {
      name: "Show documents",
    });
    expect(
      within(filter)
        .getAllByRole("radio")
        .map((radio) => radio.textContent),
    ).toEqual(["All 3", "Decisions and letters 1", "Income 2"]);
    expect(
      within(filter).getByRole("radio", { checked: true }).textContent,
    ).toBe("All 3");

    await userEvent
      .setup()
      .click(within(filter).getByRole("radio", { name: /^Income/ }));
    expect(regionNames()).toEqual(["Needs you", "Income"]);
    expect(
      within(screen.getByRole("region", { name: "Income" })).getAllByRole(
        "link",
      ),
    ).toHaveLength(1);
    expect(screen.queryByRole("link", { name: "Kela decision" })).toBeNull();

    await userEvent
      .setup()
      .click(within(filter).getByRole("radio", { name: /^All/ }));
    expect(regionNames()).toEqual([
      "Needs you",
      "Decisions and letters",
      "Income",
    ]);
  });

  it("shows the filter only when there are two kinds or more", async () => {
    serve({
      list: () => [
        documentItem({ id: DOC, type: "unclassified", status: "parsing" }),
        documentItem({ id: OTHER, status: "reviewed" }),
      ],
    });
    renderIn("en", <Documents />);
    await screen.findByRole("region", { name: "Needs you" });
    // The one being read has no kind yet: not "Other".
    expect(screen.queryByRole("radiogroup")).toBeNull();
  });

  it("lets a document leave the top when it is reviewed, then closes the section", async () => {
    vi.useFakeTimers({
      toFake: ["setTimeout", "setInterval", "clearTimeout", "clearInterval"],
    });
    let status: S["DocumentStatus"] = "parsing";
    serve({
      list: () => [
        documentItem({ id: DOC, type: "payslip", status }),
        documentItem({ id: OTHER, status: "reviewed" }),
      ],
    });
    renderIn("en", <Documents />);
    await vi.waitFor(() => screen.getByText("Being read"));
    const top = screen.getByRole("region", { name: "Needs you" });
    within(top).getByRole("link", { name: "payslip" }).focus();

    status = "reviewed";
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS));
    // Still there while its row leaves, hidden from assistive technology, the focus on the section.
    await vi.waitFor(() =>
      expect(top.querySelector("[data-leaving]")).not.toBeNull(),
    );
    expect(top.isConnected).toBe(true);
    expect(document.activeElement).toBe(top);

    await act(() => vi.advanceTimersByTimeAsync(600));
    expect(screen.queryByRole("region", { name: "Needs you" })).toBeNull();
    const income = screen.getByRole("region", { name: "Income" });
    within(income).getByRole("link", { name: "payslip" });
    // The focus follows the document into the groups instead of falling to the page.
    expect(document.activeElement).toBe(screen.getAllByRole("region")[0]);
  });

  it("keeps the chosen kind until it has no documents, then shows all", async () => {
    vi.useFakeTimers({
      toFake: ["setTimeout", "setInterval", "clearTimeout", "clearInterval"],
    });
    let payslip = true;
    serve({
      list: () => [
        // Being read: the list polls.
        documentItem({ id: DOC, type: "unclassified", status: "parsing" }),
        documentItem({ id: OTHER, status: "reviewed" }),
        ...(payslip
          ? [documentItem({ id: THIRD, type: "payslip", status: "reviewed" })]
          : []),
        documentItem({
          id: "0190a000-0000-7000-8000-000000000004",
          type: "rental_agreement",
          status: "reviewed",
        }),
      ],
    });
    renderIn("en", <Documents />);
    await vi.waitFor(() => screen.getByRole("radio", { name: /^Income/ }));
    fireEvent.click(screen.getByRole("radio", { name: /^Income/ }));
    expect(regionNames()).toEqual(["Needs you", "Income"]);

    payslip = false;
    await act(() => vi.advanceTimersByTimeAsync(POLL_MS));
    await vi.waitFor(() =>
      expect(regionNames()).toEqual([
        "Needs you",
        "Decisions and letters",
        "Housing",
      ]),
    );
    expect(screen.getByRole("radio", { checked: true }).textContent).toMatch(
      /^All/,
    );
  });

  it("shows a document being read under every filter", async () => {
    serve({
      list: () => [
        documentItem({ id: DOC, type: "unclassified", status: "parsing" }),
        documentItem({ id: OTHER, status: "reviewed" }),
        documentItem({ id: THIRD, type: "payslip", status: "reviewed" }),
      ],
    });
    renderIn("en", <Documents />);
    fireEvent.click(await screen.findByRole("radio", { name: /^Income/ }));
    expect(
      within(screen.getByRole("region", { name: "Needs you" })).getByRole(
        "link",
        { name: "New document" },
      ),
    ).toBeTruthy();
  });

  it("offers the large drop box only while there are no documents", async () => {
    serve({ list: () => [] });
    const { container } = renderIn("en", <Documents />);
    expect(
      await screen.findByRole("heading", { name: "No documents yet" }),
    ).toBeTruthy();
    expect(screen.getByLabelText("Choose a file")).toBeTruthy();
    expect(screen.queryByRole("radiogroup")).toBeNull();
    expect(await violations(container)).toEqual([]);
  });

  it("takes a file dropped anywhere on the page", async () => {
    let posted = 0;
    serve({
      upload: () => {
        posted += 1;
        return Response.json({
          event_id: "e",
          replayed: false,
          objects: [{ type: "document", id: OTHER, status: "received" }],
          duplicate: false,
        });
      },
    });
    renderIn("en", <Documents />);
    await screen.findByRole("link", { name: "Kela decision" });
    expect(screen.queryByText("Drop the file to add it")).toBeNull();

    fireEvent.dragEnter(document.body, {
      dataTransfer: { types: ["Files"] },
    });
    expect(screen.getByText("Drop the file to add it")).toBeTruthy();
    fireEvent.drop(document.body, {
      dataTransfer: { types: ["Files"], files: [pdf()] },
    });
    expect(screen.queryByText("Drop the file to add it")).toBeNull();
    await vi.waitFor(() => expect(posted).toBe(1));
    expect((await screen.findByRole("status")).textContent).toBe(
      messages.en.documents.upload.added,
    );
  });

  it("takes no second file while one is being sent", async () => {
    let posted = 0;
    let release = () => {};
    serve({
      upload: () => {
        posted += 1;
        return new Promise((resolve) => {
          release = () =>
            resolve(
              Response.json({
                event_id: "e",
                replayed: false,
                objects: [{ type: "document", id: OTHER, status: "received" }],
                duplicate: false,
              }),
            );
        });
      },
    });
    renderIn("en", <Documents />);
    await screen.findByRole("link", { name: "Kela decision" });
    fireEvent.drop(document.body, {
      dataTransfer: { types: ["Files"], files: [pdf()] },
    });
    await vi.waitFor(() => expect(posted).toBe(1));

    // No promise to drop a file that would be ignored.
    fireEvent.dragEnter(document.body, {
      dataTransfer: { types: ["Files"] },
    });
    expect(screen.queryByText("Drop the file to add it")).toBeNull();
    fireEvent.drop(document.body, {
      dataTransfer: { types: ["Files"], files: [pdf()] },
    });
    release();
    await vi.waitFor(() =>
      expect(screen.getByRole("status").textContent).toBe(
        messages.en.documents.upload.added,
      ),
    );
    expect(posted).toBe(1);
  });

  it("ignores something dragged that isn't a file", async () => {
    serve();
    renderIn("en", <Documents />);
    await screen.findByRole("link", { name: "Kela decision" });
    fireEvent.dragEnter(document.body, {
      dataTransfer: { types: ["text/plain"] },
    });
    expect(screen.queryByText("Drop the file to add it")).toBeNull();
  });
});

const regionNames = () =>
  screen
    .getAllByRole("region")
    .map((region) => region.getAttribute("aria-label") ?? labelOf(region));

const labelOf = (region: HTMLElement) =>
  document.getElementById(region.getAttribute("aria-labelledby") ?? "")
    ?.textContent ?? "";

/** The browser the page sees: from `lg` or not, and whether it has a PDF viewer. */
function browser({ wide, pdfViewer }: { wide: boolean; pdfViewer: boolean }) {
  vi.stubGlobal("matchMedia", (media: string) => ({
    matches: wide,
    media,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
  Object.defineProperty(navigator, "pdfViewerEnabled", {
    value: pdfViewer,
    configurable: true,
  });
}

describe("DocumentDetail", () => {
  // A block: Vitest would call a returned function (the mock) as the cleanup.
  beforeEach(() => {
    fetchMock.mockReset();
    browser({ wide: true, pdfViewer: true });
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    Reflect.deleteProperty(navigator, "pdfViewerEnabled");
  });

  const INLINE = `/api/v1/documents/${DOC}/file?disposition=inline`;

  // Synthetic: a reviewed Kela decision and a value read with it.
  const detail: S["DocumentDetail"] = {
    document: documentItem({ status: "reviewed" }),
    decisions: [
      {
        id: "0190a000-0000-7000-8000-000000000010",
        document_id: DOC,
        authority: "kela",
        benefit: "housing_allowance",
        decision_date: { value: "2026-09-12", provenance: "document" },
        status: "active",
      },
    ],
    facts: [
      {
        id: "0190a000-0000-7000-8000-000000000020",
        key: "income.earned_monthly_gross",
        category: "income",
        value: { type: "money", value: { cents: 245000, currency: "EUR" } },
        unit: "eur_per_month",
        periodic: true,
        provenance: "document",
        source_id: DOC,
        valid_from: "2026-09-01",
        valid_to: "2026-09-30",
        status: "confirmed",
        supersedes_id: null,
        created_at: "2026-10-05T06:00:00Z",
        updated_at: "2026-10-05T06:00:00Z",
        actions: ["correct_fact"],
      },
    ],
    missing_values: [],
  };

  it("shows the read values with their provenance and links the file", async () => {
    serve({ detail });
    const { container } = renderIn("en", <DocumentDetail id={DOC} />);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Kela decision" }),
    ).toBeTruthy();
    expect(screen.getByText("Earned income, gross")).toBeTruthy();
    expect(screen.getByText("€2,450.00 a month")).toBeTruthy();
    expect(screen.getByText("housing allowance · Kela")).toBeTruthy();
    expect(screen.getByText("Decided September 12, 2026")).toBeTruthy();
    expect(
      screen.getAllByRole("button", { name: /From a document/ }),
    ).toHaveLength(2);
    expect(
      screen
        .getByRole("link", { name: "Download the original" })
        .getAttribute("href"),
    ).toBe(`/api/v1/documents/${DOC}/file`);
    expect(await violations(container, { iframes: false })).toEqual([]);
  });

  it("lays the page out as a header band, the document's card and the values' cards", async () => {
    serve({ detail });
    const { container } = renderIn("en", <DocumentDetail id={DOC} />);
    await screen.findByRole("heading", { level: 1, name: "Kela decision" });
    expect(
      container
        .querySelector('[data-slot="page-header"]')
        ?.hasAttribute("data-band"),
    ).toBe(true);
    // The document first: its state and file, then what was read from it.
    expect(regionNames()).toEqual([
      "This document",
      "The original",
      "Values read",
      "Decisions",
    ]);
    const own = screen.getByRole("region", { name: "This document" });
    expect(within(own).getByText("Reviewed")).toBeTruthy();
    expect(
      within(own).getByRole("link", { name: "Download the original" }),
    ).toBeTruthy();
    const values = screen.getByRole("region", { name: "Values read" });
    expect(within(values).getAllByRole("listitem")).toHaveLength(1);
    const decisions = screen.getByRole("region", { name: "Decisions" });
    expect(
      within(decisions)
        .getByRole("link", { name: "housing allowance · Kela" })
        .getAttribute("href"),
    ).toBe("/decisions/0190a000-0000-7000-8000-000000000010");
    // The capital comes from CSS: only a block's first letter can take it.
    const name = within(decisions).getByText("housing allowance · Kela");
    expect(name.tagName).toBe("SPAN");
    expect(name.className).toContain("first-letter:uppercase");
    for (const region of [own, values, decisions])
      expect(region.getAttribute("data-slot")).toBe("card");
  });

  it("shows a PDF in the browser's viewer, in a frame titled with the card's name", async () => {
    serve({ detail });
    const { container } = renderIn("en", <DocumentDetail id={DOC} />);
    const original = await screen.findByRole("region", {
      name: "The original",
    });
    const frame = within(original).getByTitle("The original");
    expect(frame.tagName).toBe("IFRAME");
    expect(frame.getAttribute("src")).toBe(INLINE);
    expect(
      within(original).queryByRole("link", { name: "Open the original" }),
    ).toBeNull();
    expect(await violations(container, { iframes: false })).toEqual([]);
  });

  it.each([
    ["no PDF viewer", { wide: true, pdfViewer: false }],
    ["below lg", { wide: false, pdfViewer: true }],
  ])("offers to open a PDF in a new tab with %s", async (_, seen) => {
    browser(seen);
    serve({ detail });
    const { container } = renderIn("en", <DocumentDetail id={DOC} />);
    const original = await screen.findByRole("region", {
      name: "The original",
    });
    const open = within(original).getByRole("link", {
      name: "Open the original",
    });
    expect(open.getAttribute("href")).toBe(INLINE);
    expect(open.getAttribute("target")).toBe("_blank");
    expect(open.getAttribute("rel")).toBe("noopener noreferrer");
    expect(original.querySelector("iframe")).toBeNull();
    expect(await violations(container)).toEqual([]);
  });

  it.each([
    ["image/jpeg", true],
    ["image/png", false],
  ])("shows a %s as an image (from lg: %s)", async (mime, wide) => {
    browser({ wide, pdfViewer: false });
    serve({
      detail: {
        ...detail,
        document: documentItem({ status: "reviewed", mime }),
      },
    });
    const { container } = renderIn("en", <DocumentDetail id={DOC} />);
    const original = await screen.findByRole("region", {
      name: "The original",
    });
    expect(
      within(original)
        .getByRole("img", { name: "The original" })
        .getAttribute("src"),
    ).toBe(INLINE);
    expect(original.querySelector("iframe")).toBeNull();
    expect(
      within(original).queryByRole("link", { name: "Open the original" }),
    ).toBeNull();
    expect(await violations(container)).toEqual([]);
  });

  it("says on an empty state when nothing was read", async () => {
    serve({
      detail: { ...detail, decisions: [], facts: [], missing_values: [] },
    });
    const { container } = renderIn("en", <DocumentDetail id={DOC} />);
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Nothing was read from this document.",
      }),
    ).toBeTruthy();
    expect(container.querySelector('[data-slot="empty-state"]')).toBeTruthy();
  });

  it("names the document's cards in Finnish and Swedish", async () => {
    for (const locale of ["fi", "sv"] as const) {
      serve({ detail });
      const { unmount } = renderIn(locale, <DocumentDetail id={DOC} />);
      expect(
        await screen.findByRole("region", {
          name: messages[locale].documents.detail.document,
        }),
      ).toBeTruthy();
      expect(
        screen.getByRole("region", {
          name: messages[locale].documents.detail.original,
        }),
      ).toBeTruthy();
      unmount();
    }
  });

  it("says a type that isn't read is stored, and offers no retry", async () => {
    serve({
      detail: {
        document: documentItem({
          type: "receipt",
          status: "failed",
          failure_reason: "unsupported_type",
        }),
        decisions: [],
        facts: [],
        missing_values: [],
      },
    });
    renderIn("en", <DocumentDetail id={DOC} />);
    expect(await screen.findByText("Stored, not read")).toBeTruthy();
    expect(
      screen.getByText(messages.en.documents.failure.unsupported_type),
    ).toBeTruthy();
    expect(screen.queryByText("Couldn't be read")).toBeNull();
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("shows a missing document as not found", async () => {
    serve();
    renderIn("en", <DocumentDetail id={DOC} />);
    expect((await screen.findByRole("alert")).textContent).toContain(
      messages.en.errors.not_found,
    );
  });
});
