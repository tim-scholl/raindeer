import { readFileSync } from "node:fs";
import { join } from "node:path";

import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { sectionVersion } from "@/components/objects/fixtures";
import type { components } from "@/lib/api/schema";
import { expectOnlyValues, renderIn, violations } from "@/test-utils";

import { Decision } from "./decision";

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

// Aleksi's seeded housing allowance decision on the demo clock, its found deadline untracked.
const seeded = read<S["DecisionDetail"]>("decision-seeded.json");
const ready = read<S["ExplanationView"]>("explanation-ready.json");
const none = read<S["ExplanationView"]>("explanation-none.json");
// The explainer on the dev stack (task A.2): Aleksi's September decision explained in Finnish,
// preparing then ready, and in Swedish failed with the gateway down.
const recordedPreparing = read<S["ExplanationView"]>(
  "explanation-preparing.json",
);
const recorded = read<S["ExplanationView"]>("explanation-recorded.json");
const recordedFailed = read<S["ExplanationView"]>("explanation-failed.json");
const spec = read<S["DraftSpecView"]>("draft-spec.json");
const [deadline] = seeded.deadlines as [S["DeadlineEntry"]];
const deadlineId = deadline.id;

// The served reconsideration spec (task 7.9): decisions on toimeentulotuki with that route; and
// a spec without an appeal route, which a draft started without a type never gets (8.15a).
const catalog = {
  draft_types: [
    {
      code: "change_report",
      spec: {
        ...spec,
        sources: [
          {
            ...spec.sources[0],
            appeal_type: null,
            benefits: ["housing_allowance"],
          },
        ],
      },
    },
    { code: "reconsideration_request", spec },
  ],
} as unknown as S["CatalogView"];
const noSpecs = {
  draft_types: [{ code: "reconsideration_request", spec: null }],
} as unknown as S["CatalogView"];
// The seeded decision with what the served spec takes.
const covered: S["DecisionDetail"] = { ...seeded, benefit: "toimeentulotuki" };

const DRAFT = "0190a000-0000-7000-8000-0000000000d1";

/**
 * The decision, its explanation (a view, or a status the route answers with), the catalog and
 * a section version; a command answers as the API does, after `hold` when given, and records
 * its body.
 */
