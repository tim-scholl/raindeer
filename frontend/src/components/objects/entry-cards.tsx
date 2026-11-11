"use client";

import { useTranslations } from "next-intl";
import Link from "next/link";
import type { ReactNode } from "react";

import type { components } from "@/lib/api/schema";

import { ActionButtons } from "./action-buttons";
import { useValueFormat } from "./format";
import { DueDate } from "./values";

type S = components["schemas"];
export type TimelineEntry = S["TimelineView"]["entries"][number];

/** A link inside a card: told apart from text by colour and underline, not weight alone (WCAG 1.4.1). */
export const linkClass =
  "w-fit text-sm font-medium text-primary underline underline-offset-2";

/** A deadline's assumptions (ADR-0018), shown wherever its date is. */
export function Assumptions({ items }: { items: S["DeadlineAssumption"][] }) {
  const t = useTranslations("objects.assumption");
  if (items.length === 0) return null;
  return (
    <ul className="list-disc pl-5 text-[13px] text-muted-foreground">
      {items.map((item) => (
        <li key={item}>{t(item)}</li>
      ))}
    </ul>
  );
}

/**
 * A row as in Main.dc.html's "Coming up": the short date, then what and when. `tile` sets it as a
 * card of its own, for Now's strip of what's coming up.
 */
function EntryRow({
  date,
  title,
  tile = false,
  children,
}: {
  date: string;
  title: string;
  tile?: boolean;
  children: ReactNode;
}) {
  const format = useValueFormat();
  // The full date is in the entry; the short one is for the eye.
  const short = (
    <span
      aria-hidden
      className="font-heading text-lg font-medium text-foreground"
    >
      {format.shortDate(date)}
    </span>
  );
  if (tile)
    return (
      <article className="flex min-w-0 flex-col gap-1 rounded-xl border border-border bg-card p-4 text-[13px] text-muted-foreground shadow-xs">
        {short}
        <h3 className="text-[15px] font-medium text-foreground">{title}</h3>
        {children}
      </article>
    );
  return (
    <article className="grid grid-cols-[64px_minmax(0,1fr)] gap-3 border-t border-border py-3">
      {short}
      <div className="flex min-w-0 flex-col gap-1 text-[13px] text-muted-foreground">
        <h3 className="text-[15px] font-medium text-foreground">{title}</h3>
        {children}
      </div>
    </article>
  );
}

function Reminder({ at }: { at: string | null }) {
  const t = useTranslations("objects.entry");
  const format = useValueFormat();
  return at && <p>{t("reminder", { date: format.timestamp(at) })}</p>;
}

/** Now's "Coming up" (as tiles) and Timeline's entries, by kind. */
export function TimelineEntryCard({
  entry,
  tile = false,
}: {
  entry: TimelineEntry;
  tile?: boolean;
}) {
  switch (entry.kind) {
    case "deadline":
      return <DeadlineCard entry={entry} linked tile={tile} />;
    case "obligation":
      return <ObligationCard entry={entry} tile={tile} />;
    case "draft_reply":
      return <DraftReplyCard entry={entry} tile={tile} />;
  }
}

/** `linked` adds the way to the decision, which the decision page itself doesn't need. */
export function DeadlineCard({
  entry,
  linked = false,
  tile = false,
}: {
  entry: S["DeadlineEntry"];
  linked?: boolean;
  tile?: boolean;
}) {
  const t = useTranslations("objects");
  const ref = { type: "deadline", id: entry.id } as const;
  return (
    <EntryRow
      date={entry.due.value}
      title={t(`deadlineKind.${entry.deadline_kind}`)}
      tile={tile}
    >
      <p>{t(`deadlineStatus.${entry.status}`)}</p>
      <DueDate due={entry.due} of={ref} />
      <Assumptions items={entry.assumptions} />
      <Reminder at={entry.next_reminder_at} />
      <ActionButtons actions={entry.actions} on={ref} />
      {linked && entry.source_decision_id && (
        <Link
          href={`/decisions/${entry.source_decision_id}`}
          className={linkClass}
        >
          {t("finding.deadline_found.link")}
        </Link>
      )}
    </EntryRow>
  );
}

export function ObligationCard({
  entry,
  tile = false,
}: {
  entry: S["ObligationEntry"];
  tile?: boolean;
}) {
  const t = useTranslations("objects");
  return (
    <EntryRow
      date={entry.due.value}
      title={t(`obligationKind.${entry.obligation_kind}`)}
      tile={tile}
    >
      <DueDate due={entry.due} of={{ type: "obligation", id: entry.id }} />
      <Reminder at={entry.next_reminder_at} />
    </EntryRow>
  );
}

export function DraftReplyCard({
  entry,
  tile = false,
}: {
  entry: S["DraftReplyEntry"];
  tile?: boolean;
}) {
  const t = useTranslations("objects");
  return (
    <EntryRow
      date={entry.due.value}
      title={t(`draftType.${entry.draft_type}`)}
      tile={tile}
    >
      <p>
        {t(`draftStatus.${entry.status}`)} · {t("entry.replyExpected")}
      </p>
      <DueDate due={entry.due} of={{ type: "draft", id: entry.id }} />
      <Link href={`/drafts/${entry.id}`} className={linkClass}>
        {t("entry.openDraft")}
      </Link>
    </EntryRow>
  );
}

/** Now's "drafts needing action". */
export function DraftSummaryCard({ draft }: { draft: S["DraftSummary"] }) {
  const t = useTranslations("objects");
  const format = useValueFormat();
  return (
    <article className="flex flex-col gap-1 border-t border-border py-3 text-[13px] text-muted-foreground">
      <h3 className="text-[15px] font-medium text-foreground">
        {t(`draftType.${draft.type}`)}
      </h3>
      <p>
        {t(`draftStatus.${draft.status}`)} ·{" "}
        {t("entry.updated", { date: format.timestamp(draft.updated_at) })}
      </p>
      <Link href={`/drafts/${draft.id}`} className={linkClass}>
        {t("entry.openDraft")}
      </Link>
    </article>
  );
}
