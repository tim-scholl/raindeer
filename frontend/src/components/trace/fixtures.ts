// Test fixtures for the trace, in the API's response shape and typed by `schema.d.ts`: a schema
// change breaks the typecheck here. Synthetic values only (AGENTS.md rule 5).
import type { components } from "@/lib/api/schema";

type S = components["schemas"];

export const ids = {
  fact: "019a3c10-0000-7000-8000-000000000501",
  sectionVersion: "019a3c10-0000-7000-8000-000000000601",
  decision: "019a3c10-0000-7000-8000-000000000701",
};

const money = (cents: number): S["MoneyValue"] => ({
  type: "money",
  value: { cents, currency: "EUR" },
});

const external: S["TraceExternalSource"] = {
  kind: "external",
  title: "Kela: General support",
  url: "https://example.test/yleistuki",
  page_url: null,
  published: "2026-07-09",
  read_on: "2026-11-10",
};

/**
 * Four steps that between them use every kind of value, rule and parameter source the trace
 * shows. The step's labels are real codes, so a missing text fails the test.
 */
export const trace: S["TraceView"] = {
  month: "2026-09-01",
  rules_version: "2026-11-10",
  tables_version: "2026-11-10",
  steps: [
    {
      code: "yleistuki.earnings_adjustment",
      inputs: [
        {
          name: "income.applicant.wages",
          value: { value: money(90_000), provenance: "document" },
          sources: [{ type: "fact", id: ids.fact }],
        },
      ],
      parameters: [
        {
          name: "yleistuki.earned_income_rate",
          value: "50",
          unit: "percent",
          valid_from: "2026-05-01",
          valid_to: null,
          source: {
            kind: "corpus",
            section_version_id: ids.sectionVersion,
          },
          assumed_unchanged: false,
        },
        {
          name: "yleistuki.days_per_month",
          value: "21.5",
          unit: "days",
          valid_from: "2026-05-01",
          valid_to: "2026-09-01",
          source: external,
          assumed_unchanged: true,
        },
      ],
      rules: [
        {
          kind: "corpus",
          statute_id: "48/2026",
          section_key: "15",
          subsection: 2,
          section_version_id: ids.sectionVersion,
        },
        external,
      ],
      result: { value: money(2_093), provenance: "calculated" },
    },
    {
      code: "yleistuki.daily",
      inputs: [
        {
          name: "full_amount",
          value: { value: money(3_721), provenance: "calculated" },
          sources: [],
        },
        {
          name: "earnings_adjustment",
          value: { value: money(2_093), provenance: "calculated" },
          sources: [],
        },
      ],
      parameters: [
        {
          name: "yleistuki.full_daily",
          value: "37.21",
          unit: "eur",
          valid_from: "2026-05-01",
          valid_to: null,
          source: external,
          assumed_unchanged: false,
        },
      ],
      // A statute section the corpus holds no wording of: shown as text, not as a button.
      rules: [
        {
          kind: "corpus",
          statute_id: "48/2026",
          section_key: "7a",
          subsection: null,
          section_version_id: null,
        },
      ],
      result: { value: money(1_628), provenance: "estimated" },
    },
    {
      code: "housing_allowance.municipality_group",
      inputs: [
        {
          name: "municipality",
          value: {
            value: { type: "code", value: "837" },
            provenance: "user",
          },
          sources: [{ type: "fact", id: ids.fact }],
        },
      ],
      parameters: [],
      rules: [external],
      result: {
        value: { type: "code", value: "group_2" },
        provenance: "calculated",
      },
    },
    {
      code: "toimeentulotuki.net_income",
      inputs: [
        {
          name: "withholding_rate",
          value: {
            value: { type: "rate", value: "0.1825" },
            provenance: "document",
          },
          sources: [{ type: "fact", id: ids.fact }],
        },
        {
          name: "water_paid_separately",
          value: {
            value: { type: "boolean", value: true },
            provenance: "user",
          },
          sources: [],
        },
        {
          name: "adults",
          value: {
            value: { type: "integer", value: 2 },
            provenance: "user",
          },
          sources: [],
        },
      ],
      parameters: [],
      rules: [external],
      result: { value: money(73_575), provenance: "calculated" },
    },
  ],
  assumptions: ["no_assets", "income_carried_forward"],
  reason: null,
};

/**
 * Every value `trace` shows, formatted for English, as `expectOnlyValues` takes them. It removes
 * each from the text in turn, so a short one comes after the longer ones that contain it.
 */
export const traceValuesEn = [
  "September 2026",
  "48/2026, section 15, subsection 2",
  "48/2026, section 7 a",
  "€900.00",
  "€20.93",
  "€37.21",
  "€16.28",
  "€735.75",
  "50 %",
  "21.5 days",
  "May 1, 2026",
  "July 9, 2026",
  "November 10, 2026",
  "18.25%",
  "837",
  "2",
];

/** The reason a refused trace gives, with no steps. */
export const refused = (reason: S["ReasonCode"]): S["TraceView"] => ({
  month: "2026-09-01",
  rules_version: "2026-11-10",
  tables_version: "2026-11-10",
  steps: [],
  assumptions: [],
  reason,
});

export const allAssumptions: Record<S["Assumption"], true> = {
  electricity_paid_separately: true,
  water_and_heating_from_utilities: true,
  no_assets: true,
  no_disabled_member: true,
  no_subtenant: true,
  children_under_10: true,
  other_income_is_yleistuki: true,
  means_test_income_as_recorded: true,
  not_living_with_parents: true,
  electricity_and_insurance_not_counted: true,
  household_is_one_family: true,
  child_benefit_as_recorded: true,
  income_carried_forward: true,
  net_from_payslip_rate: true,
  gross_as_net: true,
  rent_above_norm: true,
  parameters_assumed_unchanged: true,
  full_time_work_adjusted: true,
};

export const allReasons: Record<S["ReasonCode"], true> = {
  aland_municipality: true,
  unknown_municipality: true,
  month_before_supported_period: true,
  missing_fact: true,
  missing_parameter: true,
  yleistuki_not_applicable: true,
};
