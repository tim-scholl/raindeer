"use client";

import { useQuery } from "@tanstack/react-query";
import { CircleHelp, Route, Wallet } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useId, useRef, type ReactNode } from "react";

import { useValueFormat } from "@/components/objects/format";
import { Amount, DateValue, Period } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardHead } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { IconTile } from "@/components/ui/icon-tile";
import { PageHeader } from "@/components/ui/page-header";
import { StatTile } from "@/components/ui/stat-tile";
import { StatusChip, type StatusTone } from "@/components/ui/status-chip";
import { useTraceLabels } from "@/components/trace/labels";
import { TraceDisclosure } from "@/components/trace/trace";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { BENEFIT_ICON } from "./benefit-icon";
import { BENEFIT_STATUS_TONE } from "./benefit-status";
import { StudyAidCard } from "./study-aid/study-aid";

type S = components["schemas"];

/**
 * `GET /v1/benefits`, after Benefits.dc.html: each benefit with its status and amount, how it was
 * calculated (the trace) and, for the latest decision, whether our calculation reproduces it.
 * Every value comes from the response. Before any row exists the empty state points to Documents.
 */
export function Benefits() {
  const t = useTranslations("benefits");
  const tObjects = useTranslations("objects");
  const tErrors = useTranslations("errors");
  const query = useQuery({
    queryKey: ["benefits"],
    queryFn: () => unwrap(api.GET("/v1/benefits")),
  });
  const view = query.data;
  // A link from Now (`/benefits#benefit-<code>`) arrives before the cards exist, so the
  // browser can't scroll to one; do it once they have rendered, and once only.
  const linked = useRef(false);
  useEffect(() => {
    if (!view || linked.current) return;
    linked.current = true;
    const card = document.getElementById(window.location.hash.slice(1));
    if (!card?.id.startsWith("benefit-")) return;
    card.scrollIntoView();
    card.focus({ preventScroll: true });
  }, [view]);
  return (
    <div className="motion-stagger flex flex-col gap-6">
      <PageHeader band title={t("title")} description={t("intro")} />
      {/* For a student only: the study grant's income limit (ADR-0034). */}
      <StudyAidCard />
      {!view ? (
        query.isError ? (
          <p role="alert">{tErrors(errorKey(query.error))}</p>
        ) : (
          <PageSkeleton label={t("loading")} />
        )
      ) : view.benefits.length === 0 ? (
        <EmptyState
          icon={Wallet}
          title={t("empty.title")}
          description={t("empty.description")}
          action={
            <Link href="/documents" className={buttonVariants()}>
              {t("toDocuments")}
            </Link>
          }
          className="max-w-2xl"
        />
      ) : (
        <>
          <ul className="flex max-w-3xl flex-col gap-5">
            {view.benefits.map((benefit) => (
              <BenefitCard key={benefit.id} benefit={benefit} />
            ))}
          </ul>
          <p className="max-w-3xl text-sm text-muted-foreground">
            {t("note", { status: tObjects("benefitStatus.maybe_eligible") })}
          </p>
        </>
      )}
    </div>
  );
}

/**
 * A benefit: its status as a chip, its monthly amount and period as the leading figures (the
 * view's values as they are; AGENTS.md rule 1), its latest decision, and how it was worked out.
 */
function BenefitCard({ benefit }: { benefit: S["BenefitItem"] }) {
  const t = useTranslations("benefits");
  const tObjects = useTranslations("objects");
  const format = useValueFormat();
  const of = { type: "benefit", id: benefit.id } as const;
  const decision = benefit.latest_decision;
  return (
    // Findings on Now link to this card by the benefit's code.
    <li
      id={`benefit-${benefit.benefit_code}`}
      tabIndex={-1}
      className="scroll-mt-4 rounded-2xl"
    >
      <Card className="gap-4 pb-card">
        <CardHead
          icon={BENEFIT_ICON[benefit.benefit_code]}
          title={
            <span className="block first-letter:uppercase">
              {tObjects(`benefit.${benefit.benefit_code}`)}
            </span>
          }
          aside={
            <StatusChip tone={BENEFIT_STATUS_TONE[benefit.status]}>
              {tObjects(`benefitStatus.${benefit.status}`)}
            </StatusChip>
          }
          className="items-center"
        />
        <div className="flex flex-col gap-4 px-card">
          {(benefit.amount_monthly || benefit.period) && (
            // A value alone takes the whole row.
            <div className="grid gap-4 sm:grid-cols-2 sm:[&>*:last-child:nth-child(odd)]:col-span-2">
              {benefit.amount_monthly && (
                <StatTile
                  label={t("fields.amount")}
                  value={<Amount value={benefit.amount_monthly.value} />}
                  hint={
                    <ProvenanceBadge
                      kind={benefit.amount_monthly.provenance}
                      of={of}
                    />
                  }
                />
              )}
              {benefit.period && (
                <StatTile
                  label={t("fields.period")}
                  value={
                    <span className="type-section block">
                      <Period value={benefit.period.value} />
                    </span>
                  }
                  hint={
                    <ProvenanceBadge kind={benefit.period.provenance} of={of} />
                  }
                />
              )}
            </div>
          )}
          {decision && (
            <dl>
              <Row label={t("fields.decision")}>
                <Link
                  href={`/decisions/${decision.id}`}
                  className="font-medium"
                >
                  {decision.decision_date
                    ? t.rich("decisionOf", {
                        date: () => (
                          <DateValue value={decision.decision_date!.value} />
                        ),
                      })
                    : t("decisionOpen")}
                </Link>
                {decision.decision_date && (
                  <ProvenanceBadge
                    kind={decision.decision_date.provenance}
                    of={{ type: "decision", id: decision.id }}
                  />
                )}
              </Row>
            </dl>
          )}
          {benefit.missing.length > 0 && <Missing keys={benefit.missing} />}
          {benefit.reproduction && (
            <Reproduction reproduction={benefit.reproduction} />
          )}
          {/* Named apart from the decision check's calculation, which is for another month
              and from the decision's own basis (owner, 9.6). */}
          {benefit.trace && (
            <TraceDisclosure
              trace={benefit.trace}
              label={t("cardTrace", {
                month: format.month(benefit.trace.month),
              })}
            />
          )}
          {/* A calculation the rules refused has nothing to trace (13.5). */}
          {benefit.trace?.reason === null && benefit.trace.steps.length > 0 && (
            <Link
              href={`/benefits/${benefit.id}/lineage`}
              aria-label={t("lineage.linkLabel", {
                benefit: tObjects(`benefit.${benefit.benefit_code}`),
              })}
              className="flex w-fit items-center gap-2 font-medium"
            >
              <Route aria-hidden className="size-4 shrink-0" />
              {t("lineage.link")}
            </Link>
          )}
        </div>
      </Card>
    </li>
  );
}

