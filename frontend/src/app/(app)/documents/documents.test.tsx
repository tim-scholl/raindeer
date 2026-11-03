import { act, fireEvent, screen } from "@testing-library/react";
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

async function choose(file: File) {
  const user = userEvent.setup();
  await user.upload(await screen.findByLabelText("Choose a file"), file);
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
    await user.upload(await screen.findByLabelText("Valitse tiedosto"), pdf());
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
    const zone = (
      await screen.findByRole("heading", { name: "Add a document" })
    ).parentElement!;
    fireEvent.drop(zone, { dataTransfer: { files: [pdf(), pdf()] } });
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

  it("says when there are no documents", async () => {
    serve({ list: () => [] });
    renderIn("en", <Documents />);
    expect(
      await screen.findByText(messages.en.documents.list.empty),
    ).toBeTruthy();
  });
});

describe("DocumentDetail", () => {
  // A block: Vitest would call a returned function (the mock) as the cleanup.
  beforeEach(() => {
    fetchMock.mockReset();
  });

  // Synthetic: what intake proposes from a Kela decision before its review.
  const detail: S["DocumentDetail"] = {
    document: documentItem(),
    decisions: [
      {
        id: "0190a000-0000-7000-8000-000000000010",
        document_id: DOC,
        authority: "kela",
        benefit: "housing_allowance",
        decision_date: { value: "2026-09-12", provenance: "document" },
        status: "proposed",
      },
    ],
    facts: [
      {
        id: "0190a000-0000-7000-8000-000000000020",
        key: "income.earned_monthly_gross",
        category: "income",
        value: { type: "money", value: { cents: 245000, currency: "EUR" } },
        unit: "eur_per_month",
        provenance: "document",
        source_id: DOC,
        valid_from: "2026-09-01",
        valid_to: "2026-09-30",
        status: "proposed",
        supersedes_id: null,
        created_at: "2026-10-05T06:00:00Z",
        updated_at: "2026-10-05T06:00:00Z",
        actions: ["confirm_fact", "correct_fact", "dismiss_fact"],
      },
    ],
    missing_values: [
      {
        key: "housing.utilities_monthly",
        field: "utilities",
        valid_from: null,
        valid_to: null,
        validity_known: false,
      },
    ],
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
    expect(screen.getByText("Utilities")).toBeTruthy();
    expect(
      screen
        .getByRole("link", { name: "Download the original" })
        .getAttribute("href"),
    ).toBe(`/api/v1/documents/${DOC}/file`);
    expect(await violations(container)).toEqual([]);
  });

  it("shows a missing document as not found", async () => {
    serve();
    renderIn("en", <DocumentDetail id={DOC} />);
    expect((await screen.findByRole("alert")).textContent).toContain(
      messages.en.errors.not_found,
    );
  });
});
