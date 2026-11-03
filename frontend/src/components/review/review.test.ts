import { describe, expect, it } from "vitest";

import type { components } from "@/lib/api/schema";

import { decision, documents } from "./fixtures";
import {
  initialDraft,
  missingId,
  reviewInput,
  type ReviewDraft,
  type ReviewInput,
} from "./review";

type S = components["schemas"];

const decisionsOf = (detail: S["DocumentDetail"]) =>
  detail.decisions.length ? [decision] : [];

function build(
  detail: S["DocumentDetail"],
  change: (draft: ReviewDraft) => void = () => {},
) {
  const draft = initialDraft(detail, decisionsOf(detail));
  change(draft);
  return reviewInput(detail, decisionsOf(detail), draft);
}

const skipAll = (detail: S["DocumentDetail"]) => (draft: ReviewDraft) => {
  for (const value of detail.missing_values)
    draft.missing[missingId(value)].skip = true;
};

describe("reviewInput on the recorded responses", () => {
  it.each(Object.entries(documents))(
    "confirms everything read from a %s",
    (_, detail) => {
      const expected: ReviewInput = {
        document_id: detail.document.id,
        facts: detail.facts.map((f) => ({ fact_id: f.id, action: "confirm" })),
        missing: detail.missing_values.map((m) => ({
          key: m.key,
          field: m.field,
          value: null,
        })),
        decisions: detail.decisions.map((d) => ({
          decision_id: d.id,
          action: "confirm",
          corrections: [],
        })),
      };
      expect(build(detail, skipAll(detail))).toEqual({
        input: expected,
        invalid: [],
      });
    },
  );

  it("corrects an invoice's amount and kind", () => {
    const detail = documents.invoice;
    const [amount, kind] = detail.facts;
    const { input } = build(detail, (draft) => {
      draft.facts[amount.id] = { action: "correct", text: "1 300,5" };
      draft.facts[kind.id] = { action: "correct", text: "health_care" };
    });
    expect(input?.facts).toEqual([
      {
        fact_id: amount.id,
        action: "correct",
        value: { type: "money", value: { cents: 130050, currency: "EUR" } },
      },
      {
        fact_id: kind.id,
        action: "correct",
        value: { type: "code", value: "health_care" },
      },
    ]);
  });

  it("confirms a value changed to what was read", () => {
    const detail = documents.invoice;
    const [amount] = detail.facts;
    const { input } = build(detail, (draft) => {
      draft.facts[amount.id] = { action: "correct", text: "1 245,60" };
    });
    expect(input?.facts[0]).toEqual({ fact_id: amount.id, action: "confirm" });
  });

  it("dismisses a payslip's value", () => {
    const detail = documents.payslip;
    const { input } = build(detail, (draft) => {
      draft.facts[detail.facts[0].id].action = "dismiss";
    });
    expect(input?.facts).toEqual([
      { fact_id: detail.facts[0].id, action: "dismiss" },
    ]);
  });

  it("gives a rental agreement's missing utilities, in the document's validity", () => {
    const detail = documents.rental_agreement;
    const [missing] = detail.missing_values;
    const { input } = build(detail, (draft) => {
      draft.missing[missingId(missing)].text = "45,50";
    });
    expect(input?.missing).toEqual([
      {
        key: "housing.utilities_monthly",
        field: "utilities_monthly",
        value: { type: "money", value: { cents: 4550, currency: "EUR" } },
      },
    ]);
  });

  it("confirms a decision with only the fields the user changed", () => {
    const detail = documents.kela_decision;
    const { input } = build(detail, (draft) => {
      const text = draft.decisions[decision.id].text;
      text.sent_date = "2026-05-11";
      text.amount = "38";
      text.period_end = "2026-12-31";
    });
    expect(input?.decisions).toEqual([
      {
        decision_id: decision.id,
        action: "confirm",
        corrections: [
          { field: "sent_date", value: "2026-05-11" },
          {
            field: "period",
            value: { start: "2026-05-01", end: "2026-12-31" },
          },
          { field: "amount", value: { cents: 3800, currency: "EUR" } },
        ],
      },
    ]);
  });

  it("clears an optional decision field and dismisses without corrections", () => {
    const detail = documents.kela_decision;
    const cleared = build(detail, (draft) => {
      draft.decisions[decision.id].text.amount = "";
      draft.decisions[decision.id].text.delivery_method = "";
    });
    expect(cleared.input?.decisions[0].corrections).toEqual([
      { field: "delivery_method", value: null },
      { field: "amount", value: null },
    ]);

    const dismissed = build(detail, (draft) => {
      draft.decisions[decision.id].action = "dismiss";
      draft.decisions[decision.id].text.amount = "1";
    });
    expect(dismissed.input?.decisions).toEqual([
      { decision_id: decision.id, action: "dismiss", corrections: [] },
    ]);
  });
});

