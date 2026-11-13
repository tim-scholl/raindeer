"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useFormatter, useTranslations } from "next-intl";
import {
  useEffect,
  useId,
  useMemo,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";

import { AnswerInput } from "@/app/(app)/onboarding/answer-input";
import type { Question } from "@/app/(app)/onboarding/questions";
import { useValueFormat } from "@/components/objects/format";
import { Button } from "@/components/ui/button";
import { Card, CardHead } from "@/components/ui/card";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { ApiError, errorKey, unwrap, useCommand } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import {
  checkInput,
  defaultDrafts,
  monthChoices,
  requestOf,
  type Drafts,
  type InputError,
} from "./inputs";
import { useWhatIfLabels } from "./labels";
import { ResultView } from "./result";
import { SCENARIO_ICON } from "./type-icon";

type S = components["schemas"];
type Input = S["ScenarioInputView"];

/** How long the form waits after the last keystroke before it asks for a new result. */
const DEBOUNCE_MS = 300;

// The onboarding texts for an answer of each kind that isn't in the form's own limits.
const invalidKey = {
  money: "money",
  integer: "integer",
  boolean: "boolean",
  municipality: "municipality",
  choice: "code",
  month: "code",
} as const satisfies Record<Input["kind"], string>;

const field =
  "min-h-11 rounded-[10px] border border-input bg-card px-4 aria-invalid:border-destructive";

function useDebounced<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

/** The question `AnswerInput` renders for one of the spec's inputs. */
function questionOf(input: Input, codes: string[] | null): Question {
  return {
    id: input.name,
    fact_key: input.default_fact_key ?? input.name,
    required: input.required,
    show_if: null,
    value_type:
      input.kind === "choice" || input.kind === "municipality"
        ? "code"
        : input.kind === "month"
          ? "date"
          : input.kind,
    unit: input.kind === "money" ? "eur_per_month" : null,
    codes,
  };
}

/**
 * The form of a scenario type, generated from its catalog spec (ADR-0029): each input by its
 * kind, defaults from the case file, and a live result from the preview, asked for once the
 * answers are complete and have stopped changing. Saving stores the result as it is now.
 */
export function ScenarioForm({
  type,
  spec,
  facts,
  onSaved,
}: {
  type: S["ScenarioType"];
  spec: S["ScenarioSpecView"];
  facts: S["FactItem"][];
  onSaved: (id: string) => void;
}) {
  const t = useTranslations("whatIf");
  const tErrors = useTranslations("errors");
  const heading = useId();
  const [now] = useState(() => new Date());
  const [defaults] = useState(() => defaultDrafts(spec.inputs, facts, now));
  const [drafts, setDrafts] = useState<Drafts>(defaults);
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const save = useCommand("save_scenario");

  const request = useMemo(
    () => requestOf(spec.inputs, drafts, now),
    [spec.inputs, drafts, now],
  );
  const key = request ? JSON.stringify(request) : null;
  const settled = useDebounced(key, DEBOUNCE_MS);
  const preview = useQuery({
    queryKey: ["scenario-preview", type, settled],
    queryFn: () =>
      unwrap(
        api.POST("/v1/scenarios/preview", {
          body: { type, inputs: JSON.parse(settled!) },
        }),
      ),
    enabled: settled !== null,
    placeholderData: keepPreviousData,
    retry: false,
  });

  // Inputs the API refused, by name (a 422 names them in `loc`, never the value).
  const refused = new Set(
    [preview.error, save.error].flatMap((error) =>
      error instanceof ApiError
        ? error.problems
            .filter((p) => p.loc[0] === "inputs")
            .map((p) => String(p.loc[1]))
        : [],
    ),
  );
  const otherError = [preview.error, save.error].find(
    (error) =>
      error && !(error instanceof ApiError && error.problems.length > 0),
  );
  // The result shown is for the answers as they are now.
  const current =
    request !== null &&
    preview.data !== undefined &&
    !preview.isPlaceholderData &&
    settled === key;
  const visible = request !== null ? preview.data : undefined;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!request || !current) return;
    save
      .mutateAsync({ type, inputs: request })
      .then(({ objects }) => {
        const saved = objects.find((ref) => ref.type === "scenario");
        if (saved) onSaved(saved.id);
      })
      .catch(() => {});
  }

  return (
    <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
      <Card>
        <CardHead
          icon={SCENARIO_ICON[type]}
          title={t(`type.${type}.title`)}
          titleId={heading}
          className="items-center"
        />
        <form
          noValidate
          onSubmit={submit}
          aria-labelledby={heading}
          onBlur={(event) => {
            const name = (event.target as HTMLElement).closest<HTMLElement>(
              "[data-input]",
            )?.dataset.input;
            if (name) setTouched((prev) => ({ ...prev, [name]: true }));
          }}
          className="flex flex-col gap-5 p-card"
        >
          {spec.inputs.map((input) => (
            <Field
              key={input.name}
              input={input}
              draft={drafts[input.name] ?? ""}
              fromFile={
                defaults[input.name] !== undefined &&
                drafts[input.name] === defaults[input.name]
              }
              now={now}
              problem={
                refused.has(input.name)
                  ? "refused"
                  : touched[input.name]
                    ? checkInput(input, drafts[input.name] ?? "", now).error
                    : null
              }
              onChange={(value) =>
                setDrafts((prev) => ({ ...prev, [input.name]: value }))
              }
            />
          ))}
          <div className="flex flex-col gap-2 border-t border-border pt-4">
            <Button type="submit" disabled={!current || save.isPending}>
              {save.isPending ? t("form.saving") : t("form.save")}
            </Button>
            <p className="text-sm text-muted-foreground">
              {t("form.saveNote")}
            </p>
            {otherError && (
              <p role="alert" className="text-sm text-destructive">
                {tErrors(errorKey(otherError))}
              </p>
            )}
          </div>
        </form>
      </Card>
      <div aria-busy={preview.isFetching} className="min-w-0">
        {request === null ? (
          <Card className="p-card text-secondary-foreground">
            <p>{t("form.incomplete")}</p>
          </Card>
        ) : visible ? (
          <div className="flex flex-col gap-3">
            {!current && (
              <p role="status" className="text-sm text-muted-foreground">
                {t("form.calculating")}
              </p>
            )}
            <ResultView result={visible} spec={spec} />
          </div>
        ) : preview.isError ? null : (
          <Card role="status" className="p-card text-secondary-foreground">
            <p>{t("form.calculating")}</p>
          </Card>
        )}
      </div>
    </div>
  );
}