/** The facts or rule values the rules lacked, in words. */
function Missing({ keys }: { keys: string[] }) {
  const t = useTranslations("benefits");
  const labels = useTraceLabels();
  const id = useId();
  return (
    <div className="flex items-start gap-3 text-[15px]">
      <IconTile icon={CircleHelp} tone="warning" size="sm" />
      <div className="flex min-w-0 flex-col gap-1.5 pt-1">
        <p id={id} className="font-medium">
          {t("missing.title")}
        </p>
        <ul
          aria-labelledby={id}
          className="list-disc pl-5 text-secondary-foreground"
        >
          {keys.map((key) => (
            <li key={key}>{labels.missing(key)}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}

/**
 * The latest decision recomputed on its own basis (D13): what it says, what the rules give, and
 * the trace of ours. The decision is what applies; the text says so when they differ.
 */
function Reproduction({
  reproduction,
}: {
  reproduction: S["ReproductionView"];
}) {
  const t = useTranslations("benefits");
  const format = useValueFormat();
  const heading = useId();
  const amount = (value: S["Money"]) =>
    reproduction.per_day ? (
      <span className="whitespace-nowrap">
        {t("perDay", { amount: format.amount(value) })}
      </span>
    ) : (
      <Amount value={value} unit="eur_per_month" />
    );
  const decision = reproduction.decision_amount;
  const ours = reproduction.calculated_amount;
  // The answer to the title's question at a glance; the sentence below says it in full.
  const [tone, verdict]: [StatusTone, string] = !ours
    ? ["neutral", t("reproduction.chip.none")]
    : reproduction.differs
      ? ["warning", t("reproduction.chip.differs")]
      : ["success", t("reproduction.chip.matches")];
  return (
    <div
      role="group"
      aria-labelledby={heading}
      className="flex flex-col gap-3 rounded-xl bg-muted/50 p-4"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id={heading} className="type-item">
          {t("reproduction.title")}
        </h3>
        <StatusChip tone={tone}>{verdict}</StatusChip>
      </div>
      <dl>
        <Row label={t("reproduction.month")}>
          {format.month(reproduction.month)}
        </Row>
        <Row label={t("reproduction.decisionSays")} figures>
          {amount(decision.value)}
          <ProvenanceBadge kind={decision.provenance} />
        </Row>
        <Row label={t("reproduction.ours")} figures>
          {ours ? (
            <>
              {amount(ours.value)}
              <ProvenanceBadge kind={ours.provenance} />
            </>
          ) : (
            t("reproduction.notCalculated")
          )}
        </Row>
      </dl>
      <p>
        {!ours
          ? t("reproduction.noResult")
          : reproduction.differs
            ? t("reproduction.differs")
            : t("reproduction.matches")}
      </p>
      {reproduction.missing.length > 0 && (
        <Missing keys={reproduction.missing} />
      )}
      <Link
        href={`/decisions/${reproduction.decision.id}`}
        className="w-fit font-medium"
      >
        {t("reproduction.open")}
      </Link>
      <TraceDisclosure
        trace={reproduction.trace}
        level={4}
        label={t("reproduction.trace", {
          month: format.month(reproduction.trace.month),
        })}
      />
    </div>
  );
}

function Row({
  label,
  figures = false,
  children,
}: {
  label: string;
  /** Tabular figures: the decision's amount and ours, one above the other, compare digit by digit. */
  figures?: boolean;
  children: ReactNode;
}) {
  return (
    <div className="grid gap-1 border-t border-border py-3 text-[15px] sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)] sm:gap-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd
        className={cn(
          "flex flex-wrap items-center gap-x-2 gap-y-1",
          figures && "tabular-nums",
        )}
      >
        {children}
      </dd>
    </div>
  );
}
