"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useId, useState } from "react";

import { useValueFormat } from "@/components/objects/format";
import { Amount } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { ApiError, errorKey, unwrap } from "@/lib/api/use-command";

import { useDebounced } from "./use-debounced";
import { Verdict } from "./verdict";

type S = components["schemas"];

/** How long to wait after the last change before asking for a new answer (as the What if form). */
const DEBOUNCE_MS = 300;
// The slider's range and step, in euros: bounds of the control, not figures shown as facts. The
// top of the range grows to hold an estimate above it.
const PAY_MAX = 6000;
const PAY_STEP = 50;

const sliderMax = (estimateCents: number) =>
  Math.max(PAY_MAX, Math.ceil(estimateCents / 100 / PAY_STEP) * PAY_STEP);

/**
 * What would change if the pay of the months not yet recorded were another, or if some months of
 * grant were given up (D11), asked of `POST /v1/study-aid/preview` once the controls have been
 * still for a moment. Nothing is saved. The slider and the checkboxes only choose what is sent:
 * the pay is the slider's value in euros, the months are the view's own; every figure and the
 * months to cancel or return come back from the API.
 */
export function WhatIfControls({
  year,
  result,
  returnBy,
}: {
  year: number;
  result: S["StudyAidResultView"];
  returnBy: string;
}) {
  const t = useTranslations("benefits.studyAid.whatIf");
  const tErrors = useTranslations("errors");
  const format = useValueFormat();
  const heading = useId();
  const estimate = result.estimate?.value ?? null;
  // Null: the pay is the estimate, as the file has it.
  const [pay, setPay] = useState<number | null>(null);
  const [givenUp, setGivenUp] = useState<string[]>([]);
  const aidMonths = result.months.filter((m) => m.aid_status !== null);
  const suggested = result.give_up?.months.map((m) => m.month) ?? [];

  const asked =
    pay === null && givenUp.length === 0
      ? null
      : JSON.stringify({
          year,
          ...(pay !== null && {
            expected_earned: { cents: pay * 100, currency: "EUR" },
          }),
          given_up: [...givenUp].sort(),
        });
  const settled = useDebounced(asked, DEBOUNCE_MS);
  const preview = useQuery({
    queryKey: ["study-aid-preview", "card", settled],
    queryFn: () =>
      unwrap(api.POST("/v1/study-aid/preview", { body: JSON.parse(settled!) })),
    enabled: settled !== null,
    placeholderData: keepPreviousData,
    retry: false,
  });
  const answer = settled !== null ? preview.data : undefined;
  const refused =
    preview.error instanceof ApiError && preview.error.status === 422;
  const waiting = asked !== null && (settled !== asked || preview.isFetching);

  const toggle = (month: string, on: boolean) =>
    setGivenUp(on ? [...givenUp, month] : givenUp.filter((m) => m !== month));

  return (
    <section aria-labelledby={heading} className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h3 id={heading} className="type-item">
          {t("title")}
        </h3>
        <p className="text-sm text-secondary-foreground">{t("intro")}</p>
      </div>

      {estimate && (
        <div className="flex flex-col gap-1">
          <span className="font-medium">{t("payLabel")}</span>
          <Slider
            value={
              pay ?? Math.round(estimate.cents / 100 / PAY_STEP) * PAY_STEP
            }
            onValueChange={setPay}
            min={0}
            max={sliderMax(estimate.cents)}
            step={PAY_STEP}
            label={t("payLabel")}
            valueText={format.amount(
              pay === null
                ? estimate
                : { cents: pay * 100, currency: estimate.currency },
              "eur_per_month",
            )}
          />
          <p className="flex flex-wrap items-center gap-2 text-sm text-secondary-foreground">
            {pay === null ? (
              <>
                {t("payEstimated", {
                  pay: format.amount(estimate, "eur_per_month"),
                })}
                <ProvenanceBadge kind="estimated" />
              </>
            ) : (
              t("pay", {
                pay: format.amount(
                  { cents: pay * 100, currency: estimate.currency },
                  "eur_per_month",
                ),
              })
            )}
          </p>
        </div>
      )}

      {aidMonths.length > 0 && (
        <fieldset className="flex flex-col gap-1">
          <legend className="font-medium">{t("giveUpLegend")}</legend>
          <ul className="grid gap-x-6 sm:grid-cols-2">
            {aidMonths.map((m) => (
              <li key={m.month}>
                <label className="flex min-h-11 items-center gap-3">
                  <input
                    type="checkbox"
                    checked={givenUp.includes(m.month)}
                    onChange={(event) => toggle(m.month, event.target.checked)}
                    className="size-4 shrink-0 accent-primary"
                  />
                  <span>
                    {t("option", {
                      month: format.month(m.month),
                      amount: format.amount(m.aid.value),
                      status: m.aid_status!,
                    })}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        </fieldset>
      )}

      <div className="flex flex-wrap gap-2">
        {suggested.length > 0 && (
          <Button
            type="button"
            variant="outline"
            onClick={() => setGivenUp(suggested)}
          >
            {t("suggested")}
          </Button>
        )}
        <Button
          type="button"
          variant="ghost"
          disabled={asked === null}
          onClick={() => {
            setPay(null);
            setGivenUp([]);
          }}
        >
          {t("reset")}
        </Button>
      </div>

      <div
        aria-busy={waiting}
        className="flex flex-col gap-3 rounded-xl bg-muted/50 p-4 empty:hidden"
      >
        {waiting && (
          <p role="status" className="text-sm text-muted-foreground">
            {t("calculating")}
          </p>
        )}
        {refused && <p role="alert">{t("refused")}</p>}
        {preview.isError && !refused && (
          <p role="alert">{tErrors(errorKey(preview.error))}</p>
        )}
        {answer && !refused && (
          <PreviewResult
            year={year}
            view={answer}
            now={result}
            returnBy={returnBy}
          />
        )}
      </div>
    </section>
  );
}

function PreviewResult({
  year,
  view,
  now,
  returnBy,
}: {
  year: number;
  view: S["StudyAidView"];
  now: S["StudyAidResultView"];
  returnBy: string;
}) {
  const t = useTranslations("benefits.studyAid.whatIf");
  const after = view.result;
  if (!after || view.reason !== null) return <p>{t("noResult")}</p>;
  const rows: [string, S["SourcedMoney"] | null, S["SourcedMoney"] | null][] = [
    [t("counted", { year }), now.projection, after.projection],
    [t("limit"), now.limit, after.limit],
    [t("excess"), now.excess, after.excess],
  ];
  const recovery = (r: S["RecoveryView"] | null) =>
    r && r.months.length > 0 ? (
      <Cell value={r.total} />
    ) : (
      <span>{t("nothing")}</span>
    );
  return (
    <>
      {/* Scrolls sideways on a narrow screen: focusable, so the keyboard can scroll it (WCAG 2.1.1). */}
      <div
        role="group"
        aria-label={t("caption", { year })}
        tabIndex={0}
        className="overflow-x-auto rounded-[6px] outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        <table className="w-full min-w-[19rem] text-[15px] tabular-nums">
          <caption className="sr-only">{t("caption", { year })}</caption>
          <thead>
            <tr>
              <td />
              <th
                scope="col"
                className="py-2 pl-3 text-right text-sm font-normal text-muted-foreground"
              >
                {t("before")}
              </th>
              <th
                scope="col"
                className="py-2 pl-3 text-right text-sm font-normal text-muted-foreground"
              >
                {t("after")}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, a, b]) => (
              <tr key={label} className="border-t border-border">
                <th scope="row" className="py-2 pr-3 text-left font-normal">
                  {label}
                </th>
                <td className="py-2 pl-3 text-right align-top">
                  {a && <Cell value={a} />}
                </td>
                <td className="py-2 pl-3 text-right align-top">
                  {b && <Cell value={b} />}
                </td>
              </tr>
            ))}
            <tr className="border-t border-border">
              <th scope="row" className="py-2 pr-3 text-left font-normal">
                {t("recovery")}
              </th>
              <td className="py-2 pl-3 text-right align-top">
                {recovery(now.recovery)}
              </td>
              <td className="py-2 pl-3 text-right align-top">
                {recovery(after.recovery)}
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <Verdict result={after} returnBy={returnBy} live />
    </>
  );
}

function Cell({ value }: { value: S["SourcedMoney"] }) {
  return (
    <span className="flex flex-col items-end gap-1">
      <Amount value={value.value} />
      <ProvenanceBadge kind={value.provenance} />
    </span>
  );
}