function Field({
  input,
  draft,
  fromFile,
  now,
  problem,
  onChange,
}: {
  input: Input;
  draft: string;
  fromFile: boolean;
  now: Date;
  problem: InputError | "refused" | null;
  onChange: (value: string) => void;
}) {
  const t = useTranslations("whatIf");
  const tOnboarding = useTranslations("onboarding");
  const labels = useWhatIfLabels();
  const formatter = useFormatter();
  const id = useId();
  const label = labels.input(input.name);
  const hasLimits =
    (input.kind === "money" || input.kind === "integer") &&
    input.minimum !== null &&
    input.maximum !== null;
  const limit = (value: number) =>
    input.kind === "money"
      ? formatter.number(value, {
          style: "currency",
          currency: "EUR",
          maximumFractionDigits: 0,
        })
      : formatter.number(value);
  const limits = hasLimits
    ? { min: limit(input.minimum!), max: limit(input.maximum!) }
    : null;
  const message =
    problem === null || problem === "missing"
      ? null
      : problem === "refused"
        ? t("form.refused")
        : problem === "range" && limits
          ? t("form.range", limits)
          : tOnboarding(`invalid.${invalidKey[input.kind]}`);
  const describedBy = cn(
    limits && `${id}-limits`,
    message && `${id}-problem`,
    fromFile && `${id}-file`,
  );
  const codes = input.codes ?? [];
  return (
    <fieldset data-input={input.name} className="flex min-w-0 flex-col gap-2">
      <legend id={`${id}-legend`} className="mb-2 font-medium">
        {label}
      </legend>
      {input.kind === "month" ? (
        <MonthSelect
          input={input}
          draft={draft}
          now={now}
          labelledBy={`${id}-legend`}
          describedBy={describedBy}
          invalid={message !== null}
          onChange={onChange}
        />
      ) : (
        <AnswerInput
          question={questionOf(input, input.kind === "choice" ? codes : null)}
          draft={draft}
          onChange={onChange}
          labels={Object.fromEntries(
            codes.map((code) => [code, labels.choice(input.name, code)]),
          )}
          labelledBy={`${id}-legend`}
          describedBy={describedBy}
          invalid={message !== null}
        />
      )}
      {limits && !message && (
        <p id={`${id}-limits`} className="text-sm text-muted-foreground">
          {t("form.limits", limits)}
        </p>
      )}
      {fromFile && (
        <p id={`${id}-file`} className="text-sm text-muted-foreground">
          {t("form.fromFile")}
        </p>
      )}
      {message && (
        <p id={`${id}-problem`} className="text-sm text-destructive">
          {message}
        </p>
      )}
    </fieldset>
  );
}

function MonthSelect({
  input,
  draft,
  now,
  labelledBy,
  describedBy,
  invalid,
  onChange,
}: {
  input: Input;
  draft: string;
  now: Date;
  labelledBy: string;
  describedBy: string;
  invalid: boolean;
  onChange: (value: string) => void;
}): ReactNode {
  const t = useTranslations("whatIf.form");
  const format = useValueFormat();
  return (
    <select
      value={draft}
      onChange={(event) => onChange(event.target.value)}
      aria-labelledby={labelledBy}
      aria-describedby={describedBy || undefined}
      aria-invalid={invalid}
      className={cn(field, "self-start")}
    >
      <option value="">{t("choose")}</option>
      {monthChoices(input, now).map((month) => (
        <option key={month} value={month}>
          {format.month(month)}
        </option>
      ))}
    </select>
  );
}
