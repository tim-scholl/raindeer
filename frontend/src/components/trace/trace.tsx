"use client";

import { ChevronDown } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useState, type ReactNode } from "react";

import { useValueFormat } from "@/components/objects/format";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { SectionVersionSheet } from "@/components/provenance/section-version-sheet";
import { buttonVariants } from "@/components/ui/button";
import type { components } from "@/lib/api/schema";
import { cn } from "@/lib/utils";

import { useTraceLabels } from "./labels";

type S = components["schemas"];
type Step = S["TraceStepView"];
// What the trace components read: the benefit calculation's trace and the study aid's, which
// differ in their assumption and reason codes (each has its texts under `benefits.trace`).
type TraceLike = Pick<S["TraceView"], "month" | "steps"> & {
  assumptions: (S["Assumption"] | S["StudyAidAssumption"])[];
  reason: S["ReasonCode"] | S["StudyAidReason"] | null;
};

const linkClass =
  "w-fit text-left font-medium text-primary underline underline-offset-2";

/**
 * A button that opens a calculation's trace in place (ADR-0028: "how this was calculated").
 * `label` tells apart two traces on one card; `level` is the heading level of its steps. A trace the rules refused has no steps to open, so
 * its reason is shown instead.
 */
export function TraceDisclosure({
  trace,
  label,
  level,
}: {
  trace: TraceLike;
  label?: string;
  level?: 3 | 4;
}) {
  const t = useTranslations("benefits.trace");
  const [open, setOpen] = useState(false);
  const panel = useId();
  if (trace.reason !== null) return <p>{t(`reason.${trace.reason}`)}</p>;
  return (
    <div className="flex flex-col gap-3">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={open ? panel : undefined}
        onClick={() => setOpen(!open)}
        // Long labels ("How this was calculated without the change") wrap at 360 px.
        className={cn(
          buttonVariants({ variant: "outline" }),
          "w-fit py-2 text-left whitespace-normal",
        )}
      >
        {label ?? t("show")}
        <ChevronDown
          aria-hidden
          className={cn(
            "transition-transform duration-(--motion-base)",
            open && "rotate-180",
          )}
        />
      </button>
      {open && (
        <div id={panel} className="motion-reveal">
          <Trace trace={trace} level={level} />
        </div>
      )}
    </div>
  );
}

/**
 * A trace as ordered steps, inputs → rule → result, each value with where it comes from, then
 * the assumptions; or, if the rules refused to compute, the reason. Shared by Benefits and What
 * if. `level` is the heading level of a step under the caller's own headings.
 */
