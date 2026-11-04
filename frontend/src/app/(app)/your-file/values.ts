import { useLocale, useMessages, useTranslations } from "next-intl";

import {
  MUNICIPALITY,
  municipalities,
  type Question,
} from "@/app/(app)/onboarding/questions";
import { useFactLabel, useFactValue } from "@/components/review/labels";
import type { components } from "@/lib/api/schema";

type S = components["schemas"];
type Codes = Record<string, { codes?: Record<string, string> } | undefined>;

/** A fact key's label: the file's own, else a document's. */
export function useLabel() {
  const own = useMessages().file.factKey as Record<
    string,
    Record<string, string> | undefined
  >;
  const fromDocuments = useFactLabel();
  return (key: string) => {
    const [category, name] = key.split(".");
    return own[category]?.[name] ?? fromDocuments(key);
  };
}

/**
 * A fact's value as text: a code by its question's label (a municipality by its name), persons
 * counted, anything else as documents show it.
 */
export function useFactText() {
  const t = useTranslations("file");
  const locale = useLocale();
  const questions = useMessages().onboarding.questions as Codes;
  const asInDocuments = useFactValue();
  return (
    question: Question | undefined,
    value: S["FactItem"]["value"],
    unit: S["FactItem"]["unit"],
  ) => {
    if (value.type === "integer" && unit === "persons")
      return t("persons", { count: value.value });
    if (value.type === "code" && question) {
      const municipality =
        question.fact_key === MUNICIPALITY &&
        municipalities.find((m) => m.code === value.value);
      if (municipality)
        return locale === "sv" ? municipality.sv : municipality.fi;
      const label = questions[question.id]?.codes?.[value.value];
      if (label) return label;
    }
    return asInDocuments({ value, unit });
  };
}
