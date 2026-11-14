// The chat panel on ADR-0023's recorded streams (docs/api/examples/chat-*.sse) and threads.
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { focusManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  deadlineEntry,
  draftSummary,
  findings,
  ids,
  obligationEntry,
} from "@/components/objects/fixtures";
import type { components } from "@/lib/api/schema";
import { renderIn, violations } from "@/test-utils";

import { ChatPanel } from "./chat-panel";
import { ObjectCards } from "./object-card";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import; the chat
// transport calls it with a URL string and init, openapi-fetch with a Request.
const fetchMock = vi.hoisted(() => {
  const mock =
    vi.fn<(input: Request | string, init?: RequestInit) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

const EXAMPLES = join(import.meta.dirname, "../../../../docs/api/examples");
const example = (name: string) => readFileSync(join(EXAMPLES, name), "utf8");
const DECISION = { type: "decision", id: ids.decision } as const;
const THREAD = "019a3c10-0000-7000-8000-000000000005";
const QUESTION = "TEST Mihin mennessä voin valittaa?";

const eventStream = (body: BodyInit) =>
  new Response(body, {
    headers: {
      "content-type": "text/event-stream",
      "x-vercel-ai-ui-message-stream": "v1",
    },
  });
const recorded = (name: "answer" | "referral" | "error") => () =>
  eventStream(example(`chat-${name}.sse`));
const encode = (parts: object[]) =>
  parts.map((part) => `data: ${JSON.stringify(part)}\n\n`).join("");

/** An answer naming `objects`, framed as the recorded streams are. */
const answering = (objects: S["ObjectRef"][]) => () =>
  eventStream(
    encode([
      { type: "start", messageId: "019a3c10-0000-7000-8000-000000000007" },
      {
        type: "data-user-message",
        id: "user-message",
        data: {
          message_id: "019a3c10-0000-7000-8000-000000000006",
          thread_id: THREAD,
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
          objects,
        },
      },
      { type: "finish" },
    ]) + "data: [DONE]\n\n",
  );

/** A stream the network cuts after the question is stored. */
const cutOff = () =>
  eventStream(
    new ReadableStream({
      start(controller) {
        controller.enqueue(
          new TextEncoder().encode(
            example("chat-error.sse").split("\n\n").slice(0, 2).join("\n\n") +
              "\n\n",
          ),
        );
        controller.error(new TypeError("terminated"));
      },
    }),
  );

const notImplemented = () =>
  Response.json({ detail: "not_implemented" }, { status: 501 });

type Sent = { headers: Headers; body: Record<string, unknown> };

const stored = JSON.parse(example("chat-thread.json")) as S["ChatThreadDetail"];

/**
 * `history` is the decision's thread, served under `chat-threads.json`'s id; none answers 501.
 * `views` answers GETs by path; any other path is a 404.
 */
function serve({
  chat = [recorded("answer")],
  history,
  now = { findings: [] },
  command = 200,
  views = {},
}: {
  chat?: (() => Response)[];
  history?: S["ChatThreadDetail"];
  now?: Partial<S["NowView"]>;
  views?: Record<string, unknown>;
  // A command's status; a success resolves Now's findings, as accepting or dismissing does.
  command?: number;
} = {}) {
  const sent: Sent[] = [];
  const paths: string[] = [];
  const commands: [string, unknown][] = [];
  const state = { sent, paths, history, commands, resolved: false };
  fetchMock.mockImplementation(async (input, init) => {
    if (typeof input === "string") {
      paths.push(input);
      sent.push({
        headers: new Headers(init?.headers),
        body: JSON.parse(init?.body as string) as Record<string, unknown>,
      });
      return chat[Math.min(sent.length, chat.length) - 1]();
    }
    const url = new URL(input.url);
    paths.push(url.pathname);
    if (url.pathname === "/api/v1/chat/threads") {
      if (!state.history) return notImplemented();
      expect(url.searchParams.get("context_type")).toBe("decision");
      expect(url.searchParams.get("context_id")).toBe(ids.decision);
      return new Response(example("chat-threads.json"), {
        headers: { "content-type": "application/json" },
      });
    }
    if (url.pathname === `/api/v1/chat/threads/${THREAD}`)
      return Response.json(state.history);
    if (url.pathname === "/api/v1/now")
      return Response.json(state.resolved ? { findings: [] } : now);
    const name = url.pathname.match(/^\/api\/v1\/commands\/(\w+)$/)?.[1];
    if (name && input.method === "POST") {
      commands.push([name, await input.json()]);
      if (command !== 200)
        return Response.json({ detail: "conflict" }, { status: command });
      state.resolved = true;
      return Response.json({ event_id: "e", replayed: false, objects: [] });
    }
    if (url.pathname in views) return Response.json(views[url.pathname]);
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return state;
}

async function ask(question = QUESTION) {
  const panel = await screen.findByRole("complementary");
  const user = userEvent.setup();
  await user.type(within(panel).getByRole("textbox"), question);
  await user.click(
    within(panel).getByRole("button", { name: /^(Ask|Kysy|Fråga)$/ }),
  );
  return { panel, user };
}

describe("ChatPanel", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });

  it("renders a recorded answer's claims, citations, tool calls and object cards", async () => {
    const { sent } = serve();
    const { container } = renderIn("en", <ChatPanel context={DECISION} />);
    const { panel } = await ask();

    expect(
      await within(panel).findByText(/Voit valittaa päätöksestä/),
    ).toBeTruthy();
    // The slot's value formatted from the API's date, its origin on it and in the legend.
    expect(
      within(panel).getByRole("button", {
        name: "December 7, 2026 (Calculated)",
      }),
    ).toBeTruthy();
    expect(
      within(
        within(panel).getByRole("list", { name: "Where the values come from" }),
      ).getByText("Calculated"),
    ).toBeTruthy();
    // The section from its mark and from the answer's sources.
    expect(
      within(panel).getByRole("button", {
        name: /^Source \d: 938\/2014 34 §$/,
      }),
    ).toBeTruthy();
    expect(
      within(within(panel).getByRole("list", { name: "Sources" })).getByRole(
        "button",
        { name: "938/2014 34 §" },
      ),
    ).toBeTruthy();
    expect(within(panel).getByText("Read the decision")).toBeTruthy();
    expect(within(panel).getByText("Checked your deadlines")).toBeTruthy();
    expect(within(panel).getByText("Read a section of the law")).toBeTruthy();
    // The card is the deadline the claim cites; the decision in view has none (task A.6).
    expect(
      within(panel)
        .getByRole("link", { name: "Deadline" })
        .getAttribute("href"),
    ).toBe("/timeline");
    expect(within(panel).queryByRole("link", { name: "Decision" })).toBeNull();
    expect(
      within(panel)
        .getByRole("link", { name: "Deadline" })
        .getAttribute("href"),
    ).toBe("/timeline");
    expect(within(panel).getByText(QUESTION)).toBeTruthy();
    expect(within(panel).getByText(/Answers are generated by AI/)).toBeTruthy();

    // The object in view goes with the question; a new chat has no thread yet.
    expect(sent).toHaveLength(1);
    expect(sent[0].body).toEqual({
      context: DECISION,
      message: QUESTION,
      locale: "en",
      agent: "chat",
    });
    expect(within(panel).getByRole("log")).toBeTruthy();
    expect(await violations(container)).toEqual([]);
  });

  it("is a card with a head, its objects on cards, and asks from one bar", async () => {
    serve();
    renderIn("en", <ChatPanel context={DECISION} />);
    const { panel } = await ask();
    await within(panel).findByText(/Voit valittaa päätöksestä/);

    expect(panel.getAttribute("data-slot")).toBe("card");
    const head = panel.querySelector('[data-slot="card-head"]')!;
    expect(
      within(head as HTMLElement).getByRole("heading", { level: 2 })
        .textContent,
    ).toBe("Ask about this decision");
    expect(head.querySelector('[data-slot="icon-tile"]')).toBeTruthy();
    // The question and its button in one form, the button named by its word.
    const question = within(panel).getByRole("textbox", {
      name: "Your question",
    });
    expect(
      within(question.closest("form")!).getByRole("button", { name: "Ask" }),
    ).toBeTruthy();
    // An object the answer names: a card with its type's icon, its link and its origin.
    const card = within(panel)
      .getByRole("link", { name: "Deadline" })
      .closest<HTMLElement>('[data-slot="card"]')!;
    expect(card.querySelector('[data-slot="icon-tile"]')).toBeTruthy();
    expect(
      within(card).getByRole("button", {
        name: "Where this comes from: Deadline",
      }),
    ).toBeTruthy();
  });

  // Task A.6: each card names its object from the view its page reads.
  it("names each object a chat can show from its page's view", async () => {
    serve({
      views: {
        "/api/v1/file": {
          facts: [{ id: ids.fact, key: "household.adults" }],
        },
        "/api/v1/timeline": {
          today: "2026-10-05",
          entries: [deadlineEntry, obligationEntry],
        },
        [`/api/v1/decisions/${ids.decision}`]: {
          id: ids.decision,
          benefit: "housing_allowance",
        },
        "/api/v1/documents": {
          documents: [
            { id: ids.document, type: "kela_decision", status: "reviewed" },
          ],
        },
        "/api/v1/drafts": { drafts: [draftSummary] },
        "/api/v1/benefits": {
          benefits: [{ id: ids.earlierFact, benefit_code: "yleistuki" }],
        },
      },
    });
    const objects: S["ObjectRef"][] = [
      { type: "decision", id: ids.decision },
      { type: "document", id: ids.document },
      { type: "draft", id: ids.draft },
      { type: "deadline", id: ids.deadline },
      { type: "obligation", id: ids.obligation },
      { type: "fact", id: ids.fact },
      // Not in the file: named by its type.
      { type: "fact", id: ids.sectionVersion },
      { type: "benefit", id: ids.earlierFact },
      // No view gives a scenario's name.
      { type: "scenario", id: ids.sectionVersion },
      // Not in Now any more: a plain card.
      { type: "finding", id: ids.finding },
      // No page of its own.
      { type: "extraction", id: ids.earlierFact },
    ];
    const { container } = renderIn("en", <ObjectCards objects={objects} />);

    await waitFor(() =>
      expect(
        screen.getByRole("link", { name: "Adults in the household" }),
      ).toBeTruthy(),
    );
    await waitFor(() =>
      expect(
        screen
          .getAllByRole("link")
          .map((link) => [link.textContent, link.getAttribute("href")]),
      ).toEqual([
        ["Decision on housing allowance", `/decisions/${ids.decision}`],
        ["Kela decision", `/documents/${ids.document}`],
        ["Reconsideration request", `/drafts/${ids.draft}`],
        ["Reconsideration request", "/timeline"],
        ["Job applications", "/timeline"],
        ["Adults in the household", "/your-file"],
        ["Fact", "/your-file"],
        ["general support", "/benefits"],
        ["Scenario", "/what-if"],
        ["Finding", "/now"],
      ]),
    );
    expect(screen.getByText("Values read from a document").tagName).toBe(
      "SPAN",
    );
    // The origin button says whose origin it opens.
    expect(
      screen.getByRole("button", {
        name: "Where this comes from: Adults in the household",
      }),
    ).toBeTruthy();
    expect(await violations(container)).toEqual([]);
  });

  it("names a card by its type until its view answers", async () => {
    serve();
    renderIn("en", <ObjectCards objects={[{ type: "fact", id: ids.fact }]} />);

    expect(await screen.findByRole("link", { name: "Fact" })).toBeTruthy();
  });

  it("shows an agent's proposal as a finding to confirm and runs no command", async () => {
    const { paths } = serve({
      chat: [answering([{ type: "finding", id: ids.finding }])],
      now: { findings: [findings.agent_proposal] },
    });
    renderIn("en", <ChatPanel context={DECISION} />);
    const { panel } = await ask();

    expect(
      await within(panel).findByRole("heading", {
        name: "A suggested change to your file",
      }),
    ).toBeTruthy();
    expect(
      within(panel).getByText(/Nothing changes until you accept it/),
    ).toBeTruthy();
    expect(within(panel).getByRole("button", { name: "Accept" })).toBeTruthy();
    expect(within(panel).getByRole("button", { name: "Dismiss" })).toBeTruthy();
    expect(paths.filter((path) => path.includes("/commands/"))).toEqual([]);
    expect(new Set(paths)).toEqual(
      new Set(["/api/v1/chat/threads", "/api/v1/chat", "/api/v1/now"]),
    );
  });

  // After the click the finding leaves Now; the card says what happened instead (task A.3).
  it.each([
    [
      "en",
      "Accept",
      "accept_finding",
      "Accepted: the deadline is now tracked.",
    ],
    ["fi", "Ohita", "dismiss_finding", "Ohitettu: mitään ei muutettu."],
    ["sv", "Godkänn", "accept_finding", "Godkänt: tidsfristen följs nu."],
  ] as const)(
    "says in %s what a proposal's %s did, with focus on it",
    async (locale, button, command, outcome) => {
      const { commands } = serve({
        chat: [answering([{ type: "finding", id: ids.finding }])],
        now: { findings: [findings.agent_proposal] },
      });
      renderIn(locale, <ChatPanel context={DECISION} />);
      const { panel, user } = await ask();
      await user.click(
        await within(panel).findByRole("button", { name: button }),
      );

      const said = await within(panel).findByText(outcome);
      expect(commands).toEqual([[command, { finding_id: ids.finding }]]);
      await waitFor(() => expect(document.activeElement).toBe(said));
      expect(within(panel).queryByRole("button", { name: button })).toBeNull();
      expect(await violations(panel)).toEqual([]);
    },
  );

  it("keeps the proposal and says why when the command is refused", async () => {
    const { commands } = serve({
      chat: [answering([{ type: "finding", id: ids.finding }])],
      now: { findings: [findings.agent_proposal] },
      command: 409,
    });
    renderIn("en", <ChatPanel context={DECISION} />);
    const { panel, user } = await ask();
    await user.click(
      await within(panel).findByRole("button", { name: "Accept" }),
    );

    expect(await within(panel).findByRole("alert")).toBeTruthy();
    expect(commands).toHaveLength(1);
    expect(within(panel).getByRole("button", { name: "Accept" })).toBeTruthy();
    expect(within(panel).queryByText(/^Accepted/)).toBeNull();
  });

  it("shows a referral alone, in Finnish", async () => {
    serve({ chat: [recorded("referral")] });
    renderIn("fi", <ChatPanel context={DECISION} />);
    const { panel } = await ask();

    expect(
      await within(panel).findByText(
        /Valtion oikeusaputoimisto voi neuvoa sinua/,
      ),
    ).toBeTruthy();
    expect(within(panel).queryByRole("link")).toBeNull();
  });

  it("asks a failed turn again under a new key, in its thread, in Swedish", async () => {
    const { sent } = serve({ chat: [recorded("error"), recorded("answer")] });
    renderIn("sv", <ChatPanel context={DECISION} />);
    const { panel, user } = await ask();

    expect((await within(panel).findByRole("alert")).textContent).toBe(
      "Assistenten är inte tillgänglig just nu.",
    );
    await user.click(
      within(panel).getByRole("button", { name: "Försök igen" }),
    );
    expect(document.activeElement).toBe(within(panel).getByRole("textbox"));

    expect(
      await within(panel).findByText(/Voit valittaa päätöksestä/),
    ).toBeTruthy();
    expect(within(panel).queryByRole("alert")).toBeNull();
    expect(within(panel).getAllByText(QUESTION)).toHaveLength(1);
    expect(sent[1].headers.get("idempotency-key")).not.toBe(
      sent[0].headers.get("idempotency-key"),
    );
    expect(sent[1].body).toEqual({
      thread_id: THREAD,
      context: DECISION,
      message: QUESTION,
      locale: "sv",
      agent: "chat",
    });
  });

  it("retries a cut-off stream with the same key and body", async () => {
    const { sent } = serve({ chat: [cutOff, recorded("answer")] });
    renderIn("en", <ChatPanel context={DECISION} />);
    const { panel, user } = await ask();

    expect((await within(panel).findByRole("alert")).textContent).toBe(
      "The answer didn't come through.",
    );
    await user.click(within(panel).getByRole("button", { name: "Try again" }));

    expect(
      await within(panel).findByText(/Voit valittaa päätöksestä/),
    ).toBeTruthy();
    expect(sent).toHaveLength(2);
    expect(sent[1].headers.get("idempotency-key")).toBe(
      sent[0].headers.get("idempotency-key"),
    );
    expect(sent[1].body).toEqual(sent[0].body);
  });

  it("says chat isn't available while the API answers 501, and resends under the same key", async () => {
    const { sent } = serve({ chat: [notImplemented, recorded("answer")] });
    renderIn("en", <ChatPanel context={DECISION} />);
    const { panel, user } = await ask();

    expect((await within(panel).findByRole("alert")).textContent).toBe(
      "This is not available yet.",
    );
    await user.click(within(panel).getByRole("button", { name: "Try again" }));

    expect(
      await within(panel).findByText(/Voit valittaa päätöksestä/),
    ).toBeTruthy();
    expect(sent[1].headers.get("idempotency-key")).toBe(
      sent[0].headers.get("idempotency-key"),
    );
    expect(sent[1].body).toEqual(sent[0].body);
  });

  it("is used from the keyboard: Enter asks and focus stays on the question", async () => {
    serve();
    renderIn("en", <ChatPanel context={DECISION} />);
    const panel = await screen.findByRole("complementary");
    const input = within(panel).getByRole("textbox", { name: "Your question" });
    const user = userEvent.setup();

    await user.click(input);
    await user.keyboard(`${QUESTION}{Enter}`);
    expect(
      await within(panel).findByText(/Voit valittaa päätöksestä/),
    ).toBeTruthy();
    expect(document.activeElement).toBe(input);
    expect((input as HTMLInputElement).value).toBe("");

    // Ask from its button by keyboard returns focus to the question too.
    await user.tab();
    expect(document.activeElement).toBe(
      within(panel).getByRole("button", { name: "Ask" }),
    );
    await user.keyboard("{Enter}");
    expect(document.activeElement).toBe(input);
  });

  it("keeps the chat through a refetch that finds its new thread", async () => {
    const state = serve();
    renderIn("en", <ChatPanel context={DECISION} />);
    const { panel } = await ask();
    expect(
      await within(panel).findByText(/Voit valittaa päätöksestä/),
    ).toBeTruthy();

    // The turn is stored now; a refetch (focus, a command's invalidation) lists its thread.
    state.history = stored;
    act(() => {
      focusManager.setFocused(false);
      focusManager.setFocused(true);
    });
    await waitFor(() =>
      expect(state.paths).toContain(`/api/v1/chat/threads/${THREAD}`),
    );

    expect(screen.queryByText("Loading earlier questions…")).toBeNull();
    expect(within(panel).getByText(QUESTION)).toBeTruthy();
    expect(within(panel).getByText(/Voit valittaa päätöksestä/)).toBeTruthy();
    focusManager.setFocused(undefined);
  });

  it("continues the object's latest thread", async () => {
    const { sent } = serve({ history: stored });
    renderIn("en", <ChatPanel context={DECISION} />);

    const panel = await screen.findByRole("complementary");
    expect(
      await within(panel).findByText("TEST Voinko valittaa tästä päätöksestä?"),
    ).toBeTruthy();
    expect(within(panel).getByText(/Voit valittaa päätöksestä/)).toBeTruthy();
    expect(within(panel).queryByRole("alert")).toBeNull();

    await ask("TEST Entä sitten?");
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].body).toMatchObject({
      thread_id: THREAD,
      message: "TEST Entä sitten?",
    });
  });

  it("leaves a failed turn out of the history", async () => {
    const [question, answer] = stored.messages;
    serve({
      history: {
        ...stored,
        messages: [
          { ...question, id: ids.fact, text: "TEST Epäonnistunut kysymys?" },
          {
            ...answer,
            id: ids.earlierFact,
            status: "failed",
            text: null,
            answer: null,
          },
          question,
          answer,
        ],
      },
    });
    renderIn("en", <ChatPanel context={DECISION} />);

    const panel = await screen.findByRole("complementary");
    expect(
      await within(panel).findByText("TEST Voinko valittaa tästä päätöksestä?"),
    ).toBeTruthy();
    expect(within(panel).queryByText("TEST Epäonnistunut kysymys?")).toBeNull();
    expect(
      within(panel).getAllByText(/Voit valittaa päätöksestä/),
    ).toHaveLength(1);
    expect(within(panel).queryByRole("alert")).toBeNull();
  });

  it("opens the same conversation in a sheet on small screens", async () => {
    serve();
    renderIn("en", <ChatPanel context={DECISION} />);
    const { user } = await ask();
    await screen.findAllByText(/Voit valittaa päätöksestä/);

    await user.click(
      screen.getByRole("button", { name: "Ask about this decision" }),
    );
    const sheet = await screen.findByRole("dialog", {
      name: "Ask about this decision",
    });
    expect(within(sheet).getByText(/Voit valittaa päätöksestä/)).toBeTruthy();
    expect(within(sheet).getByRole("log")).toBeTruthy();
    expect(await violations(sheet)).toEqual([]);
  });
});
