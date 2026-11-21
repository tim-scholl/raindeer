"use client";

import {
  Calculator,
  CircleAlert,
  Clock,
  Coins,
  FileSearch,
  FileText,
  GraduationCap,
  Lightbulb,
  Scale,
  type LucideIcon,
} from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import Link from "next/link";
import type { ReactNode } from "react";

import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

import { ActionButtons, type OnRun } from "./action-buttons";
import { Assumptions, linkClass } from "./entry-cards";
import { useValueFormat } from "./format";

type S = components["schemas"];

const icon: Record<S["FindingKind"], LucideIcon> = {
  new_decision: FileText,
  income_mismatch: Lightbulb,
  deadline_found: Clock,
  possible_entitlement: Coins,
  rule_change: Scale,
  agent_proposal: CircleAlert,
  document_review: FileSearch,
  calculation_differs: Calculator,
  income_limit_at_risk: GraduationCap,
};

const tone: Record<S["Severity"], string> = {
  urgent: "bg-warning text-warning-foreground",
  attention: "bg-primary/10 text-primary",
  info: "bg-secondary text-secondary-foreground",
};

/**
 * A finding rendered from its kind and payload through i18n (ADR-0011), as a row of Main.dc.html's
 * "Findings to review", with the view's actions. The model-written `title` and `body` aren't
 * shown: system findings have none, and uncited model text may not reach the user (rule 7).
 */
export function FindingCard({
  finding,
  onRun,
}: {
  finding: S["FindingItem"];
  onRun?: OnRun;
}) {
  const { title, body, more } = useFindingText(finding.payload);
  const Icon = icon[finding.kind];
  const headingId = `finding-${finding.id}`;
  return (
    <article
      aria-labelledby={headingId}
      className="flex gap-4 border-t border-border py-[18px]"
    >
      <span
        className={cn(
          "flex size-10 shrink-0 items-center justify-center rounded-[10px]",
          tone[finding.severity],
        )}
      >
        <Icon aria-hidden className="size-5" strokeWidth={1.7} />
      </span>
      <div className="flex min-w-0 grow flex-col gap-1.5">
        <h3 id={headingId} className="type-item">
          {title}
        </h3>
        <p className="text-sm leading-normal text-secondary-foreground">
          {body}
        </p>
        {more}
        <ActionButtons
          actions={finding.actions}
          on={finding.actions_on}
          onRun={onRun}
        />
      </div>
    </article>
  );
}

