"use client";

import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";

import { cn } from "@/lib/utils";

import { municipalities, type Question } from "./questions";

const field =
  "min-h-11 rounded-[10px] border border-input bg-card px-4 aria-invalid:border-destructive";
const option =
  "flex min-h-11 items-center gap-3 rounded-[10px] border border-input bg-card px-4";

type Props = {
  question: Question;
  /** The field's text; for choices, the chosen code (`yes` or `no` for a boolean). */
  draft: string;
  onChange: (draft: string) => void;
  /** Codes' labels, by code; every catalog code has one (tested). */
  labels: Record<string, string>;
  labelledBy: string;
  describedBy: string;
  invalid: boolean;
};

/** The input for `question`'s value type, with its unit. */
export function AnswerInput(props: Props) {
  const t = useTranslations("onboarding");
  const { question, draft, onChange, labelledBy, describedBy, invalid } = props;
  // In the messages' order, "other" last: the API sends codes sorted by name.
  const choices =
    question.value_type === "boolean"
      ? [
          ["yes", t("yes")],
          ["no", t("no")],
        ]
      : question.codes &&
        Object.entries(props.labels).filter(([code]) =>
          question.codes!.includes(code),
        );

  if (choices)
    return (
      <div className="flex flex-col gap-2">
        {choices.map(([code, label]) => (
          <label key={code} className={option}>
            <input
              type="radio"
              name={question.id}
              value={code}
              checked={draft === code}
              onChange={() => onChange(code)}
              aria-describedby={describedBy}
              className="size-4 accent-primary"
            />
            {label}
          </label>
        ))}
      </div>
    );

  if (question.value_type === "code") return <MunicipalityInput {...props} />;

  const common = {
    value: draft,
    onChange: (event: React.ChangeEvent<HTMLInputElement>) =>
      onChange(event.target.value),
    "aria-labelledby": labelledBy,
    "aria-describedby": describedBy,
    "aria-invalid": invalid,
  };
  if (question.value_type === "date" || question.value_type === "period")
    return (
      <input type="date" className={cn(field, "self-start")} {...common} />
    );

  return (
    <div className="flex items-center gap-3">
      <input
        type="text"
        inputMode={question.value_type === "money" ? "decimal" : "numeric"}
        autoComplete="off"
        className={cn(field, "w-40")}
        {...common}
      />
      {question.unit && <span>{t(`units.${question.unit}`)}</span>}
    </div>
  );
}

/** A municipality by its name in the locale (Finnish in English); the draft is its number. */
function MunicipalityInput({
  draft,
  onChange,
  labelledBy,
  describedBy,
  invalid,
}: Props) {
  const locale = useLocale();
  const nameOf = (m: (typeof municipalities)[number]) =>
    locale === "sv" ? m.sv : m.fi;
  const [text, setText] = useState(() => {
    const chosen = municipalities.find((m) => m.code === draft);
    return chosen ? nameOf(chosen) : draft;
  });

  function change(value: string) {
    setText(value);
    const name = value.trim().toLowerCase();
    const match = municipalities.find(
      (m) => m.fi.toLowerCase() === name || m.sv.toLowerCase() === name,
    );
    onChange(match?.code ?? value);
  }

  return (
    <>
      <input
        type="text"
        list="municipalities"
        autoComplete="off"
        value={text}
        onChange={(event) => change(event.target.value)}
        aria-labelledby={labelledBy}
        aria-describedby={describedBy}
        aria-invalid={invalid}
        className={field}
      />
      <datalist id="municipalities">
        {municipalities.map((m) => (
          <option key={m.code} value={nameOf(m)} />
        ))}
      </datalist>
    </>
  );
}
