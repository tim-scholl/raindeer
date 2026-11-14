import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "@/lib/api/schema";
import { renderIn, violations } from "@/test-utils";

import { catalog } from "./fixtures";
import { Onboarding } from "./questionnaire";
import type { Answers } from "./questions";

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

/** `GET /v1/file` with `answers` as facts the user told (synthetic). */
function fileWith(answers: Answers): components["schemas"]["FileView"] {
  return {
    facts: Object.entries(answers).map(([key, value], i) => ({
      id: `0190a000-0000-7000-8000-${String(i).padStart(12, "0")}`,
      key,
      category: key.split(".")[0] as components["schemas"]["FactCategory"],
      // No onboarding question is a period, where an input and a fact differ.
      value: value as components["schemas"]["FactItem"]["value"],
      unit: null,
      // Onboarding asks for no monthly key.
      periodic: false,
      provenance: "user",
      source_id: null,
      valid_from: null,
      valid_to: null,
      status: "confirmed",
      supersedes_id: null,
      created_at: "2026-10-05T06:00:00Z",
      updated_at: "2026-10-05T06:00:00Z",
      actions: [],
    })),
  };
}

/** The API: the catalog, `file`'s facts, and `answer_onboarding` accepted; the bodies sent. */
function serve(file = fileWith({})) {
  const sent: unknown[] = [];
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === "/api/v1/catalog")
      return Response.json({
        document_types: [],
        scenario_types: [],
        draft_types: [],
        onboarding: catalog,
      });
    if (path === "/api/v1/file") return Response.json(file);
    if (path === "/api/v1/commands/answer_onboarding") {
      sent.push(await request.json());
      return Response.json({ event_id: "e", results: [] });
    }
    return new Response(null, { status: 404 });
  });
  return sent;
}

const answers = (sent: unknown[]) =>
  sent.flatMap((body) => (body as { answers: unknown[] }).answers);

const question = (text: string) => screen.findByRole("group", { name: text });

