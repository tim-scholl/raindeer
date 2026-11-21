"use client";

import { useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { ActionButtons } from "@/components/objects/action-buttons";
import { StatusChip, type StatusTone } from "@/components/ui/status-chip";
import type { components } from "@/lib/api/schema";

import { notRead, processing } from "./document-groups";

type S = components["schemas"];

export { processing };

export const POLL_MS = 3000;

/** The type's label; a document still being read has no type yet. */
export function DocumentName({ document }: { document: S["DocumentItem"] }) {
  const t = useTranslations();
  return document.type === "unclassified" && processing(document)
    ? t("documents.list.newDocument")
    : t(`objects.documentType.${document.type}`);
}

const TONE: Record<S["DocumentStatus"], StatusTone> = {
  received: "info",
  parsing: "info",
  extracted: "warning",
  reviewed: "success",
  failed: "danger",
};

/** Where intake is, in a word: a type that isn't read is stored, a neutral state, not a failure. */
export function DocumentStatusChip({
  document,
}: {
  document: Pick<S["DocumentItem"], "status" | "failure_reason">;
}) {
  const t = useTranslations("documents.status");
  return notRead(document) ? (
    <StatusChip tone="neutral">{t("notRead")}</StatusChip>
  ) : (
    <StatusChip tone={TONE[document.status]}>{t(document.status)}</StatusChip>
  );
}

/**
 * Where intake is, why it gave up, and the retry when one can help; `extraActions` sit beside it
 * (Now's Dismiss).
 */
export function DocumentStatus({
  document,
  extraActions,
}: {
  document: S["DocumentItem"];
  extraActions?: ReactNode;
}) {
  const t = useTranslations("documents");
  return (
    <div className="flex flex-col items-start gap-1.5 text-sm">
      <DocumentStatusChip document={document} />
      {document.delayed && (
        <span className="text-muted-foreground">{t("delayed")}</span>
      )}
      {document.failure_reason && (
        <span className="text-muted-foreground">
          {t(`failure.${document.failure_reason}`)}
        </span>
      )}
      <ActionButtons
        actions={document.actions}
        on={{ type: "document", id: document.id }}
      >
        {extraActions}
      </ActionButtons>
    </div>
  );
}
