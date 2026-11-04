"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import Link from "next/link";
import type { ReactNode } from "react";

import { Amount, DateValue, Period } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { PageTitle } from "@/components/shell/page-title";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";

type S = components["schemas"];

const card = "rounded-[14px] border border-border bg-card";

/**
 * `GET /v1/benefits`, after Benefits.dc.html. Rows come with phase 6's rules engine; until then
 * the empty state points to the decisions under Documents.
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
    <li className={`${card} flex flex-col gap-3 px-6 pt-5 pb-3`}>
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
    </li>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 border-t border-border py-3 text-[15px] sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)] sm:gap-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="flex flex-wrap items-center gap-x-2 gap-y-1">
        {children}
      </dd>
    </div>
  );
}
