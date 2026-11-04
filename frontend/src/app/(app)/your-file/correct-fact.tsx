"use client";

import { useMessages, useTranslations } from "next-intl";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";

import { AnswerInput } from "@/app/(app)/onboarding/answer-input";
import {
  answerOf,
  draftOf,
  type Question,
} from "@/app/(app)/onboarding/questions";
import { Button } from "@/components/ui/button";
import type { components } from "@/lib/api/schema";
import { errorKey, useCommand } from "@/lib/api/use-command";

type S = components["schemas"];
type Codes = Record<string, { codes?: Record<string, string> } | undefined>;

/** `correct_fact` with the input of the fact's value type, as onboarding asks for it. */
export function CorrectFact({
  fact,
  question,
  label,
  onCancel,
  onCorrected,
}: {
  fact: S["FactItem"];
  question: Question;
  label: string;
  onCancel: () => void;
  /** With the new fact's id, once the file shows it in place of this one. */
  onCorrected: (id: string) => void;
}) {
  const t = useTranslations("file");
  const tOnboarding = useTranslations("onboarding");
  const tErrors = useTranslations("errors");
  const codes = (useMessages().onboarding.questions as Codes)[question.id]
    ?.codes;
  const [draft, setDraft] = useState(() => draftOf(fact.value));
  const [invalid, setInvalid] = useState(false);
  const command = useCommand("correct_fact");
  const fieldset = useRef<HTMLFieldSetElement>(null);
  const id = useId();
  const municipality = question.value_type === "code" && !question.codes;

  useEffect(() => {
    const inputs = [...(fieldset.current?.querySelectorAll("input") ?? [])];
    (inputs.find((input) => input.checked) ?? inputs[0])?.focus();
  }, []);

  function submit(event: FormEvent) {
    event.preventDefault();
    const value = answerOf(question, draft);
    setInvalid(!value);
    // A promise, not `onSuccess`: the refetch replaces this row, and an unmounted observer's
    // callbacks don't run. A failure shows through `command.isError`.
    if (value)
      command
        .mutateAsync({ fact_id: fact.id, value })
        .then(({ objects }) => {
          const created = objects.find(
            (ref) => ref.type === "fact" && ref.status === "confirmed",
          );
          if (created) onCorrected(created.id);
        })
        .catch(() => {});
  }

  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-3">
      <fieldset ref={fieldset} className="flex flex-col gap-2">
        <legend id={`${id}-legend`} className="mb-2 text-sm">
          {t("newValue", { label })}
        </legend>
        <AnswerInput
          question={question}
          draft={draft}
          onChange={(value) => {
            setDraft(value);
            setInvalid(false);
          }}
          labels={codes ?? {}}
          labelledBy={`${id}-legend`}
          describedBy={invalid ? `${id}-invalid` : ""}
          invalid={invalid}
        />
        {invalid && (
          <p
            id={`${id}-invalid`}
            role="alert"
            className="text-sm text-destructive"
          >
            {tOnboarding(
              `invalid.${municipality ? "municipality" : question.value_type}`,
            )}
          </p>
        )}
      </fieldset>
      {command.isError && (
        <p role="alert" className="text-sm text-destructive">
          {tErrors(errorKey(command.error))}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={command.isPending}>
          {command.isPending ? t("saving") : t("save")}
        </Button>
        <Button type="button" variant="outline" onClick={onCancel}>
          {t("cancel")}
        </Button>
      </div>
    </form>
  );
}
