"use client";

import {
  Calculator,
  Coins,
  ListChecks,
  Scale,
  type LucideIcon,
} from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import {
  createContext,
  useContext,
  useId,
  type ComponentProps,
  type ReactNode,
} from "react";

import { BENEFIT_ICON } from "@/app/(app)/benefits/benefit-icon";
import { useValueFormat } from "@/components/objects/format";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { SectionVersionSheet } from "@/components/provenance/section-version-sheet";
import { TraceDisclosure } from "@/components/trace/trace";
import { Card, CardHead } from "@/components/ui/card";
import { StatTile } from "@/components/ui/stat-tile";
import { StatusChip, type StatusTone } from "@/components/ui/status-chip";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

import { useWhatIfLabels } from "./labels";

type S = components["schemas"];
type Kind = S["ProvenanceKind"];
/** A catalog scenario's result, or a free-form change's (the assistant's, ADR-0033). */
type Result = S["ScenarioResultView"] | S["ChangesResultView"];

const KIND_TONE: Record<S["WhatChangesKind"], StatusTone> = {
  calculated: "info",
  your_action: "warning",
  reminder: "neutral",
};

const linkClass =
  "w-fit text-left font-medium text-primary underline underline-offset-2";

/** A currency amount with its sign, `+` included: a difference reads as one. */
export function useSigned() {
  const formatter = useFormatter();
  return (value: S["Money"]) =>
    formatter.number(value.cents / 100, {
      style: "currency",
      currency: value.currency,
      signDisplay: "exceptZero",
    });
}

/**
 * A scenario's result: the change in wages and benefits, each benefit month by month with and
 * without the change, the wages and the total before tax, how each benefit was calculated, and
 * what changes for you. Every figure comes from the response (ADR-0024); nothing is computed here
 * except bar lengths.
 */
export function ResultView({
  result,
  spec,
  embedded = false,
}: {
  result: Result;
  spec: S["ScenarioSpecView"] | null | undefined;
  /**
   * In the assistant's panel, under the panel's own second-level title: the headings start at the
   * third level, and the sections are groups, not landmarks (an answer may hold two results).
   */
  embedded?: boolean;
}) {
  const t = useTranslations("whatIf.result");
  const format = useValueFormat();
  const signed = useSigned();
  const heading = useId();
  const benefits = result.months[0]?.benefits.map((b) => b.benefit) ?? [];
  return (
    <EmbeddedContext.Provider value={embedded}>
      <div className="flex min-w-0 flex-col gap-4">
        <Region
          aria-labelledby={heading}
          className="flex min-w-0 flex-col gap-4"
        >
          <Card className="gap-4 pb-card">
            <CardHead
              icon={Calculator}
              title={t("title")}
              titleId={heading}
              level={embedded ? 3 : 2}
              className="items-center"
            />
            <div className="flex flex-col gap-3 px-card">
              <div aria-live="polite">
                {result.total_difference ? (
                  // The result's one leading figure: the response's total, signed.
                  <StatTile
                    highlighted
                    tone="brand"
                    label={t("headline")}
                    value={signed(result.total_difference.value)}
                    hint={
                      <span className="flex flex-col items-start gap-1">
                        <ProvenanceBadge
                          kind={result.total_difference.provenance}
                        />
                        {t("headlineNote")}
                      </span>
                    }
                  />
                ) : (
                  <div className="flex flex-col gap-1">
                    <p className="text-sm text-muted-foreground">
                      {t("headline")}
                    </p>
                    <p>{t("noTotal")}</p>
                  </div>
                )}
              </div>
              <p className="text-sm text-secondary-foreground">
                {t("estimate", { date: format.date(result.rules_version) })}
              </p>
            </div>
          </Card>
          {benefits.map((code) => (
            <BenefitBlock key={code} code={code} result={result} />
          ))}
          <WagesBlock result={result} />
          <TotalBlock result={result} />
        </Region>
        <WhatChanges result={result} spec={spec} />
      </div>
    </EmbeddedContext.Provider>
  );
}

const EmbeddedContext = createContext(false);