describe("reviewInput on a value without a validity", () => {
  const undated = (
    periodic: boolean,
    value_type: S["FactValueType"] = "money",
  ): S["DocumentDetail"] => ({
    ...documents.payslip,
    facts: [],
    missing_values: [
      {
        key: periodic
          ? "income.earned_monthly_gross"
          : "expenses.large_recent_kind",
        field: periodic ? "gross" : "category",
        valid_from: null,
        valid_to: null,
        validity_known: false,
        value_type,
        periodic,
      },
    ],
  });

  it("asks a month for a monthly key", () => {
    const detail = undated(true);
    const id = missingId(detail.missing_values[0]);
    const { input } = build(detail, (draft) => {
      draft.missing[id] = { skip: false, text: "2450", when: "2026-09" };
    });
    expect(input?.missing).toEqual([
      {
        key: "income.earned_monthly_gross",
        field: "gross",
        value: { type: "money", value: { cents: 245000, currency: "EUR" } },
        valid_from: "2026-09-01",
      },
    ]);
  });

  it("asks a date for any other key", () => {
    const detail = undated(false, "code");
    const id = missingId(detail.missing_values[0]);
    const impossible = build(detail, (draft) => {
      draft.missing[id] = { skip: false, text: "dental", when: "2026-02-31" };
    });
    expect(impossible.invalid).toEqual([`${id} when`]);
    const { input } = build(detail, (draft) => {
      draft.missing[id] = { skip: false, text: "dental", when: "2026-09-14" };
    });
    expect(input?.missing[0]).toMatchObject({
      value: { type: "code", value: "dental" },
      valid_from: "2026-09-14",
    });
  });

  it.each(["", "2026-13", "2026-9"])("refuses the month %j", (when) => {
    const detail = undated(true);
    const id = missingId(detail.missing_values[0]);
    const result = build(detail, (draft) => {
      draft.missing[id] = { skip: false, text: "2450", when };
    });
    expect(result).toEqual({ input: null, invalid: [`${id} when`] });
  });
});

describe("reviewInput refuses", () => {
  it("an answer that isn't a value, and an unanswered missing value", () => {
    const detail = documents.rental_agreement;
    const [fact] = detail.facts;
    const result = build(detail, (draft) => {
      draft.facts[fact.id] = { action: "correct", text: "12,345" };
    });
    expect(result).toEqual({
      input: null,
      invalid: [fact.id, missingId(detail.missing_values[0])],
    });
  });

  it("a decision without its date, an end before its start, and a bad amount", () => {
    const detail = documents.kela_decision;
    const result = build(detail, (draft) => {
      const text = draft.decisions[decision.id].text;
      text.decision_date = "";
      text.period_end = "2026-04-30";
      text.amount = "abc";
    });
    expect(result).toEqual({
      input: null,
      invalid: [
        `${decision.id} decision_date`,
        `${decision.id} period_end`,
        `${decision.id} amount`,
      ],
    });
  });

  it("an end without a start", () => {
    const detail = documents.kela_decision;
    const result = build(detail, (draft) => {
      draft.decisions[decision.id].text.period_start = "";
      draft.decisions[decision.id].text.period_end = "2026-12-31";
    });
    expect(result.invalid).toEqual([`${decision.id} period_start`]);
  });
});
