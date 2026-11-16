"use client";

import { useTranslations } from "next-intl";

import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

import { ProvenanceDrawer, type FactValueText } from "./provenance-drawer";

type S = components["schemas"];

const tone: Record<S["ProvenanceKind"], string> = {
  document: "bg-primary/10 text-primary",
  calculated: "bg-secondary text-secondary-foreground",
  estimated: "bg-warning text-warning-foreground",
  user: "bg-secondary text-secondary-foreground",
  unknown: "border border-dashed border-input text-muted-foreground",
  ai_estimate:
    "border border-warning-foreground bg-warning text-warning-foreground",
  law: "bg-secondary text-secondary-foreground",
};

/**
 * Where a value comes from; with `of`, a button opening that object's origin chain, and with
 * `value`, a fact's steps show their values as it formats them.
 */
export function ProvenanceBadge({
  kind,
  of,
  value,
}: {
  kind: S["ProvenanceKind"];
  of?: S["ObjectRef"];
  value?: FactValueText;
}) {
  const t = useTranslations("provenance");
  const label = t(`kind.${kind}`);
  const className = cn(
    "inline-flex h-6 items-center rounded-full px-2.5 text-xs font-semibold whitespace-nowrap",
    tone[kind],
  );
  if (!of) return <span className={className}>{label}</span>;
  return (
    <ProvenanceDrawer of={of} value={value}>
      <button
        type="button"
        aria-label={`${label}. ${t("showOrigin")}`}
        className={cn(className, "underline-offset-2 hover:underline")}
      >
        {label}
      </button>
    </ProvenanceDrawer>
  );
}