describe("Onboarding", () => {
  // A block: Vitest would call a returned function (the mock) as the cleanup.
  beforeEach(() => {
    fetchMock.mockReset();
  });

  it("is answered with the keyboard alone, skipping what `show_if` hides", async () => {
    const sent = serve();
    const user = userEvent.setup();
    const { container } = renderIn("en", <Onboarding />);

    await question("How many adults live in your household, including you?");
    expect(await violations(container)).toEqual([]);
    expect(screen.getByText("Question 1 of 11")).toBeTruthy();
    await user.tab(); // the first question doesn't take focus from the page
    await user.keyboard("1{Enter}");

    await question("How many children live in your household?");
    // Focus moved to the new question's field.
    expect(document.activeElement?.tagName).toBe("INPUT");
    await user.keyboard("0{Enter}");

    // A radio group: focus on its first option, arrows choose, Enter submits.
    await question("What kind of home do you live in?");
    await user.keyboard("{ArrowDown}{ArrowDown}{Enter}"); // owner_occupied
    // housing_rent is only for renters: not asked.
    await question(
      "How much do you pay per month for water, heating and similar charges on top of the rent?",
    );
    expect(screen.getByText("Question 4 of 11")).toBeTruthy();
    expect(await violations(container)).toEqual([]);
    await user.keyboard("{Enter}"); // optional and empty: skipped

    await question("Which municipality do you live in?");
    await user.keyboard("tammerfors{Enter}");

    await question("What is your main situation right now?");
    await user.keyboard("{Enter}"); // required: nothing chosen
    expect(await screen.findByRole("alert")).toHaveProperty(
      "textContent",
      "Choose one of the options.",
    );
    await user.keyboard("{ArrowDown}{Enter}"); // part_time_work

    await question("Since when?");
    expect(await violations(container)).toEqual([]);
    await user.tab(); // past Back
    await user.tab(); // to Skip
    await user.keyboard("{Enter}");

    for (const text of [
      "Do you currently receive yleistuki?",
      "Do you currently receive housing allowance?",
      "Do you currently receive toimeentulotuki?",
    ]) {
      await question(text);
      await user.keyboard("{ArrowDown}{Enter}"); // No
    }

    await question(
      "Have you recently had a large one-off expense? If so, what kind?",
    );
    await user.keyboard("{ArrowDown}{Enter}"); // dental

    // Shown once the kind is answered.
    await question("How much was it?");
    expect(screen.getByText("Question 12 of 12")).toBeTruthy();
    await user.keyboard("320,50{Enter}");

    // Focus follows to the checklist's title.
    expect(document.activeElement).toBe(
      await screen.findByRole("heading", { name: "Bring your documents" }),
    );
    expect(
      screen.getByRole("link", { name: "Upload documents" }),
    ).toHaveProperty("pathname", "/documents");
    expect(await violations(container)).toEqual([]);

    expect(answers(sent)).toEqual([
      { key: "household.adults", value: { type: "integer", value: 1 } },
      { key: "household.children", value: { type: "integer", value: 0 } },
      { key: "housing.type", value: { type: "code", value: "owner_occupied" } },
      { key: "housing.municipality", value: { type: "code", value: "837" } },
      {
        key: "situation.main",
        value: { type: "code", value: "part_time_work" },
      },
      {
        key: "benefits.receives_yleistuki",
        value: { type: "boolean", value: false },
      },
      {
        key: "benefits.receives_housing_allowance",
        value: { type: "boolean", value: false },
      },
      {
        key: "benefits.receives_toimeentulotuki",
        value: { type: "boolean", value: false },
      },
      {
        key: "expenses.large_recent_kind",
        value: { type: "code", value: "dental" },
      },
      {
        key: "expenses.large_recent_amount",
        value: { type: "money", value: { cents: 32050, currency: "EUR" } },
      },
    ]);
    // One answer per command, each its own action with its own key.
    expect(sent).toHaveLength(10);
  });

  it("refuses an amount it can't read without sending it", async () => {
    const sent = serve(
      fileWith({
        "household.adults": { type: "integer", value: 1 },
        "household.children": { type: "integer", value: 0 },
        "housing.type": { type: "code", value: "rental" },
      }),
    );
    const user = userEvent.setup();
    renderIn("fi", <Onboarding />);

    await question("Paljonko maksat vuokraa kuukaudessa?");
    expect(screen.getByText("€ kuukaudessa")).toBeTruthy();
    await user.type(screen.getByRole("textbox"), "paljon{Enter}");
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Anna summa euroina, esimerkiksi 850 tai 850,50.",
    );
    expect(screen.getByRole("textbox").getAttribute("aria-invalid")).toBe(
      "true",
    );
    expect(sent).toEqual([]);
  });

  it("resumes after a reload from the answers the user told, and goes back to them", async () => {
    const told: Answers = {
      "household.adults": { type: "integer", value: 2 },
      "household.children": { type: "integer", value: 1 },
      "housing.type": { type: "code", value: "rental" },
      "housing.rent_monthly": {
        type: "money",
        value: { cents: 85050, currency: "EUR" },
      },
    };
    const sent = serve(fileWith(told));
    const user = userEvent.setup();
    renderIn("sv", <Onboarding />);

    await question(
      "Hur mycket betalar du per månad för vatten, uppvärmning och liknande avgifter utöver hyran?",
    );
    expect(screen.getByText("Fråga 5 av 12")).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Tillbaka" }));
    await question("Hur mycket betalar du i hyra per månad?");
    expect(screen.getByRole("textbox")).toHaveProperty("value", "850,50");
    // Unchanged: no new fact.
    await user.click(screen.getByRole("button", { name: "Nästa" }));
    await question(
      "Hur mycket betalar du per månad för vatten, uppvärmning och liknande avgifter utöver hyran?",
    );
    expect(sent).toEqual([]);
  });

  it("keeps its place when a refetch fails, and a refusal's message stays with its question", async () => {
    let fileLoads = 0;
    let refuse = true;
    fetchMock.mockImplementation(async (request) => {
      const path = new URL(request.url).pathname;
      if (path === "/api/v1/catalog")
        return Response.json({
          document_types: [],
          scenario_types: [],
          draft_types: [],
          onboarding: catalog,
        });
      // Every refetch after the first load fails.
      if (path === "/api/v1/file")
        return fileLoads++
          ? new Response(null, { status: 500 })
          : Response.json(fileWith({}));
      if (refuse) {
        refuse = false;
        return Response.json({ detail: "invalid_input" }, { status: 422 });
      }
      return Response.json({ event_id: "e", results: [] });
    });
    const user = userEvent.setup();
    renderIn("en", <Onboarding />);

    await question("How many adults live in your household, including you?");
    await user.type(screen.getByRole("textbox"), "1{Enter}");
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Check the details and try again.",
    );
    await user.keyboard("{Enter}"); // accepted the second time
    await question("How many children live in your household?");
    // The refusal was the previous question's.
    expect(screen.queryByRole("alert")).toBeNull();
    await vi.waitFor(() => expect(fileLoads).toBeGreaterThan(1));
    expect(screen.getByText("Question 2 of 11")).toBeTruthy();
  });

  it("shows the checklist once everything is answered", async () => {
    serve(
      fileWith(
        Object.fromEntries(
          catalog.sections
            .flatMap((s) => s.questions)
            .map((q) => [
              q.fact_key,
              q.value_type === "boolean"
                ? { type: "boolean", value: true }
                : { type: "code", value: "other" },
            ]),
        ) as Answers,
      ),
    );
    const { container } = renderIn("en", <Onboarding />);
    expect(
      await screen.findByRole("heading", { name: "Bring your documents" }),
    ).toBeTruthy();
    // The setup's last step, then a card per type with its icon, and the upload as the one action.
    expect(
      within(screen.getByRole("list", { name: "Getting started" }))
        .getByText("Your documents")
        .closest("li")
        ?.getAttribute("aria-current"),
    ).toBe("step");
    const types = screen.getByRole("list", { name: "Bring your documents" });
    const items = within(types).getAllByRole("listitem");
    expect(items).toHaveLength(5);
    for (const item of items) {
      expect(item.querySelector("[data-slot=card]")).not.toBeNull();
      expect(item.querySelector("[data-slot=icon-tile]")).not.toBeNull();
    }
    expect(screen.getAllByRole("link").map((link) => link.textContent)).toEqual(
      ["Upload documents"],
    );
    expect(await violations(container)).toEqual([]);
  });

  it("shows the setup's second step, the question on a card and the bar at its share", async () => {
    serve();
    const { container } = renderIn("en", <Onboarding />);
    const group = await question(
      "How many adults live in your household, including you?",
    );
    expect(
      within(screen.getByRole("list", { name: "Getting started" }))
        .getByText("A few questions")
        .closest("li")
        ?.getAttribute("aria-current"),
    ).toBe("step");
    expect(group.closest("[data-slot=card]")).not.toBeNull();
    // The bar repeats "Question 1 of 11" for the eye.
    const bar = container.querySelector("[data-slot=question-progress]")!;
    expect(bar.getAttribute("aria-hidden")).toBe("true");
    expect((bar.firstElementChild as HTMLElement).style.width).toBe(
      `${(1 / 11) * 100}%`,
    );
  });

  it("says so when the questions can't load", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 500 }));
    renderIn("en", <Onboarding />);
    expect((await screen.findByRole("alert")).textContent).toBe(
      "The questions could not be loaded. Refresh the page to try again.",
    );
  });
});
