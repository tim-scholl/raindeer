import type { components } from "@/lib/api/schema";
import type { CommandInput } from "@/lib/api/use-command";
import { centsText, parseCents } from "@/lib/money";

type S = components["schemas"];
export type ReviewInput = CommandInput<"review_document">;
type Value = NonNullable<S["FactAnswer"]["value"]>;
type Correction = NonNullable<S["DecisionAnswer"]["corrections"]>[number];

/** The review's answers as its fields hold them; `reviewInput` reads them into the command. */
export type FactDraft = { action: S["FactAction"]; text: string };
/** `when`: the month (`YYYY-MM`) or the date, asked only when the document's validity is unknown. */
export type MissingDraft = { skip: boolean; text: string; when: string };
export type DecisionText = Record<
  | "authority"
  | "benefit"
  | "decision_date"
  | "sent_date"
  | "delivery_method"
  | "period_start"
  | "period_end"
  | "amount"
  | "income_basis_monthly",
  string
>;
export type DecisionDraft = { action: S["DecisionAction"]; text: DecisionText };
export type ReviewDraft = {
  facts: Record<string, FactDraft>;
  missing: Record<string, MissingDraft>;
  decisions: Record<string, DecisionDraft>;
};

export const missingId = (value: S["MissingValueItem"]) =>
  `${value.key} ${value.field}`;

const MONTH = /^\d{4}-(0[1-9]|1[0-2])$/;
/** A calendar day as `YYYY-MM-DD`: a text field can hold 2026-02-31. */
const isDay = (text: string) =>
  /^\d{4}-\d{2}-\d{2}$/.test(text) &&
  new Date(`${text}T00:00:00Z`).toISOString().startsWith(text);

/** A value as its field shows it. */
export function valueText(value: S["FactItem"]["value"] | Value): string {
  if (value.type === "money") return centsText(value.value.cents);
  return value.type === "code" ? value.value : "";
}

/** The value a field's text gives for a key of `type`; null when it isn't one. */
function valueOf(type: S["FactValueType"], text: string): Value | null {
  const trimmed = text.trim();
  if (type === "money") {
    const cents = parseCents(trimmed);
    return cents === null
      ? null
      : { type: "money", value: { cents, currency: "EUR" } };
  }
  // shortcut: documents map only money and code keys (docs/catalog/documents); a spec that
  // maps another type needs its input here and in the form.
  return type === "code" && trimmed ? { type: "code", value: trimmed } : null;
}

const moneyText = (value: S["SourcedMoney"] | null) =>
  value ? centsText(value.value.cents) : "";

/** A decision's correctable fields as the form shows them. */
export function decisionText(decision: S["DecisionDetail"]): DecisionText {
  return {
    authority: decision.authority ?? "",
    benefit: decision.benefit ?? "",
    decision_date: decision.decision_date?.value ?? "",
    sent_date: decision.sent_date?.value ?? "",
    delivery_method: decision.delivery_method ?? "",
    period_start: decision.period?.value.start ?? "",
    period_end: decision.period?.value.end ?? "",
    amount: moneyText(decision.amount),
    income_basis_monthly: moneyText(decision.income_basis_monthly),
  };
}

/** Everything confirmed as read; each missing value waits for a value or a skip. */
export function initialDraft(
  detail: S["DocumentDetail"],
  decisions: S["DecisionDetail"][],
): ReviewDraft {
  return {
    facts: Object.fromEntries(
      proposedFacts(detail).map((fact) => [
        fact.id,
        { action: "confirm", text: valueText(fact.value) },
      ]),
    ),
    missing: Object.fromEntries(
      detail.missing_values.map((value) => [
        missingId(value),
        { skip: false, text: "", when: "" },
      ]),
    ),
    decisions: Object.fromEntries(
      decisions.map((decision) => [
        decision.id,
        { action: "confirm", text: decisionText(decision) },
      ]),
    ),
  };
}

export const proposedFacts = (detail: S["DocumentDetail"]) =>
  detail.facts.filter((fact) => fact.status === "proposed");

/**
 * `review_document`'s input from the draft, or null with the ids of the fields that don't hold
 * an answer: a fact's id, a missing value's `missingId` (and ` when`), `<decision id> <field>`.
 * `decisions` are the document's proposed decisions.
 */