export function Trace({
  trace,
  level = 3,
}: {
  trace: TraceLike;
  level?: 3 | 4;
}) {
  const t = useTranslations("benefits.trace");
  const format = useValueFormat();
  const assumptions = useId();
  return (
    <div className="flex flex-col gap-4 text-[15px]">
      <p className="text-sm text-muted-foreground">
        {t("intro", { month: format.month(trace.month) })}
      </p>
      {trace.reason !== null && <p>{t(`reason.${trace.reason}`)}</p>}
      {trace.steps.length > 0 && (
        <ol aria-label={t("steps")} className="flex flex-col">
          {trace.steps.map((step, index) => (
            <StepCard
              key={`${step.code}-${index}`}
              step={step}
              month={trace.month}
              level={level}
            />
          ))}
        </ol>
      )}
      {trace.assumptions.length > 0 && (
        <div className="flex flex-col gap-1.5 border-t border-border pt-4">
          <p id={assumptions} className="font-medium">
            {t("assumptions")}
          </p>
          <ul
            aria-labelledby={assumptions}
            className="list-disc pl-5 text-sm text-secondary-foreground"
          >
            {trace.assumptions.map((code) => (
              <li key={code}>{t(`assumption.${code}`)}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function StepCard({
  step,
  month,
  level,
}: {
  step: Step;
  month: string;
  level: 3 | 4;
}) {
  const t = useTranslations("benefits.trace");
  const labels = useTraceLabels();
  const heading = useId();
  const Heading = `h${level}` as const;
  // What a code value is called follows the step: `municipality_group` for its result.
  const resultName = step.code.split(".").at(-1) ?? step.code;
  return (
    <li
      aria-labelledby={heading}
      className="flex flex-col gap-3 border-t border-border py-4 first:border-t-0 first:pt-0"
    >
      <Heading id={heading} className="font-semibold">
        {labels.step(step.code)}
      </Heading>
      {step.inputs.length > 0 && (
        <Group title={t("inputs")}>
          {step.inputs.map((input) => (
            <Line
              key={input.name}
              label={labels.input(input.name)}
              value={labels.figure(input.name, input.value.value)}
              provenance={input.value.provenance}
              of={input.sources[0]}
            />
          ))}
        </Group>
      )}
      {step.parameters.length > 0 && (
        <Group title={t("parameters")}>
          {step.parameters.map((parameter) => (
            <Parameter
              key={`${parameter.name}-${parameter.valid_from}`}
              parameter={parameter}
              month={month}
            />
          ))}
        </Group>
      )}
      <Group title={t("rules")}>
        {step.rules.map((rule, index) => (
          <li key={index}>
            <Rule rule={rule} month={month} />
          </li>
        ))}
      </Group>
      <p className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-lg bg-muted px-3 py-2 font-medium">
        <span>{t("result")}</span>
        <span className="flex flex-wrap items-center gap-2">
          <span className="tabular-nums">
            {labels.figure(resultName, step.result.value)}
          </span>
          <ProvenanceBadge kind={step.result.provenance} />
        </span>
      </p>
    </li>
  );
}

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <p className="text-sm text-muted-foreground">{title}</p>
      <ul className="flex flex-col gap-1.5">{children}</ul>
    </div>
  );
}

function Line({
  label,
  value,
  provenance,
  of,
}: {
  label: string;
  value: string;
  provenance: S["ProvenanceKind"];
  of?: S["ObjectRef"];
}) {
  return (
    <li className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
      <span className="min-w-0 break-words">{label}</span>
      <span className="flex flex-wrap items-center gap-2">
        <span className="tabular-nums">{value}</span>
        <ProvenanceBadge kind={provenance} of={of} />
      </span>
    </li>
  );
}

function Parameter({
  parameter,
  month,
}: {
  parameter: S["TraceParameterView"];
  month: string;
}) {
  const t = useTranslations("benefits.trace");
  const labels = useTraceLabels();
  const format = useValueFormat();
  return (
    <li className="flex flex-col gap-1">
      <span className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <span className="min-w-0 break-words">
          {labels.parameter(parameter.name)}
        </span>
        <span className="tabular-nums">
          {labels.parameterValue(parameter.value, parameter.unit)}
        </span>
      </span>
      <span className="flex flex-col gap-0.5 text-sm text-muted-foreground">
        <span>
          {t("validFrom", { date: format.date(parameter.valid_from) })}
        </span>
        {parameter.assumed_unchanged && <span>{t("assumedUnchanged")}</span>}
        {parameter.source.kind === "corpus" ? (
          <SectionVersionSheet
            id={parameter.source.section_version_id}
            asOf={month}
          >
            <button type="button" className={linkClass}>
              {t("lawText")}
            </button>
          </SectionVersionSheet>
        ) : (
          <ExternalSource source={parameter.source} />
        )}
      </span>
    </li>
  );
}

/** A statute section, opening its text when the corpus holds the wording; or an outside source. */
function Rule({
  rule,
  month,
}: {
  rule: S["TraceStepView"]["rules"][number];
  month: string;
}) {
  const t = useTranslations("benefits.trace");
  if (rule.kind === "external") return <ExternalSource source={rule} />;
  // "7a" is section 7 a.
  const section = rule.section_key.replace(/^(\d+)([a-z])$/i, "$1 $2");
  const label =
    rule.subsection === null
      ? t("rule.section", { statute: rule.statute_id, section })
      : t("rule.subsection", {
          statute: rule.statute_id,
          section,
          subsection: rule.subsection,
        });
  if (rule.section_version_id === null) return <span>{label}</span>;
  return (
    <SectionVersionSheet id={rule.section_version_id} asOf={month}>
      <button type="button" className={linkClass}>
        {label}
      </button>
    </SectionVersionSheet>
  );
}

/** A source outside the corpus: its title as a link, and when it was published and read. */
export function ExternalSource({
  source,
}: {
  source: S["TraceExternalSource"];
}) {
  const t = useTranslations("benefits.trace");
  const format = useValueFormat();
  // Only web links: the URL is a stored value, and a `javascript:` one must never become a link.
  // finlex.fi's page rather than the open data API, which a browser shows as XML (task 9.6).
  const href = source.page_url ?? source.url;
  const web = /^https?:\/\//i.test(href);
  return (
    <span className="flex flex-col gap-0.5">
      {web ? (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className={cn(linkClass, "break-words")}
        >
          {source.title}
        </a>
      ) : (
        <span className="break-words">{source.title}</span>
      )}
      <span className="text-sm text-muted-foreground">
        {t("published", { date: format.date(source.published) })},{" "}
        {t("readOn", { date: format.date(source.read_on) })}
      </span>
    </span>
  );
}
