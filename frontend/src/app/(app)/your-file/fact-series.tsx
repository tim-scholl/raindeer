"use client";

import { ChevronDown } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useRef, useState, type RefObject } from "react";

import type { Question } from "@/app/(app)/onboarding/questions";
import { ActionButtons, type OnRun } from "@/components/objects/action-buttons";
import { useValueFormat } from "@/components/objects/format";
import { Button } from "@/components/ui/button";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

import { CorrectFact } from "./correct-fact";
import {
  CorrectButton,
  OriginValue,
  ToCheckChip,
  useCorrection,
} from "./fact-row";
import type { FileRow } from "./file-rows";

type S = components["schemas"];
type Series = Extract<FileRow, { kind: "series" }>;

// A periodic fact always has its month (ADR-0016).
const monthOf = (fact: S["FactItem"]) => fact.valid_from!;

/**
 * A value recorded month by month (earned income) as one row: the newest month's value, and the
 * months in a small table behind it, each correctable. The table is open while a month waits to
 * be checked.
 */
export function SeriesRow({
  row,
  label,
  question,
  focusId,
  onFocused,
  onCorrected,
}: {
  row: Series;
  label: string;
  question: Question | undefined;
  focusId: string | undefined;
  onFocused: () => void;
  onCorrected: (id: string) => void;
}) {
  const t = useTranslations("file");
  const format = useValueFormat();
  const id = useId();
  const tableId = useId();
  const [open, setOpen] = useState(row.toCheck);
  const toggle = useRef<HTMLButtonElement>(null);
  return (
    <div
      role="listitem"
      aria-labelledby={id}
      className="flex flex-col gap-1.5 py-3.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
        <span id={id} className="text-sm text-muted-foreground">
          {label}
        </span>
        {row.toCheck && <ToCheckChip />}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
        <span className="flex flex-col items-start">
          <OriginValue fact={row.shown} question={question} />
          <span className="type-small text-muted-foreground">
            {format.month(monthOf(row.shown))}
          </span>
        </span>
        <Button
          ref={toggle}
          variant="ghost"
          size="lg"
          aria-expanded={open}
          // Only while the table is there to point at.
          aria-controls={open ? tableId : undefined}
          onClick={() => setOpen(!open)}
        >
          <ChevronDown
            aria-hidden
            className={cn(
              "transition-transform duration-(--motion-base)",
              open && "rotate-180",
            )}
          />
          {open
            ? t("months.hide")
            : t("months.show", { count: row.months.length })}
        </Button>
      </div>
      {open && (
        <div id={tableId} className="motion-reveal">
          <table className="w-full text-sm">
            <caption className="sr-only">
              {t("months.caption", { label })}
            </caption>
            <thead>
              <tr className="type-small text-muted-foreground">
                <th scope="col" className="py-2 pe-3 text-start font-medium">
                  {t("months.month")}
                </th>
                <th scope="col" className="py-2 text-start font-medium">
                  {t("months.value")}
                </th>
              </tr>
            </thead>
            <tbody>
              {row.months.map((month) => (
                <MonthRow
                  key={month.id}
                  fact={month}
                  label={t("months.of", {
                    label,
                    month: format.month(monthOf(month)),
                  })}
                  question={question}
                  focus={month.id === focusId}
                  onFocused={onFocused}
                  onCorrected={onCorrected}
                  toggle={toggle}
                />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** A month: its value with its origin, and its correction in place. */
function MonthRow({
  fact,
  label,
  question,
  focus,
  onFocused,
  onCorrected,
  toggle,
}: {
  fact: S["FactItem"];
  /** "Earned income, gross, August 2026": the month's control names. */
  label: string;
  question: Question | undefined;
  focus: boolean;
  onFocused: () => void;
  onCorrected: (id: string) => void;
  /** Takes the focus once a month is dismissed, as its row goes. */
  toggle: RefObject<HTMLButtonElement | null>;
}) {
  const format = useValueFormat();
  const { correcting, button, start, cancel } = useCorrection(focus, onFocused);
  const toCheck = fact.status === "proposed";
  const correctable = question && fact.actions.includes("correct_fact");
  const correct = correctable && (
    <CorrectButton ref={button} label={label} onClick={start} />
  );
  const onRun: OnRun = (action, result) => {
    if (action === "dismiss_fact")
      result.then(() => toggle.current?.focus()).catch(() => undefined);
  };
  return (
    <tr className="border-t border-border align-top">
      <th scope="row" className="py-3 pe-3 text-start font-normal">
        <span className="flex min-h-9 flex-col items-start justify-center gap-1">
          {format.month(monthOf(fact))}
          {toCheck && <ToCheckChip />}
        </span>
      </th>
      <td className="py-3">
        {correcting && question ? (
          <div className="flex flex-col items-start gap-3">
            <OriginValue fact={fact} question={question} />
            <CorrectFact
              fact={fact}
              question={question}
              label={label}
              onCancel={cancel}
              onCorrected={onCorrected}
            />
          </div>
        ) : toCheck ? (
          // A month to check: its value, then a bar with its confirm, dismiss and correct.
          <div className="flex flex-col items-start gap-1">
            <span className="flex min-h-9 items-center">
              <OriginValue fact={fact} question={question} />
            </span>
            <div className="flex flex-wrap items-start gap-2">
              <ActionButtons
                actions={fact.actions}
                on={{ type: "fact", id: fact.id }}
                onRun={onRun}
              />
              {correct && <span className="pt-2.5">{correct}</span>}
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center justify-between gap-x-3">
            <span className="flex min-h-9 items-center">
              <OriginValue fact={fact} question={question} />
            </span>
            {correct}
          </div>
        )}
      </td>
    </tr>
  );
}
