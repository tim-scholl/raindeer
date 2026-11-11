"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useId, useRef, type ReactNode } from "react";

import { useValueFormat } from "@/components/objects/format";
import { Amount, DateValue, Period } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { PageTitle } from "@/components/shell/page-title";
import { useTraceLabels } from "@/components/trace/labels";
import { TraceDisclosure } from "@/components/trace/trace";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

type S = components["schemas"];

const card = "rounded-[14px] border border-border bg-card";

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
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        <PageTitle>{t("title")}</PageTitle>
        <p className="text-secondary-foreground">{t("intro")}</p>
      </header>
      {!view ? (
        query.isError ? (
          <p role="alert">{tErrors(errorKey(query.error))}</p>
        ) : (
          <p role="status">{t("loading")}</p>
        )
      ) : view.benefits.length === 0 ? (
        <div
          className={`${card} flex max-w-2xl flex-col gap-3 p-6 text-secondary-foreground`}
        >
          <p>{t("empty")}</p>
          <Link href="/documents" className="w-fit font-medium">
            {t("toDocuments")}
          </Link>
        </div>
      ) : (
        <>
          <ul className="flex max-w-3xl flex-col gap-4">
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

function BenefitCard({ benefit }: { benefit: S["BenefitItem"] }) {
  const t = useTranslations("benefits");
  const tObjects = useTranslations("objects");
  const of = { type: "benefit", id: benefit.id } as const;
  const decision = benefit.latest_decision;
  return (
    // Findings on Now link to this card by the benefit's code.
    <li
      id={`benefit-${benefit.benefit_code}`}
      tabIndex={-1}
      className={`${card} flex scroll-mt-4 flex-col gap-3 px-6 pt-5 pb-4`}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-heading text-xl font-medium first-letter:uppercase">
          {tObjects(`benefit.${benefit.benefit_code}`)}
        </h2>
        <span className="rounded-full bg-muted px-2.5 py-0.5 text-sm font-semibold">
          {tObjects(`benefitStatus.${benefit.status}`)}
        </span>
      </div>
      <dl>
        {benefit.amount_monthly && (
          <Row label={t("fields.amount")}>
            <Amount value={benefit.amount_monthly.value} />
            <ProvenanceBadge kind={benefit.amount_monthly.provenance} of={of} />
          </Row>
        )}
        {benefit.period && (
          <Row label={t("fields.period")}>
            <Period value={benefit.period.value} />
            <ProvenanceBadge kind={benefit.period.provenance} of={of} />
          </Row>
        )}
        {decision && (
          <Row label={t("fields.decision")}>
            <Link href={`/decisions/${decision.id}`} className="font-medium">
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
        )}
      </dl>
      {benefit.missing.length > 0 && <Missing keys={benefit.missing} />}
      {benefit.reproduction && (
        <Reproduction reproduction={benefit.reproduction} />
      )}
      {benefit.trace && <TraceDisclosure trace={benefit.trace} />}
    </li>
  );
}

/** The facts or rule values the rules lacked, in words. */
function Missing({ keys }: { keys: string[] }) {
  const t = useTranslations("benefits");
  const labels = useTraceLabels();
  const id = useId();
  return (
    <div className="flex flex-col gap-1.5 text-[15px]">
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
  return (
    <div
      role="group"
      aria-labelledby={heading}
      className="flex flex-col gap-3 rounded-[10px] bg-muted/50 p-4"
    >
      <h3 id={heading} className="font-semibold">
        {t("reproduction.title")}
      </h3>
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
        label={t("reproduction.trace")}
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
