"use client";

import { useQuery } from "@tanstack/react-query";
import { useMessages, useTranslations } from "next-intl";
import Link from "next/link";

import { useValueFormat } from "@/components/objects/format";
import { Period, Timestamp } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { PageTitle } from "@/components/shell/page-title";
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

/** A fact key's label; documents give only the keys the messages name. */
function useFactLabel() {
  const labels = useMessages().documents.factKey as Record<
    string,
    Record<string, string> | undefined
  >;
  return (key: string) => {
    const [category, name] = key.split(".");
    return labels[category]?.[name] ?? key;
  };
}

/** What intake read from one document, read only; the review is task 8.7b's. */
export function DocumentDetail({ id }: { id: string }) {
  const t = useTranslations("documents.detail");
  const tErrors = useTranslations("errors");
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
          <p role="status">{t("loading")}</p>
        )}
      </div>
    );

  const { document, facts, decisions, missing_values } = query.data;
  const read =
    document.status === "extracted" || document.status === "reviewed";
  return (
    <div className="flex max-w-2xl flex-col gap-6">
      {back}
      <div className="flex flex-col gap-2">
        <PageTitle>
          <span className="block first-letter:uppercase">
            <DocumentName document={document} />
          </span>
        </PageTitle>
        <span className="text-sm text-muted-foreground">
          <Timestamp value={document.received_at} />
        </span>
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
      {facts.length > 0 && <Facts facts={facts} />}
      {decisions.length > 0 && <Decisions decisions={decisions} />}
      {missing_values.length > 0 && <Missing missing={missing_values} />}
      {read &&
        facts.length + decisions.length + missing_values.length === 0 && (
          <p className="text-muted-foreground">{t("noValues")}</p>
        )}
    </div>
  );
}

function Facts({ facts }: { facts: S["FactItem"][] }) {
  const t = useTranslations("documents");
  const codes = useMessages().documents.code;
  const format = useValueFormat();
  const label = useFactLabel();
  const valueOf = ({ value, unit }: S["FactItem"]) =>
    value.type === "code"
      ? Object.hasOwn(codes, value.value)
        ? t(`code.${value.value as keyof typeof codes}`)
        : value.value
      : format.slot(value, unit === "eur_per_month" ? unit : null);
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
              <span className="font-medium tabular-nums">{valueOf(fact)}</span>
              <ProvenanceBadge
                kind={fact.provenance}
                of={{ type: "fact", id: fact.id }}
              />
              {fact.status === "proposed" && (
                <span className="text-sm">{t("detail.proposed")}</span>
              )}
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
            <span className="font-medium first-letter:uppercase">
              {t("detail.decision", {
                benefit: decision.benefit
                  ? tObjects(`benefit.${decision.benefit}`)
                  : t("detail.unknownBenefit"),
                authority: decision.authority
                  ? t(`authority.${decision.authority}`)
                  : t("detail.unknownAuthority"),
              })}
            </span>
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
            {decision.status === "proposed" && (
              <span className="text-sm">{t("detail.proposed")}</span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Missing({ missing }: { missing: S["MissingValueItem"][] }) {
  const t = useTranslations("documents.detail");
  const label = useFactLabel();
  return (
    <section aria-labelledby="missing-title" className="flex flex-col gap-3">
      <h2 id="missing-title" className="font-heading text-xl font-medium">
        {t("missing")}
      </h2>
      <p className="text-sm text-muted-foreground">{t("missingHint")}</p>
      <ul className="flex flex-col gap-3">
        {missing.map((value) => (
          <li key={`${value.key} ${value.field}`} className={card}>
            {label(value.key)}
            {value.validity_known && value.valid_from && (
              <span className="text-sm text-muted-foreground">
                <Period
                  value={{ start: value.valid_from, end: value.valid_to }}
                />
              </span>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
