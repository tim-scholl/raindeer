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
import { Button } from "@/components/ui/button";
import { LeavingList } from "@/components/ui/leaving-list";
import type { components } from "@/lib/api/schema";
import { errorKey, useCommand } from "@/lib/api/use-command";

import { Section } from "./section";

type S = components["schemas"];

/**
 * The documents that need the user and have no finding saying so: being read, read but without
 * their review finding in the view yet, or failed with something to do (a retry) and not taken off
 * Now by the user (`dismissed`, from `GET /v1/documents`; a retry clears it).
 */
export function documentsNeedingAttention(
  documents: S["DocumentItem"][],
  findings: S["FindingItem"][],
  dismissed: readonly string[],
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
      (document.status === "failed" &&
        document.actions.length > 0 &&
        !dismissed.includes(document.id)),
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
        <DocumentStatus
          document={document}
          extraActions={
            document.status === "failed" && (
              <DismissButton documentId={document.id} />
            )
          }
        />
        <Link href={`/documents/${document.id}`} className={linkClass}>
          {t("openDocument")}
        </Link>
      </div>
    </article>
  );
}

/** Takes a failed document off Now; it stays on Documents with its retry. */
function DismissButton({ documentId }: { documentId: string }) {
  const t = useTranslations("now.attention");
  const tErrors = useTranslations("errors");
  const command = useCommand("dismiss_document");
  return (
    <>
      <Button
        variant="outline"
        disabled={command.isPending}
        onClick={() =>
          // A refusal shows below the button.
          command
            .mutateAsync({ document_id: documentId })
            .catch(() => undefined)
        }
      >
        {t("dismiss")}
      </Button>
      {command.isError && (
        <p role="alert" className="basis-full text-sm text-destructive">
          {tErrors(errorKey(command.error))}
        </p>
      )}
    </>
  );
}
