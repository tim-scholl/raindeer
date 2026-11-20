import { readFileSync } from "node:fs";
import { join } from "node:path";

import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema";
import { expectOnlyValues, renderIn, violations } from "@/test-utils";

import { Draft } from "./draft";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});
const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

const read = <T,>(name: string) =>
  JSON.parse(
    readFileSync(
      join(import.meta.dirname, "../../../../../../docs/api/examples", name),
      "utf8",
    ),
  ) as T;

// A drafting reconsideration request (tasks 7.9 and 7.10), with a choice field as the data
// request's `recipient`, so every field kind is there.
const served = read<S["DraftDetail"]>("draft.json");
const servedSpec = read<S["DraftSpecView"]>("draft-spec.json");
const spec: S["DraftSpecView"] = {
  ...servedSpec,
  fields: [
    ...servedSpec.fields,
    {
      name: "recipient",
      kind: "choice",
      required: true,
      max_length: null,
      codes: ["kela"],
    },
  ],
};
const example: S["DraftDetail"] = {
  ...served,
  // As the API's draft_actions lists it for a drafting draft (the example predates 7.7).
  actions: [...served.actions, "discard_draft"],
  fields: { ...served.fields, recipient: "kela" },
  field_details: [
    ...served.field_details,
    {
      name: "recipient",
      kind: "choice",
      text: "kela",
      value: null,
      claims: [],
      user_edited: false,
    },
  ],
};
const catalog = {
  draft_types: [{ code: "reconsideration_request", spec }],
} as unknown as S["CatalogView"];

// The API's lifecycle (DRAFT_LIFECYCLE), so the fake moves the draft as the API does.
const next: Record<S["DraftStatus"], S["DraftStatus"][]> = {
  drafting: ["ready"],
  ready: ["drafting", "submitted"],
  submitted: ["awaiting"],
  awaiting: ["answered"],
  answered: [],
  discarded: [],
};
const withStatus = (
  draft: S["DraftDetail"],
  status: S["DraftStatus"],
): S["DraftDetail"] => ({
  ...draft,
  status,
  next_statuses: next[status],
  actions: [
    ...(status === "drafting" || status === "ready"
      ? (["update_draft_fields"] as const)
      : []),
    ...(next[status].length > 0 ? (["advance_draft_status"] as const) : []),
    ...(status === "drafting" || status === "ready"
      ? (["discard_draft"] as const)
      : []),
  ],
});
const submittedAt = "2026-10-05T06:00:00Z";
const replyDue: S["DueDate"] = {
  value: "2026-11-20",
  provenance: "calculated",
  days_remaining: 46,
};

/**
 * The draft and the catalog; `advance_draft_status` and `update_draft_fields` change the draft
 * as the API does, the drafter, the export and discard answer 501 (until phase 7) unless
 * `exported` gives a file. Returns the commands' bodies.
 */