function useFindingText(payload: S["FindingItem"]["payload"]): {
  title: string;
  body: string;
  more?: ReactNode;
} {
  const t = useTranslations("objects");
  const format = useValueFormat();
  const list = useFormatter();
  switch (payload.kind) {
    case "new_decision": {
      const benefit = t(`benefit.${payload.benefit_code}`);
      const amount = payload.amount_monthly;
      const previous = payload.previous_amount_monthly;
      return {
        title: t("finding.new_decision.title", { benefit }),
        body:
          amount && previous
            ? t("finding.new_decision.bodyChanged", {
                previous: format.amount(previous),
                amount: format.amount(amount),
              })
            : amount
              ? t("finding.new_decision.bodyAmount", {
                  amount: format.amount(amount),
                })
              : t("finding.new_decision.bodyNoAmount"),
        more: (
          <Link
            href={`/decisions/${payload.decision.id}`}
            className={linkClass}
          >
            {t("finding.new_decision.link")}
          </Link>
        ),
      };
    }
    case "income_mismatch":
      return {
        title: t("finding.income_mismatch.title"),
        body: t("finding.income_mismatch.body", {
          period: format.period(payload.period),
          expected: format.amount(payload.expected),
          observed: format.amount(payload.observed),
        }),
      };
    case "deadline_found":
      return {
        title: t("finding.deadline_found.title", {
          date: format.date(payload.due_date),
        }),
        body: t("finding.deadline_found.body", {
          fromDecision: String(payload.source_decision !== null),
        }),
        more: (
          <>
            <Assumptions items={payload.assumptions} />
            <span>
              <ProvenanceBadge kind="calculated" of={payload.deadline} />
            </span>
            {payload.source_decision && (
              <Link
                href={`/decisions/${payload.source_decision.id}`}
                className={linkClass}
              >
                {t("finding.deadline_found.link")}
              </Link>
            )}
          </>
        ),
      };
    case "possible_entitlement": {
      const estimate = payload.estimated_monthly;
      return {
        title: t("finding.possible_entitlement.title", {
          benefit: t(`benefit.${payload.benefit_code}`),
        }),
        body: estimate
          ? t("finding.possible_entitlement.bodyAmount", {
              amount: format.amount(estimate),
            })
          : t("finding.possible_entitlement.bodyNoAmount"),
        more: (
          <>
            {estimate && (
              <span>
                <ProvenanceBadge kind="estimated" />
              </span>
            )}
            <BenefitLink code={payload.benefit_code} />
          </>
        ),
      };
    }
    case "rule_change":
      return {
        title: t("finding.rule_change.title", {
          date: format.date(payload.effective_from),
        }),
        body: t("finding.rule_change.body", { count: payload.affected.length }),
      };
    case "agent_proposal":
      return {
        title: t("finding.agent_proposal.title"),
        // The proposed command, so the user knows what Accept does (rule 3).
        body: t("finding.agent_proposal.body", { command: payload.command }),
      };
    case "document_review":
      return {
        title: t("finding.document_review.title", {
          documentType: t(`documentType.${payload.document_type}`),
        }),
        body: t("finding.document_review.body", {
          toCheck: payload.values_to_check,
          missing: payload.values_missing,
        }),
        more: (
          <Link
            href={`/documents/${payload.document.id}`}
            className={linkClass}
          >
            {t("finding.document_review.link")}
          </Link>
        ),
      };
    // Both amounts come from the engine and the letter (ADR-0028); the card only states them.
    case "calculation_differs":
      return {
        title: t("finding.calculation_differs.title", {
          benefit: t(`benefit.${payload.benefit_code}`),
        }),
        body: t("finding.calculation_differs.body", {
          month: format.month(payload.month),
          decision: format.amount(payload.decision_amount),
          calculated: format.amount(payload.calculated_amount),
          perDay: String(payload.per_day),
        }),
        more: (
          <>
            <Link
              href={`/decisions/${payload.decision.id}`}
              className={linkClass}
            >
              {t("finding.calculation_differs.link")}
            </Link>
            <BenefitLink code={payload.benefit_code} />
          </>
        ),
      };
    // Every figure and date is the study aid engine's, as the finding stored it (ADR-0034).
    case "income_limit_at_risk": {
      const year = String(payload.year);
      const count = payload.give_up.length;
      const months = list.list(
        payload.give_up.map((m) =>
          t("finding.income_limit_at_risk.month", {
            month: format.month(m.month),
            action: m.action,
          }),
        ),
        { type: "conjunction" },
      );
      // The engine's provenance: an estimate while a month is estimated or a parameter assumed.
      const estimated = payload.provenance === "estimated";
      const body = t("finding.income_limit_at_risk.body", {
        year,
        counted: format.amount(payload.counted_total),
        excess: format.amount(payload.excess),
        limit: format.amount(payload.limit),
        recovery: format.amount(payload.recovery_total),
        count: payload.recovered_months.length,
      });
      return {
        title: t("finding.income_limit_at_risk.title", { year }),
        body: estimated
          ? `${body} ${t("finding.income_limit_at_risk.estimate")}`
          : body,
        more: (
          <>
            {estimated && (
              <span>
                <ProvenanceBadge kind="estimated" />
              </span>
            )}
            {count > 0 && (
              <p className="text-sm leading-normal text-secondary-foreground">
                {t("finding.income_limit_at_risk.giveUp", { count, months })}
              </p>
            )}
            <p className="flex flex-wrap items-center gap-2 text-sm leading-normal text-secondary-foreground">
              {t("finding.income_limit_at_risk.returnBy", {
                date: format.date(payload.return_by),
              })}
              <ProvenanceBadge kind="calculated" of={payload.deadline} />
            </p>
            <Link
              href={`/benefits?year=${payload.year}#study-aid`}
              className={linkClass}
            >
              {t("finding.income_limit_at_risk.link")}
            </Link>
          </>
        ),
      };
    }
  }
}

/** The Benefits card of `code`, where the calculation and its trace are (task 6.12). */
function BenefitLink({ code }: { code: S["BenefitCode"] }) {
  const t = useTranslations("now.findings");
  return (
    <Link href={`/benefits#benefit-${code}`} className={linkClass}>
      {t("seeBenefit")}
    </Link>
  );
}
