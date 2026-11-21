// The What if assistant (task 11.7, ADR-0033) on the recorded streams and thread of task 11.3
// (docs/api/examples/what-if-*): through the chat panel, and through the page for the form it
// opens. The texts of the examples are TEST wording; their amounts are the engines'.
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChatPanel } from "@/components/chat/chat-panel";
import {
  ids,
  sectionVersion,
  factFromUser,
} from "@/components/objects/fixtures";
import type { components } from "@/lib/api/schema";
import { messages, renderIn, violations } from "@/test-utils";

import { catalog, file, me, specs } from "./fixtures";
import { WhatIf } from "./what-if";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import; the chat
// transport calls it with a URL string and init, openapi-fetch with a Request.
const fetchMock = vi.hoisted(() => {
  const mock =
    vi.fn<(input: Request | string, init?: RequestInit) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

const EXAMPLES = join(import.meta.dirname, "../../../../../docs/api/examples");
const example = (name: string) => readFileSync(join(EXAMPLES, name), "utf8");
const json = <T,>(name: string) => JSON.parse(example(name)) as T;

const thread = json<S["ChatThreadDetail"]>("what-if-thread.json");
const preview = json<S["ScenarioResultView"]>("scenario-preview.json");
const savedExample = json<S["ScenarioDetail"]>("scenario-saved.json");
const THREAD = thread.id;
const SAVED = "0190a000-0000-7000-8000-0000000000f1";
const QUESTION = "TEST Jos saisin kokoaikatyön, miten tukeni muuttuisivat?";

const eventStream = (body: BodyInit) =>
  new Response(body, {
    headers: {
      "content-type": "text/event-stream",
      "x-vercel-ai-ui-message-stream": "v1",
    },
  });
const simulationStream = () => eventStream(example("what-if-simulation.sse"));
const estimateStream = () => eventStream(example("what-if-estimate.sse"));

/** The answer of a recorded stream, to build variants of it. */
function answerOf(name: string): S["ChatAnswer"] {
  const line = example(name)
    .split("\n\n")
    .find((part) => part.includes('"type":"data-answer"'))!;
  return JSON.parse(line.slice("data: ".length)).data;
}
/** A stream as recorded, with its answer replaced. */
function streamWith(name: string, answer: S["ChatAnswer"]) {
  return () =>
    eventStream(
      example(name)
        .split("\n\n")
        .map((part) =>
          part.includes('"type":"data-answer"')
            ? `data: ${JSON.stringify({ type: "data-answer", id: "answer", data: answer })}`
            : part,
        )
        .join("\n\n"),
    );
}

type Sent = { headers: Headers; body: Record<string, unknown> };

/** The API as the assistant and the page need it. */
function serve({
  chat = [simulationStream],
  history,
  caseCatalog = catalog,
  caseFile = file,
}: {
  chat?: (() => Response)[];
  history?: S["ChatThreadDetail"];
  caseCatalog?: S["CatalogView"];
  caseFile?: S["FileView"];
} = {}) {
  const sent: Sent[] = [];
  const queries: URLSearchParams[] = [];
  const paths: string[] = [];
  const saves: unknown[] = [];
  const previews: unknown[] = [];
  const state = { sent, queries, paths, saves, previews };
  fetchMock.mockImplementation(async (input, init) => {
    if (typeof input === "string") {
      sent.push({
        headers: new Headers(init?.headers),
        body: JSON.parse(init?.body as string) as Record<string, unknown>,
      });
      return chat[Math.min(sent.length, chat.length) - 1]();
    }
    const url = new URL(input.url);
    paths.push(url.pathname);
    if (url.pathname === "/api/v1/chat/threads") {
      queries.push(url.searchParams);
      return Response.json({
        threads: history
          ? [
              {
                id: history.id,
                context_object: null,
                agent: "what_if",
                message_count: history.messages.length,
                created_at: "2026-10-05T06:00:00Z",
                last_message_at: "2026-10-05T06:05:30Z",
              },
            ]
          : [],
      });
    }
    if (history && url.pathname === `/api/v1/chat/threads/${history.id}`)
      return Response.json(history);
    if (url.pathname === "/api/v1/catalog") return Response.json(caseCatalog);
    if (url.pathname === "/api/v1/file") return Response.json(caseFile);
    if (url.pathname === "/api/v1/me") return Response.json(me);
    if (url.pathname === "/api/v1/scenarios")
      return Response.json({ scenarios: [] });
    if (url.pathname === "/api/v1/scenarios/preview") {
      previews.push(await input.clone().json());
      return Response.json(preview);
    }
    if (url.pathname === `/api/v1/scenarios/${SAVED}`)
      return Response.json({ ...savedExample, id: SAVED });
    if (url.pathname === "/api/v1/commands/save_scenario") {
      saves.push(await input.json());
      return Response.json({
        event_id: "0190a000-0000-7000-8000-0000000000e1",
        replayed: false,
        objects: [{ type: "scenario", id: SAVED, status: "saved" }],
      });
    }
    if (url.pathname.startsWith("/api/v1/provenance/fact/"))
      return Response.json(factFromUser);
    if (url.pathname.startsWith("/api/v1/corpus/section-versions/"))
      return Response.json(sectionVersion);
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return state;
}

async function ask(question = QUESTION) {
  const panel = await screen.findByRole("complementary", {
    name: "Ask what if",
  });
  const user = userEvent.setup();
  await user.type(within(panel).getByRole("textbox"), question);
  await user.click(within(panel).getByRole("button", { name: "Ask" }));
  return { panel, user };
}

const en = messages.en.chat.whatIf;

describe("the What if assistant in the chat panel", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });

  it("asks as the What if agent, with no context, and answers with the engine's simulation", async () => {
    const { sent, queries } = serve();
    renderIn("en", <ChatPanel agent="what_if" />);
    const { panel } = await ask();

    // The claim as the assistant wrote it, the statement left out, the tool it called.
    expect(
      await within(panel).findByText(
        /Kuuden kuukauden aikana tulosi ja tukesi/,
      ),
    ).toBeTruthy();
    expect(
      within(panel).getByText(
        "One statement was left out because its source couldn't be checked.",
      ),
    ).toBeTruthy();
    expect(within(panel).getByText("Calculated the change")).toBeTruthy();

    // The title and the empty state are the assistant's; a What if thread takes no context.
    expect(within(panel).getByText(en.intro)).toBeTruthy();
    expect(queries[0].get("agent")).toBe("what_if");
    expect(queries[0].has("context_type")).toBe(false);
    expect(sent).toHaveLength(1);
    expect(sent[0].body).toEqual({
      message: QUESTION,
      locale: "en",
      agent: "what_if",
    });
    // No estimate in this answer: no notice.
    expect(within(panel).queryByRole("note")).toBeNull();
  });

  it("shows what was taken from the question and opens the result with its traces", async () => {
    serve();
    renderIn("en", <ChatPanel agent="what_if" onOpenForm={vi.fn()} />);
    const { panel, user } = await ask();
    const simulation = await within(panel).findByRole("group", {
      name: "I take a job",
    });

    // The inputs the simulation took, worded as the saved scenario words them.
    const taken = within(simulation).getByRole("heading", {
      name: "Taken from your question",
    }).parentElement!;
    expect(within(taken).getByText("Gross pay per month")).toBeTruthy();
    expect(within(taken).getByText("€1,600.00")).toBeTruthy();
    expect(within(taken).getByText("Full time")).toBeTruthy();
    expect(within(taken).getByText("Three months")).toBeTruthy();

    // The months and totals as the page's result shows them, behind a button.
    expect(
      within(simulation).queryByRole("group", { name: "Result" }),
    ).toBeNull();
    await user.click(
      within(simulation).getByRole("button", { name: "Show the calculation" }),
    );
    expect(
      await within(simulation).findByRole("group", { name: "Result" }),
    ).toBeTruthy();
    const housing = within(simulation).getByRole("group", {
      name: "housing allowance",
    });
    expect(
      within(housing).getByRole("table", {
        name: "housing allowance, month by month",
      }),
    ).toBeTruthy();

    // A trace opens in place.
    const trace = within(housing).getByRole("button", {
      name: "How this was calculated with the change",
    });
    expect(trace.getAttribute("aria-expanded")).toBe("false");
    await user.click(trace);
    expect(trace.getAttribute("aria-expanded")).toBe("true");
    expect(
      await within(housing).findByRole("list", { name: "Calculation steps" }),
    ).toBeTruthy();
  });

  it("offers a catalog simulation in its form, and a free-form one only in the conversation", async () => {
    serve({ chat: [simulationStream, estimateStream] });
    const open = vi.fn();
    renderIn("en", <ChatPanel agent="what_if" onOpenForm={open} />);
    const { panel, user } = await ask();
    const catalogCard = await within(panel).findByRole("group", {
      name: "I take a job",
    });
    await user.click(
      within(catalogCard).getByRole("button", { name: "Open in the form" }),
    );
    expect(open).toHaveBeenCalledTimes(1);
    expect(open.mock.calls[0][0]).toMatchObject({
      kind: "catalog",
      type: "take_job",
    });

    await user.type(within(panel).getByRole("textbox"), "TEST Entä muutto?");
    await user.click(within(panel).getByRole("button", { name: "Ask" }));
    const free = await within(panel).findByRole("group", {
      name: en.simulation.freeForm,
    });
    expect(
      within(free).queryByRole("button", { name: "Open in the form" }),
    ).toBeNull();
    expect(within(free).getByText(en.simulation.notSaved)).toBeTruthy();
    // What the engine was asked to change, in the confirmation's words.
    const changed = within(free).getByRole("heading", {
      name: "What was changed",
    }).parentElement!;
    expect(within(changed).getByText("Earned income")).toBeTruthy();
    expect(within(changed).getByText("Rent")).toBeTruthy();
    // Its traces open as well.
    await user.click(
      within(free).getByRole("button", { name: "Show the calculation" }),
    );
    await user.click(
      (
        await within(free).findAllByRole("button", {
          name: "How this was calculated with the change",
        })
      )[0],
    );
    expect(
      await within(free).findByRole("list", { name: "Calculation steps" }),
    ).toBeTruthy();
  });

  it("shows each estimate with its chip, amount, working and assumptions, and the notice once", async () => {
    serve({ chat: [estimateStream] });
    renderIn("en", <ChatPanel agent="what_if" />);
    const { panel, user } = await ask();
    const rent = await within(panel).findByRole("group", {
      name: /^Kuinka paljon enemmän vuokraa maksaisit/,
    });

    expect(within(rent).getByText("AI estimate")).toBeTruthy();
    expect(within(rent).getByText("€170.00 a month")).toBeTruthy();
    // The working is behind a button.
    expect(within(rent).queryByText("Working")).toBeNull();
    await user.click(
      within(rent).getByRole("button", { name: en.estimate.show }),
    );
    expect(
      within(rent).getByText("rise: new rent − current rent = €170.00 a month"),
    ).toBeTruthy();
    expect(
      within(rent).getByText("Nykyinen vuokra pysyy ennallaan muuttoon asti."),
    ).toBeTruthy();
    expect(within(rent).getByText("From your question")).toBeTruthy();

    // Three estimates, one notice for the answer: AI output, an estimate, not legal advice.
    expect(
      within(panel).getAllByRole("group", { name: /./ }).length,
    ).toBeGreaterThanOrEqual(4);
    const notes = within(panel).getAllByRole("note");
    expect(notes).toHaveLength(1);
    expect(notes[0].textContent).toBe(en.notice);
    expect(notes[0].textContent).toMatch(/AI output/);
    expect(notes[0].textContent).toMatch(/not legal advice/);
    // The statement left out.
    expect(
      within(panel).getByText(
        "One statement was left out because its source couldn't be checked.",
      ),
    ).toBeTruthy();
    // The claims' three values carry the AI estimate origin, in the text and in the legend.
    expect(panel.querySelectorAll('[data-origin="ai_estimate"]')).toHaveLength(
      3,
    );
    expect(
      within(
        within(panel).getByRole("list", { name: "Where the values come from" }),
      ).getByText("AI estimate"),
    ).toBeTruthy();
  });

  it("names an estimate's inputs and steps by their labels where the answer gives them", async () => {
    const answer = answerOf("what-if-estimate.sse");
    const [rent, ...others] = answer.estimates;
    const label = (text: string) => ({ type: "text" as const, text });
    const labelled: S["ChatAnswer"] = {
      ...answer,
      estimates: [
        {
          ...rent,
          // The new rent keeps its identifier: an answer before 11.10a has no labels.
          inputs: rent.inputs.map((input) =>
            input.name === "current_rent"
              ? { ...input, label: label("Nykyinen vuokra") }
              : input,
          ),
          steps: rent.steps.map((step) => ({
            ...step,
            label: label("Vuokran nousu"),
          })),
        },
        ...others,
      ],
    };
    serve({ chat: [streamWith("what-if-estimate.sse", labelled)] });
    renderIn("en", <ChatPanel agent="what_if" />);
    const { panel, user } = await ask();
    const group = await within(panel).findByRole("group", {
      name: /^Kuinka paljon enemmän vuokraa maksaisit/,
    });
    await user.click(
      within(group).getByRole("button", { name: en.estimate.show }),
    );

    expect(within(group).getByText("Nykyinen vuokra")).toBeTruthy();
    expect(
      within(group).getByText(
        "Vuokran nousu: new rent − Nykyinen vuokra = €170.00 a month",
      ),
    ).toBeTruthy();
    expect(within(group).queryByText("current rent")).toBeNull();
  });

  it("opens each kind of source an estimate's inputs read", async () => {
    const answer = answerOf("what-if-estimate.sse");
    const [rent, , limit] = answer.estimates;
    // A section version as a source: no example holds one (11.3).
    const quoted: S["ChatAnswer"] = {
      ...answer,
      estimates: [
        {
          ...rent,
          inputs: [
            ...rent.inputs,
            {
              name: "appeal_days",
              label: null,
              value: "30",
              unit: "days",
              source: {
                type: "section_version",
                section_version_id: ids.sectionVersion,
                statute_id: "938/2014",
                section_key: "34",
                label: "34 §",
                heading: "Muutoksenhaku",
                language: "fin",
                as_of: "2026-10-05",
              },
            },
          ],
        },
        answer.estimates[1],
        limit,
      ],
    };
    serve({ chat: [streamWith("what-if-estimate.sse", quoted)] });
    renderIn("en", <ChatPanel agent="what_if" />);
    const { panel, user } = await ask();
    const [first, second, third] = await within(panel).findAllByRole("group", {
      name: /^(Kuinka|Ero)/,
    });
    for (const one of [first, second, third])
      await user.click(
        within(one).getByRole("button", { name: en.estimate.show }),
      );

    // The case file: the provenance drawer.
    await user.click(
      within(first).getByRole("button", { name: "From your file: Fact" }),
    );
    const drawer = await screen.findByRole("dialog", {
      name: "Where this comes from",
    });
    expect((await within(drawer).findAllByRole("list")).length).toBeGreaterThan(
      0,
    );
    await user.click(within(drawer).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    // A section of the law: the section sheet.
    await user.click(
      within(first).getByRole("button", { name: "938/2014 34 §" }),
    );
    const sheet = await screen.findByRole("dialog", {
      name: /34 §, 938\/2014/,
    });
    expect(
      await within(sheet).findByText(/Päätökseen saa hakea muutosta/),
    ).toBeTruthy();
    await user.click(within(sheet).getByRole("button", { name: "Close" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    // A reviewed parameter with its outside source; the simulation it reads by its month.
    expect(
      within(third)
        .getByRole("link", { name: "Kela: Asumismenojen ylärajat" })
        .getAttribute("href"),
    ).toBe("https://www.kela.fi/asumismenojen-ylarajat");
    expect(within(third).getByText(/Rule value in force from/)).toBeTruthy();
    expect(
      within(second).getByText(/^From the calculation above, \w+ \d{4}$/),
    ).toBeTruthy();
  });

  it("continues the latest What if thread with its earlier answers", async () => {
    const { sent } = serve({ history: thread, chat: [simulationStream] });
    renderIn("en", <ChatPanel agent="what_if" />);
    const panel = await screen.findByRole("complementary", {
      name: "Ask what if",
    });

    // Both turns of the stored thread: the simulation and the estimates, with the notice.
    expect(
      await within(panel).findByText(/^TEST Jos saisin kokoaikatyön/),
    ).toBeTruthy();
    expect(
      await within(panel).findByRole("group", { name: "I take a job" }),
    ).toBeTruthy();
    expect(
      within(panel).getAllByRole("group", { name: /^(Kuinka|Ero)/ }),
    ).toHaveLength(3);
    expect(within(panel).getAllByRole("note")).toHaveLength(1);

    // The next question goes on the same thread.
    await ask("TEST Entä jos?");
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].body).toMatchObject({ thread_id: THREAD, agent: "what_if" });
  });

  it("answers in Finnish and Swedish", async () => {
    for (const locale of ["fi", "sv"] as const) {
      fetchMock.mockReset();
      serve({ chat: [estimateStream] });
      const texts = messages[locale].chat;
      const { unmount } = renderIn(locale, <ChatPanel agent="what_if" />);
      const panel = await screen.findByRole("complementary", {
        name: texts.whatIf.title,
      });
      expect(within(panel).getByText(texts.whatIf.intro)).toBeTruthy();
      const user = userEvent.setup();
      await user.type(within(panel).getByRole("textbox"), QUESTION);
      await user.click(
        within(panel).getByRole("button", {
          name: locale === "fi" ? "Kysy" : "Fråga",
        }),
      );
      const notice = await within(panel).findByRole("note");
      expect(notice.textContent).toBe(texts.whatIf.notice);
      unmount();
    }
  });
});

/** Matches the reduced-motion query, as the screen rule's checks do. */
function reduceMotion() {
  vi.stubGlobal("matchMedia", (media: string) => ({
    matches: media.includes("prefers-reduced-motion: reduce"),
    media,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }));
}

describe("the assistant's panel and its cards pass axe", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
    delete document.documentElement.dataset.theme;
  });

  it("at 1280 and 360 px, in both themes, with reduced motion", async () => {
    reduceMotion();
    serve({ chat: [simulationStream, estimateStream] });
    const { container } = renderIn(
      "en",
      <ChatPanel agent="what_if" onOpenForm={vi.fn()} />,
    );
    const { panel, user } = await ask();
    await within(panel).findByRole("group", { name: "I take a job" });
    await user.type(within(panel).getByRole("textbox"), "TEST Entä muutto?");
    await user.click(within(panel).getByRole("button", { name: "Ask" }));
    await within(panel).findAllByRole("group", { name: /^(Kuinka|Ero)/ });
    // Everything opened: the result, a trace, every estimate's working.
    for (const button of within(panel).getAllByRole("button", {
      name: /^(Show the calculation|Show the working and sources)$/,
    }))
      await user.click(button);
    await user.click(
      within(panel).getAllByRole("button", {
        name: "How this was calculated with the change",
      })[0],
    );

    const width = window.innerWidth;
    try {
      for (const theme of ["light", "dark"]) {
        document.documentElement.dataset.theme = theme;
        for (const size of [1280, 360]) {
          window.innerWidth = size;
          await act(async () => {
            window.dispatchEvent(new Event("resize"));
          });
          expect(await violations(container)).toEqual([]);
        }
      }
    } finally {
      window.innerWidth = width;
    }
  }, 30_000);
});

