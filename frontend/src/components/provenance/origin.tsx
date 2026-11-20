"use client";

import {
  Calculator,
  ChartSpline,
  CircleHelp,
  FileText,
  Scale,
  Sparkles,
  UserRound,
  type LucideIcon,
} from "lucide-react";
import { useTranslations } from "next-intl";

import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

type S = components["schemas"];

/**
 * A value's origin in running text (ADR-0031): an underline style and an icon per origin, so
 * neither depends on colour alone. The legend shows the same, once per card.
 */
export const origin: Record<
  S["ProvenanceKind"],
  { icon: LucideIcon; line: string }
> = {
  document: { icon: FileText, line: "decoration-solid decoration-primary" },
  calculated: {
    icon: Calculator,
    line: "decoration-double decoration-primary",
  },
  // Straight, not wavy: easier to read in a sentence (owner, task 9.4); its colour and icon tell
  // it from a document's.
  estimated: {
    icon: ChartSpline,
    line: "decoration-solid decoration-warning-foreground",
  },
  user: { icon: UserRound, line: "decoration-dotted decoration-foreground" },
  unknown: {
    icon: CircleHelp,
    line: "decoration-dashed decoration-muted-foreground",
  },
  // A What if answer's AI estimate (ADR-0033): a wavy line, told apart from a document's by it and
  // its icon; the brand's colour, as the error colour would read as a fault.
  ai_estimate: {
    icon: Sparkles,
    line: "decoration-wavy decoration-primary",
  },
  // A statute's amount in a What if answer (L6): solid like a document's, told apart by its icon
  // and the text colour.
  law: { icon: Scale, line: "decoration-solid decoration-foreground" },
};

export const underline =
  "underline decoration-[1.5px] underline-offset-[0.22em]";

export function OriginIcon({ kind }: { kind: S["ProvenanceKind"] }) {
  const Icon = origin[kind].icon;
  return (
    <Icon
      aria-hidden
      className="ms-0.5 inline size-[0.85em] align-[-0.08em] text-muted-foreground"
    />
  );
}

/** The origins a card's values have, each named with its underline and icon. */
export function OriginLegend({
  origins,
  className,
}: {
  origins: S["ProvenanceKind"][];
  className?: string;
}) {
  const t = useTranslations("provenance");
  if (origins.length === 0) return null;
  return (
    <ul
      aria-label={t("legend")}
      className={cn(
        "type-small flex flex-wrap gap-x-4 gap-y-1 text-muted-foreground",
        className,
      )}
    >
      {origins.map((kind) => (
        <li key={kind}>
          <span className={cn(underline, origin[kind].line)}>
            {t(`kind.${kind}`)}
          </span>
          <OriginIcon kind={kind} />
        </li>
      ))}
    </ul>
  );
}
