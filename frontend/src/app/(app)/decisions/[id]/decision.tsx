"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";

import { ChatPanel } from "@/components/chat/chat-panel";
import { DeadlineCard } from "@/components/objects/entry-cards";
import { useValueFormat } from "@/components/objects/format";
import { Amount, DateValue, Period } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { SectionVersionSheet } from "@/components/provenance/section-version-sheet";
import { PageTitle } from "@/components/shell/page-title";
import { Button, buttonVariants } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap, useCommand } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { Explanation } from "./explanation";
import { Section } from "@/components/objects/section";

type S = components["schemas"];

/**
 * `GET /v1/decisions/{id}` as in Decision.dc.html (desktop) and M_Decision.dc.html (mobile):
 * what the decision says, each value with its origin; its deadlines and the request it allows.
 */
export function Decision({ id }: { id: string }) {
  const t = useTranslations("decision");
  const tErrors = useTranslations("errors");
  const query = useQuery({
    queryKey: ["decisions", id],
    queryFn: () =>
      unwrap(
        api.GET("/v1/decisions/{decision_id}", {
          params: { path: { decision_id: id } },
        }),
      ),
  });
  const decision = query.data;
  if (!decision)
    return query.isError ? (
      <p role="alert">{tErrors(errorKey(query.error))}</p>
    ) : (
      <p role="status">{t("loading")}</p>
    );
  return <DecisionView decision={decision} />;
}

function DecisionView({ decision }: { decision: S["DecisionDetail"] }) {
  const t = useTranslations("decision");
  const tObjects = useTranslations("objects");
  const tDocuments = useTranslations("documents");
  // Flex below xl: the chat button sticks within the whole column, not a grid row of its own.
  return (
    <div className="flex flex-col gap-6 xl:grid xl:grid-cols-[minmax(0,1fr)_380px] xl:items-start">
      <div className="flex flex-col gap-6">
        <header className="flex flex-col gap-1">
          {decision.authority && (
            <span className="text-sm text-muted-foreground">
              {tDocuments(`authority.${decision.authority}`)}
            </span>
          )}
          <PageTitle>
            <span className="block first-letter:uppercase">
              {decision.benefit
                ? t("title", {
                    benefit: tObjects(`benefit.${decision.benefit}`),
                  })
                : t("unknownBenefit")}
            </span>
          </PageTitle>
        </header>
        {/* One column beside the chat from xl; two again once there's room for both (2xl). */}
        <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)] xl:grid-cols-1 2xl:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
          <div className="flex flex-col gap-5">
            <Explanation decisionId={decision.id} />
            <Fields decision={decision} />
            {decision.citations.length > 0 && (
              <Citations citations={decision.citations} />
            )}
          </div>
          <div className="flex flex-col gap-5">
            <Appeal decision={decision} />
            <Section title={t("document.title")}>
              <Link
                href={`/documents/${decision.document_id}`}
                className="w-fit pb-3 font-medium"
              >
                {t("document.open")}
              </Link>
            </Section>
          </div>
        </div>
      </div>
      <ChatPanel context={{ type: "decision", id: decision.id }} />
    </div>
  );
}

function Fields({ decision }: { decision: S["DecisionDetail"] }) {
  const t = useTranslations("decision");
  const tObjects = useTranslations("objects");
  const tDocuments = useTranslations("documents");
  const format = useValueFormat();
  const { appeal } = decision;
  const rows: [S["DecisionField"], string, ReactNode][] = [
    [
      "authority",
      t("fields.authority"),
      decision.authority && tDocuments(`authority.${decision.authority}`),
    ],
    [
      "benefit",
      t("fields.benefit"),
      decision.benefit && (
        <span className="block first-letter:uppercase">
          {tObjects(`benefit.${decision.benefit}`)}
        </span>
      ),
    ],
    [
      "decision_date",
      t("fields.decisionDate"),
      decision.decision_date && (
        <DateValue value={decision.decision_date.value} />
      ),
    ],
    [
      "sent_date",
      t("fields.sentDate"),
      decision.sent_date && <DateValue value={decision.sent_date.value} />,
    ],
    [
      "delivery_method",
      t("fields.deliveryMethod"),
      decision.delivery_method && t(`delivery.${decision.delivery_method}`),
    ],
    [
      "period",
      t("fields.period"),
      decision.period && <Period value={decision.period.value} />,
    ],
    [
      "amount",
      t("fields.amount"),
      decision.amount && <Amount value={decision.amount.value} />,
    ],
    [
      "income_basis_monthly",
      t("fields.incomeBasis"),
      decision.income_basis_monthly && (
        <Amount
          value={decision.income_basis_monthly.value}
          unit="eur_per_month"
        />
      ),
    ],
    [
      "legal_basis",
      t("fields.legalBasis"),
      decision.legal_basis.length > 0 && (
        <ul>
          {decision.legal_basis.map((basis) => (
            <li key={basis}>{basis}</li>
          ))}
        </ul>
      ),
    ],
    [
      "appeal",
      t("fields.appeal"),
      appeal && (
        <>
          {t(`appeal.type.${appeal.type}`)}.{" "}
          {t("appeal.to", {
            recipient: appeal.recipient,
            days: format.slot(
              { type: "integer", value: appeal.period_days },
              "days",
            ),
          })}
        </>
      ),
    ],
  ];
  // The view gives the dates and amounts their provenance; the others follow the same rule
  // (queries/_items.py, decision_provenance): corrected in the review is the user's.
  const provenance: Partial<Record<S["DecisionField"], S["ProvenanceKind"]>> = {
    decision_date: decision.decision_date?.provenance,
    sent_date: decision.sent_date?.provenance,
    period: decision.period?.provenance,
    amount: decision.amount?.provenance,
    income_basis_monthly: decision.income_basis_monthly?.provenance,
  };
  const of = { type: "decision", id: decision.id } as const;
  return (
    <Section title={t("fields.title")}>
      <dl className="flex flex-col">
        {rows.map(([field, label, value]) => {
          const corrected = decision.corrected_fields.includes(field);
          return (
            <div
              key={field}
              className="grid gap-1 border-t border-border py-3 text-[15px] sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)] sm:gap-4"
            >
              <dt className="text-sm text-muted-foreground">{label}</dt>
              <dd className="flex flex-wrap items-center gap-x-2 gap-y-1">
                {value ? (
                  <>
                    <span>{value}</span>
                    <ProvenanceBadge
                      kind={
                        provenance[field] ?? (corrected ? "user" : "document")
                      }
                      of={of}
                    />
                    {corrected && (
                      <span className="text-[13px] text-muted-foreground">
                        {t("fields.corrected")}
                      </span>
                    )}
                  </>
                ) : (
                  <span className="text-muted-foreground">
                    {t("fields.notGiven")}
                  </span>
                )}
              </dd>
            </div>
          );
        })}
      </dl>
    </Section>
  );
}