describe("the form a simulation opens", () => {
  beforeEach(() => {
    fetchMock.mockReset();
    // The browser's clock is months off the server's today (`me`, 11 Nov 2026): the form offers
    // its months from the server's.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2027-03-01T12:00:00Z"));
  });
  afterEach(() => vi.useRealTimers());

  it("is filled in with the simulation's inputs, says where they come from and saves through save_scenario", async () => {
    const { saves } = serve();
    renderIn("en", <WhatIf />);
    const { panel, user } = await ask();
    await user.click(
      await within(panel).findByRole("button", { name: "Open in the form" }),
    );

    const form = await screen.findByRole("form", { name: "I take a job" });
    // Every input of the simulation, as the form shows it.
    const field = (label: string) =>
      within(form).getByRole("group", { name: label });
    expect(
      (
        within(field("Gross pay per month")).getByRole(
          "textbox",
        ) as HTMLInputElement
      ).value,
    ).toBe("1600");
    expect(
      (
        within(field("Working time")).getByRole("radio", {
          name: "Full time",
        }) as HTMLInputElement
      ).checked,
    ).toBe(true);
    expect(
      (
        within(form).getByRole("combobox", {
          name: "Start month",
        }) as HTMLSelectElement
      ).value,
    ).toBe("2026-11-01");
    expect(
      (
        within(field("How long")).getByRole("radio", {
          name: "Three months",
        }) as HTMLInputElement
      ).checked,
    ).toBe(true);
    expect(
      (
        within(field("Does this job replace your current job?")).getByRole(
          "radio",
          {
            name: "Yes",
          },
        ) as HTMLInputElement
      ).checked,
    ).toBe(true);

    // The note, and each field marked as taken from the question.
    const note = screen.getByRole("note", {
      name: "",
    });
    expect(note.textContent).toBe(messages.en.whatIf.form.fromQuestionNote);
    expect(within(form).getAllByText("Taken from your question.")).toHaveLength(
      5,
    );
    expect(within(form).queryByText("Filled in from your file.")).toBeNull();

    // Saving is the form's own, once the result for these answers is in.
    const save = within(form).getByRole("button", {
      name: "Save this scenario",
    });
    await waitFor(() =>
      expect((save as HTMLButtonElement).disabled).toBe(false),
    );
    await user.click(save);
    await waitFor(() => expect(saves).toHaveLength(1));
    expect(saves[0]).toEqual({
      type: "take_job",
      inputs: {
        gross_monthly_pay: { cents: 160000, currency: "EUR" },
        work_time: "full_time",
        start_month: "2026-11-01",
        duration: "three_months",
        replaces_current_job: true,
      },
    });
    expect(
      await screen.findByText(messages.en.whatIf.saved.justSaved),
    ).toBeTruthy();
  });

  it("leaves an optional input the simulation left out empty, whatever the file holds", async () => {
    const answer = answerOf("what-if-simulation.sse");
    const [simulation] = answer.simulations;
    if (simulation.kind !== "catalog") throw new Error("a catalog example");
    const { gross_monthly_pay: _left, ...inputs } = simulation.inputs;
    void _left;
    const left: S["ChatAnswer"] = {
      ...answer,
      simulations: [{ ...simulation, inputs }],
    };
    // The pay is optional here, and the file holds a pay the form would otherwise offer.
    const caseCatalog: S["CatalogView"] = {
      ...catalog,
      scenario_types: catalog.scenario_types.map((entry) =>
        entry.code === "take_job"
          ? {
              code: "take_job",
              spec: {
                ...specs.take_job,
                inputs: specs.take_job.inputs.map((i) =>
                  i.name === "gross_monthly_pay"
                    ? { ...i, required: false }
                    : i,
                ),
              },
            }
          : entry,
      ),
    };
    const caseFile: S["FileView"] = {
      facts: file.facts.map((f) =>
        f.key === "income.earned_monthly_gross"
          ? {
              ...f,
              value: {
                type: "money",
                value: { cents: 120000, currency: "EUR" },
              },
            }
          : f,
      ),
    };
    const { saves, previews } = serve({
      chat: [streamWith("what-if-simulation.sse", left)],
      caseCatalog,
      caseFile,
    });
    renderIn("en", <WhatIf />);
    const { panel, user } = await ask();
    await user.click(
      await within(panel).findByRole("button", { name: "Open in the form" }),
    );
    const form = await screen.findByRole("form", { name: "I take a job" });
    expect(
      (
        within(form).getByRole("textbox", {
          name: "Gross pay per month",
        }) as HTMLInputElement
      ).value,
    ).toBe("");
    expect(within(form).queryByText("Filled in from your file.")).toBeNull();
    expect(within(form).getAllByText("Taken from your question.")).toHaveLength(
      4,
    );

    // The form asks for, and saves, the simulation's inputs and nothing from the file.
    const expected = {
      work_time: "full_time",
      start_month: "2026-11-01",
      duration: "three_months",
      replaces_current_job: true,
    };
    await waitFor(() =>
      expect(previews).toContainEqual({ type: "take_job", inputs: expected }),
    );
    const save = within(form).getByRole("button", {
      name: "Save this scenario",
    });
    await waitFor(() =>
      expect((save as HTMLButtonElement).disabled).toBe(false),
    );
    await user.click(save);
    await waitFor(() => expect(saves).toHaveLength(1));
    expect(saves[0]).toEqual({ type: "take_job", inputs: expected });
  });

  it("shows the form's error on a taken value it rejects, without a touch", async () => {
    const answer = answerOf("what-if-simulation.sse");
    const [simulation] = answer.simulations;
    if (simulation.kind !== "catalog") throw new Error("a catalog example");
    // A month the form no longer offers (it offers this one and the next three).
    const stale: S["ChatAnswer"] = {
      ...answer,
      simulations: [
        {
          ...simulation,
          inputs: { ...simulation.inputs, start_month: "2027-08-01" },
        },
      ],
    };
    serve({ chat: [streamWith("what-if-simulation.sse", stale)] });
    renderIn("en", <WhatIf />);
    const { panel, user } = await ask();
    await user.click(
      await within(panel).findByRole("button", { name: "Open in the form" }),
    );
    const form = await screen.findByRole("form", { name: "I take a job" });
    const month = within(form).getByRole("combobox", { name: "Start month" });
    expect(month.getAttribute("aria-invalid")).toBe("true");
    expect(
      within(
        form.querySelector('[data-input="start_month"]') as HTMLElement,
      ).getByText(messages.en.onboarding.invalid.code),
    ).toBeTruthy();
    // The other four are fine and still say where they came from.
    expect(within(form).getAllByText("Taken from your question.")).toHaveLength(
      4,
    );
  });

  it("keeps the taken answers when the open type's button is pressed again", async () => {
    serve();
    renderIn("en", <WhatIf />);
    const { panel, user } = await ask();
    await user.click(
      await within(panel).findByRole("button", { name: "Open in the form" }),
    );
    const form = await screen.findByRole("form", { name: "I take a job" });
    await user.click(screen.getByRole("button", { name: /^I take a job/ }));
    const after = screen.getByRole("form", { name: "I take a job" });
    expect(after).toBe(form);
    expect(
      (
        within(after).getByRole("textbox", {
          name: "Gross pay per month",
        }) as HTMLInputElement
      ).value,
    ).toBe("1600");
  });
});

