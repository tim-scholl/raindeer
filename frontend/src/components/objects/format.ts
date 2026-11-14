import { useFormatter, useTranslations } from "next-intl";

import type { components } from "@/lib/api/schema";

type S = components["schemas"];
type Slot = S["ResolvedSlot"]["value"];

// API dates are calendar dates: formatted at UTC midnight, they can't move a day in any zone.
const day = (value: string) => new Date(`${value}T00:00:00Z`);
const dateOnly = { dateStyle: "long", timeZone: "UTC" } as const;
const shortDate = { dateStyle: "medium", timeZone: "UTC" } as const;

/**
 * Formats API values as text for the locale; messages take them as arguments. Nothing here
 * computes a value (AGENTS.md rule 1).
 */
export function useValueFormat() {
  const format = useFormatter();
  const t = useTranslations("objects.value");
  const date = (value: string) => format.dateTime(day(value), dateOnly);
  const amount = (value: S["Money"], unit?: S["SlotUnit"] | null) => {
    const text = format.number(value.cents / 100, {
      style: "currency",
      currency: value.currency,
    });
    return unit === "eur_per_month" ? t("perMonth", { amount: text }) : text;
  };
  const period = (value: S["DatePeriod"]) =>
    value.end === null
      ? t("from", { start: date(value.start) })
      : format.dateTimeRange(day(value.start), day(value.end), dateOnly);
  /** "Sep 1, 2026 – Apr 30, 2027": a period where the long one is too wide (a stat tile). */
  const shortPeriod = (value: S["DatePeriod"]) =>
    value.end === null
      ? t("from", { start: format.dateTime(day(value.start), shortDate) })
      : format.dateTimeRange(day(value.start), day(value.end), shortDate);
  /** A claim slot's resolved value (ADR-0024), by its type and unit. */
  const slot = (value: Slot, unit: S["SlotUnit"] | null) => {
    switch (value.type) {
      case "money":
        return amount(value.value, unit);
      case "integer":
        return unit === "days"
          ? t("days", { count: value.value })
          : format.number(value.value);
      case "boolean":
        return t(value.value ? "yes" : "no");
      case "date":
        return date(value.value);
      case "period":
        return period(value.value);
      case "code":
        // shortcut: the raw code; labels come when the resolver (task 7.11) lists its code slots.
        return value.value;
    }
  };
  return {
    amount,
    date,
    period,
    shortPeriod,
    /** "23 Oct": the date column of Now's and Timeline's entries. */
    shortDate: (value: string) =>
      format.dateTime(day(value), {
        day: "numeric",
        month: "short",
        timeZone: "UTC",
      }),
    /** "October 2026": the month an API date falls in, as Timeline groups entries. */
    month: (value: string) =>
      format.dateTime(day(value), {
        month: "long",
        year: "numeric",
        timeZone: "UTC",
      }),
    /** "Oct", or "Oct 2026" with `year`: a month on Timeline's strip. */
    monthShort: (value: string, year = false) =>
      format.dateTime(day(value), {
        month: "short",
        ...(year && { year: "numeric" }),
        timeZone: "UTC",
      }),
    /** A moment as a short date, "Oct 5, 2026": when a document arrived, on its card. */
    shortTimestamp: (value: string) =>
      format.dateTime(new Date(value), { dateStyle: "medium" }),
    /** A moment (an event, a reminder), in the configured zone, Europe/Helsinki. */
    timestamp: (value: string) =>
      format.dateTime(new Date(value), {
        dateStyle: "long",
        timeStyle: "short",
      }),
    slot,
    /**
     * A slot inside model text: a count of days goes bare, since the model writes the word after
     * it in its case ("30 päivän kuluessa"), as the letter does (drafts/drafted.py).
     */
    slotInText: (value: Slot, unit: S["SlotUnit"] | null) =>
      value.type === "integer" && unit === "days"
        ? format.number(value.value)
        : slot(value, unit),
  };
}
