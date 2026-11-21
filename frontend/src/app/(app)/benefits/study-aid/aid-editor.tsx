"use client";

import { useTranslations } from "next-intl";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";

import { useValueFormat } from "@/components/objects/format";
import { Button } from "@/components/ui/button";
import type { components } from "@/lib/api/schema";
import { errorKey, useCommand } from "@/lib/api/use-command";
import { centsText, parseCents } from "@/lib/money";
import { cn } from "@/lib/utils";

type S = components["schemas"];

type Row = { month: string; checked: boolean; amount: string };

const field =
  "min-h-11 w-full rounded-[10px] border border-input bg-card px-4 aria-invalid:border-destructive disabled:opacity-50";

/** The year's months as the editor starts: a month with aid is checked, with its amount. */
const rowsOf = (months: S["StudyAidMonthView"][]): Row[] =>
  months.map((m) => ({
    month: m.month,
    checked: m.aid_status !== null,
    amount: m.aid_status !== null ? centsText(m.aid.value.cents) : "",
  }));

/**
 * The months the student gets study grant (ADR-0034, 2; D9): a checkbox and an amount for each of
 * the year's twelve, grant and housing supplement together, and one amount to put in every month.
 * Saving runs `record_study_aid` with all twelve (an unchecked month is sent as zero, which
 * removes it; a month that hasn't changed is left alone by the command). The amounts are typed by
 * the student and sent as they are typed; none is worked out here. `focusOnOpen` moves focus to
 * the heading when the student has just opened the editor (not when the page starts with it);
 * Cancel closes it without saving.
 */
export function AidEditor({
  year,
  months,
  focusOnOpen,
  onSaved,
  onCancel,
}: {
  year: number;
  months: S["StudyAidMonthView"][];
  focusOnOpen: boolean;
  onSaved: () => void;
  onCancel: () => void;
}) {
  const t = useTranslations("benefits.studyAid.editor");
  const tErrors = useTranslations("errors");
  const format = useValueFormat();
  const heading = useId();
  const title = useRef<HTMLHeadingElement>(null);
  const [rows, setRows] = useState(() => rowsOf(months));
  const [copy, setCopy] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const save = useCommand("record_study_aid");
  useEffect(() => {
    if (focusOnOpen) title.current?.focus();
  }, [focusOnOpen]);

  const set = (month: string, change: Partial<Row>) => {
    setRows(rows.map((r) => (r.month === month ? { ...r, ...change } : r)));
    save.reset();
  };
  // A checked month needs an amount above zero; unchecking it is how a month is removed.
  const cents = (row: Row) => (row.checked ? parseCents(row.amount) : 0);
  const invalid = (row: Row) => row.checked && !cents(row);
  const copyCents = parseCents(copy);
  const initial = rowsOf(months);
  const changed = rows.some(
    (r, i) =>
      r.checked !== initial[i].checked || r.amount !== initial[i].amount,
  );

  function submit(event: FormEvent) {
    event.preventDefault();
    setSubmitted(true);
    if (!changed || rows.some(invalid)) return;
    // `mutateAsync`: the refetch after the command can replace this form before a callback of
    // `mutate` would run; the error is shown from the mutation's state.
    save
      .mutateAsync({
        year,
        months: rows.map((r) => ({
          month: r.month,
          amount: { cents: cents(r)!, currency: "EUR" },
        })),
      })
      .then(onSaved)
      .catch(() => {});
  }

  return (
    <form
      noValidate
      onSubmit={submit}
      aria-labelledby={heading}
      className="flex flex-col gap-4"
    >
      <div className="flex flex-col gap-1">
        <h3 ref={title} id={heading} tabIndex={-1} className="type-item">
          {t("title", { year })}
        </h3>
        <p className="text-sm text-secondary-foreground">{t("intro")}</p>
      </div>
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex min-w-0 flex-col gap-1.5 text-sm">
          <span className="font-medium">{t("copyLabel")}</span>
          <input
            inputMode="decimal"
            value={copy}
            onChange={(event) => setCopy(event.target.value)}
            className={cn(field, "w-40")}
          />
        </label>
        <Button
          type="button"
          variant="outline"
          disabled={copyCents === null || copyCents === 0}
          onClick={() => {
            setRows(rows.map((r) => ({ ...r, checked: true, amount: copy })));
            save.reset();
          }}
        >
          {t("copy")}
        </Button>
      </div>
      <ul className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
        {rows.map((row) => {
          const error = submitted && invalid(row);
          const label = format.month(row.month);
          const errorId = `${heading}-${row.month}`;
          return (
            <li key={row.month} className="flex flex-col gap-1">
              <div className="flex items-center gap-3">
                <label className="flex min-h-11 min-w-0 flex-1 items-center gap-3">
                  <input
                    type="checkbox"
                    checked={row.checked}
                    onChange={(event) =>
                      set(row.month, { checked: event.target.checked })
                    }
                    className="size-4 shrink-0 accent-primary"
                  />
                  <span className="min-w-0">{label}</span>
                </label>
                <input
                  inputMode="decimal"
                  aria-label={t("amount", { month: label })}
                  aria-invalid={error || undefined}
                  aria-describedby={error ? errorId : undefined}
                  disabled={!row.checked}
                  value={row.amount}
                  onChange={(event) =>
                    set(row.month, { amount: event.target.value })
                  }
                  className={cn(field, "w-32 shrink-0")}
                />
              </div>
              {error && (
                <p id={errorId} className="text-sm text-destructive">
                  {t("invalid", { month: label })}
                </p>
              )}
            </li>
          );
        })}
      </ul>
      {save.isError && (
        <p role="alert" className="text-destructive">
          {tErrors(errorKey(save.error))}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" pending={save.isPending} disabled={!changed}>
          {save.isPending ? t("saving") : t("save")}
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={save.isPending}
          onClick={onCancel}
        >
          {t("cancel")}
        </Button>
      </div>
    </form>
  );
}