describe("opening a simulation from the phone's sheet", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });

  /** Opens the sheet, asks in it and returns the dialog with its "Open in the form". */
  async function askInSheet() {
    const user = userEvent.setup();
    await user.click(
      await screen.findByRole("button", { name: "Ask what if" }),
    );
    const dialog = await screen.findByRole("dialog", { name: "Ask what if" });
    await user.type(within(dialog).getByRole("textbox"), QUESTION);
    await user.click(within(dialog).getByRole("button", { name: "Ask" }));
    const open = await within(dialog).findByRole("button", {
      name: "Open in the form",
    });
    return { user, dialog, open };
  }

  it("closes when the page opened the form", async () => {
    serve();
    const onOpenForm = vi.fn(() => true);
    renderIn("en", <ChatPanel agent="what_if" onOpenForm={onOpenForm} />);
    const { user, open } = await askInSheet();
    await user.click(open);
    expect(onOpenForm).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("stays open when the page had no form to open", async () => {
    serve();
    const onOpenForm = vi.fn(() => false);
    renderIn("en", <ChatPanel agent="what_if" onOpenForm={onOpenForm} />);
    const { user, dialog, open } = await askInSheet();
    await user.click(open);
    expect(onOpenForm).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("dialog", { name: "Ask what if" })).toBe(dialog);
  });
});

describe("a simulation's result in the panel", () => {
  beforeEach(() => {
    fetchMock.mockReset();
  });

  it("keeps its headings under the panel's title, 'What changes' included", async () => {
    serve();
    renderIn("en", <ChatPanel agent="what_if" />);
    const { panel, user } = await ask();
    const simulation = await within(panel).findByRole("group", {
      name: "I take a job",
    });
    await user.click(
      within(simulation).getByRole("button", { name: "Show the calculation" }),
    );
    const heading = await within(simulation).findByRole("heading", {
      name: "What changes",
    });
    expect(heading.tagName).toBe("H3");
  });
});
