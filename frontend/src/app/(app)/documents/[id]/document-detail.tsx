"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { useValueFormat } from "@/components/objects/format";
import { Period, Timestamp } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { useFactLabel, useFactValue } from "@/components/review/labels";
import { ReviewForm } from "@/components/review/review-form";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { PageHeader } from "@/components/ui/page-header";
import { buttonVariants } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";

import {
  DocumentName,
  DocumentStatus,
  POLL_MS,
  processing,
} from "../document-status";

type S = components["schemas"];

const card =
  "flex flex-col gap-1 rounded-[10px] border border-border bg-card px-4 py-3";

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
    <Link href="/documents" className="self-start text-sm underline">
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
  return (
    <div className="flex max-w-2xl flex-col gap-6">
      {back}
      <div className="flex flex-col gap-2">
        <PageHeader
          title={
            <span className="block first-letter:uppercase">
              <DocumentName document={document} />
            </span>
          }
          description={<Timestamp value={document.received_at} />}
        />
        <DocumentStatus document={document} />
      </div>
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
        {t("download")}
      </a>
      {done && (
        // Focused: the review that had the focus is gone.
        <p role="status" tabIndex={-1} ref={status} className="font-medium">
          {t("reviewDone")}
        </p>
      )}
      {document.status === "extracted" ? (
        <ReviewForm detail={query.data} onDone={() => setDone(true)} />
      ) : (
        <>
          {facts.length > 0 && <Facts facts={facts} />}
          {decisions.length > 0 && <Decisions decisions={decisions} />}
          {document.status === "reviewed" &&
            facts.length + decisions.length === 0 && (
              <p className="text-muted-foreground">{t("noValues")}</p>
            )}
        </>
      )}
    </div>
  );
}

function Facts({ facts }: { facts: S["FactItem"][] }) {
  const t = useTranslations("documents");
  const label = useFactLabel();
  const valueOf = useFactValue();
  return (
    <section aria-labelledby="facts-title" className="flex flex-col gap-3">
      <h2 id="facts-title" className="font-heading text-xl font-medium">
        {t("detail.facts")}
      </h2>
      <ul className="flex flex-col gap-3">
        {facts.map((fact) => (
          <li key={fact.id} className={card}>
            <span className="text-sm text-muted-foreground">
              {label(fact.key)}
            </span>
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
          </li>
        ))}
      </ul>
    </section>
  );
}

function Decisions({ decisions }: { decisions: S["DecisionSummary"][] }) {
  const t = useTranslations("documents");
  const tObjects = useTranslations("objects");
  const format = useValueFormat();
  return (
    <section aria-labelledby="decisions-title" className="flex flex-col gap-3">
      <h2 id="decisions-title" className="font-heading text-xl font-medium">
        {t("detail.decisions")}
      </h2>
      <ul className="flex flex-col gap-3">
        {decisions.map((decision) => (
          <li key={decision.id} className={card}>
            <Link
              href={`/decisions/${decision.id}`}
              className="w-fit font-medium first-letter:uppercase"
            >
              {t("detail.decision", {
                benefit: decision.benefit
                  ? tObjects(`benefit.${decision.benefit}`)
                  : t("detail.unknownBenefit"),
                authority: decision.authority
                  ? t(`authority.${decision.authority}`)
                  : t("detail.unknownAuthority"),
              })}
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
    </section>
  );
}
