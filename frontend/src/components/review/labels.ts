import { useMessages, useTranslations } from "next-intl";

import { useValueFormat } from "@/components/objects/format";
import type { components } from "@/lib/api/schema";

type S = components["schemas"];

/** A fact key's label; documents give only the keys the messages name. */
export function useFactLabel() {
  const labels = useMessages().documents.factKey as Record<
    string,
    Record<string, string> | undefined
  >;
  return (key: string) => {
    const [category, name] = key.split(".");
    return labels[category]?.[name] ?? key;
  };
}

/** The codes a document's code value can take, with their labels, in the messages' order. */
// shortcut: every code for any code key; only `expenses.large_recent_kind` comes from documents
// today. Filter by the key's codes when a second one does.
export function useCodes(): [string, string][] {
  return Object.entries(useMessages().documents.code);
}

/** A fact's value as text: a code by its label, an amount for the locale. */
export function useFactValue() {
  const t = useTranslations("documents");
  const codes = useMessages().documents.code;
  const format = useValueFormat();
  return ({ value, unit }: Pick<S["FactItem"], "value" | "unit">) =>
    value.type === "code"
      ? Object.hasOwn(codes, value.value)
        ? t(`code.${value.value as keyof typeof codes}`)
        : value.value
      : format.slot(value, unit === "eur_per_month" ? unit : null);
}
