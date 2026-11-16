"use client";

import { Info } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useId } from "react";

import { useValueFormat } from "@/components/objects/format";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { ProvenanceDrawer } from "@/components/provenance/provenance-drawer";
import { SectionVersionSheet } from "@/components/provenance/section-version-sheet";
import { ExternalSource } from "@/components/trace/trace";
import { useTraceLabels } from "@/components/trace/labels";
import type { components } from "@/lib/api/schema";

import { Reveal } from "./reveal";

type S = components["schemas"];
type Estimate = S["EstimateView"];
type Quantity = S["QuantityUnit"];

const linkClass =
  "w-fit text-left font-medium text-primary underline underline-offset-2";

/** The model's name for an input or step (`new_rent`) as words. */
const words = (name: string) => name.replaceAll("_", " ");

/**
 * An input or step as the person reads it: its label in their language where the answer gives one
 * (task 11.10a), else its identifier as words (an answer stored before labels).
 */
const named = (item: { name: string; label: { text: string } | null }) =>
  item.label?.text ?? words(item.name);

/**
 * A number the working holds, as the model wrote it, formatted for the locale and its unit. Only
 * formatting: the stated working was recomputed by code before the answer was shown (D5).
 */
function useQuantity() {
  const t = useTranslations("chat.whatIf.estimate.unit");
  const tValue = useTranslations("objects.value");
  const formatter = useFormatter();
  const euros = (n: number) =>
    formatter.number(n, { style: "currency", currency: "EUR" });
  return (value: string, unit: Quantity | null) => {
    const n = Number(value);
    if (value.trim() === "" || !Number.isFinite(n)) return value;
    switch (unit) {
      case "eur":
        return euros(n);
      case "eur_per_month":
        return tValue("perMonth", { amount: euros(n) });
      case "eur_per_day":
        return t("eur_per_day", { amount: euros(n) });
      case "days":
      case "months":
      case "persons":
        return t(unit, { count: n });
      case "percent":
        return t("percent", {
          value: formatter.number(n, { maximumFractionDigits: 6 }),
        });
      default:
        return formatter.number(n, { maximumFractionDigits: 6 });
    }
  };
}

/**
 * The notice every answer with an estimate carries (ADR-0033): AI output, an estimate, not legal
 * advice.
 */
export function EstimateNotice() {
  const t = useTranslations("chat.whatIf");
  return (
    <p
      role="note"
      className="flex gap-2 rounded-xl bg-warning px-3 py-2.5 text-sm text-warning-foreground"
    >
      <Info aria-hidden className="mt-0.5 size-4 shrink-0" />
      <span>{t("notice")}</span>
    </p>
  );
}

/**
 * An AI estimate (ADR-0033): its chip, what it estimates and the amount, then, behind a button,
 * what it is based on with each input's source, the working and the assumptions. `simulations`
 * are the answer's, which an input may read.
 */
export function EstimateCard({
  estimate,
  simulations,
}: {
  estimate: Estimate;
  simulations: (S["CatalogSimulationView"] | S["ChangesSimulationView"])[];
}) {
  const t = useTranslations("chat.whatIf.estimate");
  const format = useValueFormat();
  const heading = useId();
  return (
    <div
      role="group"
      aria-labelledby={heading}
      className="flex min-w-0 flex-col gap-3 rounded-2xl border border-border bg-card p-3 text-card-foreground"
    >
      <div className="flex flex-col items-start gap-1.5">
        <ProvenanceBadge kind={estimate.amount.provenance} />
        <h3 id={heading} className="type-item">
          {estimate.subject.map((run) => run.text).join("")}
        </h3>
        <p className="type-section">
          {format.amount(
            estimate.amount.value,
            estimate.unit === "eur_per_month" ? estimate.unit : null,
          )}
        </p>
      </div>
      <Reveal label={t("show")}>
        <Working estimate={estimate} simulations={simulations} />
      </Reveal>
    </div>
  );
}

const SYMBOL = { add: "+", subtract: "−", multiply: "×", divide: "÷" } as const;

/** One step's operation over its operands, in words or with the operator between them. */
function useExpression() {
  const t = useTranslations("chat.whatIf.estimate");
  return (step: S["EstimateStep"], names: Map<string, string>): string => {
    const operands = step.operands.map(
      (name) => names.get(name) ?? words(name),
    );
    switch (step.operation) {
      case "add":
      case "subtract":
      case "multiply":
      case "divide":
        return operands.join(` ${SYMBOL[step.operation]} `);
      case "minimum":
      case "maximum":
        return t(step.operation, { operands: operands.join(", ") });
      case "round":
        return t("round", {
          operands: operands.join(", "),
          places: step.places ?? 0,
        });
    }
  };
}

