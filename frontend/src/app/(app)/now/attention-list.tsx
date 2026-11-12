"use client";

import { FileText, Inbox, LoaderCircle } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useId, useRef } from "react";

import {
  DocumentName,
  DocumentStatus,
  processing,
} from "@/app/(app)/documents/document-status";
import { DraftSummaryCard, linkClass } from "@/components/objects/entry-cards";
import { FindingCard } from "@/components/objects/finding-card";
import { LeavingList } from "@/components/ui/leaving-list";
import type { components } from "@/lib/api/schema";

import { Section } from "./section";

type S = components["schemas"];

/**
 * The documents that need the user and have no finding saying so: being read, read but without
 * their review finding in the view yet, or failed with something to do (a retry).
 */
export function documentsNeedingAttention(
  documents: S["DocumentItem"][],
  findings: S["FindingItem"][],
): S["DocumentItem"][] {
  const reviewed = new Set(
    findings.flatMap((finding) =>
      finding.payload.kind === "document_review"
        ? [finding.payload.document.id]
        : [],
    ),
  );
  return documents.filter(
    (document) =>
      processing(document) ||
      (document.status === "extracted" && !reviewed.has(document.id)) ||
      (document.status === "failed" && document.actions.length > 0),
  );
}

/**
 * Findings first (in the view's order: most severe, then newest), then documents, then drafts. A
 * row that is handled (tracked, dismissed, reviewed) leaves the list instead of vanishing.
 */
export function AttentionList({
  findings,
  documents,
  drafts,
}: {
  findings: S["FindingItem"][];
  documents: S["DocumentItem"][];
  drafts: S["DraftSummary"][];
}) {
  const t = useTranslations("now.attention");
  const section = useRef<HTMLElement>(null);
  return (
    <Section ref={section} title={t("title")} icon={Inbox}>
      <LeavingList
        // Shown once the last row has left, not under it while it fades.
        empty={
          <p className="border-t border-border py-4 text-sm text-muted-foreground">
            {t("empty")}
          </p>
        }
        focusFallback={() => section.current}
        entries={[
          ...findings.map((finding) => ({
            key: `finding-${finding.id}`,
            node: <FindingCard finding={finding} />,
          })),
          ...documents.map((document) => ({
            key: `document-${document.id}`,
            node: <DocumentRow document={document} />,
          })),
          ...drafts.map((draft) => ({
            key: `draft-${draft.id}`,
            node: <DraftSummaryCard draft={draft} />,
          })),
        ]}
      />
    </Section>
  );
}

/** A document as a row of the list, laid out like a finding: its icon, name, state and link. */
function DocumentRow({ document }: { document: S["DocumentItem"] }) {
  const t = useTranslations("now.attention");
  const id = useId();
  const Icon = processing(document) ? LoaderCircle : FileText;
  return (
    <article
      aria-labelledby={id}
      className="flex gap-4 border-t border-border py-[18px]"
    >
      <span className="flex size-10 shrink-0 items-center justify-center rounded-[10px] bg-secondary text-secondary-foreground">
        <Icon aria-hidden className="size-5" strokeWidth={1.7} />
      </span>
      <div className="flex min-w-0 grow flex-col gap-1.5">
        <h3 id={id} className="type-item first-letter:uppercase">
          <DocumentName document={document} />
        </h3>
        <DocumentStatus document={document} />
        <Link href={`/documents/${document.id}`} className={linkClass}>
          {t("openDocument")}
        </Link>
      </div>
    </article>
  );
}