function Appeal({ decision }: { decision: S["DecisionDetail"] }) {
  const t = useTranslations("decision.appeal");
  return (
    <Section title={t("title")}>
      {decision.deadlines.map((deadline) => (
        <DeadlineCard key={deadline.id} entry={deadline} />
      ))}
      {decision.appeal ? (
        <DraftRequest decision={decision} appeal={decision.appeal} />
      ) : (
        <p className="text-sm text-muted-foreground">{t("none")}</p>
      )}
    </Section>
  );
}

/** Starts the draft type the catalog gives for the decision's appeal route (ADR-0025). */
function DraftRequest({
  decision,
  appeal,
}: {
  decision: S["DecisionDetail"];
  appeal: S["AppealInstructions"];
}) {
  const t = useTranslations("decision.appeal");
  const tErrors = useTranslations("errors");
  const router = useRouter();
  const catalog = useQuery({
    queryKey: ["catalog"],
    queryFn: () => unwrap(api.GET("/v1/catalog")),
  });
  // create_draft's own conditions; without a type the server takes the appeal route's, so a
  // source without one (a change report) never applies here (8.15a).
  const offered =
    (decision.status === "active" || decision.status === "superseded") &&
    !!catalog.data?.draft_types.some(({ spec }) =>
      spec?.sources.some(
        (source) =>
          source.object_type === "decision" &&
          source.appeal_type === appeal.type &&
          !!decision.benefit &&
          source.benefits.includes(decision.benefit),
      ),
    );
  const command = useCommand("create_draft");
  return (
    <div className="flex flex-col gap-2 pb-2">
      <Button
        className="w-fit"
        // Pending or done, a second click would start a second draft.
        disabled={!offered || command.isPending || command.isSuccess}
        onClick={() =>
          command.mutate(
            // The type from the appeal route, the language from the user's locale (ADR-0008
            // amendment 2026-11-04).
            { source_object: { type: "decision", id: decision.id } },
            {
              onSuccess: (result) => {
                const draft = result.objects.find((o) => o.type === "draft");
                if (draft) router.push(`/drafts/${draft.id}`);
              },
            },
          )
        }
      >
        {t("draft")}
      </Button>
      {catalog.isError ? (
        <p className="text-sm text-muted-foreground">{t("unavailable")}</p>
      ) : (
        catalog.data &&
        !offered && (
          <p className="text-sm text-muted-foreground">{t("noDraft")}</p>
        )
      )}
      {command.isError && (
        <p role="alert" className="text-sm text-destructive">
          {tErrors(errorKey(command.error))}
        </p>
      )}
    </div>
  );
}

function Citations({ citations }: { citations: S["CitationItem"][] }) {
  const t = useTranslations("decision.citations");
  return (
    <Section title={t("title")}>
      <ul className="flex flex-col">
        {citations.map((citation) => (
          <li
            key={citation.id}
            className="flex flex-col gap-1 border-t border-border py-3"
          >
            <span>{citation.claim}</span>
            <SectionVersionSheet id={citation.section_version_id}>
              <button
                type="button"
                className={cn(
                  buttonVariants({ variant: "link" }),
                  "h-auto w-fit p-0",
                )}
              >
                {t("open")}
              </button>
            </SectionVersionSheet>
          </li>
        ))}
      </ul>
    </Section>
  );
}
