"use client";

import { useQuery } from "@tanstack/react-query";
import {
  useFormatter,
  useLocale,
  useMessages,
  useTranslations,
} from "next-intl";
import { useEffect, useId, useRef, useState } from "react";

import { MUNICIPALITY, municipalities } from "@/app/(app)/onboarding/questions";
import { useValueFormat } from "@/components/objects/format";
import { Button } from "@/components/ui/button";
import { Card, CardHead } from "@/components/ui/card";
import {
  Sheet,
  SheetClose,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { ApiError, errorKey, unwrap, useCommand } from "@/lib/api/use-command";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { StatusChip } from "@/components/ui/status-chip";

import { useWhatIfLabels } from "./labels";
import { ResultView } from "./result";
import { SCENARIO_ICON } from "./type-icon";

type S = components["schemas"];
type Codes = Record<string, { codes?: Record<string, string> } | undefined>;

/** A municipality by its name in the locale, else its number. */
function useMunicipality() {
  const locale = useLocale();
  return (code: string) => {
    const found = municipalities.find((m) => m.code === code);
    return found ? (locale === "sv" ? found.sv : found.fi) : code;
  };
}

/**
 * A saved scenario (`GET /v1/scenarios/{id}`): what was entered and the result as it was calculated,
 * which stays as it was. A saved one can be confirmed once the change has happened.
 */
export function SavedScenario({
  id,
  catalog,
  justSaved,
  onBack,
}: {
  id: string;
  catalog: S["ScenarioTypeEntry"][];
  justSaved: boolean;
  onBack: () => void;
}) {
  const t = useTranslations("whatIf");
  const tErrors = useTranslations("errors");
  const format = useValueFormat();
  const heading = useRef<HTMLHeadingElement>(null);
  const [asking, setAsking] = useState(false);
  const query = useQuery({
    queryKey: ["scenario", id],
    queryFn: () =>
      unwrap(
        api.GET("/v1/scenarios/{scenario_id}", {
          params: { path: { scenario_id: id } },
        }),
      ),
  });
  const scenario = query.data;
  // The view replaces the form or the list: move to it.
  useEffect(() => {
    if (scenario) heading.current?.focus();
  }, [scenario?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!scenario)
    return query.isError ? (
      <p role="alert">{tErrors(errorKey(query.error))}</p>
    ) : (
      <PageSkeleton label={t("loading")} />
    );
  const spec = catalog.find((entry) => entry.code === scenario.type)?.spec;
  const when = format.timestamp(scenario.computed_at);
  const banner =
    scenario.status === "confirmed"
      ? t("saved.confirmed")
      : justSaved
        ? t("saved.justSaved")
        : null;
  return (
    <div className="flex flex-col gap-4">
      <Button variant="outline" className="w-fit" onClick={onBack}>
        {t("saved.back")}
      </Button>
      <section aria-labelledby="saved-heading">
        <Card className="gap-4 pb-card">
          <CardHead
            icon={SCENARIO_ICON[scenario.type]}
            title={t(`type.${scenario.type}.title`)}
            titleId="saved-heading"
            titleRef={heading}
            aside={
              <StatusChip
                tone={scenario.status === "confirmed" ? "success" : "neutral"}
              >
                {t(`status.${scenario.status}`)}
              </StatusChip>
            }
            className="items-center"
          />
          <div className="flex flex-col gap-4 px-card">
            {banner && <p role="status">{banner}</p>}
            <p className="text-sm text-secondary-foreground">
              {t("saved.snapshot", {
                when,
                date: format.date(scenario.rules_version),
              })}
            </p>
            <Entered inputs={scenario.inputs} spec={spec} />
            {scenario.status === "saved" && (
              <div className="flex flex-col items-start gap-2 border-t border-border pt-4">
                <Button onClick={() => setAsking(true)}>
                  {t("confirm.button")}
                </Button>
                <p className="text-sm text-muted-foreground">
                  {t("confirm.hint")}
                </p>
              </div>
            )}
          </div>
        </Card>
      </section>
      {scenario.result ? (
        <ResultView result={scenario.result} spec={spec} />
      ) : (
        <p>{t("saved.noResult")}</p>
      )}
      {scenario.result && (
        <ConfirmDialog
          open={asking}
          onOpenChange={setAsking}
          scenarioId={scenario.id}
          result={scenario.result}
          onDone={() => heading.current?.focus()}
        />
      )}
    </div>
  );
}

/**
 * The answers a scenario was calculated from, in the spec's order; the assistant's answer shows
 * the inputs it took from a question the same way.
 */
export function Entered({
  inputs,
  spec,
  title,
}: {
  inputs: Record<string, S["ScenarioInputValue"]>;
  spec: S["ScenarioSpecView"] | null | undefined;
  /** The heading; "What you entered" by default. */
  title?: string;
}) {
  const t = useTranslations("whatIf");
  const labels = useWhatIfLabels();
  const format = useValueFormat();
  const formatter = useFormatter();
  const municipality = useMunicipality();
  const names = spec
    ? spec.inputs.map((input) => input.name)
    : Object.keys(inputs);
  const text = (name: string, value: S["ScenarioInputValue"]) => {
    if (typeof value === "object") return format.amount(value);
    const kind = spec?.inputs.find((input) => input.name === name)?.kind;
    switch (kind) {
      case "month":
        return format.month(String(value));
      case "choice":
        return labels.choice(name, String(value));
      case "boolean":
        return t(value ? "saved.yes" : "saved.no");
      case "municipality":
        return municipality(String(value));
      case "integer":
        return formatter.number(Number(value));
      default:
        return String(value);
    }
  };
  const entered = names.filter((name) => name in inputs);
  if (entered.length === 0) return null;
  return (
    <div className="flex flex-col gap-1">
      <h3 className="type-item">{title ?? t("saved.entered")}</h3>
      <dl>
        {entered.map((name) => (
          <div
            key={name}
            className="grid gap-1 border-t border-border py-2 text-[15px] sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] sm:gap-4"
          >
            <dt className="text-sm text-muted-foreground">
              {labels.input(name)}
            </dt>
            <dd>{text(name, inputs[name])}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

/** What `confirm_life_event` will write, as the saved result resolved it, in words. */
export function useChangeText() {
  const t = useTranslations("whatIf.confirm");
  const tFile = useTranslations("file");
  const format = useValueFormat();
  const municipality = useMunicipality();
  const situations = (useMessages().onboarding.questions as Codes)
    .situation_main?.codes;
  const value = (change: S["ScenarioChangeView"]) => {
    const v = change.value;
    if (v.type === "integer") return tFile("persons", { count: v.value });
    if (v.type === "code")
      return change.fact_key === MUNICIPALITY
        ? municipality(v.value)
        : (situations?.[v.value] ?? v.value);
    return format.slot(v, v.type === "money" ? "eur_per_month" : null);
  };
  const timing = (change: S["ScenarioChangeView"]) =>
    [
      t("from", { month: format.month(change.first_month) }),
      change.months !== null && t("forMonths", { count: change.months }),
      change.mode === "add" && t("add"),
    ]
      .filter(Boolean)
      .join(", ");
  return { value, timing };
}

/**
 * The confirmation (ADR-0029): lists the facts confirming creates, from the saved result, and
 * what the owner decided about when and how: a change of home, household or situation only once
 * it starts, and a limited job's following month recorded with the income from before.
 */
function ConfirmDialog({
  open,
  onOpenChange,
  scenarioId,
  result,
  onDone,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  scenarioId: string;
  result: S["ScenarioResultView"];
  onDone: () => void;
}) {
  const t = useTranslations("whatIf");
  const tErrors = useTranslations("errors");
  const labels = useWhatIfLabels();
  const format = useValueFormat();
  const change = useChangeText();
  const confirm = useCommand("confirm_life_event");
  const heading = useId();
  const later = result.changes.some(
    (c) => c.months === null && c.first_month > result.current_month,
  );
  const restores = result.changes.flatMap((c) =>
    c.restore_month ? [c.restore_month] : [],
  );
  const problem = confirm.error;
  return (
    <Sheet
      open={open}
      onOpenChange={(next) => {
        if (!next) confirm.reset();
        onOpenChange(next);
      }}
    >
      <SheetContent
        closeLabel={t("confirm.close")}
        aria-describedby={`${heading}-intro`}
        onCloseAutoFocus={(event) => {
          // The button that opened this goes away once the scenario is confirmed.
          event.preventDefault();
          onDone();
        }}
        className="w-full overflow-y-auto sm:max-w-md"
      >
        <SheetHeader className="pr-14">
          <SheetTitle>{t("confirm.title")}</SheetTitle>
          <SheetDescription id={`${heading}-intro`}>
            {t("confirm.intro")}
          </SheetDescription>
        </SheetHeader>
        <div className="flex flex-col gap-4 px-4 text-[15px]">
          <div className="flex flex-col gap-1">
            <h3 className="type-item">{t("confirm.facts")}</h3>
            <ul>
              {result.changes.map((c) => (
                <li
                  key={`${c.fact_key}-${c.first_month}-${c.mode}`}
                  className="flex flex-col gap-0.5 border-t border-border py-2"
                >
                  <span>
                    <span className="font-medium">
                      {labels.fact(c.fact_key)}
                    </span>
                    : {change.value(c)}
                  </span>
                  <span className="text-sm text-muted-foreground">
                    {change.timing(c)}
                  </span>
                </li>
              ))}
            </ul>
          </div>
          {restores.map((month) => (
            <p key={month}>
              {t("confirm.restore", { month: format.month(month) })}
            </p>
          ))}
          {later && <p>{t("confirm.starts")}</p>}
          <p className="text-secondary-foreground">{t("confirm.replace")}</p>
          <p className="text-secondary-foreground">{t("confirm.notSent")}</p>
          {problem && (
            <p role="alert" className="text-destructive">
              {problem instanceof ApiError && problem.code === "not_started"
                ? t("error.not_started")
                : problem instanceof ApiError && problem.code === "stale_result"
                  ? t("error.stale_result")
                  : tErrors(errorKey(problem))}
            </p>
          )}
        </div>
        <SheetFooter>
          <Button
            disabled={confirm.isPending}
            onClick={() =>
              confirm
                .mutateAsync({ scenario_id: scenarioId })
                .then(() => onOpenChange(false))
                .catch(() => {})
            }
          >
            {confirm.isPending ? t("confirm.submitting") : t("confirm.submit")}
          </Button>
          <SheetClose asChild>
            <Button variant="outline">{t("confirm.cancel")}</Button>
          </SheetClose>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  );
}