function serve({
  decision = seeded,
  explanation = 501,
  drafts = catalog,
  section = sectionVersion,
  hold,
}: {
  decision?: S["DecisionDetail"];
  explanation?: S["ExplanationView"] | number | (() => S["ExplanationView"]);
  drafts?: S["CatalogView"];
  section?: typeof sectionVersion;
  hold?: Promise<void>;
} = {}) {
  const commands: [string, unknown][] = [];
  fetchMock.mockImplementation(async (request) => {
    const url = new URL(request.url);
    if (url.pathname === `/api/v1/decisions/${decision.id}`)
      return Response.json(decision);
    if (url.pathname === `/api/v1/decisions/${decision.id}/explanation`) {
      const view =
        typeof explanation === "function" ? explanation() : explanation;
      return typeof view === "number"
        ? Response.json({ detail: "not_implemented" }, { status: view })
        : Response.json(view);
    }
    if (url.pathname === "/api/v1/catalog") return Response.json(drafts);
    if (url.pathname === `/api/v1/corpus/section-versions/${section.id}`)
      return Response.json(section);
    const command = url.pathname.match(/^\/api\/v1\/commands\/(\w+)$/)?.[1];
    if (command && request.method === "POST") {
      commands.push([command, await request.json()]);
      await hold;
      return Response.json({
        event_id: "e",
        replayed: false,
        objects: [{ type: "draft", id: DRAFT, status: "drafting" }],
      });
    }
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return commands;
}

const section = (name: string) =>
  screen.getByRole("region", { name: new RegExp(`^${name}`) });

const title = () =>
  screen.findByRole("heading", {
    level: 1,
    name: "Decision on housing allowance",
  });

describe("Decision", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    push.mockReset();
  });

  it("shows every field of the seeded decision with its badge, and the deadline with Track", async () => {
    serve();
    const { container } = renderIn("en", <Decision id={seeded.id} />);
    await title();
    const fields = section("What the decision says");
    for (const label of [
      "Authority",
      "Benefit",
      "Decision date",
      "Sent",
      "Delivered",
      "Period",
      "Amount",
      "Income used",
      "Legal basis",
      "How to appeal",
    ])
      expect(within(fields).getByText(label)).toBeTruthy();
    // Nothing corrected: every field is the document's, said once above the rows, the badge
    // opening the decision's origin.
    expect(
      within(fields).getByText("Where these values come from:"),
    ).toBeTruthy();
    expect(
      within(fields).getAllByRole("button", { name: /^From a document/ }),
    ).toHaveLength(1);
    expect(within(fields).queryByText("Corrected by you")).toBeNull();

    const appeal = section("If you disagree");
    expect(
      within(appeal).getByRole("heading", { name: "Reconsideration request" }),
    ).toBeTruthy();
    expect(
      within(appeal).getByRole("button", { name: "Track deadline" }),
    ).toBeTruthy();
    expect(
      within(appeal).getByRole("button", { name: /^Calculated/ }),
    ).toBeTruthy();
    expect(
      within(section("Original document"))
        .getByRole("link", { name: "Open the document" })
        .getAttribute("href"),
    ).toBe(`/documents/${seeded.document_id}`);

    expectOnlyValues(container, [
      // The key values: the amount (also a row), the period, the days left to disagree.
      "Sep 1, 2026 – Apr 30, 2027",
      "18 days left",
      "September 15, 2026",
      "September 16, 2026",
      "September 1, 2026 – April 30, 2027",
      "€412.00",
      "€1,650.00 a month",
      "Laki yleisestä asumistuesta (938/2014) 17 §",
      "Laki yleisestä asumistuesta (938/2014) 22 §",
      "Kela, PL 10, 00056 KELA",
      "30 days",
      "Oct 23",
      "October 23, 2026",
      "in 18 days",
    ]);
    expect(await violations(container)).toEqual([]);
  });

  it("tracks the deadline", async () => {
    const commands = serve();
    renderIn("en", <Decision id={seeded.id} />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Track deadline" }),
    );
    expect(commands).toEqual([
      ["track_deadline", { deadline_id: deadline.id }],
    ]);
  });

  // The Aleksi story's chat step (task A.3): the chat agent's `track_deadline` call is recorded
  // as a proposal (ADR-0008) and named among the answer's objects (test_phase7_flow.py); the
  // user's Accept tracks the deadline, and the page shows it without a reload.
  it("tracks the deadline when the chat's proposal is accepted", async () => {
    const FINDING = "0190a000-0000-7000-8000-0000000000f1";
    const proposal: S["FindingItem"] = {
      id: FINDING,
      kind: "agent_proposal",
      severity: "info",
      payload: {
        kind: "agent_proposal",
        agent: "chat",
        command: "track_deadline",
      },
      title: null,
      body: null,
      related_objects: [],
      created_at: "2026-10-05T07:00:00Z",
      actions: ["accept_finding", "dismiss_finding"],
      actions_on: { type: "finding", id: FINDING },
    };
    const tracked: S["DecisionDetail"] = {
      ...seeded,
      deadlines: [
        {
          ...deadline,
          status: "tracked",
          next_reminder_at: "2026-10-16T06:00:00Z",
          actions: ["complete_deadline", "dismiss_deadline"],
        },
      ],
    };
    const stream = [
      { type: "start", messageId: "0190a000-0000-7000-8000-0000000000c2" },
      {
        type: "data-user-message",
        id: "user-message",
        data: {
          message_id: "0190a000-0000-7000-8000-0000000000c1",
          thread_id: "0190a000-0000-7000-8000-0000000000c0",
        },
        transient: true,
      },
      {
        type: "data-answer",
        id: "answer",
        data: {
          kind: "answer",
          claims: [],
          removed_claims: 0,
          referral: null,
          objects: [
            { type: "deadline", id: deadline.id },
            { type: "finding", id: FINDING },
          ],
        },
      },
      { type: "finish" },
    ];
    let accepted = false;
    const commands: [string, unknown][] = [];
    const served = vi.fn<(path: string) => void>();
    // The chat transport calls fetch with a URL string, openapi-fetch with a Request.
    const handle = async (input: Request | string): Promise<Response> => {
      if (typeof input === "string") {
        served(input);
        return new Response(
          stream.map((part) => `data: ${JSON.stringify(part)}\n\n`).join("") +
            "data: [DONE]\n\n",
          {
            headers: {
              "content-type": "text/event-stream",
              "x-vercel-ai-ui-message-stream": "v1",
            },
          },
        );
      }
      const url = new URL(input.url);
      served(url.pathname);
      if (url.pathname === `/api/v1/decisions/${seeded.id}`)
        return Response.json(accepted ? tracked : seeded);
      if (url.pathname === "/api/v1/now")
        return Response.json({ findings: accepted ? [] : [proposal] });
      if (url.pathname === "/api/v1/catalog") return Response.json(catalog);
      if (url.pathname === "/api/v1/commands/accept_finding") {
        commands.push(["accept_finding", await input.json()]);
        accepted = true;
        return Response.json({
          event_id: "e",
          replayed: false,
          objects: [
            { type: "finding", id: FINDING, status: "accepted" },
            { type: "deadline", id: deadline.id, status: "tracked" },
          ],
        });
      }
      return Response.json({ detail: "not_implemented" }, { status: 501 });
    };
    fetchMock.mockImplementation(
      handle as (request: Request) => Promise<Response>,
    );
    renderIn("en", <Decision id={seeded.id} />);
    const appeal = await vi.waitFor(() => section("If you disagree"));
    expect(within(appeal).getByText("Found, not tracked")).toBeTruthy();

    // The panel mounts once its threads have loaded, a request of its own (task 10.4: under the
    // whole suite's load the decision could arrive first).
    const panel = await screen.findByRole("complementary");
    const user = userEvent.setup();
    await user.type(
      within(panel).getByRole("textbox"),
      "TEST Can you track my appeal deadline?",
    );
    await user.click(within(panel).getByRole("button", { name: "Ask" }));
    await within(panel).findByRole("heading", {
      name: "A suggested change to your file",
    });
    // A proposal runs nothing until the user accepts it (AGENTS.md rule 3).
    expect(commands).toEqual([]);
    const decisionReads = () =>
      served.mock.calls.filter(([path]) =>
        path.startsWith("/api/v1/decisions/"),
      ).length;
    const before = decisionReads();

    await user.click(within(panel).getByRole("button", { name: "Accept" }));

    expect(await within(appeal).findByText("Tracked")).toBeTruthy();
    expect(within(appeal).queryByText("Found, not tracked")).toBeNull();
    expect(commands).toEqual([["accept_finding", { finding_id: FINDING }]]);
    // Refetched in place: the decision read again, the answer still in the chat.
    expect(decisionReads()).toBeGreaterThan(before);
    expect(
      within(panel).getByRole("heading", { name: "Mentioned in this answer" }),
    ).toBeTruthy();
    expect(
      await within(panel).findByText("Accepted: the deadline is now tracked."),
    ).toBeTruthy();
  });

  it("marks a corrected field as the user's", async () => {
    serve({
      // As the API gives a corrected value: its provenance is the user.
      decision: {
        ...seeded,
        corrected_fields: ["amount", "authority"],
        amount: { ...seeded.amount!, provenance: "user" },
      },
    });
    renderIn("en", <Decision id={seeded.id} />);
    await title();
    const fields = section("What the decision says");
    // The rows that differ carry their own mark; the note names the others' origin.
    expect(
      within(fields).getAllByRole("button", { name: /^Told by you/ }),
    ).toHaveLength(2);
    expect(within(fields).getAllByText("Corrected by you")).toHaveLength(2);
    expect(
      within(fields).getByText("Where the unmarked values come from:"),
    ).toBeTruthy();
    expect(
      within(fields).getAllByRole("button", { name: /^From a document/ }),
    ).toHaveLength(1);
  });

  it("shows the amount, the period and the days left to disagree on top, each with its origin", async () => {
    serve();
    const { container } = renderIn("en", <Decision id={seeded.id} />);
    await title();
    const tiles = [...container.querySelectorAll("[data-slot=stat-tile]")];
    expect(
      tiles.map((tile) =>
        tile.querySelector("dt")?.textContent?.replace(/\s+/g, " "),
      ),
    ).toEqual(["Amount", "Period", "Reconsideration request"]);
    const [amount, period, deadline] = tiles as [
      HTMLElement,
      HTMLElement,
      HTMLElement,
    ];
    expect(amount.textContent).toContain("€412.00");
    expect(period.textContent?.replace(/\s+/g, " ")).toContain(
      "Sep 1, 2026 – Apr 30, 2027",
    );
    // The API's days remaining, as served; the tile leads while there is time.
    expect(deadline.textContent).toContain("18 days left");
    expect(deadline.textContent).toContain("By October 23, 2026");
    expect(deadline.dataset.highlighted).toBe("true");
    expect(
      within(amount).getByRole("button", { name: /^From a document/ }),
    ).toBeTruthy();
    fetchMock.mockClear();
    await userEvent.click(
      within(deadline).getByRole("button", { name: /^Calculated/ }),
    );
    await screen.findByRole("dialog", { name: "Where this comes from" });
    await vi.waitFor(() =>
      expect(
        fetchMock.mock.calls.some(
          ([request]) =>
            new URL(request.url).pathname ===
            `/api/v1/provenance/deadline/${deadlineId}`,
        ),
      ).toBe(true),
    );
  });

  it.each<[string, Partial<S["DeadlineEntry"]>, string, boolean]>([
    [
      "due today",
      { due: { ...deadline.due, days_remaining: 0 } },
      "Today",
      true,
    ],
    [
      "missed",
      { status: "missed", due: { ...deadline.due, days_remaining: -2 } },
      "Passed",
      false,
    ],
    // Past its day but not marked missed: the API's days, not a status of its own.
    [
      "past its day",
      { status: "tracked", due: { ...deadline.due, days_remaining: -2 } },
      "2 days ago",
      false,
    ],
    ["done", { status: "done" }, "Done", false],
  ])(
    "says when the time to disagree is %s",
    async (_, change, shown, leads) => {
      serve({
        decision: { ...seeded, deadlines: [{ ...deadline, ...change }] },
      });
      const { container } = renderIn("en", <Decision id={seeded.id} />);
      await title();
      const tile = [
        ...container.querySelectorAll<HTMLElement>("[data-slot=stat-tile]"),
      ].at(-1)!;
      expect(tile.querySelector("dd")?.textContent).toBe(shown);
      expect(tile.dataset.highlighted === "true").toBe(leads);
    },
  );

  it("leaves out a key value the decision doesn't have, and the strip without any", async () => {
    serve({
      decision: {
        ...seeded,
        amount: null,
        deadlines: [{ ...deadline, status: "dismissed" }],
      },
    });
    const { container, unmount } = renderIn("en", <Decision id={seeded.id} />);
    await title();
    expect(
      [...container.querySelectorAll("[data-slot=stat-tile] dt")].map(
        (label) => label.textContent,
      ),
    ).toEqual(["Period"]);
    unmount();

    serve({
      decision: { ...seeded, amount: null, period: null, deadlines: [] },
    });
    const second = renderIn("en", <Decision id={seeded.id} />);
    await title();
    expect(
      second.container.querySelectorAll("[data-slot=stat-tile]"),
    ).toHaveLength(0);
  });

  it("starts one draft from the decision, its type and language left to the server, and opens it", async () => {
    let release!: () => void;
    const commands = serve({
      decision: covered,
      hold: new Promise((resolve) => (release = resolve)),
    });
    renderIn("en", <Decision id={seeded.id} />);
    const draft = await screen.findByRole("button", { name: "Draft request" });
    await vi.waitFor(() => expect(draft.hasAttribute("disabled")).toBe(false));

    const user = userEvent.setup();
    await user.click(draft);
    await user.click(draft);
    release();

    await vi.waitFor(() =>
      expect(push).toHaveBeenCalledWith(`/drafts/${DRAFT}`),
    );
    expect(commands).toEqual([
      ["create_draft", { source_object: { type: "decision", id: seeded.id } }],
    ]);
    const keys = fetchMock.mock.calls
      .map(([request]) => request)
      .filter((request) => request.method === "POST")
      .map((request) => request.headers.get("idempotency-key"));
    expect(keys).toHaveLength(1);
  });

  it("offers no draft when the catalog has no type for the decision's appeal route", async () => {
    serve({ drafts: noSpecs });
    renderIn("en", <Decision id={seeded.id} />);
    await screen.findByText("No draft can be started from this decision.");
    expect(
      screen
        .getByRole("button", { name: "Draft request" })
        .hasAttribute("disabled"),
    ).toBe(true);
  });

  it("says the draft is unavailable when the catalog doesn't load", async () => {
    serve();
    const served = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (request) =>
      new URL(request.url).pathname === "/api/v1/catalog"
        ? Response.json({ detail: "unknown" }, { status: 500 })
        : served(request),
    );
    renderIn("en", <Decision id={seeded.id} />);
    await screen.findByText("Drafting this request isn't available yet.");
  });

  it.each<[string, Partial<S["DecisionDetail"]>]>([
    ["another appeal route", { appeal: { ...seeded.appeal!, type: "appeal" } }],
    ["a benefit the spec doesn't take", { benefit: "housing_allowance" }],
    ["a decision not in force", { status: "proposed" }],
    ["a dismissed decision", { status: "dismissed" }],
  ])("offers no draft for %s", async (_, change) => {
    serve({ decision: { ...covered, ...change } });
    renderIn("en", <Decision id={seeded.id} />);
    await screen.findByText("No draft can be started from this decision.");
  });

  it("offers the draft for a superseded decision", async () => {
    serve({ decision: { ...covered, status: "superseded" } });
    renderIn("en", <Decision id={seeded.id} />);
    const draft = await screen.findByRole("button", { name: "Draft request" });
    await vi.waitFor(() => expect(draft.hasAttribute("disabled")).toBe(false));
  });

  it("shows the refusal's type as its message", async () => {
    serve({ decision: covered });
    const served = fetchMock.getMockImplementation()!;
    fetchMock.mockImplementation(async (request) =>
      request.method === "POST"
        ? Response.json(
            {
              detail: [
                { loc: ["body", "source_object"], type: "not_in_force" },
              ],
            },
            { status: 422 },
          )
        : served(request),
    );
    renderIn("en", <Decision id={seeded.id} />);
    const draft = await screen.findByRole("button", { name: "Draft request" });
    await vi.waitFor(() => expect(draft.hasAttribute("disabled")).toBe(false));
    await userEvent.setup().click(draft);
    expect((await screen.findByRole("alert")).textContent).toBe(
      "This decision is no longer in force.",
    );
  });

  it("shows an empty explanation area while the route answers 501", async () => {
    serve({ explanation: 501 });
    const { container } = renderIn("en", <Decision id={seeded.id} />);
    await title();
    const area = section("What this means");
    await vi.waitFor(() =>
      expect(area.querySelector("[data-explanation=unavailable]")).toBeTruthy(),
    );
    // Only the heading: nothing that reads as an explanation.
    expect(area.textContent).toBe("What this means");
    expect(await violations(container)).toEqual([]);
  });

  it("renders the ready explanation with its modes", async () => {
    serve({ explanation: ready });
    const { container } = renderIn("en", <Decision id={seeded.id} />);
    const area = await screen.findByRole("region", { name: "What this means" });
    await within(area).findByText(/Kela myönsi sinulle/);
    expect(within(area).getByText(/Tuen määrään vaikuttavat/)).toBeTruthy();
    expect(
      within(area).getByText(
        "1 statement was left out because the source couldn't be checked.",
      ),
    ).toBeTruthy();

    const easy = within(area).getByRole("radio", { name: "Easy language" });
    await userEvent.click(easy);
    expect(easy.getAttribute("aria-checked")).toBe("true");
    expect(within(area).getByText(/Saat asumistukea/)).toBeTruthy();
    expect(within(area).queryByText(/Tuen määrään vaikuttavat/)).toBeNull();
    expect(within(area).queryByText(/left out/)).toBeNull();
    expect(await violations(container)).toEqual([]);
  });

  it("renders the recorded explanation, a count of days once, and its legal citation's day", async () => {
    const modes = recorded.modes!;
    const [cited] = modes.legal_detail.claims[0].citations as [
      S["LegalCitationView"],
    ];
    serve({
      explanation: recorded,
      section: {
        ...sectionVersion,
        id: cited.section_version_id,
        section_key: "17",
        label: "17 §",
        heading: "Asumistuen hakeminen",
      },
    });
    const { container } = renderIn("fi", <Decision id={seeded.id} />);
    const area = await screen.findByRole("region", {
      name: "Mitä tämä tarkoittaa",
    });
    // Plain language opens with the headline, word for word: it shows once.
    expect(
      await within(area).findAllByText(
        /Kela teki asumistukea koskevan päätöksen/,
      ),
    ).toHaveLength(1);
    // The model writes "päivää" after the slot; the slot goes bare, its origin on it.
    expect(area.textContent?.replace(/\s+/g, " ")).toMatch(
      /Valitusajan pituus on 30 päivää ja/,
    );
    expect(
      within(area).getByRole("button", { name: "30 (Asiakirjasta)" }),
    ).toBeTruthy();
    expect(area.textContent).not.toMatch(/päivää päivää/);

    await userEvent.click(
      within(area).getByRole("radio", {
        name: "Oikeudelliset yksityiskohdat",
      }),
    );
    const citation = within(area).getAllByRole("button", {
      name: "938/2014 17 §",
    })[0];
    await userEvent.click(citation);
    const dialog = await screen.findByRole("dialog", {
      name: "17 §, 938/2014",
    });
    await within(dialog).findByRole("heading", {
      name: "Asumistuen hakeminen",
    });
    expect(dialog.textContent).toContain(
      "Viitattu 1. syyskuuta 2026 voimassa olleessa muodossa",
    );
    expect(await violations(container)).toEqual([]);
  });

  it("asks for the explanation in the user's locale", async () => {
    serve({ explanation: ready });
    renderIn("sv", <Decision id={seeded.id} />);
    await screen.findByRole("heading", { level: 1 });
    await vi.waitFor(() => {
      const url = fetchMock.mock.calls
        .map(([request]) => new URL(request.url))
        .find((url) => url.pathname.endsWith("/explanation"));
      expect(url?.searchParams.get("locale")).toBe("sv");
    });
  });

  it("offers the request when there is no explanation", async () => {
    let view = none;
    const commands = serve({ explanation: () => view });
    renderIn("en", <Decision id={seeded.id} />);
    await screen.findByText("This decision hasn't been explained yet.");
    view = recordedPreparing;
    await userEvent.click(
      screen.getByRole("button", { name: "Explain this decision" }),
    );
    expect(commands).toEqual([
      ["request_explanation", { decision_id: seeded.id, locale: "en" }],
    ]);
    expect(await screen.findByText("Preparing the explanation…")).toBeTruthy();
  });

  // Found in the browser (A.2): the button left the page and focus fell to the body.
  it("moves focus to the explanation's heading after the request", async () => {
    let view = none;
    serve({ explanation: () => view });
    renderIn("en", <Decision id={seeded.id} />);
    const area = await screen.findByRole("region", { name: "What this means" });
    const request = await within(area).findByRole("button", {
      name: "Explain this decision",
    });
    view = recordedPreparing;
    await userEvent.click(request);
    await within(area).findByText("Preparing the explanation…");
    // After every view's refetch, which can come after the status shows.
    await vi.waitFor(() =>
      expect(document.activeElement).toBe(
        within(area).getByRole("heading", { name: "What this means" }),
      ),
    );
  });

  it("offers the request again when the explanation failed", async () => {
    serve({ explanation: recordedFailed });
    renderIn("en", <Decision id={seeded.id} />);
    await screen.findByText("The explanation couldn't be prepared.");
    expect(
      screen.getByRole("button", { name: "Explain this decision" }),
    ).toBeTruthy();
  });

  it("opens a citation's section in the language of its text", async () => {
    serve({
      decision: {
        ...seeded,
        citations: [
          {
            id: "0190a000-0000-7000-8000-0000000000e1",
            section_version_id: sectionVersion.id,
            claim: "TEST: the appeal route",
          },
        ],
      },
    });
    renderIn("en", <Decision id={seeded.id} />);
    const sources = await screen.findByRole("region", {
      name: "Legal sources",
    });
    expect(within(sources).getByText("TEST: the appeal route")).toBeTruthy();
    await userEvent.click(
      within(sources).getByRole("button", { name: "Read the section" }),
    );
    const dialog = await screen.findByRole("dialog", {
      name: "34 §, 938/2014",
    });
    const heading = await within(dialog).findByRole("heading", {
      name: "Muutoksenhaku",
    });
    expect(heading.closest("[lang]")?.getAttribute("lang")).toBe("fi");
    expect(await violations(document.body)).toEqual([]);
  });

  it("renders in Finnish", async () => {
    serve();
    renderIn("fi", <Decision id={seeded.id} />);
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Päätös: asumistuki",
      }),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "Laadi pyyntö" })).toBeTruthy();
  });
});
