"use client";

import { useQuery } from "@tanstack/react-query";
import {
  Calculator,
  Coins,
  GraduationCap,
  ListChecks,
  Scale,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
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
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { ApiError, errorKey, unwrap } from "@/lib/api/use-command";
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
          <StudentBlock result={result} />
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

type Pay =
  { kind: "none" } | { kind: "varies" } | { kind: "one"; pay: S["Money"] };

/**
 * The monthly pay the scenario sets in `year`, as the result states it: the wages of the months
 * where they differ from the baseline's. One figure for all of them, or none (the change doesn't
 * touch wages), or several (a pay that changes mid-year can't go in as one figure). The preview
 * puts one pay into every estimated month of the study aid view, so a single figure also needs
 * the scenario to change each of those months; a month it leaves at the baseline's pay would be
 * counted wrongly. Nothing is computed: the amounts are the result's own.
 */
function scenarioPay(
  result: Result,
  year: number,
  estimated: ReadonlySet<string>,
): Pay {
  const changed = result.months.flatMap((m) =>
    m.month.startsWith(`${year}-`) &&
    m.scenario_wages &&
    m.baseline_wages?.value.cents !== m.scenario_wages.value.cents
      ? [{ month: m.month, pay: m.scenario_wages.value }]
      : [],
  );
  const distinct = new Set(changed.map((c) => c.pay.cents));
  if (distinct.size === 0) return { kind: "none" };
  const months = new Set(changed.map((c) => c.month));
  const covers = [...estimated].every((month) => months.has(month));
  return distinct.size === 1 && covers
    ? { kind: "one", pay: changed[0].pay }
    : { kind: "varies" };
}

/**
 * For a student, what the scenario's pay does to the study grant's income limit (ADR-0034, task
 * 12.4): the scenario's wages go into the study aid preview as the pay of the months not yet
 * recorded, next to the limit as the file stands. The form debounces the scenario's result, and
 * the preview is keyed by the pay, so it asks only when the figure changes. Nothing here is
 * shown for someone who isn't a student, for a file without aid months, or for a saved result
 * from another month than the server's current one.
 */
function StudentBlock({ result }: { result: Result }) {
  const view = useQuery({
    queryKey: ["study-aid"],
    queryFn: () => unwrap(api.GET("/v1/study-aid")),
    retry: false,
  });
  const now =
    view.data?.applies && view.data.reason === null ? view.data : null;
  const sameMonth =
    now?.result?.month.slice(0, 7) === result.current_month.slice(0, 7);
  const estimated = new Set(
    (now?.result?.months ?? [])
      .filter((m) => m.earned_basis === "estimated")
      .map((m) => m.month),
  );
  const pay =
    now && sameMonth ? scenarioPay(result, now.year, estimated) : null;
  const cents = pay?.kind === "one" ? pay.pay.cents : null;
  const preview = useQuery({
    queryKey: ["study-aid-preview", cents],
    queryFn: () =>
      unwrap(
        api.POST("/v1/study-aid/preview", {
          body: { expected_earned: { cents: cents!, currency: "EUR" } },
        }),
      ),
    enabled: cents !== null,
    retry: false,
  });
  if (!now?.result || !pay || pay.kind === "none") return null;
  if (pay.kind === "varies") return <StudentVaries />;
  // The engine refuses a pay no month would use (422): then there is nothing to show.
  if (preview.error instanceof ApiError && preview.error.status === 422)
    return null;
  if (preview.isError) return <StudentError error={preview.error} />;
  const after = preview.data?.result;
  if (!after || preview.data?.reason !== null) return null;
  return (
    <StudentLimit
      year={now.year}
      pay={pay.pay}
      now={now.result}
      after={after}
    />
  );
}

function StudentError({ error }: { error: unknown }) {
  const t = useTranslations("whatIf.result.student");
  const tErrors = useTranslations("errors");
  const id = useId();
  return (
    <Region aria-labelledby={id} className="min-w-0">
      <Card className="gap-3 pb-card">
        <CardHead
          icon={GraduationCap}
          level={3}
          title={t("title")}
          titleId={id}
          className="items-center"
        />
        <p role="alert" className="px-card">
          {tErrors(errorKey(error))}
        </p>
      </Card>
    </Region>
  );
}

function StudentVaries() {
  const t = useTranslations("whatIf.result.student");
  const id = useId();
  return (
    <Region aria-labelledby={id} className="min-w-0">
      <Card className="gap-3 pb-card">
        <CardHead
          icon={GraduationCap}
          level={3}
          title={t("title")}
          titleId={id}
          className="items-center"
        />
        <div className="flex flex-col gap-2 px-card">
          <p className="text-secondary-foreground">{t("varies")}</p>
          <Link href="/benefits#study-aid" className={linkClass}>
            {t("link")}
          </Link>
        </div>
      </Card>
    </Region>
  );
}

function StudentLimit({
  year,
  pay,
  now,
  after,
}: {
  year: number;
  pay: S["Money"];
  now: S["StudyAidResultView"];
  after: S["StudyAidResultView"];
}) {
  const t = useTranslations("whatIf.result.student");
  const tResult = useTranslations("whatIf.result");
  const list = useFormatter();
  const format = useValueFormat();
  const recovered = after.recovery?.months.length ?? 0;
  const giveUp = after.give_up?.months ?? [];
  const rows: [string, S["SourcedMoney"] | null, S["SourcedMoney"] | null][] = [
    [t("counted", { year: String(year) }), now.projection, after.projection],
    [t("limit"), now.limit, after.limit],
    [t("excess"), now.excess, after.excess],
  ];
  const kinds = [
    ...rows.flatMap(([, a, b]) => [a?.provenance, b?.provenance]),
    now.recovery?.total.provenance,
    after.recovery?.total.provenance,
  ].filter(present);
  const cell = (recovery: S["RecoveryView"] | null, badge: boolean) =>
    recovery && recovery.months.length > 0 ? (
      <Figure value={recovery.total} badge={badge} />
    ) : (
      t("nothing")
    );
  return (
    <Block title={t("title")} icon={GraduationCap} kinds={kinds}>
      {(mixed) => (
        <>
          <p className="text-sm text-secondary-foreground">
            {t("intro", {
              pay: format.amount(pay, "eur_per_month"),
              year: String(year),
            })}
          </p>
          {/* Scrolls sideways on a narrow screen: focusable, so the keyboard can scroll it (WCAG 2.1.1). */}
          <div
            role="group"
            aria-label={t("caption", { year: String(year) })}
            tabIndex={0}
            className="overflow-x-auto rounded-[6px] outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            <table className="w-full min-w-[19rem] text-[15px] tabular-nums">
              <caption className="sr-only">
                {t("caption", { year: String(year) })}
              </caption>
              <thead>
                <tr>
                  <td />
                  {[tResult("without"), tResult("with")].map((label) => (
                    <th
                      key={label}
                      scope="col"
                      className="py-2 pl-3 text-right text-sm font-normal text-muted-foreground"
                    >
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map(([label, a, b]) => (
                  <tr key={label} className="border-t border-border">
                    <th scope="row" className="py-2 pr-3 text-left font-normal">
                      {label}
                    </th>
                    <td className="py-2 pl-3 text-right align-top">
                      <Figure value={a} badge={mixed} />
                    </td>
                    <td className="py-2 pl-3 text-right align-top">
                      <Figure value={b} badge={mixed} />
                    </td>
                  </tr>
                ))}
                <tr className="border-t border-border">
                  <th scope="row" className="py-2 pr-3 text-left font-normal">
                    {t("recovery")}
                  </th>
                  <td className="py-2 pl-3 text-right align-top">
                    {cell(now.recovery, mixed)}
                  </td>
                  <td className="py-2 pl-3 text-right align-top">
                    {cell(after.recovery, mixed)}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
          <p aria-live="polite" className="font-medium">
            {after.recovery && recovered > 0
              ? t("recover", {
                  amount: format.amount(after.recovery.total.value),
                  count: recovered,
                })
              : t("safe")}
          </p>
          {recovered > 0 && giveUp.length > 0 && (
            <p className="text-secondary-foreground">
              {t("giveUp", {
                count: giveUp.length,
                months: list.list(
                  giveUp.map((m) =>
                    t("month", {
                      month: format.month(m.month),
                      action: m.action,
                    }),
                  ),
                  { type: "conjunction" },
                ),
              })}
            </p>
          )}
          <Link href="/benefits#study-aid" className={linkClass}>
            {t("link")}
          </Link>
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
