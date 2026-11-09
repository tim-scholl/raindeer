"use client";

import { useTranslations } from "next-intl";
import { Fragment } from "react";

import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { ProvenanceDrawer } from "@/components/provenance/provenance-drawer";
import { SectionVersionSheet } from "@/components/provenance/section-version-sheet";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

import { useValueFormat } from "./format";

type S = components["schemas"];

const citationClass =
  "inline-flex h-6 items-center rounded-md border border-border px-1.5 align-baseline text-xs font-medium text-primary hover:bg-accent";

/**
 * Verified claims (ADR-0024): the model's text runs as written, each value slot formatted from
 * its resolved value with its provenance, then the claim's citations. Shared by the explanation
 * (8.9), drafted fields (8.10) and chat answers (8.13).
 */
export function Claims({ claims }: { claims: S["ClaimView"][] }) {
  return (
    <div className="flex flex-col gap-3">
      {claims.map((claim, index) => (
        <Claim key={index} claim={claim} />
      ))}
    </div>
  );
}

export function Claim({ claim }: { claim: S["ClaimView"] }) {
  const format = useValueFormat();
  return (
    <p className="leading-relaxed">
      {claim.parts.map((part, index) =>
        part.type === "text" ? (
          <Fragment key={index}>{part.text}</Fragment>
        ) : (
          <Fragment key={index}>
            <span
              className={cn(
                "font-semibold",
                // A period on one line is wider than a 360 px card; it wraps between its dates.
                part.value.type !== "period" && "whitespace-nowrap",
              )}
            >
              {format.slotInText(part.value, part.unit)}
            </span>{" "}
            <ProvenanceBadge kind={part.provenance} />
          </Fragment>
        ),
      )}
      {claim.citations.map((citation, index) => (
        <Fragment key={index}>
          {" "}
          <Citation citation={citation} />
        </Fragment>
      ))}
    </p>
  );
}

/** The referral code of a `referral.<code>` entry; "other" for any other entry. */
function referralCode(entry: string): string {
  const [kind, code, ...rest] = entry.split(".");
  return kind === "referral" && code && rest.length === 0 ? code : "other";
}

function Citation({
  citation,
}: {
  citation: S["ClaimView"]["citations"][number];
}) {
  const t = useTranslations("provenance");
  switch (citation.type) {
    case "section_version":
      return (
        <SectionVersionSheet
          id={citation.section_version_id}
          asOf={citation.as_of}
        >
          <button type="button" className={citationClass}>
            {citation.statute_id} {citation.label}
          </button>
        </SectionVersionSheet>
      );
    case "object":
      return (
        <ProvenanceDrawer of={citation.object}>
          <button type="button" className={citationClass}>
            {t(`objectType.${citation.object.type}`)}
          </button>
        </ProvenanceDrawer>
      );
    case "catalog":
      // The API serves the entry's key only (`referral.legal_aid`): a referral is labelled with
      // its organisation from i18n, any other entry as the guide.
      return (
        <span className="text-xs text-muted-foreground">
          {t("catalog", { code: referralCode(citation.entry) })}
        </span>
      );
  }
}
