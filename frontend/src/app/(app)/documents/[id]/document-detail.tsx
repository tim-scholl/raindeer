"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ChevronRight,
  CircleCheck,
  Download,
  ExternalLink,
  FileSearch,
  FileText,
  ListChecks,
  Scale,
  type LucideIcon,
} from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import {
  useEffect,
  useId,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";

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
      {/* The document's cards first, so a phone reads its state before the review; from lg they
          stand in the right column and stay in view while the review scrolls. */}
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <div className="flex min-w-0 flex-col gap-5 lg:sticky lg:top-10 lg:col-start-2 lg:row-start-1">
          <DetailCard
            icon={TYPE_ICON[document.type]}
            tone="neutral"
            title={t("document")}
          >
            <DocumentStatus document={document} />
            {/* shortcut: a 404 or 503 from the file route downloads its JSON error, and the
                original's frame, image or new tab shows it; check the response first if users
                meet it. */}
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
          <Original document={document} />
        </div>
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

const noSubscription = () => () => {};

/** Whether the screen is `lg` wide; false on the server, so the first render matches. */
function useWide() {
  return useSyncExternalStore(
    (onChange) => {
      const query = window.matchMedia("(min-width: 64rem)");
      query.addEventListener("change", onChange);
      return () => query.removeEventListener("change", onChange);
    },
    () => window.matchMedia("(min-width: 64rem)").matches,
    () => false,
  );
}

/** Whether the browser shows a PDF itself (false on Android Chrome, for one). */
function usePdfViewer() {
  return useSyncExternalStore(
    noSubscription,
    () => navigator.pdfViewerEnabled === true,
    () => false,
  );
}

/**
 * The original file: a PDF in the browser's own viewer from lg (no PDF.js, task 10.16), else a link
 * to it in a new tab; an image is shown everywhere.
 */
function Original({ document }: { document: S["DocumentItem"] }) {
  const t = useTranslations("documents.detail");
  const wide = useWide();
  const pdfViewer = usePdfViewer();
  const src = `/api/v1/documents/${document.id}/file?disposition=inline`;
  const title = t("original");
  let shown: ReactNode;
  if (document.mime !== "application/pdf")
    shown = (
      // The file route answers the image itself; next/image would only pass it through.
      // eslint-disable-next-line @next/next/no-img-element
      <img
        src={src}
        alt={title}
        className="w-full rounded-lg border border-border object-contain lg:max-h-[min(40rem,calc(100dvh-24rem))]"
      />
    );
  else if (wide && pdfViewer)
    shown = (
      // The sticky column fits the viewport: 24rem is its top, the document's card and this head.
      <iframe
        src={src}
        title={title}
        className="h-[min(40rem,calc(100dvh-24rem))] min-h-72 w-full rounded-lg border border-border"
      />
    );
  else
    shown = (
      <a
        href={src}
        target="_blank"
        rel="noopener noreferrer"
        className={buttonVariants({ variant: "outline", className: "w-fit" })}
      >
        {t("openOriginal")}
        <ExternalLink aria-hidden />
      </a>
    );
  return (
    <DetailCard icon={FileText} tone="neutral" title={title}>
      {shown}
    </DetailCard>
  );
}

/** A card of the document's page: a region named by its head's title. */
function DetailCard({
  icon,
  tone,
  title,
  children,
}: {
  icon: LucideIcon;
  tone?: "neutral";
  title: string;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <Card role="region" aria-labelledby={id}>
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