function Working({
  estimate,
  simulations,
}: {
  estimate: Estimate;
  simulations: (S["CatalogSimulationView"] | S["ChangesSimulationView"])[];
}) {
  const t = useTranslations("chat.whatIf.estimate");
  const quantity = useQuantity();
  const expression = useExpression();
  const inputs = useId();
  const working = useId();
  const assumptions = useId();
  const title = "type-item";
  // Operands name inputs and earlier steps: shown by the same names as their own lines.
  const names = new Map(
    [...estimate.inputs, ...estimate.steps].map((item) => [
      item.name,
      named(item),
    ]),
  );
  return (
    <div className="flex min-w-0 flex-col gap-4 text-[15px]">
      <div className="flex flex-col gap-1.5">
        <h4 id={inputs} className={title}>
          {t("inputs")}
        </h4>
        <ul aria-labelledby={inputs} className="flex flex-col">
          {estimate.inputs.map((input) => (
            <li
              key={input.name}
              className="flex flex-col gap-0.5 border-t border-border py-2 first:border-t-0"
            >
              <span className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                <span className="min-w-0 break-words">{named(input)}</span>
                <span className="tabular-nums">
                  {quantity(input.value, input.unit)}
                </span>
              </span>
              <span className="text-sm text-muted-foreground">
                <Source source={input.source} simulations={simulations} />
              </span>
            </li>
          ))}
        </ul>
      </div>
      <div className="flex flex-col gap-1.5">
        <h4 id={working} className={title}>
          {t("working")}
        </h4>
        <ol
          aria-labelledby={working}
          className="flex list-decimal flex-col gap-1.5 ps-5 marker:text-muted-foreground"
        >
          {estimate.steps.map((step) => (
            <li key={step.name} className="ps-1 break-words">
              {t("stepLine", {
                name: named(step),
                expression: expression(step, names),
                result: quantity(step.result, step.unit),
              })}
            </li>
          ))}
        </ol>
      </div>
      {estimate.assumptions.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <h4 id={assumptions} className={title}>
            {t("assumptions")}
          </h4>
          <ul
            aria-labelledby={assumptions}
            className="list-disc ps-5 text-sm text-secondary-foreground"
          >
            {estimate.assumptions.map((run, index) => (
              <li key={index}>{run.text}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/** Where an input's value comes from, opening the section, the origin chain or the source. */
function Source({
  source,
  simulations,
}: {
  source: S["EstimateInputView"]["source"];
  simulations: (S["CatalogSimulationView"] | S["ChangesSimulationView"])[];
}) {
  const t = useTranslations("chat.whatIf.estimate");
  const tProvenance = useTranslations("provenance");
  const tTrace = useTranslations("benefits.trace");
  const format = useValueFormat();
  const labels = useTraceLabels();
  switch (source.type) {
    case "case":
      return (
        <ProvenanceDrawer of={source.object}>
          <button type="button" className={linkClass}>
            {t("source.case", {
              type: tProvenance(`objectType.${source.object.type}`),
            })}
          </button>
        </ProvenanceDrawer>
      );
    case "section_version":
      return (
        <span className="flex flex-col gap-0.5">
          <SectionVersionSheet
            id={source.section_version_id}
            asOf={source.as_of}
          >
            <button type="button" className={linkClass}>
              {source.statute_id} {source.label}
            </button>
          </SectionVersionSheet>
          {source.heading && <span>{source.heading}</span>}
        </span>
      );
    case "parameter":
      return (
        <span className="flex flex-col gap-0.5">
          <span>
            {labels.parameter(source.name)}:{" "}
            {labels.parameterValue(source.value, source.unit)}
          </span>
          <span>
            {t("source.parameter", { date: format.date(source.valid_from) })}
          </span>
          {source.source.kind === "corpus" ? (
            <SectionVersionSheet
              id={source.source.section_version_id}
              asOf={source.valid_from}
            >
              <button type="button" className={linkClass}>
                {tTrace("lawText")}
              </button>
            </SectionVersionSheet>
          ) : (
            <ExternalSource source={source.source} />
          )}
        </span>
      );
    case "message":
      return <span>{t("source.message")}</span>;
    case "simulation": {
      // `simulation.m2.…` is the second month of that simulation's result.
      const index = /^simulation\.m(\d+)\./.exec(source.slot)?.[1];
      const result = simulations.find(
        (s) => s.id === source.simulation_id,
      )?.result;
      const month = index ? result?.months[Number(index) - 1]?.month : null;
      return (
        <span>
          {month
            ? t("source.simulationMonth", { month: format.month(month) })
            : t("source.simulation")}
        </span>
      );
    }
  }
}