function serve(
  start: S["DraftDetail"] = example,
  {
    exported,
    refused,
    discards,
    types = catalog,
    writes,
  }: {
    exported?: Response;
    // The catalog's draft types, for a draft of another type.
    types?: S["CatalogView"];
    // generate_draft_text succeeds (task 7.14) and the detail answers this after.
    writes?: S["DraftDetail"];
    // update_draft_fields' 422 problems, as the API locates them.
    refused?: { loc: string[]; type: string }[];
    // discard_draft succeeds (task 7.7) and the detail answers 404 after.
    discards?: boolean;
  } = {},
) {
  let draft = start;
  let discarded = false;
  const commands: [string, unknown][] = [];
  fetchMock.mockImplementation(async (request) => {
    const url = new URL(request.url);
    if (url.pathname === `/api/v1/drafts/${draft.id}`)
      return discarded
        ? Response.json({ detail: "not_found" }, { status: 404 })
        : Response.json(draft);
    if (url.pathname === `/api/v1/drafts/${draft.id}/export`)
      return (
        exported ??
        Response.json({ detail: "not_implemented" }, { status: 501 })
      );
    if (url.pathname === "/api/v1/catalog") return Response.json(types);
    const command = url.pathname.match(/^\/api\/v1\/commands\/(\w+)$/)?.[1];
    if (command && request.method === "POST") {
      const body = (await request.json()) as {
        status?: S["DraftStatus"];
        fields?: Record<string, string>;
      };
      commands.push([command, body]);
      if (command === "update_draft_fields" && refused)
        return Response.json({ detail: refused }, { status: 422 });
      if (command === "discard_draft" && discards) discarded = true;
      else if (command === "generate_draft_text" && writes) draft = writes;
      else if (command === "advance_draft_status" && body.status) {
        draft = withStatus(draft, body.status);
        if (body.status === "submitted")
          draft = {
            ...draft,
            submitted_at: { value: submittedAt, provenance: "user" },
            reply_due: replyDue,
          };
      } else if (command === "update_draft_fields")
        draft = withStatus(
          { ...draft, fields: { ...draft.fields, ...body.fields } },
          "drafting",
        );
      else return Response.json({ detail: "not_implemented" }, { status: 501 });
      return Response.json({
        event_id: "e",
        replayed: false,
        objects: [{ type: "draft", id: draft.id, status: draft.status }],
      });
    }
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return commands;
}

// The drafter on the dev stack (task A.2): Aleksi's appeal of his September decision, its text
// preparing, then ready; and a Swedish appeal whose text failed with the gateway down.
const appealTypes = {
  draft_types: [
    {
      code: "appeal",
      spec: read<S["DraftSpecView"]>("draft-spec-appeal.json"),
    },
  ],
} as unknown as S["CatalogView"];
const recordedPreparing = read<S["DraftDetail"]>("draft-preparing.json");
const recordedDrafted = read<S["DraftDetail"]>("draft-drafted.json");
const recordedFailed = read<S["DraftDetail"]>("draft-text-failed.json");

const section = (name: string) =>
  screen.getByRole("region", { name: new RegExp(`^${name}`) });

const title = () =>
  screen.findByRole("heading", { level: 1, name: "Reconsideration request" });

const current = () =>
  within(screen.getByRole("list", { name: "Steps" }))
    .getAllByRole("listitem")
    .find((item) => item.getAttribute("aria-current") === "step")
    ?.querySelector('[data-slot="step-label"]')?.textContent;

const advanceLabels = [
  "Back to editing",
  "Mark as ready",
  "I've submitted it",
  "Mark as awaiting reply",
  "Reply received",
];
const offered = () =>
  advanceLabels.filter((name) => screen.queryByRole("button", { name }));

describe("Draft", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    push.mockReset();
  });
  afterEach(() => vi.restoreAllMocks());

  it("lists the drafted fields' sources once for the card, each numbered once", async () => {
    const grounds = example.field_details.find((f) => f.name === "grounds")!;
    serve({
      ...example,
      // Two drafted fields citing the same decision.
      field_details: example.field_details.map((field) =>
        field.name === "demand"
          ? { ...field, user_edited: false, claims: grounds.claims }
          : field,
      ),
    });
    renderIn("en", <Draft id={example.id} />);
    await title();
    const fields = section("Details");
    expect(
      within(fields).getAllByRole("list", { name: "Sources" }),
    ).toHaveLength(1);
    expect(
      within(fields).getAllByRole("button", { name: "Source 1: Decision" }),
    ).toHaveLength(2);
    expect(
      within(fields).getAllByRole("list", {
        name: "Where the values come from",
      }),
    ).toHaveLength(1);
  });

  it("shows the fields as the spec types them", async () => {
    serve();
    const { container } = renderIn("en", <Draft id={example.id} />);
    await title();
    const fields = section("Details");
    // The slot's value with its origin, the drafted field's claims with theirs.
    expect(within(fields).getByText("Date of the decision")).toBeTruthy();
    expect(within(fields).getAllByText("From a document")).toHaveLength(2);
    expect(within(fields).getByText(/Päätöksessä tuloiksi/)).toBeTruthy();
    expect(
      within(fields).getByRole("button", { name: "Decision" }),
    ).toBeTruthy();
    // One legend for the card, not one per drafted field.
    expect(
      within(fields).getAllByRole("list", {
        name: "Where the values come from",
      }),
    ).toHaveLength(1);
    // Text up to the spec's limit, a choice of the spec's codes only.
    const ownWords = within(fields).getByRole("textbox", {
      name: "In your own words",
    });
    expect(ownWords.getAttribute("maxlength")).toBe("6000");
    expect((ownWords as HTMLTextAreaElement).value).toBe(
      "TEST Lisäselvitys liitteenä.",
    );
    expect(ownWords.getAttribute("aria-describedby")).toBeTruthy();
    const recipient = within(fields).getByRole("combobox", {
      name: "Recipient (required)",
    });
    expect(
      within(recipient)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["Choose", "Kela"]);
    expect((recipient as HTMLSelectElement).value).toBe("kela");
    expectOnlyValues(fields, [
      "September 28, 2026",
      "€910.00 a month",
      "1,500",
      "6,000",
      "1,000",
      "20,000",
      // The drafted claim's mark: its source, the decision.
      "1",
    ]);
    expect(screen.getByText("Letter in Finnish")).toBeTruthy();
    // The body read-only.
    expect(
      within(section("Letter")).getByText("TEST rendered letter"),
    ).toBeTruthy();
    expect(await violations(container)).toEqual([]);
  });

  it("goes drafting → ready → submitted → awaiting → answered, offering only the API's statuses", async () => {
    const user = userEvent.setup();
    const commands = serve();
    const { container } = renderIn("en", <Draft id={example.id} />);
    await title();
    expect(current()).toBe("Draft");
    expect(offered()).toEqual(["Mark as ready"]);

    await user.click(screen.getByRole("button", { name: "Mark as ready" }));
    await waitFor(() => expect(current()).toBe("Ready to submit"));
    expect(offered()).toEqual(["Back to editing", "I've submitted it"]);

    // Submitting asks first: rAIndeer never sends.
    await user.click(screen.getByRole("button", { name: "I've submitted it" }));
    const confirm = screen.getByRole("button", {
      name: "Yes, I sent it myself",
    });
    expect(document.activeElement).toBe(confirm);
    expect(screen.getByText(/never sends anything/)).toBeTruthy();
    expect(commands).toHaveLength(1);
    expect(await violations(container)).toEqual([]);
    await user.click(confirm);
    await waitFor(() => expect(current()).toBe("Submitted"));
    // The time the API stored, in Helsinki time, with the user's badge.
    expect(
      within(section("Status")).getByText("October 5, 2026 at 9:00 AM"),
    ).toBeTruthy();
    expect(
      within(section("Status")).getByText(/You marked it submitted on/),
    ).toBeTruthy();
    expect(within(section("Status")).getByText("Told by you")).toBeTruthy();
    // Focus on the next step's button, not lost with the confirmation.
    await waitFor(() =>
      expect(document.activeElement?.textContent).toBe(
        "Mark as awaiting reply",
      ),
    );
    expect(screen.getByText("Reply expected")).toBeTruthy();
    expect(offered()).toEqual(["Mark as awaiting reply"]);

    await user.click(
      screen.getByRole("button", { name: "Mark as awaiting reply" }),
    );
    await waitFor(() => expect(current()).toBe("Waiting for a reply"));
    await user.click(screen.getByRole("button", { name: "Reply received" }));
    await waitFor(() => expect(current()).toBe("Answered"));
    expect(offered()).toEqual([]);
    // Answered, the fields are what the user sent: read-only.
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(screen.queryByRole("textbox")).toBeNull();

    expect(commands).toEqual(
      ["ready", "submitted", "awaiting", "answered"].map((status) => [
        "advance_draft_status",
        { draft_id: example.id, status },
      ]),
    );
    expect(await violations(container)).toEqual([]);
  });

  it("cancels the submission without sending anything", async () => {
    const user = userEvent.setup();
    const commands = serve(withStatus(example, "ready"));
    renderIn("en", <Draft id={example.id} />);
    await title();
    await user.click(screen.getByRole("button", { name: "I've submitted it" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(commands).toEqual([]);
    expect(document.activeElement?.textContent).toBe("I've submitted it");
    expect(offered()).toEqual(["Back to editing", "I've submitted it"]);
  });

  it("returns a ready draft to drafting when a field is edited, sending only the changed field", async () => {
    const user = userEvent.setup();
    const commands = serve(withStatus(example, "ready"));
    renderIn("en", <Draft id={example.id} />);
    await title();
    expect(screen.getByText(/returns the draft to Draft/)).toBeTruthy();
    const save = screen.getByRole("button", { name: "Save" });
    expect(save.hasAttribute("disabled")).toBe(true);
    const ownWords = screen.getByRole("textbox", { name: "In your own words" });
    await user.clear(ownWords);
    await user.type(ownWords, "TEST new words");
    await user.click(save);
    await waitFor(() => expect(current()).toBe("Draft"));
    expect(commands).toEqual([
      [
        "update_draft_fields",
        { draft_id: example.id, fields: { own_words: "TEST new words" } },
      ],
    ]);
    expect(offered()).toEqual(["Mark as ready"]);
  });

  it("edits a drafted field's text in place of its claims", async () => {
    const user = userEvent.setup();
    serve();
    renderIn("en", <Draft id={example.id} />);
    await title();
    await user.click(screen.getByRole("button", { name: "Edit: Grounds" }));
    const grounds = screen.getByRole("textbox", { name: "Grounds (required)" });
    expect((grounds as HTMLTextAreaElement).value).toBe(
      "TEST rendered grounds",
    );
    expect(screen.queryByText(/Päätöksessä tuloiksi/)).toBeNull();
  });

  it("shows the drafter running, and its 501 as unavailable", async () => {
    const user = userEvent.setup();
    serve({ ...example, text_status: "preparing", body: null });
    const { unmount } = renderIn("en", <Draft id={example.id} />);
    await title();
    expect(screen.getByRole("status").textContent).toBe("Writing the text…");
    unmount();

    serve({ ...example, text_status: "none", body: null });
    const { container } = renderIn("en", <Draft id={example.id} />);
    await title();
    const write = screen.getByRole("button", { name: "Write the text" });
    await user.click(write);
    await screen.findByText("This isn't available yet.");
    expect(write.hasAttribute("disabled")).toBe(true);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(await violations(container)).toEqual([]);
  });

  it("shows the export's and discard's 501 as unavailable, not as an error", async () => {
    const user = userEvent.setup();
    const commands = serve();
    renderIn("en", <Draft id={example.id} />);
    await title();
    const pdf = within(section("Download")).getByRole("button", {
      name: "PDF",
    });
    await user.click(pdf);
    await within(section("Download")).findByText("This isn't available yet.");
    expect(pdf.hasAttribute("disabled")).toBe(true);

    await user.click(screen.getByRole("button", { name: "Discard draft" }));
    await user.click(screen.getByRole("button", { name: "Yes, discard" }));
    await waitFor(() =>
      expect(screen.getAllByText("This isn't available yet.")).toHaveLength(2),
    );
    expect(commands).toEqual([["discard_draft", { draft_id: example.id }]]);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(push).not.toHaveBeenCalled();
  });

  it("points to the DOCX when the PDF can't show some of the letter's characters", async () => {
    serve({ ...example, pdf_missing_characters: ["漢", "字"] });
    const { container } = renderIn("en", <Draft id={example.id} />);
    await title();

    const note = within(section("Download")).getByRole("note");
    expect(note.textContent).toBe(
      "The PDF can't show these characters of the letter: 漢 字. Download the Word file (DOCX) instead, which shows them all.",
    );
    const pdf = within(section("Download")).getByRole("button", {
      name: "PDF",
    });
    expect(pdf).toHaveProperty("disabled", false);
    expect(pdf.getAttribute("aria-describedby")).toBe(note.id);
    expect(
      within(section("Download"))
        .getByRole("button", { name: "Word (DOCX)" })
        .hasAttribute("aria-describedby"),
    ).toBe(false);
    expect(await violations(container)).toEqual([]);
  });

  it("names a single missing character in the singular", async () => {
    serve({ ...example, pdf_missing_characters: ["漢"] });
    renderIn("fi", <Draft id={example.id} />);
    await screen.findByRole("heading", { level: 1 });

    expect(screen.getByRole("note").textContent).toBe(
      "PDF ei näytä tätä kirjeen merkkiä: 漢. Lataa sen sijaan Word-tiedosto (DOCX), joka näyttää kaikki merkit.",
    );
  });

  it("says nothing of characters while the PDF shows them all", async () => {
    serve();
    renderIn("en", <Draft id={example.id} />);
    await title();

    expect(within(section("Download")).queryByRole("note")).toBeNull();
  });

  it("downloads the export under the API's file name", async () => {
    const user = userEvent.setup();
    serve(example, {
      exported: new Response("TEST", {
        headers: {
          "content-type": "application/pdf",
          "content-disposition":
            'attachment; filename="reconsideration_request-2026-10-05.pdf"',
        },
      }),
    });
    URL.createObjectURL = vi.fn(() => "blob:test");
    URL.revokeObjectURL = vi.fn();
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        expect(this.download).toBe("reconsideration_request-2026-10-05.pdf");
      });
    renderIn("en", <Draft id={example.id} />);
    await title();
    await user.click(screen.getByRole("button", { name: "PDF" }));
    await waitFor(() => expect(click).toHaveBeenCalledOnce());
  });

  it("waits for the catalog's spec, and says when it can't be loaded", async () => {
    serve();
    const draftOnly = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (request) =>
      new URL(request.url).pathname === "/api/v1/catalog"
        ? Response.json({ detail: "api_unavailable" }, { status: 502 })
        : draftOnly(request),
    );
    renderIn("en", <Draft id={example.id} />);
    expect((await screen.findByRole("alert")).textContent).toMatch(
      /can't be reached/,
    );
    expect(screen.queryByRole("textbox")).toBeNull();
  });

  it("says there is nothing to fill while the type has no spec", async () => {
    serve({
      ...example,
      type: "decision_grounds_request",
      spec_version: null,
      field_details: [],
      fields: {},
    });
    renderIn("en", <Draft id={example.id} />);
    await screen.findByRole("heading", {
      level: 1,
      name: "Request for the grounds of a decision",
    });
    expect(
      screen.getByText("This draft has no details to fill in yet."),
    ).toBeTruthy();
  });

  it("lists the spec's fields while the view has only the stored ones, untyped (until 7.14)", async () => {
    const user = userEvent.setup();
    const commands = serve({
      ...example,
      spec_version: null,
      fields: { own_words: "TEST omin sanoin" },
      field_details: [
        {
          name: "own_words",
          kind: null,
          text: "TEST omin sanoin",
          value: null,
          claims: [],
          user_edited: false,
        },
      ],
    });
    const { container } = renderIn("en", <Draft id={example.id} />);
    await title();
    const fields = section("Details");
    // In the spec's order, typed by it; the slot without a value is left out.
    expect(
      within(fields)
        .getAllByRole("textbox")
        .map((box) => box.getAttribute("maxlength")),
    ).toEqual(["1500", "6000", "6000", "1000"]);
    expect(within(fields).queryByText("Date of the decision")).toBeNull();
    expect(
      (
        within(fields).getByRole("textbox", {
          name: "In your own words",
        }) as HTMLTextAreaElement
      ).value,
    ).toBe("TEST omin sanoin");
    await user.type(
      within(fields).getByRole("textbox", { name: "Demand (required)" }),
      "TEST",
    );
    await user.click(within(fields).getByRole("button", { name: "Save" }));
    expect(commands).toContainEqual([
      "update_draft_fields",
      { draft_id: example.id, fields: { demand: "TEST" } },
    ]);
    expect(await violations(container)).toEqual([]);
  });

  it.each<[string, string[], string, string]>([
    [
      "too_long",
      ["own_words"],
      "In your own words",
      "A text is too long. Shorten it and try again.",
    ],
    [
      "unknown_code",
      ["recipient"],
      "Recipient (required)",
      "That choice isn't offered. Pick another one.",
    ],
    [
      "agent_choice_only",
      ["own_words"],
      "In your own words",
      "Only choices can be set here.",
    ],
    [
      "string_too_long",
      ["own_words"],
      "In your own words",
      "Check the details and try again.",
    ],
  ])("shows a %s refusal at its field", async (type, at, label, message) => {
    const user = userEvent.setup();
    serve(example, { refused: [{ loc: ["body", "fields", ...at], type }] });
    const { container } = renderIn("en", <Draft id={example.id} />);
    await title();
    const fields = section("Details");
    await user.type(
      within(fields).getByRole("textbox", { name: "In your own words" }),
      " TEST",
    );
    await user.click(within(fields).getByRole("button", { name: "Save" }));
    const input = await within(fields).findByRole(
      label.startsWith("Recipient") ? "combobox" : "textbox",
      {
        name: label,
        description: new RegExp(message.replace(/[.?]/g, "\\$&")),
      },
    );
    expect(input.getAttribute("aria-invalid")).toBe("true");
    // Announced above the form as a summary, since the message itself is at the field.
    expect(within(fields).getByRole("alert").textContent).toBe(
      "Check the details and try again.",
    );
    expect(await violations(container)).toEqual([]);
  });

  it("shows a slot's refusal at the slot", async () => {
    const user = userEvent.setup();
    serve(example, {
      refused: [
        { loc: ["body", "fields", "decision_date"], type: "slot_field" },
      ],
    });
    renderIn("en", <Draft id={example.id} />);
    await title();
    const fields = section("Details");
    await user.type(
      within(fields).getByRole("textbox", { name: "In your own words" }),
      " TEST",
    );
    await user.click(within(fields).getByRole("button", { name: "Save" }));
    // At the slot, not above the form, which has the summary.
    const message = await within(fields).findByText(
      "This detail comes from the decision and can't be edited.",
    );
    expect(message.previousElementSibling?.textContent).toBe(
      "September 28, 2026From a document",
    );
    expect(within(fields).getByRole("alert").textContent).toBe(
      "Check the details and try again.",
    );
  });

  it("shows a refusal without problems above the form", async () => {
    const user = userEvent.setup();
    serve();
    const served = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (request) =>
      new URL(request.url).pathname.endsWith("/update_draft_fields")
        ? Response.json({ detail: "invalid_transition" }, { status: 409 })
        : served(request),
    );
    renderIn("en", <Draft id={example.id} />);
    await title();
    const fields = section("Details");
    await user.type(
      within(fields).getByRole("textbox", { name: "In your own words" }),
      " TEST",
    );
    await user.click(within(fields).getByRole("button", { name: "Save" }));
    expect((await within(fields).findByRole("alert")).textContent).toBe(
      "This can no longer be done. Refresh the view.",
    );
  });

  it.each<[string, string[], string]>([
    [
      "unknown_field",
      ["fields"],
      "This draft has no such detail. Refresh the view.",
    ],
    [
      "total_too_long",
      ["fields"],
      "The texts are too long together (at most 20,000 characters). Shorten them and try again.",
    ],
    ["no_spec", ["fields"], "This kind of draft can't be started yet."],
    [
      "outdated_draft",
      ["draft_id"],
      "This draft no longer matches its decision and can't be edited. Start a new one.",
    ],
  ])("shows a %s refusal above the form", async (type, at, message) => {
    const user = userEvent.setup();
    serve(example, { refused: [{ loc: ["body", ...at], type }] });
    const { container } = renderIn("en", <Draft id={example.id} />);
    await title();
    const fields = section("Details");
    await user.type(
      within(fields).getByRole("textbox", { name: "In your own words" }),
      " TEST",
    );
    await user.click(within(fields).getByRole("button", { name: "Save" }));
    const alert = await within(fields).findByRole("alert");
    expect(alert.textContent).toBe(message);
    // Above the form's first field.
    expect(
      alert.compareDocumentPosition(
        within(fields).getByText("Date of the decision"),
      ) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(await violations(container)).toEqual([]);
  });

  it("shows every problem of one refusal, in Swedish too", async () => {
    const user = userEvent.setup();
    serve(example, {
      refused: [
        { loc: ["body", "fields", "own_words"], type: "too_long" },
        { loc: ["body", "fields"], type: "total_too_long" },
      ],
    });
    renderIn("sv", <Draft id={example.id} />);
    const fields = await screen.findByRole("region", { name: /^Uppgifter/ });
    await user.type(
      within(fields).getByRole("textbox", { name: "Med egna ord" }),
      " TEST",
    );
    await user.click(within(fields).getByRole("button", { name: "Spara" }));
    expect(
      await within(fields).findByText(
        "En text är för lång. Korta den och försök igen.",
      ),
    ).toBeTruthy();
    expect(
      [...within(fields).getByRole("alert").children].map((p) => p.textContent),
    ).toEqual([
      "Texterna är för långa tillsammans (högst 20 000 tecken). Korta dem och försök igen.",
      "Kontrollera uppgifterna och försök igen.",
    ]);
  });

  it("clears a choice with an empty text, and says the total limit", async () => {
    const user = userEvent.setup();
    const commands = serve();
    renderIn("en", <Draft id={example.id} />);
    await title();
    const fields = section("Details");
    expect(
      within(fields).getByText(
        "All texts together can be up to 20,000 characters.",
      ),
    ).toBeTruthy();
    await user.selectOptions(
      within(fields).getByRole("combobox", { name: "Recipient (required)" }),
      "",
    );
    await user.click(within(fields).getByRole("button", { name: "Save" }));
    expect(commands).toEqual([
      [
        "update_draft_fields",
        { draft_id: example.id, fields: { recipient: "" } },
      ],
    ]);
  });

  it("shows the letter as the API renders it after a save", async () => {
    const user = userEvent.setup();
    serve();
    const served = fetchMock.getMockImplementation()!;
    let saved = false;
    fetchMock.mockImplementation(async (request) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/update_draft_fields")) saved = true;
      if (saved && url.pathname === `/api/v1/drafts/${example.id}`)
        return Response.json({
          ...example,
          body: "TEST letter rendered again",
        });
      return served(request);
    });
    renderIn("en", <Draft id={example.id} />);
    await title();
    await user.type(
      within(section("Details")).getByRole("textbox", {
        name: "In your own words",
      }),
      " TEST",
    );
    await user.click(
      within(section("Details")).getByRole("button", { name: "Save" }),
    );
    expect(
      await within(section("Letter")).findByText("TEST letter rendered again"),
    ).toBeTruthy();
  });

  it("discards from the view's actions and goes back to the drafts, without loading it again", async () => {
    const user = userEvent.setup();
    const commands = serve(example, { discards: true });
    renderIn("en", <Draft id={example.id} />);
    await title();
    const loads = () =>
      fetchMock.mock.calls.filter(
        ([request]) =>
          new URL(request.url).pathname === `/api/v1/drafts/${example.id}`,
      ).length;
    const before = loads();
    await user.click(screen.getByRole("button", { name: "Discard draft" }));
    await user.click(screen.getByRole("button", { name: "Yes, discard" }));
    await waitFor(() => expect(push).toHaveBeenCalledWith("/drafts"));
    expect(commands).toEqual([["discard_draft", { draft_id: example.id }]]);
    expect(loads()).toBe(before);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the status as a stepper, the current step marked, and the cards with their heads", async () => {
    serve(withStatus(example, "submitted"));
    const { container } = renderIn("en", <Draft id={example.id} />);
    await title();
    const steps = within(
      screen.getByRole("list", { name: "Steps" }),
    ).getAllByRole("listitem");
    expect(
      steps.map((step) =>
        step
          .querySelector('[data-slot="step-circle"]')
          ?.getAttribute("data-state"),
      ),
    ).toEqual(["done", "done", "next", "later", "later"]);
    expect(steps.map((step) => step.getAttribute("aria-current"))).toEqual([
      null,
      null,
      "step",
      null,
      null,
    ]);
    // The state in words beside the circle: done and current, the later ones without.
    expect(
      steps.map((step) => {
        const chip = step.querySelector('[data-slot="status-chip"]');
        return chip && [chip.textContent, chip.getAttribute("data-tone")];
      }),
    ).toEqual([
      ["Done", "success"],
      ["Done", "success"],
      ["Current", "info"],
      null,
      null,
    ]);
    // The current status as a chip in the Status card's head, outside its heading.
    const status = section("Status");
    expect(status.getAttribute("data-slot")).toBe("card");
    const head = status.querySelector('[data-slot="card-head"]')!;
    const chip = head.querySelector('[data-slot="status-chip"]');
    expect([chip?.textContent, chip?.getAttribute("data-tone")]).toEqual([
      "Submitted",
      "success",
    ]);
    for (const name of ["Details", "Letter", "Status", "Download"])
      expect(
        within(section(name)).getByRole("heading", { level: 2, name }),
      ).toBeTruthy();
    expect(
      [section("Details"), section("Letter"), section("Download")].map((card) =>
        card.getAttribute("data-slot"),
      ),
    ).toEqual(["card", "card", "card"]);
    expect(await violations(container)).toEqual([]);
  });

  it("offers no discard when the view lists none, and never a discarded step", async () => {
    serve(withStatus(example, "submitted"));
    renderIn("en", <Draft id={example.id} />);
    await title();
    expect(screen.queryByRole("button", { name: "Discard draft" })).toBeNull();
    expect(
      within(screen.getByRole("list", { name: "Steps" }))
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).not.toContain("Discarded");
  });

  it("renders in Finnish", async () => {
    serve();
    const { container } = renderIn("fi", <Draft id={example.id} />);
    await screen.findByRole("heading", { level: 1, name: "Oikaisuvaatimus" });
    expect(
      screen.getByRole("button", { name: "Merkitse valmiiksi" }),
    ).toBeTruthy();
    expect(screen.getByText("Omin sanoin")).toBeTruthy();
    expect(await violations(container)).toEqual([]);
  });
  describe("on the drafter's recorded responses", () => {
    it("shows the text being written", async () => {
      serve(recordedPreparing, { types: appealTypes });
      renderIn("en", <Draft id={recordedPreparing.id} />);
      await screen.findByRole("heading", { level: 1, name: "Appeal" });
      expect(within(section("Letter")).getByRole("status").textContent).toBe(
        "Writing the text…",
      );
      expect(
        screen.queryByRole("button", { name: "Write the text" }),
      ).toBeNull();
    });

    it("shows the drafted fields' claims and the letter, each count of days once", async () => {
      serve(recordedDrafted, { types: appealTypes });
      const { container } = renderIn("fi", <Draft id={recordedDrafted.id} />);
      await screen.findByRole("heading", { level: 1 });
      const fields = section("Tiedot");
      // The model writes the word after the count in its case; the slot goes bare, its origin
      // on it.
      expect(fields.textContent?.replace(/\s+/g, " ")).toMatch(
        /viimeistään 30 päivänä sen päivän jälkeen/,
      );
      expect(
        within(fields).getByRole("button", { name: "30 (Asiakirjasta)" }),
      ).toBeTruthy();
      expect(container.textContent).not.toMatch(/päivää päivä/);
      expect(
        within(fields).getAllByRole("button", { name: "938/2014 34 §" }),
      ).toHaveLength(1);
      const letter = section("Kirje");
      expect(letter.textContent).toContain(
        "viimeistään 30 päivänä sen päivän jälkeen",
      );
      expect(letter.textContent).toContain(
        "TEST Tulot on arvioitu liian suuriksi.",
      );
      expect(within(letter).queryByRole("status")).toBeNull();
      expect(screen.queryByText(/jätettiin pois/)).toBeNull();
      expect(await violations(container)).toEqual([]);
    });

    // Found in the browser (A.2): the button left the page and focus fell to the body.
    it("offers the text again when it failed, keeping focus on the letter's heading", async () => {
      const commands = serve(recordedFailed, {
        types: appealTypes,
        writes: { ...recordedFailed, text_status: "preparing" },
      });
      renderIn("sv", <Draft id={recordedFailed.id} />);
      await screen.findByRole("heading", { level: 1 });
      const letter = section("Brev");
      await within(letter).findByText(/kunde inte skrivas/);
      await userEvent.click(
        within(letter).getByRole("button", { name: /Skriv texten/ }),
      );
      expect(commands).toEqual([
        ["generate_draft_text", { draft_id: recordedFailed.id }],
      ]);
      await within(letter).findByText("Texten skrivs…");
      await waitFor(() =>
        expect(document.activeElement).toBe(
          within(letter).getByRole("heading", { name: "Brev" }),
        ),
      );
    });
  });
});
