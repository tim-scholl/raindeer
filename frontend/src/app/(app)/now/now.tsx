"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BellRing,
  CalendarClock,
  CalendarDays,
  FileText,
  HandCoins,
  Wallet,
} from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useRef } from "react";

import { BENEFIT_STATUS_TONE } from "@/app/(app)/benefits/benefit-status";
import {
  DocumentName,
  DocumentStatusChip,
  POLL_MS,
  processing,
} from "@/app/(app)/documents/document-status";
import { UploadButton } from "@/app/(app)/documents/upload";
import { TimelineEntryCard, linkClass } from "@/components/objects/entry-cards";
import { useValueFormat } from "@/components/objects/format";
import { Amount, DateValue, DueDate } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { buttonVariants } from "@/components/ui/button";
import { PageHeader } from "@/components/ui/page-header";
import { StatTile } from "@/components/ui/stat-tile";
import { StatusChip } from "@/components/ui/status-chip";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";

import { AttentionList, documentsNeedingAttention } from "./attention-list";
import {
  GuidedStart,
  startOpen,
  startSteps,
  useStartDisplay,
} from "./guided-start";
import { Section } from "./section";
import { StudyAidNow } from "./study-aid-card";

type S = components["schemas"];

// How many of the newest documents the dashboard lists; the rest are on Documents.
const LATEST_DOCUMENTS = 3;

/**
 * The dashboard: `GET /v1/now` with the documents (`GET /v1/documents`) and how far onboarding got
 * (`GET /v1/me`), under the keys the shell and the other screens use, so the cache is shared.
 * Commands invalidate every view (`useCommand`), so tracking or dismissing refetches in place.
 */
export function Now() {
  const t = useTranslations("now");
  const tErrors = useTranslations("errors");
  const now = useQuery({
    queryKey: ["now"],
    queryFn: () => unwrap(api.GET("/v1/now")),
  });
  const documents = useQuery({
    queryKey: ["documents"],
    queryFn: () => unwrap(api.GET("/v1/documents")),
    refetchInterval: (query) =>
      query.state.data?.documents.some((d) => processing(d)) ? POLL_MS : false,
  });
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => unwrap(api.GET("/v1/me")),
  });
  useNowAfterReading(documents.data?.documents);
  const error = now.error ?? documents.error ?? me.error;
  // The sections enter in order (ADR-0032), the header band first; refetches don't replay it.
  return (
    <div className="motion-stagger flex flex-col gap-6">
      <PageHeader
        band
        eyebrow={now.data && <DateValue value={now.data.today} />}
        title={t("title")}
        actions={
          <>
            <UploadButton />
            <Link
              href="/what-if"
              className={buttonVariants({ variant: "outline" })}
            >
              {t("actions.whatIf")}
            </Link>
            <Link
              href="/drafts"
              className={buttonVariants({ variant: "outline" })}
            >
              {t("actions.drafts")}
            </Link>
          </>
        }
        className="items-start"
      />
      {now.data && documents.data && me.data ? (
        <Dashboard
          now={now.data}
          documents={documents.data.documents}
          dismissed={documents.data.attention_dismissed_ids}
          me={me.data}
        />
      ) : error ? (
        <p role="alert">{tErrors(errorKey(error))}</p>
      ) : (
        <PageSkeleton label={t("loading")} />
      )}
    </div>
  );
}

/**
 * A document finishing its reading gets a review finding in `GET /v1/now`, which the documents
 * poll doesn't refresh: fetch Now again whenever the set of documents being read changes.
 */
function useNowAfterReading(documents: S["DocumentItem"][] | undefined) {
  const queryClient = useQueryClient();
  const reading = (documents ?? [])
    .filter(processing)
    .map((document) => document.id)
    .join();
  const before = useRef(reading);
  useEffect(() => {
    if (before.current && before.current !== reading)
      void queryClient.invalidateQueries({ queryKey: ["now"] });
    before.current = reading;
  }, [reading, queryClient]);
}