export function reviewInput(
  detail: S["DocumentDetail"],
  decisions: S["DecisionDetail"][],
  draft: ReviewDraft,
): { input: ReviewInput | null; invalid: string[] } {
  const invalid: string[] = [];

  const facts = proposedFacts(detail).map((fact) => {
    const { action, text } = draft.facts[fact.id];
    if (action !== "correct") return { fact_id: fact.id, action };
    const value = valueOf(fact.value.type, text);
    if (!value) invalid.push(fact.id);
    // The value as read is a confirmation: a correction would make it the user's own.
    else if (valueText(value) === valueText(fact.value))
      return { fact_id: fact.id, action: "confirm" as const };
    return { fact_id: fact.id, action, value };
  });

  const missing = detail.missing_values.map((slot) => {
    const id = missingId(slot);
    const { skip, text, when } = draft.missing[id];
    const answer = { key: slot.key, field: slot.field };
    if (skip) return { ...answer, value: null };
    const value = valueOf(slot.value_type, text);
    if (!value) invalid.push(id);
    if (slot.validity_known) return { ...answer, value };
    // The month's first day stands for the month (ADR-0016).
    const validFrom = slot.periodic
      ? MONTH.test(when) && `${when}-01`
      : isDay(when) && when;
    if (!validFrom) invalid.push(`${id} when`);
    return { ...answer, value, valid_from: validFrom || null };
  });

  const answers = decisions.map((decision) => {
    const { action, text } = draft.decisions[decision.id];
    const corrections =
      action === "dismiss"
        ? []
        : corrected(decision, text, (field) =>
            invalid.push(`${decision.id} ${field}`),
          );
    return { decision_id: decision.id, action, corrections };
  });

  if (invalid.length) return { input: null, invalid };
  return {
    input: {
      document_id: detail.document.id,
      facts,
      missing,
      decisions: answers,
    },
    invalid,
  };
}

/** The corrections for the fields whose text the user changed, in the API's field order. */
function corrected(
  decision: S["DecisionDetail"],
  text: DecisionText,
  refuse: (field: keyof DecisionText) => void,
): Correction[] {
  const read = decisionText(decision);
  const changed = (field: keyof DecisionText) => text[field] !== read[field];
  const required = (field: "authority" | "benefit" | "decision_date") => {
    if (!text[field] || (field === "decision_date" && !isDay(text[field])))
      refuse(field);
  };
  const date = (field: "sent_date" | "period_start" | "period_end") => {
    if (text[field] && !isDay(text[field])) refuse(field);
    return text[field] || null;
  };
  const money = (field: "amount" | "income_basis_monthly") => {
    if (!text[field].trim()) return null;
    const cents = parseCents(text[field]);
    if (cents === null) refuse(field);
    return { cents: cents ?? 0, currency: "EUR" as const };
  };

  required("authority");
  required("benefit");
  required("decision_date");
  const corrections: Correction[] = [];
  if (changed("authority"))
    corrections.push({
      field: "authority",
      value: text.authority as S["Authority"],
    });
  if (changed("benefit"))
    corrections.push({
      field: "benefit",
      value: text.benefit as S["BenefitCode"],
    });
  if (changed("decision_date"))
    corrections.push({ field: "decision_date", value: text.decision_date });
  if (changed("sent_date"))
    corrections.push({ field: "sent_date", value: date("sent_date") });
  if (changed("delivery_method"))
    corrections.push({
      field: "delivery_method",
      value: (text.delivery_method || null) as S["DeliveryMethod"] | null,
    });
  if (changed("period_start") || changed("period_end")) {
    const start = date("period_start");
    const end = date("period_end");
    if (end && !start) refuse("period_start");
    else if (start && end && end < start) refuse("period_end");
    corrections.push({ field: "period", value: start ? { start, end } : null });
  }
  if (changed("amount"))
    corrections.push({ field: "amount", value: money("amount") });
  if (changed("income_basis_monthly"))
    corrections.push({
      field: "income_basis_monthly",
      value: money("income_basis_monthly"),
    });
  return corrections;
}
