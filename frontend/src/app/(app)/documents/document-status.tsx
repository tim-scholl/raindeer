"use client";

import { useTranslations } from "next-intl";

import { ActionButtons } from "@/components/objects/action-buttons";
import type { components } from "@/lib/api/schema";

type S = components["schemas"];

export const POLL_MS = 3000;

/** Intake hasn't finished with `document`: its view is refetched until it has. */
export const processing = (document?: S["DocumentItem"]) =>
  document?.status === "received" || document?.status === "parsing";

/** The type's label; a document still being read has no type yet. */
export function DocumentName({ document }: { document: S["DocumentItem"] }) {
  const t = useTranslations();
  return document.type === "unclassified" && processing(document)
    ? t("documents.list.newDocument")
    : t(`objects.documentType.${document.type}`);
}

/** Where intake is, why it gave up, and the retry when it did. */
export function DocumentStatus({ document }: { document: S["DocumentItem"] }) {
  const t = useTranslations("documents");
  return (
    <div className="flex flex-col gap-1 text-sm">
      <span className="font-medium">{t(`status.${document.status}`)}</span>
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
      />
    </div>
  );
}