function Dashboard({
  now,
  documents,
  dismissed,
  me,
}: {
  now: S["NowView"];
  documents: S["DocumentItem"][];
  dismissed: string[];
  me: S["MeView"];
}) {
  const t = useTranslations("now");
  const steps = startSteps(me, documents);
  const start = useStartDisplay(steps);
  const attention = documentsNeedingAttention(
    documents,
    now.findings,
    dismissed,
  );
  // While the start isn't done, a section shows only once it has something (task 10.3).
  const showAttention =
    !startOpen(steps) ||
    now.findings.length + attention.length + now.drafts_needing_action.length >
      0;
  return (
    <>
      {start.show && (
        <GuidedStart
          steps={steps}
          moments={start.moments}
          documents={documents}
        />
      )}
      <Tiles now={now} />
      <StudyAidNow />
      {now.coming_up.length > 0 && (
        <Section
          title={t("comingUp.title")}
          icon={CalendarDays}
          aside={
            <Link href="/timeline" className={linkClass}>
              {t("comingUp.timeline")}
            </Link>
          }
        >
          {/* Timeline's row, so an entry reads the same in both places (task 10.8). */}
          {now.coming_up.map((entry) => (
            <TimelineEntryCard key={entry.id} entry={entry} />
          ))}
        </Section>
      )}
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        {showAttention && (
          <AttentionList
            findings={now.findings}
            documents={attention}
            drafts={now.drafts_needing_action}
          />
        )}
        <div className="flex flex-col gap-5">
          {now.benefits.length > 0 && (
            <Section
              title={t("benefits.title")}
              icon={HandCoins}
              aside={
                <Link href="/benefits" className={linkClass}>
                  {t("benefits.all")}
                </Link>
              }
            >
              {now.benefits.map((benefit) => (
                <BenefitRow key={benefit.id} benefit={benefit} />
              ))}
            </Section>
          )}
          {documents.length > 0 && (
            <LatestDocuments documents={documents.slice(0, LATEST_DOCUMENTS)} />
          )}
          {now.reminders.length > 0 && (
            <Section title={t("reminders.title")} icon={BellRing}>
              {now.reminders.map((reminder) => (
                <Reminder key={reminder.id} reminder={reminder} />
              ))}
            </Section>
          )}
        </div>
      </div>
    </>
  );
}

/** The expected monthly total and the open deadlines, each only when the view has one. */
function Tiles({ now }: { now: S["NowView"] }) {
  const t = useTranslations("now");
  const tObjects = useTranslations("objects");
  const total = now.expected_monthly_total;
  const next = now.coming_up.find((entry) => entry.kind === "deadline");
  if (!total && now.open_deadline_count === 0) return null;
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {total && (
        <StatTile
          label={t("expected.label")}
          icon={Wallet}
          tone="brand"
          value={<Amount value={total.value} />}
          hint={
            <span className="flex flex-wrap items-center gap-2">
              {t("expected.note")}
              <ProvenanceBadge kind={total.provenance} />
            </span>
          }
        />
      )}
      {now.open_deadline_count > 0 && (
        <StatTile
          label={t("deadlines.label")}
          icon={CalendarClock}
          value={now.open_deadline_count}
          hint={
            next && (
              <span className="flex flex-col gap-1">
                <span>
                  {t("deadlines.next", {
                    what: tObjects(`deadlineKind.${next.deadline_kind}`),
                  })}
                </span>
                <DueDate
                  due={next.due}
                  of={{ type: "deadline", id: next.id }}
                />
              </span>
            )
          }
        />
      )}
    </div>
  );
}

function BenefitRow({ benefit }: { benefit: S["BenefitSummary"] }) {
  const t = useTranslations("objects");
  const amount = benefit.amount_monthly;
  return (
    // The benefit and its state on one line, its amount under them: the chip with its icon
    // doesn't fit beside an amount in the narrow column (10.13b).
    <div className="flex flex-col gap-1.5 border-t border-border py-3 text-[15px]">
      <span className="flex flex-wrap items-center justify-between gap-2">
        <span className="first-letter:uppercase">
          {t(`benefit.${benefit.benefit_code}`)}
        </span>
        <StatusChip tone={BENEFIT_STATUS_TONE[benefit.status]}>
          {t(`benefitStatus.${benefit.status}`)}
        </StatusChip>
      </span>
      {amount && (
        <span className="flex flex-wrap items-center gap-2">
          <Amount value={amount.value} unit="eur_per_month" />
          <ProvenanceBadge kind={amount.provenance} />
        </span>
      )}
    </div>
  );
}

function LatestDocuments({ documents }: { documents: S["DocumentItem"][] }) {
  const t = useTranslations();
  const format = useValueFormat();
  return (
    <Section
      title={t("now.documents.title")}
      icon={FileText}
      aside={
        <Link href="/documents" className={linkClass}>
          {t("now.documents.all")}
        </Link>
      }
    >
      <ul>
        {documents.map((document) => (
          <li
            key={document.id}
            className="flex flex-col gap-0.5 border-t border-border py-3 text-[13px] text-muted-foreground"
          >
            <Link
              href={`/documents/${document.id}`}
              className="w-fit text-[15px] font-medium text-foreground underline underline-offset-2 first-letter:uppercase"
            >
              <DocumentName document={document} />
            </Link>
            <DocumentStatusChip document={document} />
            <span>
              {t("documents.list.received", {
                date: format.timestamp(document.received_at),
              })}
            </span>
          </li>
        ))}
      </ul>
    </Section>
  );
}

function Reminder({ reminder }: { reminder: S["ReminderItem"] }) {
  const t = useTranslations("now.reminders");
  return (
    <div className="flex flex-col gap-1 border-t border-border py-3 text-[13px] text-muted-foreground">
      <span className="text-[15px] font-medium text-foreground">
        {t("about", { type: reminder.about.type })}
      </span>
      <DueDate due={reminder.due} of={reminder.about} />
      <span>{t("sent", { days: reminder.lead_days })}</span>
    </div>
  );
}
