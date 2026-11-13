"use client";

import { useQueries } from "@tanstack/react-query";
import {
  Check,
  FileQuestion,
  ListChecks,
  Pencil,
  Scale,
  X,
  type LucideIcon,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";

import { Period } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHead } from "@/components/ui/card";
import { SegmentedControl } from "@/components/ui/segmented-control";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap, useCommand } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { useCodes, useFactLabel, useFactValue } from "./labels";
import {
  initialDraft,
  missingId,
  proposedFacts,
  reviewInput,
  type DecisionText,
  type ReviewDraft,
} from "./review";

type S = components["schemas"];

// A card's entries as rows split by a line.
const row =
  "flex min-w-0 flex-col border-t border-border pt-4 first:border-t-0 first:pt-0";
const field =
  "min-h-11 rounded-[10px] border border-input bg-card px-4 aria-invalid:border-destructive disabled:opacity-50";
const option = "flex min-h-11 items-center gap-3";

/**
 * The review of a document awaiting it (ADR-0016): every proposed value confirmed, corrected or
 * dismissed, every missing one given or skipped, every proposed decision confirmed (with its
 * corrections) or dismissed, sent as one `review_document`.
 */
export function ReviewForm({
  detail,
  onDone,
}: {
  detail: S["DocumentDetail"];
  onDone: () => void;
}) {
  const t = useTranslations("documents.review");
  const tErrors = useTranslations("errors");
  const proposed = detail.decisions.filter((d) => d.status === "proposed");
  const decisions = useQueries({
    queries: proposed.map((decision) => ({
      queryKey: ["decisions", decision.id],
      queryFn: () =>
        unwrap(
          api.GET("/v1/decisions/{decision_id}", {
            params: { path: { decision_id: decision.id } },
          }),
        ),
    })),
  });
  const failed = decisions.find((query) => query.isError);
  if (failed) return <p role="alert">{tErrors(errorKey(failed.error))}</p>;
  if (decisions.some((query) => !query.data))
    return <p role="status">{t("loading")}</p>;
  return (
    <Form
      detail={detail}
      decisions={decisions.map((query) => query.data!)}
      onDone={onDone}
    />
  );
}

type Update = (change: (draft: ReviewDraft) => void) => void;

function Form({
  detail,
  decisions,
  onDone,
}: {
  detail: S["DocumentDetail"];
  decisions: S["DecisionDetail"][];
  onDone: () => void;
}) {
  const t = useTranslations("documents.review");
  const tDetail = useTranslations("documents.detail");
  const tErrors = useTranslations("errors");
  const [draft, setDraft] = useState(() => initialDraft(detail, decisions));
  // Fields are marked only after a first try, then follow each change.
  const [tried, setTried] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const form = useRef<HTMLFormElement>(null);
  // After a send that found fields without an answer, the first one takes the focus.
  useEffect(() => {
    if (attempt)
      form.current
        ?.querySelector<HTMLElement>('[aria-invalid="true"]')
        ?.focus();
  }, [attempt]);
  const command = useCommand("review_document");
  const { input, invalid } = reviewInput(detail, decisions, draft);
  const shown = new Set(tried ? invalid : []);
  const update: Update = (change) =>
    setDraft((current) => {
      const next = structuredClone(current);
      change(next);
      return next;
    });
  const facts = proposedFacts(detail);

  return (
    <form
      ref={form}
      noValidate
      aria-labelledby="review-title"
      className="flex flex-col gap-6"
      onSubmit={(event) => {
        event.preventDefault();
        setTried(true);
        // `mutateAsync`: its promise settles even after the refetch has replaced this form
        // (the document is reviewed); `mutate`'s callbacks would be dropped. A refusal shows as
        // the command's error below.
        if (input) command.mutateAsync(input).then(onDone, () => undefined);
        else setAttempt((n) => n + 1);
      }}
    >
      <div className="flex flex-col gap-1">
        <h2 id="review-title" className="type-section">
          {t("title")}
        </h2>
        <p className="text-sm text-muted-foreground">{t("intro")}</p>
      </div>
      {facts.length > 0 && (
        <Section icon={ListChecks} title={tDetail("facts")}>
          {facts.map((fact) => (
            <FactReview
              key={fact.id}
              fact={fact}
              draft={draft}
              update={update}
              invalid={shown.has(fact.id)}
            />
          ))}
        </Section>
      )}
      {detail.missing_values.length > 0 && (
        <Section
          icon={FileQuestion}
          title={tDetail("missing")}
          hint={tDetail("missingHint")}
        >
          {detail.missing_values.map((value) => (
            <MissingReview
              key={missingId(value)}
              value={value}
              draft={draft}
              update={update}
              shown={shown}
            />
          ))}
        </Section>
      )}
      {decisions.length > 0 && (
        <Section icon={Scale} title={tDetail("decisions")}>
          {decisions.map((decision) => (
            <DecisionReview
              key={decision.id}
              decision={decision}
              draft={draft}
              update={update}
              shown={shown}
            />
          ))}
        </Section>
      )}
      <div className="flex flex-col gap-2">
        {shown.size > 0 && (
          <p role="alert" className="text-sm text-destructive">
            {t("fix")}
          </p>
        )}
        {/* shortcut: a refusal by the command (`month_taken`, say) shows the generic message
            and marks no field; map the 422's `loc` to the fields if users meet it. */}
        {command.isError && (
          <p role="alert" className="text-sm text-destructive">
            {tErrors(errorKey(command.error))}
          </p>
        )}
        <Button
          type="submit"
          className="self-start"
          disabled={command.isPending}
        >
          {command.isPending ? t("sending") : t("submit")}
        </Button>
      </div>
    </form>
  );
}

