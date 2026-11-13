import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { DocumentDetail } from "@/app/(app)/documents/[id]/document-detail";
import type { components } from "@/lib/api/schema";
import { messages, renderIn, violations } from "@/test-utils";

import { decision, documents } from "./fixtures";

type S = components["schemas"];

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

// Radix's radio group measures its hidden form input; jsdom has no ResizeObserver.
vi.stubGlobal(
  "ResizeObserver",
  class {
    observe() {}
    unobserve() {}
    disconnect() {}
  },
);

/** The API with `detail` and the recorded decision; returns the review inputs it was sent. */
function serve(
  detail: S["DocumentDetail"],
  review: () => Response = () => Response.json({ results: [] }),
) {
  const sent: unknown[] = [];
  let current = detail;
  fetchMock.mockImplementation(async (request) => {
    const path = new URL(request.url).pathname;
    if (path === `/api/v1/documents/${detail.document.id}`)
      return Response.json(current);
    if (path === `/api/v1/decisions/${decision.id}`)
      return Response.json(decision);
    if (path === "/api/v1/commands/review_document") {
      sent.push(await request.json());
      const response = review();
      if (response.ok)
        current = {
          ...detail,
          document: { ...detail.document, status: "reviewed" },
          facts: [],
          decisions: [],
          missing_values: [],
        };
      return response;
    }
    return Response.json({ detail: "not_found" }, { status: 404 });
  });
  return sent;
}

const show = async (detail: S["DocumentDetail"]) => {
  const view = renderIn("en", <DocumentDetail id={detail.document.id} />);
  await screen.findByRole("heading", { name: "Your review" });
  return view;
};
const submit = () =>
  userEvent.click(screen.getByRole("button", { name: "Send the review" }));

