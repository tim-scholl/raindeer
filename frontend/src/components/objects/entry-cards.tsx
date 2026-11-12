"use client";

import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { useId, type ReactNode } from "react";

import { StatusChip, type StatusTone } from "@/components/ui/status-chip";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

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

/** "Rental agreement" from "rental agreement": a label that starts a heading or a name. */
export function useUpperFirst() {
  const locale = useLocale();
  return (text: string) =>
    text.charAt(0).toLocaleUpperCase(locale) + text.slice(1);
}

/**
 * A row of Now's "Coming up", the decision's deadlines and Timeline: the short date, then what,
 * a chip that says how close it is or how it ended, and the rest. `className` replaces the
 * rule above it, where the row isn't one of a list.
 */
export function EntryRow({
  date,
  title,
  chip,
  className,
  children,
}: {
  date: string;
  title: string;
  chip?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  const format = useValueFormat();
  const id = useId();
  return (
    <article
      aria-labelledby={id}
      className={cn(
        "grid grid-cols-[64px_minmax(0,1fr)] gap-3 border-t border-border py-3",
        className,
      )}
    >
      {/* The full date is in the row; the short one is for the eye. */}
      <span aria-hidden className="type-item text-foreground">
        {format.shortDate(date)}
      </span>
      <div className="flex min-w-0 flex-col gap-1 text-[13px] text-muted-foreground">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h3 id={id} className="type-item text-foreground">
            {title}
          </h3>
          {chip}
        </div>
        {children}
      </div>
    </article>
  );
}

const FINISHED: Partial<Record<S["DeadlineStatus"], StatusTone>> = {
  done: "success",
  missed: "danger",
};

/**
 * How close an entry is, in the API's days remaining and calm words; a finished deadline by its
 * status. Only what the user does (a deadline, an obligation) turns to a warning within a week.
 */
function Closeness({ entry }: { entry: TimelineEntry }) {
  const t = useTranslations("objects");
  if (entry.kind === "deadline" && FINISHED[entry.status])
    return (
      <StatusChip tone={FINISHED[entry.status]!}>
        {t(`deadlineStatus.${entry.status}`)}
      </StatusChip>
    );
  const days = entry.due.days_remaining;
  const ours = entry.kind !== "draft_reply";
  const tone: StatusTone =
    days < 0
      ? entry.kind === "deadline"
        ? "danger"
        : "neutral"
      : days <= 7 && ours
        ? "warning"
        : "info";
  const when =
    days === 0
      ? t("due.today")
      : days > 0
        ? t("due.in", { days })
        : t("due.ago", { days: -days });
  return <StatusChip tone={tone}>{when}</StatusChip>;
}

function Reminder({ at }: { at: string | null }) {
  const t = useTranslations("objects.entry");
  const format = useValueFormat();
  return at && <p>{t("reminder", { date: format.timestamp(at) })}</p>;
}

/** An entry's title, as its row's heading and a strip's dot name it. */
export function useEntryTitle() {
  const t = useTranslations("objects");
  return (entry: TimelineEntry) => {
    switch (entry.kind) {
      case "deadline":
        return t(`deadlineKind.${entry.deadline_kind}`);
      case "obligation":
        return t(`obligationKind.${entry.obligation_kind}`);
      case "draft_reply":
        return t(`draftType.${entry.draft_type}`);
    }
  };
}

/** Now's "Coming up" and Timeline's entries, by kind. */
export function TimelineEntryCard({
  entry,
  className,
}: {
  entry: TimelineEntry;
  className?: string;
}) {
  switch (entry.kind) {
    case "deadline":
      return <DeadlineCard entry={entry} linked className={className} />;
    case "obligation":
      return <ObligationCard entry={entry} className={className} />;
    case "draft_reply":
      return <DraftReplyCard entry={entry} className={className} />;
  }
}

/** `linked` adds the way to the decision, which the decision page itself doesn't need. */
export function DeadlineCard({
  entry,
  linked = false,
  className,
}: {
  entry: S["DeadlineEntry"];
  linked?: boolean;
  className?: string;
}) {
  const t = useTranslations("objects");
  const title = useEntryTitle()(entry);
  const ref = { type: "deadline", id: entry.id } as const;
  return (
    <EntryRow
      date={entry.due.value}
      title={title}
      chip={<Closeness entry={entry} />}
      className={className}
    >
      {/* A finished deadline's status is its chip. */}
      {!FINISHED[entry.status] && <p>{t(`deadlineStatus.${entry.status}`)}</p>}
      <DueDate due={entry.due} of={ref} showWhen={false} />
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
  className,
}: {
  entry: S["ObligationEntry"];
  className?: string;
}) {
  const title = useEntryTitle()(entry);
  return (
    <EntryRow
      date={entry.due.value}
      title={title}
      chip={<Closeness entry={entry} />}
      className={className}
    >
      <DueDate
        due={entry.due}
        of={{ type: "obligation", id: entry.id }}
        showWhen={false}
      />
      <Reminder at={entry.next_reminder_at} />
    </EntryRow>
  );
}

export function DraftReplyCard({
  entry,
  className,
}: {
  entry: S["DraftReplyEntry"];
  className?: string;
}) {
  const t = useTranslations("objects");
  const title = useEntryTitle()(entry);
  return (
    <EntryRow
      date={entry.due.value}
      title={title}
      chip={<Closeness entry={entry} />}
      className={className}
    >
      <p>
        {t(`draftStatus.${entry.status}`)} · {t("entry.replyExpected")}
      </p>
      <DueDate
        due={entry.due}
        of={{ type: "draft", id: entry.id }}
        showWhen={false}
      />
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
      <h3 className="type-item text-foreground">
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
