import { municipalities } from "@/app/(app)/onboarding/questions";
import type { components } from "@/lib/api/schema";
import { centsText, parseCents } from "@/lib/money";

type S = components["schemas"];
type Input = S["ScenarioInputView"];

/** The form's answers as the fields show them, by input name. */
export type Drafts = Record<string, string>;
/** What the request carries for an input (the API's `ScenarioInputValueInput`). */
export type InputValue = S["ScenarioInputValueInput"];
export type InputError = "missing" | "invalid" | "range";

/** The calendar day in Helsinki (`YYYY-MM-DD`), where the API reckons its current month. */
export function today(now: Date): string {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Helsinki",
  }).format(now);
}

/**
 * The months a month input offers, as the first day of each, from the spec's offsets from the
 * current month. Only the choices; the API checks them again.
 */
export function monthChoices(input: Input, now: Date): string[] {
  const [year, month] = today(now).split("-").map(Number);
  const first = input.min_offset ?? 0;
  const last = input.max_offset ?? first;
  const months: string[] = [];
  for (let offset = first; offset <= last; offset++) {
    const index = year * 12 + (month - 1) + offset;
    const y = Math.floor(index / 12);
    const m = (index % 12) + 1;
    months.push(`${y}-${String(m).padStart(2, "0")}-01`);
  }
  return months;
}

const inLimits = (value: number, input: Input) =>
  (input.minimum === null || value >= input.minimum) &&
  (input.maximum === null || value <= input.maximum);

/**
 * The fact an input's default reads: the newest confirmed fact that started by today. Its
 * `valid_to` is ignored, as D17's carry-forward ignores it. A fact without a start counts as the
 * oldest.
 */
function currentFact(facts: S["FactItem"][], key: string, now: Date) {
  const day = today(now);
  return facts
    .filter(
      (fact) =>
        fact.key === key &&
        fact.status === "confirmed" &&
        (fact.valid_from === null || fact.valid_from <= day),
    )
    .sort((a, b) => (a.valid_from ?? "").localeCompare(b.valid_from ?? ""))
    .at(-1);
}

/**
 * The answers the case file already holds (`default_fact_key`), as the fields show them. A value
 * outside the input's limits (current earned income of 0 against a minimum pay of 1) is not a
 * default: that field starts empty.
 */
export function defaultDrafts(
  inputs: Input[],
  facts: S["FactItem"][],
  now: Date,
): Drafts {
  const drafts: Drafts = {};
  for (const input of inputs) {
    if (input.default_fact_key === null) continue;
    const value = currentFact(facts, input.default_fact_key, now)?.value;
    if (!value) continue;
    if (
      input.kind === "money" &&
      value.type === "money" &&
      inLimits(value.value.cents / 100, input)
    )
      drafts[input.name] = centsText(value.value.cents);
    else if (
      input.kind === "integer" &&
      value.type === "integer" &&
      inLimits(value.value, input)
    )
      drafts[input.name] = String(value.value);
    else if (input.kind === "municipality" && value.type === "code")
      drafts[input.name] = value.value;
  }
  return drafts;
}

/**
 * The fields of the form for inputs a simulation took from a question (`CatalogSimulationView`),
 * as the person would have typed them. Only the spec's own inputs; the form checks them as it
 * checks any answer.
 */
export function draftsOf(
  inputs: Input[],
  taken: Record<string, S["ScenarioInputValue"]>,
): Drafts {
  const drafts: Drafts = {};
  for (const input of inputs) {
    const value = taken[input.name];
    if (value === undefined) continue;
    if (typeof value === "object") drafts[input.name] = centsText(value.cents);
    else if (typeof value === "boolean")
      drafts[input.name] = value ? "yes" : "no";
    else drafts[input.name] = String(value);
  }
  return drafts;
}

/**
 * The form's first answers. Taken from a simulation they are its inputs alone: an optional input
 * it left out stays empty, since the engine ran without it and the case file's value would make
 * the form's preview a different calculation. Otherwise the case file's defaults.
 */
export function initialDrafts(
  inputs: Input[],
  facts: S["FactItem"][],
  now: Date,
  taken?: Drafts,
): Drafts {
  return taken ? { ...taken } : defaultDrafts(inputs, facts, now);
}

/** An answer's value for the request, or why it is none. An optional input left empty is fine. */
export function checkInput(
  input: Input,
  draft: string,
  now: Date,
): { value: InputValue | null; error: InputError | null } {
  const text = draft.trim();
  const fail = (error: InputError) => ({ value: null, error });
  if (!text)
    return input.required ? fail("missing") : { value: null, error: null };
  const ok = (value: InputValue) => ({ value, error: null });
  switch (input.kind) {
    case "money": {
      const cents = parseCents(text);
      if (cents === null) return fail("invalid");
      return inLimits(cents / 100, input)
        ? ok({ cents, currency: "EUR" })
        : fail("range");
    }
    case "integer": {
      if (!/^\d+$/.test(text) || !Number.isSafeInteger(Number(text)))
        return fail("invalid");
      return inLimits(Number(text), input) ? ok(Number(text)) : fail("range");
    }
    case "month":
      return monthChoices(input, now).includes(text)
        ? ok(text)
        : fail("invalid");
    case "choice":
      return input.codes?.includes(text) ? ok(text) : fail("invalid");
    case "boolean":
      return text === "yes" || text === "no"
        ? ok(text === "yes")
        : fail("invalid");
    case "municipality":
      return municipalities.some((m) => m.code === text)
        ? ok(text)
        : fail("invalid");
  }
}

/** The request's inputs, or null while a required answer is missing or wrong. */
export function requestOf(
  inputs: Input[],
  drafts: Drafts,
  now: Date,
): Record<string, InputValue> | null {
  const request: Record<string, InputValue> = {};
  for (const input of inputs) {
    const { value, error } = checkInput(input, drafts[input.name] ?? "", now);
    if (error) return null;
    if (value !== null) request[input.name] = value;
  }
  return request;
}
