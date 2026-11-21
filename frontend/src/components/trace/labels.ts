"use client";

import { useFormatter, useMessages, useTranslations } from "next-intl";

import { useValueFormat } from "@/components/objects/format";
import type { components } from "@/lib/api/schema";

type S = components["schemas"];
type Figure = S["TraceFigure"]["value"];

// Narrows an API string to a message key; typed messages refuse a plain string.
const isKey = <K extends string>(
  labels: Record<K, string>,
  key: string,
): key is K => Object.hasOwn(labels, key);

// Message keys are flat: the API's dots become underscores (`income.applicant.wages`).
const flat = (name: string) => name.replaceAll(".", "_");

const MAX_COSTS =
  /^housing_allowance\.max_costs\.(group_[123])\.(persons_([1-4])|additional_person)$/;

// A study aid month's input: `aid.2026_09`, `counted.2026_09`.
const MONTH_INPUT = /^(aid|counted)\.(\d{4})_(\d{2})$/;

/**
 * Words for the engine's codes: steps, inputs, parameters, missing facts and the values a trace
 * holds. A code without a text shows as itself, so a new one is seen rather than hidden. Nothing
 * here computes a value (AGENTS.md rule 1): numbers are only formatted for the locale.
 */
export function useTraceLabels() {
  const t = useTranslations("benefits.trace");
  const tValue = useTranslations("objects.value");
  const text = useMessages().benefits.trace;
  const formatter = useFormatter();
  const format = useValueFormat();

  const step = (code: string) => {
    const key = flat(code);
    return isKey(text.step, key) ? t(`step.${key}`) : code;
  };
  const input = (name: string) => {
    const month = MONTH_INPUT.exec(name);
    if (month)
      return t(`input.${month[1] as "aid" | "counted"}_month`, {
        month: format.month(`${month[2]}-${month[3]}-01`),
      });
    const key = flat(name);
    return isKey(text.input, key) ? t(`input.${key}`) : name;
  };
  const fact = (name: string) => {
    const key = flat(name);
    return isKey(text.fact, key) ? t(`fact.${key}`) : undefined;
  };

  const parameter = (name: string) => {
    const costs = MAX_COSTS.exec(name);
    if (costs) {
      const group = costs[1] as keyof typeof text.group;
      return costs[3]
        ? t("maxCosts", {
            group: t(`group.${group}`),
            persons: Number(costs[3]),
          })
        : t("maxCostsAdditional", { group: t(`group.${group}`) });
    }
    const key = flat(name);
    return isKey(text.parameter, key) ? t(`parameter.${key}`) : name;
  };

  /** A missing fact key or parameter name, in words. */
  const missing = (key: string) => fact(key) ?? parameter(key);

  /** A parameter's number in its unit: the API's decimal string, formatted. */
  const parameterValue = (value: string, unit: S["ParameterUnit"]) => {
    const number = Number(value);
    switch (unit) {
      case "eur":
        return formatter.number(number, { style: "currency", currency: "EUR" });
      case "percent":
        return t("percent", { value: formatter.number(number) });
      case "days":
        return t("days", { value: formatter.number(number) });
    }
  };

  /** A trace value; `name` is the input's or the step's last segment, which says what a code is. */
  const figure = (name: string, value: Figure): string => {
    switch (value.type) {
      case "money":
        return format.amount(value.value);
      case "integer":
        return formatter.number(value.value);
      case "boolean":
        return tValue(value.value ? "yes" : "no");
      case "date":
        return format.date(value.value);
      case "rate":
        return formatter.number(Number(value.value), {
          style: "percent",
          maximumFractionDigits: 2,
        });
      case "code": {
        if (name === "municipality")
          return t("municipalityCode", { code: value.value });
        const key = `${name}_${value.value}`;
        return isKey(text.code, key) ? t(`code.${key}`) : value.value;
      }
    }
  };

  return { step, input, parameter, missing, parameterValue, figure };
}
