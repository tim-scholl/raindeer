import type { components } from "@/lib/api/schema";

import municipalities from "./municipalities.json";

type S = components["schemas"];
export type Catalog = S["OnboardingCatalog"];
export type Question = S["OnboardingQuestion"];
export type Answer = S["OnboardingAnswer"]["value"];
/** Answers so far by fact key. */
export type Answers = Partial<Record<string, Answer>>;

// Statistics Finland's municipalities 2026 (kunta_1_20260101, data.stat.fi, CC BY 4.0): the
// registry's `housing.municipality` is a three-digit municipality number without a code list.
export { municipalities };
const MUNICIPALITY = "housing.municipality";

/** The codes `question` accepts; null for any. */
const codesOf = (question: Question) =>
  question.codes ??
  (question.fact_key === MUNICIPALITY
    ? municipalities.map((m) => m.code)
    : null);

/** Whether `question` is asked given `answers`; the same rule as the API's `queries/me.py`. */
export function shown(question: Question, answers: Answers): boolean {
  const rule = question.show_if;
  if (!rule) return true;
  const answer = answers[rule.fact_key];
  if ("answered" in rule) return answer !== undefined;
  return answer?.type === "code" && rule.in.includes(answer.value);
}

/** The questions asked given `answers`, in catalog order. */
export const visible = (catalog: Catalog, answers: Answers) =>
  catalog.sections
    .flatMap((section) => section.questions)
    .filter((question) => shown(question, answers));

/**
 * Euros as typed (`850`, `850,50`, `1 200.5`) in cents, by string arithmetic so no float rounds
 * a cent away; null when it isn't a non-negative amount with at most two decimals.
 */
export function parseCents(text: string): number | null {
  const match = /^(\d+)(?:[.,](\d{1,2}))?$/.exec(text.replace(/\s/g, ""));
  if (!match) return null;
  const cents =
    Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0"));
  return Number.isSafeInteger(cents) ? cents : null;
}

/** An answer as the text its input shows, to prefill the field. */
export function draftOf(answer: Answer | undefined): string {
  if (!answer) return "";
  switch (answer.type) {
    case "money": {
      const { cents } = answer.value;
      const rest = cents % 100;
      return rest
        ? `${Math.floor(cents / 100)},${String(rest).padStart(2, "0")}`
        : String(cents / 100);
    }
    case "integer":
      return String(answer.value);
    case "boolean":
      return answer.value ? "yes" : "no";
    case "date":
    case "code":
      return answer.value;
    case "period":
      return answer.value.start;
  }
}

/** The answer for `question` from its field's text; null when the text isn't one. */
export function answerOf(question: Question, draft: string): Answer | null {
  const text = draft.trim();
  if (!text) return null;
  switch (question.value_type) {
    case "money": {
      const cents = parseCents(text);
      return cents === null
        ? null
        : { type: "money", value: { cents, currency: "EUR" } };
    }
    case "integer":
      return /^\d+$/.test(text) && Number.isSafeInteger(Number(text))
        ? { type: "integer", value: Number(text) }
        : null;
    case "boolean":
      return text === "yes" || text === "no"
        ? { type: "boolean", value: text === "yes" }
        : null;
    case "date":
      return /^\d{4}-\d{2}-\d{2}$/.test(text)
        ? { type: "date", value: text }
        : null;
    case "code":
      return codesOf(question)?.includes(text) !== false
        ? { type: "code", value: text }
        : null;
    case "period":
      // shortcut: no catalog question asks for a period; add its input when one does.
      return null;
  }
}