describe("ReviewForm", () => {
  // A block: Vitest would call a returned function (the mock) as the cleanup.
  beforeEach(() => {
    fetchMock.mockReset();
  });

  it.each(Object.keys(documents))(
    "is axe clean on a %s awaiting its review",
    async (type) => {
      serve(documents[type]);
      const { container } = await show(documents[type]);
      expect(await violations(container)).toEqual([]);
    },
  );

  it("puts each part of the review on a card, the choices as one control per value", async () => {
    const detail = documents.rental_agreement;
    serve(detail);
    await show(detail);
    const form = screen.getByRole("form", { name: "Your review" });
    const cards = within(form).getAllByRole("region");
    expect(
      cards.map((card) => within(card).getByRole("heading").textContent),
    ).toEqual(["Values read", "Values not found"]);
    for (const card of cards) {
      expect(card.getAttribute("data-slot")).toBe("card");
      expect(within(card).getByRole("heading").tagName).toBe("H3");
    }
    // The choice is a radio group named by its value's legend; "Right" is chosen at first.
    const value = within(cards[0]).getAllByRole("group")[0];
    const choices = within(value).getByRole("radiogroup");
    expect(choices.getAttribute("aria-labelledby")).toBe(
      value.querySelector("legend")?.id,
    );
    expect(
      within(choices)
        .getAllByRole("radio")
        .map((radio) => [
          radio.textContent,
          radio.getAttribute("aria-checked"),
        ]),
    ).toEqual([
      ["Right", "true"],
      ["Change", "false"],
      ["Remove", "false"],
    ]);
    // The arrow keys move the choice, and the correction's field opens.
    within(choices).getByRole("radio", { name: "Right" }).focus();
    // Each a touch target on a phone (44 px).
    for (const radio of within(choices).getAllByRole("radio"))
      expect(radio.getAttribute("data-size")).toBe("lg");
    // Held, as a person presses it; Radix moves the roving focus on the next tick.
    await userEvent.keyboard("{ArrowRight>}");
    await waitFor(() =>
      expect(
        within(choices)
          .getByRole("radio", { name: "Change" })
          .getAttribute("aria-checked"),
      ).toBe("true"),
    );
    expect(within(value).getByLabelText("Correct value")).toBeTruthy();
  });

  it("sends a decision's corrections and then shows the document reviewed", async () => {
    const detail = documents.kela_decision;
    const sent = serve(detail);
    await show(detail);
    const card = screen.getByRole("group", { name: "general support · Kela" });
    // Shown, not edited: the user keeps or removes the whole decision.
    expect(within(card).getByText("Laki yleistuesta 2 luku 5 §")).toBeTruthy();
    expect(
      within(card).getByText(
        "Request for reconsideration within 30 days, to Kela, PL 10, 00056 KELA",
      ),
    ).toBeTruthy();
    expect(
      (within(card).getByLabelText("Amount") as HTMLInputElement).value,
    ).toBe("37,21");

    fireEvent.change(within(card).getByLabelText("Date sent"), {
      target: { value: "2026-05-11" },
    });
    await userEvent.clear(within(card).getByLabelText("Amount"));
    await userEvent.type(within(card).getByLabelText("Amount"), "38");
    await submit();

    const status = await screen.findByRole("status");
    expect(status.textContent).toBe("Review saved.");
    expect(document.activeElement).toBe(status);
    expect(sent).toEqual([
      {
        document_id: detail.document.id,
        facts: [],
        missing: [],
        decisions: [
          {
            decision_id: decision.id,
            action: "confirm",
            corrections: [
              { field: "sent_date", value: "2026-05-11" },
              { field: "amount", value: { cents: 3800, currency: "EUR" } },
            ],
          },
        ],
      },
    ]);
    expect(await screen.findByText("Reviewed")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Your review" })).toBeNull();
  });

  it("asks for a missing value before sending, then sends it", async () => {
    const detail = documents.rental_agreement;
    const sent = serve(detail);
    await show(detail);

    await submit();
    expect(screen.getByRole("alert").textContent).toBe(
      "Some answers need checking.",
    );
    const missing = screen.getByRole("group", { name: "Utilities" });
    const value = within(missing).getByLabelText("Value");
    expect(value.getAttribute("aria-invalid")).toBe("true");
    // The field takes the focus and says what to enter, with its unit.
    expect(document.activeElement).toBe(value);
    const description = (value.getAttribute("aria-describedby") ?? "")
      .split(" ")
      .map((id) => document.getElementById(id)?.textContent);
    expect(description).toEqual([
      "€",
      "Enter an amount in euros, for example 850,50.",
    ]);
    expect(sent).toEqual([]);

    await userEvent.type(value, "45,50");
    expect(value.getAttribute("aria-invalid")).toBe("false");
    await submit();
    await screen.findByText("Review saved.");
    expect(sent).toEqual([
      {
        document_id: detail.document.id,
        facts: [{ fact_id: detail.facts[0].id, action: "confirm" }],
        missing: [
          {
            key: "housing.utilities_monthly",
            field: "utilities_monthly",
            value: { type: "money", value: { cents: 4550, currency: "EUR" } },
          },
        ],
        decisions: [],
      },
    ]);
  });

  it("corrects one value, removes another and skips nothing else", async () => {
    const detail = documents.invoice;
    const sent = serve(detail);
    await show(detail);
    const amount = screen.getByRole("group", { name: "Recent large expense" });
    const kind = screen.getByRole("group", { name: "Kind of expense" });

    await userEvent.click(
      within(amount).getByRole("radio", { name: "Change" }),
    );
    const input = within(amount).getByLabelText("Correct value");
    expect((input as HTMLInputElement).value).toBe("1245,60");
    await userEvent.clear(input);
    await userEvent.type(input, "1300");
    await userEvent.click(within(kind).getByRole("radio", { name: "Remove" }));
    await submit();

    await screen.findByText("Review saved.");
    expect(sent).toEqual([
      {
        document_id: detail.document.id,
        facts: [
          {
            fact_id: detail.facts[0].id,
            action: "correct",
            value: { type: "money", value: { cents: 130000, currency: "EUR" } },
          },
          { fact_id: detail.facts[1].id, action: "dismiss" },
        ],
        missing: [],
        decisions: [],
      },
    ]);
  });

  it("says what a decision field needs and focuses the first one", async () => {
    const detail = documents.kela_decision;
    const sent = serve(detail);
    await show(detail);
    const card = screen.getByRole("group", { name: "general support · Kela" });
    const end = within(card).getByLabelText(
      "Period ends (empty if it continues)",
    );
    fireEvent.change(end, { target: { value: "2026-04-30" } });
    await userEvent.selectOptions(
      within(card).getByLabelText("Benefit"),
      "Not given",
    );
    await submit();

    const benefit = within(card).getByLabelText("Benefit");
    expect(document.activeElement).toBe(benefit);
    expect(within(card).getByText("Choose one.")).toBeTruthy();
    expect(
      within(card).getByText(
        "Enter an end on or after the start, or leave it empty.",
      ),
    ).toBeTruthy();
    expect(end.getAttribute("aria-invalid")).toBe("true");
    expect(sent).toEqual([]);
  });

  it("shows the API's refusal and keeps the answers", async () => {
    const detail = documents.payslip;
    serve(detail, () =>
      Response.json({ detail: "invalid_input" }, { status: 422 }),
    );
    await show(detail);
    await submit();
    expect((await screen.findByRole("alert")).textContent).toBe(
      messages.en.errors.invalid_input,
    );
    expect(screen.getByRole("heading", { name: "Your review" })).toBeTruthy();
  });
});
