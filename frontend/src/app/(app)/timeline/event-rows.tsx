"use client";

import { useTranslations } from "next-intl";
import Link from "next/link";

import { DocumentStatusChip } from "@/app/(app)/documents/document-status";
import {
  EntryRow,
  linkClass,
  useEntryTitle,
  useUpperFirst,
} from "@/components/objects/entry-cards";
import { useValueFormat } from "@/components/objects/format";
import { DateValue } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import type { components } from "@/lib/api/schema";

import type { TimelineItem } from "./timeline-items";

type S = components["schemas"];

/** An item's title, as its row's heading and its dot on the strip name it. */
export function useItemTitle() {
  const t = useTranslations();
  const entryTitle = useEntryTitle();
  const upperFirst = useUpperFirst();
  return ({ item }: TimelineItem) => {
    switch (item.kind) {
      case "decision":
        return t("decision.title", {
          benefit: t(`objects.benefit.${item.benefit}`),
        });
      case "document":
        return upperFirst(t(`objects.documentType.${item.document_type}`));
      default:
        return entryTitle(item);
    }
  };
}

/** A decision in force or replaced, on its decision date as reviewed, with that date's origin. */
export function DecisionEventRow({
  event,
  title,
  className,
}: {
  event: S["DecisionEvent"];
  title: string;
  className?: string;
}) {
  const t = useTranslations();
  return (
    <EntryRow
      date={event.decision_date.value}
      title={title}
      className={className}
    >
      <p>
        {/* The view serves active and superseded decisions only (task 10.7). */}
        {t(`documents.authority.${event.authority}`)} ·{" "}
        {t(
          `timeline.decisionStatus.${event.status as "active" | "superseded"}`,
        )}
      </p>
      <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
        <DateValue value={event.decision_date.value} />
        <ProvenanceBadge
          kind={event.decision_date.provenance}
          of={{ type: "decision", id: event.id }}
        />
      </span>
      <Link href={`/decisions/${event.id}`} className={linkClass}>
        {t("objects.finding.deadline_found.link")}
      </Link>
    </EntryRow>
  );
}

/** A document on the day the app received it, in the state intake left it. */
export function DocumentEventRow({
  event,
  title,
  className,
}: {
  event: S["DocumentEvent"];
  title: string;
  className?: string;
}) {
  const t = useTranslations("timeline");
  const format = useValueFormat();
  return (
    <EntryRow
      date={event.received_on}
      title={title}
      chip={<DocumentStatusChip document={event} />}
      className={className}
    >
      <p>{t("received", { date: format.date(event.received_on) })}</p>
      <Link href={`/documents/${event.id}`} className={linkClass}>
        {t("openDocument")}
      </Link>
    </EntryRow>
  );
}