/** One part of the review on a card: a region named by its head, its entries as rows. */
function Section({
  icon,
  title,
  hint,
  children,
}: {
  icon: LucideIcon;
  title: string;
  hint?: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <Card role="region" aria-labelledby={id}>
      <CardHead
        icon={icon}
        title={title}
        titleId={id}
        level={3}
        className="items-center"
      />
      <CardContent>
        {hint && <p className="text-sm text-muted-foreground">{hint}</p>}
        <ul className="flex flex-col gap-4">{children}</ul>
      </CardContent>
    </Card>
  );
}

const choiceIcon: Record<S["FactAction"], LucideIcon> = {
  confirm: Check,
  correct: Pencil,
  dismiss: X,
};

/** A labelled field with its unit and, when it holds no answer, what to enter. */
function Labelled({
  label,
  error,
  unit,
  children,
}: {
  label: string;
  error?: string;
  unit?: string;
  children: (props: {
    id: string;
    "aria-invalid": boolean;
    "aria-describedby"?: string;
  }) => ReactNode;
}) {
  const id = useId();
  const describedBy = [unit && `${id}-unit`, error && `${id}-error`]
    .filter(Boolean)
    .join(" ");
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm">
        {label}
      </label>
      <span className="flex items-center gap-3">
        {children({
          id,
          "aria-invalid": Boolean(error),
          "aria-describedby": describedBy || undefined,
        })}
        {unit && <span id={`${id}-unit`}>{unit}</span>}
      </span>
      {error && (
        <p id={`${id}-error`} className="text-sm text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

/** A value of `type` as typed: money in euros, a code from the documents' codes. */
function ValueInput({
  type,
  label,
  text,
  onChange,
  invalid,
  disabled,
}: {
  type: S["FactValueType"];
  label: string;
  text: string;
  onChange: (text: string) => void;
  invalid: boolean;
  disabled?: boolean;
}) {
  const t = useTranslations("documents.review");
  const codes = useCodes();
  const code = type === "code";
  return (
    <Labelled
      label={label}
      error={invalid ? t(code ? "error.choose" : "error.amount") : undefined}
      unit={code ? undefined : t("unit.eur")}
    >
      {(props) =>
        code ? (
          <select
            {...props}
            value={text}
            disabled={disabled}
            onChange={(event) => onChange(event.target.value)}
            className={cn(field, "self-start")}
          >
            <option value="">{t("notGiven")}</option>
            {codes.map(([code, name]) => (
              <option key={code} value={code}>
                {name}
              </option>
            ))}
          </select>
        ) : (
          <input
            {...props}
            type="text"
            inputMode="decimal"
            autoComplete="off"
            value={text}
            disabled={disabled}
            onChange={(event) => onChange(event.target.value)}
            className={cn(field, "w-40")}
          />
        )
      }
    </Labelled>
  );
}

function FactReview({
  fact,
  draft,
  update,
  invalid,
}: {
  fact: S["FactItem"];
  draft: ReviewDraft;
  update: Update;
  invalid: boolean;
}) {
  const t = useTranslations("documents.review");
  const label = useFactLabel();
  const valueOf = useFactValue();
  const legend = useId();
  const answer = draft.facts[fact.id];
  const actions: S["FactAction"][] = ["confirm", "correct", "dismiss"];
  return (
    <li className={row}>
      <fieldset className="flex min-w-0 flex-col gap-2">
        <legend id={legend} className="text-sm text-muted-foreground">
          {label(fact.key)}
        </legend>
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="font-medium">{valueOf(fact)}</span>
          <ProvenanceBadge
            kind={fact.provenance}
            of={{ type: "fact", id: fact.id }}
          />
        </span>
        {fact.valid_from && (
          <span className="text-sm text-muted-foreground">
            <Period value={{ start: fact.valid_from, end: fact.valid_to }} />
          </span>
        )}
        <SegmentedControl
          labelledBy={legend}
          value={answer.action}
          onValueChange={(action) =>
            update((d) => {
              d.facts[fact.id].action = action;
            })
          }
          options={actions.map((action) => ({
            value: action,
            label: t(`fact.${action}`),
            icon: choiceIcon[action],
          }))}
          size="lg"
          className="max-w-full flex-wrap"
        />
        {answer.action === "correct" && (
          <ValueInput
            type={fact.value.type}
            label={t("newValue")}
            text={answer.text}
            onChange={(text) =>
              update((d) => {
                d.facts[fact.id].text = text;
              })
            }
            invalid={invalid}
          />
        )}
      </fieldset>
    </li>
  );
}

function MissingReview({
  value,
  draft,
  update,
  shown,
}: {
  value: S["MissingValueItem"];
  draft: ReviewDraft;
  update: Update;
  shown: Set<string>;
}) {
  const t = useTranslations("documents.review");
  const label = useFactLabel();
  const id = missingId(value);
  const answer = draft.missing[id];
  const set = (change: Partial<typeof answer>) =>
    update((d) => {
      Object.assign(d.missing[id], change);
    });
  return (
    <li className={row}>
      <fieldset className="flex min-w-0 flex-col gap-2">
        <legend className="font-medium">{label(value.key)}</legend>
        {value.validity_known && value.valid_from && (
          <span className="text-sm text-muted-foreground">
            <Period value={{ start: value.valid_from, end: value.valid_to }} />
          </span>
        )}
        <ValueInput
          type={value.value_type}
          label={t("value")}
          text={answer.text}
          onChange={(text) => set({ text })}
          invalid={shown.has(id)}
          disabled={answer.skip}
        />
        {!value.validity_known && (
          <Labelled
            label={value.periodic ? t("month") : t("date")}
            error={
              shown.has(`${id} when`)
                ? t(value.periodic ? "error.month" : "error.date")
                : undefined
            }
          >
            {(props) => (
              // shortcut: Safari and Firefox show `month` as a text field, hence the format in
              // its label; a month picker of our own if users stumble on it.
              <input
                {...props}
                type={value.periodic ? "month" : "date"}
                value={answer.when}
                disabled={answer.skip}
                onChange={(event) => set({ when: event.target.value })}
                className={cn(field, "self-start")}
              />
            )}
          </Labelled>
        )}
        <label className={option}>
          <input
            type="checkbox"
            checked={answer.skip}
            onChange={(event) => set({ skip: event.target.checked })}
            className="size-4 accent-primary"
          />
          {t("skip")}
        </label>
      </fieldset>
    </li>
  );
}

// Every member, in the order shown: a key the API adds or drops fails the type check.
const members = <T extends string>(all: Record<T, true>) =>
  Object.keys(all) as T[];
const AUTHORITIES = members<S["Authority"]>({
  kela: true,
  employment_services: true,
  other: true,
});
const BENEFITS = members<S["BenefitCode"]>({
  yleistuki: true,
  housing_allowance: true,
  toimeentulotuki: true,
  other: true,
});
const DELIVERY_METHODS = members<S["DeliveryMethod"]>({
  post: true,
  electronic: true,
  in_person: true,
});

/** What a decision field without an answer asks for. */
const errorOf = (key: keyof DecisionText, choice: boolean) =>
  choice
    ? "error.choose"
    : key === "period_start"
      ? "error.periodStart"
      : key === "period_end"
        ? "error.periodEnd"
        : "error.date";

function DecisionReview({
  decision,
  draft,
  update,
  shown,
}: {
  decision: S["DecisionDetail"];
  draft: ReviewDraft;
  update: Update;
  shown: Set<string>;
}) {
  const t = useTranslations("documents.review");
  const tDocuments = useTranslations("documents");
  const tObjects = useTranslations("objects");
  const legend = useId();
  const answer = draft.decisions[decision.id];
  const actions: S["DecisionAction"][] = ["confirm", "dismiss"];
  const choices: Partial<Record<keyof DecisionText, [string, string][]>> = {
    authority: AUTHORITIES.map((code) => [
      code,
      tDocuments(`authority.${code}`),
    ]),
    benefit: BENEFITS.map((code) => [code, tObjects(`benefit.${code}`)]),
    delivery_method: DELIVERY_METHODS.map((code) => [
      code,
      t(`delivery.${code}`),
    ]),
  };
  const fields = Object.keys(answer.text) as (keyof DecisionText)[];

  return (
    <li className={row}>
      <fieldset className="flex min-w-0 flex-col gap-3">
        <legend id={legend} className="font-medium first-letter:uppercase">
          {tDocuments("detail.decision", {
            benefit: decision.benefit
              ? tObjects(`benefit.${decision.benefit}`)
              : tDocuments("detail.unknownBenefit"),
            authority: decision.authority
              ? tDocuments(`authority.${decision.authority}`)
              : tDocuments("detail.unknownAuthority"),
          })}
        </legend>
        {/* A flex row, so the badge keeps its own width in the column. */}
        <span className="flex">
          <ProvenanceBadge
            kind="document"
            of={{ type: "decision", id: decision.id }}
          />
        </span>
        <SegmentedControl
          labelledBy={legend}
          value={answer.action}
          onValueChange={(action) =>
            update((d) => {
              d.decisions[decision.id].action = action;
            })
          }
          options={actions.map((action) => ({
            value: action,
            label: t(`decision.${action}`),
            icon: choiceIcon[action],
          }))}
          size="lg"
          className="max-w-full flex-wrap"
        />
        {answer.action === "confirm" && (
          <div className="grid gap-3 sm:grid-cols-2">
            {fields.map((key) => {
              const text = answer.text[key];
              const onChange = (value: string) =>
                update((d) => {
                  d.decisions[decision.id].text[key] = value;
                });
              const invalid = shown.has(`${decision.id} ${key}`);
              const codes = choices[key];
              if (key === "amount" || key === "income_basis_monthly")
                return (
                  <ValueInput
                    key={key}
                    type="money"
                    label={t(`field.${key}`)}
                    text={text}
                    onChange={onChange}
                    invalid={invalid}
                  />
                );
              return (
                <Labelled
                  key={key}
                  label={t(`field.${key}`)}
                  error={invalid ? t(errorOf(key, Boolean(codes))) : undefined}
                >
                  {(props) =>
                    codes ? (
                      <select
                        {...props}
                        value={text}
                        onChange={(event) => onChange(event.target.value)}
                        className={cn(field, "self-start")}
                      >
                        <option value="">{t("notGiven")}</option>
                        {codes.map(([code, label]) => (
                          <option key={code} value={code}>
                            {label}
                          </option>
                        ))}
                      </select>
                    ) : (
                      <input
                        {...props}
                        type="date"
                        value={text}
                        onChange={(event) => onChange(event.target.value)}
                        className={cn(field, "self-start")}
                      />
                    )
                  }
                </Labelled>
              );
            })}
          </div>
        )}
        {decision.legal_basis.length > 0 && (
          <div className="flex flex-col gap-1 rounded-xl bg-secondary px-4 py-3 text-sm">
            <span className="text-muted-foreground">{t("legalBasis")}</span>
            <ul>
              {decision.legal_basis.map((basis) => (
                <li key={basis}>{basis}</li>
              ))}
            </ul>
          </div>
        )}
        {decision.appeal && (
          <p className="text-sm">
            {t("appeal", {
              type: t(`appealType.${decision.appeal.type}`),
              days: decision.appeal.period_days,
              recipient: decision.appeal.recipient,
            })}
          </p>
        )}
      </fieldset>
    </li>
  );
}
