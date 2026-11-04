"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useId, type ReactNode } from "react";

import {
  DraftSummaryCard,
  TimelineEntryCard,
} from "@/components/objects/entry-cards";
import { FindingCard } from "@/components/objects/finding-card";
import { Amount, DateValue, DueDate } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { PageTitle } from "@/components/shell/page-title";
import { buttonVariants } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

type S = components["schemas"];

const card = "rounded-[14px] border border-border bg-card";
const pill =
  "inline-flex h-6 items-center rounded-full bg-secondary px-2.5 text-xs font-semibold whitespace-nowrap text-secondary-foreground";

// The view alone can't tell a new file from a quiet one: an empty file also has no facts.
const isEmpty = (now: S["NowView"], file: S["FileView"]) =>
  file.facts.length === 0 &&
  now.findings.length === 0 &&
  now.coming_up.length === 0 &&
  now.benefits.length === 0 &&
  now.drafts_needing_action.length === 0 &&
  now.reminders.length === 0;

/**
 * `GET /v1/now` as in Main.dc.html (desktop) and M_Now.dc.html (mobile). Commands invalidate
 * every view (`useCommand`), so tracking or dismissing refetches this one in place.
 */
export function Now() {
  const t = useTranslations("now");
  const tErrors = useTranslations("errors");
  const query = useQuery({
    queryKey: ["now"],
    queryFn: () => unwrap(api.GET("/v1/now")),
  });
  const file = useQuery({
    queryKey: ["file"],
    queryFn: () => unwrap(api.GET("/v1/file")),
  });
  const now = query.data;
  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        {now && (
          <span className="text-sm text-muted-foreground">
            <DateValue value={now.today} />
          </span>
        )}
        <PageTitle>{t("title")}</PageTitle>
      </header>
      {!now || !file.data ? (
        query.isError || file.isError ? (
          <p role="alert">{tErrors(errorKey(query.error ?? file.error))}</p>
        ) : (
          <p role="status">{t("loading")}</p>
        )
      ) : isEmpty(now, file.data) ? (
        <EmptyFile />
      ) : (
        <NowView now={now} />
      )}
    </div>
  );
}

function EmptyFile() {
  const t = useTranslations("now.empty");
  return (
    <div className={cn(card, "flex max-w-2xl flex-col gap-3 p-6")}>
      <h2 className="font-heading text-xl font-medium">{t("title")}</h2>
      <p className="text-secondary-foreground">{t("body")}</p>
      <div className="flex flex-wrap gap-2">
        <Link href="/onboarding" className={buttonVariants()}>
          {t("onboarding")}
        </Link>
        <Link
          href="/documents"
          className={buttonVariants({ variant: "outline" })}
        >
          {t("documents")}
        </Link>
      </div>
    </div>
  );
}

function NowView({ now }: { now: S["NowView"] }) {
  const t = useTranslations("now");
  const tObjects = useTranslations("objects");
  const total = now.expected_monthly_total;
  const next = now.coming_up.find((entry) => entry.kind === "deadline");
  return (
    <>
      <div className="grid gap-4 md:grid-cols-2">
        {total && (
          <Summary label={t("expected.label")}>
            <span className="font-heading text-[32px] leading-tight">
              <Amount value={total.value} />
            </span>
            <span className="flex flex-wrap items-center gap-2">
              {t("expected.note")}
              <ProvenanceBadge kind={total.provenance} />
            </span>
          </Summary>
        )}
        <Summary label={t("deadlines.label")}>
          <span className="font-heading text-[32px] leading-tight">
            {now.open_deadline_count}
          </span>
          {next && (
            <>
              <span>
                {t("deadlines.next", {
                  what: tObjects(`deadlineKind.${next.deadline_kind}`),
                })}
              </span>
              <DueDate due={next.due} of={{ type: "deadline", id: next.id }} />
            </>
          )}
        </Summary>
      </div>
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <Section
          title={t("findings.title")}
          aside={
            now.findings.length > 0 && (
              <span className={pill}>
                {t("findings.new", { count: now.findings.length })}
              </span>
            )
          }
        >
          {now.findings.length === 0 ? (
            <Empty>{t("findings.empty")}</Empty>
          ) : (
            now.findings.map((finding) => (
              <FindingCard key={finding.id} finding={finding} />
            ))
          )}
        </Section>
        <div className="flex flex-col gap-5">
          <Section
            title={t("comingUp.title")}
            aside={<Link href="/timeline">{t("comingUp.timeline")}</Link>}
          >
            {now.coming_up.length === 0 ? (
              <Empty>{t("comingUp.empty")}</Empty>
            ) : (
              now.coming_up.map((entry) => (
                <TimelineEntryCard key={entry.id} entry={entry} />
              ))
            )}
          </Section>
          {now.benefits.length > 0 && (
            <Section
              title={t("benefits.title")}
              aside={<Link href="/benefits">{t("benefits.all")}</Link>}
            >
              {now.benefits.map((benefit) => (
                <BenefitRow key={benefit.id} benefit={benefit} />
              ))}
            </Section>
          )}
          {now.drafts_needing_action.length > 0 && (
            <Section
              title={t("drafts.title")}
              aside={<Link href="/drafts">{t("drafts.all")}</Link>}
            >
              {now.drafts_needing_action.map((draft) => (
                <DraftSummaryCard key={draft.id} draft={draft} />
              ))}
            </Section>
          )}
          {now.reminders.length > 0 && (
            <Section title={t("reminders.title")}>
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

function Summary({ label, children }: { label: string; children: ReactNode }) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className={cn(
        card,
        "flex flex-col gap-1.5 p-5 text-[13px] text-muted-foreground",
      )}
    >
      <h2 id={id} className="text-sm font-medium text-secondary-foreground">
        {label}
      </h2>
      {children}
    </section>
  );
}

function Section({
  title,
  aside,
  children,
}: {
  title: string;
  aside?: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className={cn(card, "px-6 pt-5 pb-2")}>
      <div className="flex items-center justify-between gap-3 pb-3 text-sm font-medium">
        <h2 id={id} className="font-heading text-xl font-medium">
          {title}
        </h2>
        {aside}
      </div>
      {children}
    </section>
  );
}

function Empty({ children }: { children: ReactNode }) {
  return (
    <p className="border-t border-border py-4 text-sm text-muted-foreground">
      {children}
    </p>
  );
}

function BenefitRow({ benefit }: { benefit: S["BenefitSummary"] }) {
  const t = useTranslations("objects");
  const amount = benefit.amount_monthly;
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border py-3 text-[15px]">
      <span className="first-letter:uppercase">
        {t(`benefit.${benefit.benefit_code}`)}
      </span>
      <span className="flex flex-wrap items-center gap-2">
        {amount && (
          <>
            <Amount value={amount.value} unit="eur_per_month" />
            <ProvenanceBadge kind={amount.provenance} />
          </>
        )}
        <span className={pill}>{t(`benefitStatus.${benefit.status}`)}</span>
      </span>
    </div>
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
