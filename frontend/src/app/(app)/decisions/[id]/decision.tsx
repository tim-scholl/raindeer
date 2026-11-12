"use client";

import { useQuery } from "@tanstack/react-query";
import {
  CalendarRange,
  FileText,
  Gavel,
  Hourglass,
  ListChecks,
  Scale,
  Wallet,
} from "lucide-react";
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
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { PageHeader } from "@/components/ui/page-header";
import { Button, buttonVariants } from "@/components/ui/button";
import { StatTile } from "@/components/ui/stat-tile";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap, useCommand } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { Explanation } from "./explanation";
import { Section } from "./section";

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
      <PageSkeleton label={t("loading")} />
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
      <div className="motion-stagger flex flex-col gap-6">
        <PageHeader
          band
          eyebrow={
            decision.authority && tDocuments(`authority.${decision.authority}`)
          }
          title={
            <span className="block first-letter:uppercase">
              {decision.benefit
                ? t("title", {
                    benefit: tObjects(`benefit.${decision.benefit}`),
                  })
                : t("unknownBenefit")}
            </span>
          }
        />
        <KeyValues decision={decision} />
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
            <Section title={t("document.title")} icon={FileText}>
              <Link
                href={`/documents/${decision.document_id}`}
                className="w-fit font-medium"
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

/**
 * The appeal route's deadline: the one the decision's instructions give, unless dismissed. The
 * engine computes one per decision (`engines/deadlines/appeal.py`); were the view to list more,
 * the tile shows the first.
 */
function appealDeadline(decision: S["DecisionDetail"]) {
  return decision.deadlines.find(
    (deadline) =>
      (deadline.deadline_kind === "reconsideration_request" ||
        deadline.deadline_kind === "appeal") &&
      deadline.status !== "dismissed",
  );
}

/**
 * The decision at a glance: its amount, its period and the time left to disagree. Each figure
 * is the view's value as it is (AGENTS.md rule 1); the days left are the API's.
 */
function KeyValues({ decision }: { decision: S["DecisionDetail"] }) {
  const t = useTranslations("decision");
  const tObjects = useTranslations("objects");
  const format = useValueFormat();
  const of = { type: "decision", id: decision.id } as const;
  const deadline = appealDeadline(decision);
  if (!decision.amount && !decision.period && !deadline) return null;
  // The API's status says whether it was met or missed; its days remaining, how long is left.
  const days = deadline?.due.days_remaining ?? 0;
  const open =
    !!deadline &&
    deadline.status !== "done" &&
    deadline.status !== "missed" &&
    days >= 0;
  return (
    // Two columns, the amount and the period side by side; the deadline, which leads, and a
    // value alone take the whole row.
    <div className="grid grid-cols-2 gap-4 [&>*:last-child:nth-child(odd)]:col-span-2">
      {decision.amount && (
        <StatTile
          label={t("fields.amount")}
          icon={Wallet}
          value={<Amount value={decision.amount.value} />}
          hint={<ProvenanceBadge kind={decision.amount.provenance} of={of} />}
        />
      )}
      {decision.period && (
        <StatTile
          label={t("fields.period")}
          icon={CalendarRange}
          value={
            <span className="type-section block">
              {format.shortPeriod(decision.period.value)}
            </span>
          }
          hint={<ProvenanceBadge kind={decision.period.provenance} of={of} />}
        />
      )}
      {deadline && (
        <StatTile
          label={tObjects(`deadlineKind.${deadline.deadline_kind}`)}
          icon={Hourglass}
          highlighted={open}
          value={
            deadline.status === "done" || deadline.status === "missed"
              ? tObjects(`deadlineStatus.${deadline.status}`)
              : days < 0
                ? tObjects("due.ago", { days: -days })
                : days === 0
                  ? t("keyValues.today")
                  : t("keyValues.daysLeft", { days })
          }
          hint={
            <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
              {t("keyValues.by", { date: format.date(deadline.due.value) })}
              <ProvenanceBadge
                kind={deadline.due.provenance}
                of={{ type: "deadline", id: deadline.id }}
              />
            </span>
          }
        />
      )}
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
  const kindOf = (field: S["DecisionField"]) =>
    provenance[field] ??
    (decision.corrected_fields.includes(field) ? "user" : "document");
  const given = rows.filter(([, , value]) => value).map(([field]) => field);
  const common = commonOrigin(given.map(kindOf));
  return (
    <Section title={t("fields.title")} icon={ListChecks}>
      {common && (
        <p className="type-small flex flex-wrap items-center gap-x-2 gap-y-1 text-muted-foreground">
          {t(
            given.every((field) => kindOf(field) === common)
              ? "fields.originAll"
              : "fields.originRest",
          )}
          <ProvenanceBadge kind={common} of={of} />
        </p>
      )}
      <dl className="flex flex-col">
        {rows.map(([field, label, value]) => {
          const corrected = decision.corrected_fields.includes(field);
          const kind = kindOf(field);
          return (
            <div
              key={field}
              className="grid gap-1 border-t border-border py-3 text-[15px] last:pb-0 sm:grid-cols-[minmax(0,1fr)_minmax(0,2fr)] sm:gap-4"
            >
              <dt className="text-sm text-muted-foreground">{label}</dt>
              <dd className="flex flex-wrap items-center gap-x-2 gap-y-1">
                {value ? (
                  <>
                    <span>{value}</span>
                    {/* The note above names the common origin; a row marks only its own. */}
                    {kind !== common && <ProvenanceBadge kind={kind} of={of} />}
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

/** The origin most of the rows share; on a tie the document's, as the letter is the source. */
function commonOrigin(
  kinds: S["ProvenanceKind"][],
): S["ProvenanceKind"] | null {
  const counts = new Map<S["ProvenanceKind"], number>();
  for (const kind of kinds) counts.set(kind, (counts.get(kind) ?? 0) + 1);
  let best: S["ProvenanceKind"] | null = null;
  for (const [kind, count] of counts) {
    const top = best === null ? 0 : counts.get(best)!;
    if (count > top || (count === top && kind === "document")) best = kind;
  }
  return best;
}

function Appeal({ decision }: { decision: S["DecisionDetail"] }) {
  const t = useTranslations("decision.appeal");
  return (
    <Section title={t("title")} icon={Gavel}>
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
    <div className="flex flex-col gap-2">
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
    <Section title={t("title")} icon={Scale}>
      <ul className="flex flex-col">
        {citations.map((citation) => (
          <li
            key={citation.id}
            className="flex flex-col gap-1 border-t border-border py-3 last:pb-0"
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
