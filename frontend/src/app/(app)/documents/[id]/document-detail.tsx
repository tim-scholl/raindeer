"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ChevronRight,
  CircleCheck,
  Download,
  FileSearch,
  ListChecks,
  Scale,
  type LucideIcon,
} from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";

import { useValueFormat } from "@/components/objects/format";
import { Period, Timestamp } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { useFactLabel, useFactValue } from "@/components/review/labels";
import { ReviewForm } from "@/components/review/review-form";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { PageHeader } from "@/components/ui/page-header";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHead } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";

import { TYPE_ICON } from "../document-groups";
import {
  DocumentName,
  DocumentStatus,
  POLL_MS,
  processing,
} from "../document-status";

type S = components["schemas"];

// A card's entries as rows split by a line, as the decision's values are.
const row =
  "flex flex-col gap-1 border-t border-border pt-3 first:border-t-0 first:pt-0";

/** What intake read from one document: its review while it awaits one, read only after. */
export function DocumentDetail({ id }: { id: string }) {
  const t = useTranslations("documents.detail");
  const tErrors = useTranslations("errors");
  const [done, setDone] = useState(false);
  const status = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (done) status.current?.focus();
  }, [done]);
  const query = useQuery({
    queryKey: ["documents", id],
    queryFn: () =>
      unwrap(
        api.GET("/v1/documents/{document_id}", {
          params: { path: { document_id: id } },
        }),
      ),
    refetchInterval: (query) =>
      processing(query.state.data?.document) ? POLL_MS : false,
  });
  const back = (
    <Link href="/documents" className="w-fit text-sm">
      {t("back")}
    </Link>
  );
  if (!query.data)
    return (
      <div className="flex flex-col gap-6">
        {back}
        {query.isError ? (
          <p role="alert">{tErrors(errorKey(query.error))}</p>
        ) : (
          <PageSkeleton label={t("loading")} />
        )}
      </div>
    );

  const { document, facts, decisions } = query.data;
  const reviewing = document.status === "extracted";
  const read = facts.length + decisions.length > 0;
  return (
    <div className="motion-stagger flex flex-col gap-6">
      {back}
      <PageHeader
        band
        title={
          <span className="block first-letter:uppercase">
            <DocumentName document={document} />
          </span>
        }
        description={<Timestamp value={document.received_at} />}
      />
      {done && (
        // Focused: the review that had the focus is gone.
        <p
          role="status"
          tabIndex={-1}
          ref={status}
          className="motion-enter flex items-center gap-2 font-medium"
        >
          <CircleCheck aria-hidden className="size-5 shrink-0 text-primary" />
          {t("reviewDone")}
        </p>
      )}
      {/* The document's card first, so a phone reads its state before the review; from lg it
          stands in the right column. */}
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <DetailCard
          icon={TYPE_ICON[document.type]}
          tone="neutral"
          title={t("document")}
          className="lg:col-start-2 lg:row-start-1"
        >
          <DocumentStatus document={document} />
          {/* shortcut: a 404 or 503 from the file route downloads its JSON error; check the
              response first if users meet it. */}
          <a
            href={`/api/v1/documents/${document.id}/file`}
            download
            className={buttonVariants({
              variant: "outline",
              className: "self-start",
            })}
          >
            <Download aria-hidden />
            {t("download")}
          </a>
        </DetailCard>
        {(reviewing || read || document.status === "reviewed") && (
          <div className="flex min-w-0 flex-col gap-5 lg:col-start-1 lg:row-start-1">
            {reviewing ? (
              <ReviewForm detail={query.data} onDone={() => setDone(true)} />
            ) : read ? (
              <>
                {facts.length > 0 && <Facts facts={facts} />}
                {decisions.length > 0 && <Decisions decisions={decisions} />}
              </>
            ) : (
              <EmptyState icon={FileSearch} title={t("noValues")} />
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/** A card of the document's page: a region named by its head's title. */
function DetailCard({
  icon,
  tone,
  title,
  className,
  children,
}: {
  icon: LucideIcon;
  tone?: "neutral";
  title: string;
  className?: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <Card role="region" aria-labelledby={id} className={className}>
      <CardHead
        icon={icon}
        tone={tone}
        title={title}
        titleId={id}
        className="items-center"
      />
      <CardContent>{children}</CardContent>
    </Card>
  );
}

function Facts({ facts }: { facts: S["FactItem"][] }) {
  const t = useTranslations("documents");
  const label = useFactLabel();
  const valueOf = useFactValue();
  return (
    <DetailCard icon={ListChecks} title={t("detail.facts")}>
      <ul className="flex flex-col gap-3">
        {facts.map((fact) => (
          <li
            key={fact.id}
            className={`${row} sm:grid sm:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] sm:gap-4`}
          >
            <span className="text-sm text-muted-foreground">
              {label(fact.key)}
            </span>
            <span className="flex flex-col gap-1">
              <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="font-medium">{valueOf(fact)}</span>
                <ProvenanceBadge
                  kind={fact.provenance}
                  of={{ type: "fact", id: fact.id }}
                />
              </span>
              {fact.valid_from && (
                <span className="text-sm text-muted-foreground">
                  <Period
                    value={{ start: fact.valid_from, end: fact.valid_to }}
                  />
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>
    </DetailCard>
  );
}

function Decisions({ decisions }: { decisions: S["DecisionSummary"][] }) {
  const t = useTranslations("documents");
  const tObjects = useTranslations("objects");
  const format = useValueFormat();
  return (
    <DetailCard icon={Scale} title={t("detail.decisions")}>
      <ul className="flex flex-col gap-3">
        {decisions.map((decision) => (
          <li key={decision.id} className={row}>
            <Link
              href={`/decisions/${decision.id}`}
              className="flex w-fit items-center gap-1 font-medium"
            >
              {/* A flex item is a block, so its first letter can be raised; the link can't. */}
              <span className="first-letter:uppercase">
                {t("detail.decision", {
                  benefit: decision.benefit
                    ? tObjects(`benefit.${decision.benefit}`)
                    : t("detail.unknownBenefit"),
                  authority: decision.authority
                    ? t(`authority.${decision.authority}`)
                    : t("detail.unknownAuthority"),
                })}
              </span>
              <ChevronRight aria-hidden className="size-4 shrink-0" />
            </Link>
            {decision.decision_date && (
              <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <span>
                  {t("detail.decisionDate", {
                    date: format.date(decision.decision_date.value),
                  })}
                </span>
                <ProvenanceBadge
                  kind={decision.decision_date.provenance}
                  of={{ type: "decision", id: decision.id }}
                />
              </span>
            )}
          </li>
        ))}
      </ul>
    </DetailCard>
  );
}
