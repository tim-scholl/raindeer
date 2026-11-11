"use client";

import { useQuery } from "@tanstack/react-query";
import { useMessages, useTranslations } from "next-intl";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";

import { PageSkeleton } from "@/components/shell/page-skeleton";
import { PageHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap, useCommand } from "@/lib/api/use-command";

import { AnswerInput } from "./answer-input";
import { Checklist } from "./checklist";
import {
  answerOf,
  draftOf,
  visible,
  type Answer,
  type Answers,
  type Catalog,
  type Question,
} from "./questions";

type QuestionText = {
  text: string;
  help?: string;
  codes?: Record<string, string>;
};

/** The confirmed answers so far, so a reload resumes where the user left off. */
const answersFrom = (file: components["schemas"]["FileView"]): Answers =>
  Object.fromEntries(
    file.facts
      .filter((fact) => fact.status === "confirmed")
      .map((fact) => [fact.key, fact.value]),
  );

/** The onboarding interview (concept, user flow step 2), then the upload checklist. */
export function Onboarding() {
  const t = useTranslations("onboarding");
  const catalog = useQuery({
    queryKey: ["catalog"],
    queryFn: () => unwrap(api.GET("/v1/catalog")),
  });
  const file = useQuery({
    queryKey: ["file"],
    queryFn: () => unwrap(api.GET("/v1/file")),
  });
  // A failed refetch keeps its data: only a first load that fails shows the error.
  if (!catalog.data || !file.data)
    return catalog.isError || file.isError ? (
      <p role="alert">{t("loadError")}</p>
    ) : (
      <PageSkeleton label={t("loading")} />
    );
  // Mounted once: the refetch after each answer doesn't reset the interview.
  return (
    <Questionnaire
      catalog={catalog.data.onboarding}
      initial={answersFrom(file.data)}
    />
  );
}

export function Questionnaire({
  catalog,
  initial,
}: {
  catalog: Catalog;
  initial: Answers;
}) {
  const [answers, setAnswers] = useState(initial);
  // The question on screen; null once the interview is done.
  const [current, setCurrent] = useState<string | null>(
    () =>
      visible(catalog, initial).find((q) => initial[q.fact_key] === undefined)
        ?.id ?? null,
  );
  const [moved, setMoved] = useState(false);
  const answer = useCommand("answer_onboarding");

  if (current === null) return <Checklist focus={moved} />;
  const asked = visible(catalog, answers);
  const index = asked.findIndex((q) => q.id === current);
  const question = asked[index];

  function go(to: Question | undefined) {
    // A refused answer's message belongs to its question.
    answer.reset();
    setMoved(true);
    setCurrent(to?.id ?? null);
  }

  // The next question is picked with the new answer, which can show or hide later ones.
  async function next(value: Answer | null) {
    const after = value ? { ...answers, [question.fact_key]: value } : answers;
    if (
      value &&
      JSON.stringify(value) !== JSON.stringify(answers[question.fact_key])
    )
      await answer.mutateAsync({
        answers: [{ key: question.fact_key, value }],
      });
    setAnswers(after);
    const list = visible(catalog, after);
    go(list[list.findIndex((q) => q.id === question.id) + 1]);
  }

  return (
    <QuestionForm
      key={question.id}
      question={question}
      number={index + 1}
      total={asked.length}
      initial={answers[question.fact_key]}
      focus={moved}
      pending={answer.isPending}
      onNext={(value) => next(value).catch(() => {})}
      onBack={index > 0 ? () => go(asked[index - 1]) : undefined}
      failed={answer.isError ? errorKey(answer.error) : undefined}
    />
  );
}

function QuestionForm({
  question,
  number,
  total,
  initial,
  focus,
  pending,
  onNext,
  onBack,
  failed,
}: {
  question: Question;
  number: number;
  total: number;
  initial: Answer | undefined;
  /** Moves focus to the question's field, after Next, Skip or Back. */
  focus: boolean;
  pending: boolean;
  /** The answer, or null to skip. */
  onNext: (answer: Answer | null) => void;
  onBack?: () => void;
  failed?: ReturnType<typeof errorKey>;
}) {
  const t = useTranslations("onboarding");
  const tErrors = useTranslations("errors");
  const texts = (
    useMessages().onboarding.questions as Record<string, QuestionText>
  )[question.id];
  const [draft, setDraft] = useState(() => draftOf(initial));
  const [invalid, setInvalid] = useState(false);
  const fieldset = useRef<HTMLFieldSetElement>(null);
  const id = useId();
  const municipality = question.value_type === "code" && !question.codes;
  const help = texts.help ?? (municipality ? t("municipalityHint") : undefined);

  useEffect(() => {
    // The field, inside the question's group: a screen reader reads the question with it.
    const inputs = [...(fieldset.current?.querySelectorAll("input") ?? [])];
    if (focus) (inputs.find((input) => input.checked) ?? inputs[0])?.focus();
  }, [focus]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!question.required && !draft.trim()) return onNext(null);
    const value = answerOf(question, draft);
    setInvalid(!value);
    if (value) onNext(value);
  }

  const describedBy = [
    help && `${id}-help`,
    !question.required && `${id}-optional`,
    invalid && `${id}-invalid`,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <form
      onSubmit={submit}
      noValidate
      className="mx-auto flex max-w-xl flex-col gap-6"
    >
      <PageHeader
        title={t("title")}
        description={t("progress", { number, total })}
      />
      <fieldset ref={fieldset} className="flex flex-col gap-3">
        <legend
          id={`${id}-legend`}
          className="mb-3 font-heading text-2xl font-medium"
        >
          {texts.text}
        </legend>
        {help && (
          <p id={`${id}-help`} className="text-muted-foreground">
            {help}
          </p>
        )}
        {!question.required && (
          <p id={`${id}-optional`} className="text-sm text-muted-foreground">
            {t("optional")}
          </p>
        )}
        <AnswerInput
          question={question}
          draft={draft}
          onChange={(value) => {
            setDraft(value);
            setInvalid(false);
          }}
          labels={texts.codes ?? {}}
          labelledBy={`${id}-legend`}
          describedBy={describedBy}
          invalid={invalid}
        />
        {invalid && (
          <p id={`${id}-invalid`} role="alert" className="text-destructive">
            {t(
              `invalid.${municipality ? "municipality" : question.value_type}`,
            )}
          </p>
        )}
      </fieldset>
      {failed && <p role="alert">{tErrors(failed)}</p>}
      <div className="flex flex-wrap gap-3">
        {onBack && (
          <Button
            type="button"
            variant="outline"
            disabled={pending}
            onClick={onBack}
          >
            {t("back")}
          </Button>
        )}
        {!question.required && (
          <Button
            type="button"
            variant="ghost"
            disabled={pending}
            onClick={() => onNext(null)}
          >
            {t("skip")}
          </Button>
        )}
        <Button type="submit" disabled={pending}>
          {t("next")}
        </Button>
      </div>
    </form>
  );
}