/** A labelled section of the result: a region on the page, a plain group in the panel. */
function Region({ children, ...props }: ComponentProps<"section">) {
  const embedded = useContext(EmbeddedContext);
  return (
    <section role={embedded ? "group" : undefined} {...props}>
      {children}
    </section>
  );
}

/** A titled block of a result, a card of its own; a single provenance for its figures is shown once. */
function Block({
  title,
  icon,
  kinds,
  children,
}: {
  title: string;
  icon: LucideIcon;
  kinds: Kind[];
  children: (mixed: boolean) => ReactNode;
}) {
  const id = useId();
  const distinct = [...new Set(kinds)];
  return (
    <Region aria-labelledby={id} className="min-w-0">
      <Card className="gap-3 pb-card">
        <CardHead
          icon={icon}
          level={3}
          title={<span className="block first-letter:uppercase">{title}</span>}
          titleId={id}
          aside={
            distinct.length === 1 && <ProvenanceBadge kind={distinct[0]} />
          }
          className="items-center"
        />
        <div className="flex min-w-0 flex-col gap-2 px-card">
          {children(distinct.length > 1)}
        </div>
      </Card>
    </Region>
  );
}

function MonthTable({
  caption,
  head,
  rows,
}: {
  caption: string;
  head: string[];
  rows: { month: string; cells: ReactNode[] }[];
}) {
  const t = useTranslations("whatIf.result");
  const format = useValueFormat();
  const th = "py-2 pl-3 text-right text-sm font-normal text-muted-foreground";
  return (
    // Scrolls sideways on a narrow screen: focusable, so the keyboard can scroll it (WCAG 2.1.1).
    // A group, not a region: the wages and total sections already are landmarks with this name.
    <div
      role="group"
      aria-label={caption}
      tabIndex={0}
      className="overflow-x-auto rounded-[6px] outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
    >
      <table className="w-full min-w-[19rem] text-[15px] tabular-nums">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr>
            <th
              scope="col"
              className="py-2 pr-3 text-left text-sm font-normal text-muted-foreground"
            >
              {t("month")}
            </th>
            {head.map((label) => (
              <th key={label} scope="col" className={th}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.month} className="border-t border-border">
              <th scope="row" className="py-2 pr-3 text-left font-normal">
                {format.month(row.month)}
              </th>
              {row.cells.map((cell, index) => (
                <td key={index} className="py-2 pl-3 text-right align-top">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Figure({
  value,
  badge,
  signedAmount,
}: {
  value: S["SourcedMoney"] | null;
  badge: boolean;
  signedAmount?: boolean;
}) {
  const t = useTranslations("whatIf.result");
  const format = useValueFormat();
  const signed = useSigned();
  if (!value)
    return (
      <>
        <span aria-hidden>—</span>
        <span className="sr-only">{t("noAmount")}</span>
      </>
    );
  return (
    <span className="inline-flex flex-wrap items-center justify-end gap-x-2 gap-y-1">
      <span className="whitespace-nowrap">
        {signedAmount ? signed(value.value) : format.amount(value.value)}
      </span>
      {badge && <ProvenanceBadge kind={value.provenance} />}
    </span>
  );
}

/** One side of a benefit's month: the amount, or the rules' reason for none. */
function Side({
  side,
  paid,
  badge,
}: {
  side: S["ScenarioSideView"];
  paid: S["PaidAmountView"] | null;
  badge: boolean;
}) {
  const t = useTranslations("whatIf.result");
  const tTrace = useTranslations("benefits.trace");
  const format = useValueFormat();
  const note = "text-sm text-muted-foreground";
  return (
    <div className="flex flex-col items-end gap-1">
      {side.amount ? (
        <Figure value={side.amount} badge={badge} />
      ) : (
        <span className="text-sm text-secondary-foreground">
          {side.reason ? tTrace(`reason.${side.reason}`) : t("noAmount")}
        </span>
      )}
      {!side.applies && <span className={note}>{t("notApplicable")}</span>}
      {paid && (
        <span className={note}>
          {t("paidBy", { amount: format.amount(paid.amount.value) })}
        </span>
      )}
    </div>
  );
}

const present = <T,>(value: T | null | undefined): value is T =>
  value !== null && value !== undefined;

function BenefitBlock({
  code,
  result,
}: {
  code: S["BenefitCode"];
  result: Result;
}) {
  const t = useTranslations("whatIf.result");
  const tObjects = useTranslations("objects");
  const format = useValueFormat();
  const rows = result.months.map((m) => ({
    month: m.month,
    item: m.benefits.find((b) => b.benefit === code),
  }));
  const kinds = rows
    .flatMap(({ item }) =>
      item
        ? [
            item.baseline.amount?.provenance,
            item.scenario.amount?.provenance,
            item.difference?.provenance,
          ]
        : [],
    )
    .filter(present);
  const trace = result.traces.find((x) => x.benefit === code);
  const name = tObjects(`benefit.${code}`);
  return (
    <Block title={name} icon={BENEFIT_ICON[code]} kinds={kinds}>
      {(mixed) => (
        <>
          <MonthTable
            caption={t("caption", { name })}
            head={[t("without"), t("with"), t("difference")]}
            rows={rows.flatMap(({ month, item }) =>
              item
                ? [
                    {
                      month,
                      cells: [
                        <Side
                          key="a"
                          side={item.baseline}
                          paid={item.paid_differs ? item.paid : null}
                          badge={mixed}
                        />,
                        <Side
                          key="b"
                          side={item.scenario}
                          paid={null}
                          badge={mixed}
                        />,
                        <Figure
                          key="c"
                          value={item.difference}
                          badge={mixed}
                          signedAmount
                        />,
                      ],
                    },
                  ]
                : [],
            )}
          />
          {trace && (
            <div className="flex flex-col items-start gap-3 pt-2">
              <p className="text-sm text-secondary-foreground">
                {t(trace.amount_changes ? "traceFirst" : "traceSame", {
                  month: format.month(trace.month),
                })}
              </p>
              <TraceSide trace={trace.baseline} label={t("traceWithout")} />
              <TraceSide trace={trace.scenario} label={t("traceWith")} />
            </div>
          )}
        </>
      )}
    </Block>
  );
}

/** A trace to open; one the rules refused has no steps, so the label goes with its reason. */
function TraceSide({ trace, label }: { trace: S["TraceView"]; label: string }) {
  const tTrace = useTranslations("benefits.trace");
  if (trace.reason !== null)
    return (
      <p className="text-sm">
        <span className="font-medium">{label}.</span>{" "}
        {tTrace(`reason.${trace.reason}`)}
      </p>
    );
  return <TraceDisclosure trace={trace} label={label} level={4} />;
}

function WagesBlock({ result }: { result: Result }) {
  const t = useTranslations("whatIf.result");
  const kinds = result.months
    .flatMap((m) => [
      m.baseline_wages?.provenance,
      m.scenario_wages?.provenance,
    ])
    .filter(present);
  if (kinds.length === 0) return null;
  return (
    <Block title={t("wages")} icon={Coins} kinds={kinds}>
      {(mixed) => (
        <MonthTable
          caption={t("wages")}
          head={[t("without"), t("with")]}
          rows={result.months.map((m) => ({
            month: m.month,
            cells: [
              <Figure key="a" value={m.baseline_wages} badge={mixed} />,
              <Figure key="b" value={m.scenario_wages} badge={mixed} />,
            ],
          }))}
        />
      )}
    </Block>
  );
}

function TotalBlock({ result }: { result: Result }) {
  const t = useTranslations("whatIf.result");
  const kinds = result.months
    .flatMap((m) => [
      m.baseline_total?.provenance,
      m.scenario_total?.provenance,
      m.total_difference?.provenance,
    ])
    .filter(present);
  if (kinds.length === 0) return null;
  return (
    <Block title={t("total")} icon={Scale} kinds={kinds}>
      {(mixed) => (
        <>
          <p className="text-sm text-secondary-foreground">{t("totalNote")}</p>
          <Bars months={result.months} />
          <MonthTable
            caption={t("total")}
            head={[t("without"), t("with"), t("difference")]}
            rows={result.months.map((m) => ({
              month: m.month,
              cells: [
                <Figure key="a" value={m.baseline_total} badge={mixed} />,
                <Figure key="b" value={m.scenario_total} badge={mixed} />,
                <Figure
                  key="c"
                  value={m.total_difference}
                  badge={mixed}
                  signedAmount
                />,
              ],
            }))}
          />
        </>
      )}
    </Block>
  );
}

/**
 * The totals as two bars a month, to the same scale. Only a picture of the table below it, so it
 * is hidden from assistive technology; the bars' lengths are the one thing computed here.
 */
function Bars({ months }: { months: S["ScenarioMonthView"][] }) {
  const t = useTranslations("whatIf.result");
  const format = useValueFormat();
  const largest = Math.max(
    1,
    ...months.flatMap((m) =>
      [m.baseline_total, m.scenario_total]
        .filter(present)
        .map((v) => v.value.cents),
    ),
  );
  const bar = (value: S["SourcedMoney"] | null, tone: string) => (
    <span
      className={cn("block h-2.5 rounded-full", tone)}
      style={{
        width: `${value ? Math.max(1, Math.round((value.value.cents / largest) * 100)) : 0}%`,
      }}
    />
  );
  return (
    <div aria-hidden className="flex flex-col gap-3 py-2">
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <li className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-full bg-border" />
          {t("without")}
        </li>
        <li className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-full bg-primary" />
          {t("with")}
        </li>
      </ul>
      {months.map((m) => (
        <div key={m.month} className="flex flex-col gap-1">
          <span className="text-xs text-muted-foreground">
            {format.month(m.month)}
          </span>
          {bar(m.baseline_total, "bg-border")}
          {bar(m.scenario_total, "bg-primary")}
        </div>
      ))}
    </div>
  );
}

function WhatChanges({
  result,
  spec,
}: {
  result: Result;
  spec: S["ScenarioSpecView"] | null | undefined;
}) {
  const t = useTranslations("whatIf.changes");
  const tTrace = useTranslations("benefits.trace");
  const labels = useWhatIfLabels();
  const heading = useId();
  const embedded = useContext(EmbeddedContext);
  // Free-form changes have no spec's what-changes items.
  if (!("what_changes" in result) || result.what_changes.length === 0)
    return null;
  return (
    <Region aria-labelledby={heading}>
      <Card className="pb-2">
        <CardHead
          icon={ListChecks}
          title={t("title")}
          titleId={heading}
          level={embedded ? 3 : 2}
          className="items-center"
        />
        <ul className="px-card pt-2">
          {result.what_changes.map((code) => {
            const view = spec?.what_changes.find((w) => w.code === code);
            const source = view?.source;
            // "7a" is section 7 a.
            const section = source?.section_key.replace(
              /^(\d+)([a-z])$/i,
              "$1 $2",
            );
            const cite =
              source &&
              tTrace("rule.section", {
                statute: source.statute_id,
                section: section!,
              });
            // The wording in force in the result's current month.
            const sourceId =
              result.what_changes_sources.find((s) => s.code === code)
                ?.section_version_id ?? null;
            return (
              <li
                key={code}
                className="flex flex-col gap-1 border-t border-border py-3 first:border-t-0"
              >
                <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1">
                  <p className="min-w-0 flex-1 basis-60">{labels.item(code)}</p>
                  {view && (
                    <StatusChip tone={KIND_TONE[view.kind]}>
                      {t(`kind.${view.kind}`)}
                    </StatusChip>
                  )}
                </div>
                {cite && (
                  <p className="text-sm text-muted-foreground">
                    {sourceId ? (
                      <SectionVersionSheet
                        id={sourceId}
                        asOf={result.current_month}
                      >
                        <button type="button" className={linkClass}>
                          {t("source", { section: cite })}
                        </button>
                      </SectionVersionSheet>
                    ) : (
                      t("source", { section: cite })
                    )}
                  </p>
                )}
              </li>
            );
          })}
        </ul>
      </Card>
    </Region>
  );
}
