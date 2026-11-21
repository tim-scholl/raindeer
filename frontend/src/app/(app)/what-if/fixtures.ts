// Test fixtures for What if, in the API's response shape and typed by `schema.d.ts`: a schema
// change breaks the typecheck here. The specs mirror `docs/catalog/scenarios/*.yaml` as
// `GET /v1/catalog` serves them. Synthetic values only (AGENTS.md rule 5).
import type { components } from "@/lib/api/schema";

type S = components["schemas"];

const input = (
  name: string,
  kind: S["InputKind"],
  rest: Partial<S["ScenarioInputView"]> = {},
): S["ScenarioInputView"] => ({
  name,
  kind,
  required: true,
  default_fact_key: null,
  minimum: null,
  maximum: null,
  min_offset: null,
  max_offset: null,
  codes: null,
  ...rest,
});

const month = (name: string) =>
  input(name, "month", { min_offset: 0, max_offset: 3 });

const item = (
  code: string,
  kind: S["WhatChangesKind"],
  rest: Partial<S["WhatChangesView"]> = {},
): S["WhatChangesView"] => ({
  code,
  kind,
  benefits: [],
  input: null,
  equals: null,
  source: null,
  ...rest,
});

const source = (statute_id: string, section_key: string) => ({
  statute_id,
  section_key,
});

export const specs: Record<S["ScenarioType"], S["ScenarioSpecView"]> = {
  take_job: {
    version: 1,
    inputs: [
      input("gross_monthly_pay", "money", {
        minimum: 1,
        maximum: 20000,
        default_fact_key: "income.earned_monthly_gross",
      }),
      input("work_time", "choice", { codes: ["part_time", "full_time"] }),
      month("start_month"),
      input("duration", "choice", {
        codes: [
          "one_month",
          "three_months",
          "six_months",
          "until_further_notice",
        ],
      }),
      input("replaces_current_job", "boolean"),
    ],
    what_changes: [
      item("wages_before_tax", "calculated"),
      item("benefit_amounts", "calculated"),
      item("report_work_to_kela_yleistuki", "your_action", {
        benefits: ["yleistuki"],
        source: source("48/2026", "22"),
      }),
      item("report_income_to_kela_housing_allowance", "your_action", {
        benefits: ["housing_allowance"],
        source: source("938/2014", "20"),
      }),
      item("housing_allowance_reviewed", "reminder", {
        benefits: ["housing_allowance"],
        source: source("938/2014", "27"),
      }),
    ],
    confirm_fact_keys: ["income.earned_monthly_gross", "situation.main"],
  },
  job_ends: {
    version: 1,
    inputs: [month("last_pay_month")],
    what_changes: [
      item("wages_before_tax", "calculated"),
      item("benefit_amounts", "calculated"),
      item("report_work_ending_to_kela_yleistuki", "your_action", {
        benefits: ["yleistuki"],
        source: source("48/2026", "22"),
      }),
      item("toimeentulotuki_reviewed", "reminder", {
        benefits: ["toimeentulotuki"],
        source: source("1412/1997", "18"),
      }),
    ],
    confirm_fact_keys: ["income.earned_monthly_gross", "situation.main"],
  },
  move_or_rent_change: {
    version: 1,
    inputs: [
      input("moves", "boolean"),
      month("from_month"),
      input("rent", "money", {
        minimum: 0,
        maximum: 10000,
        default_fact_key: "housing.rent_monthly",
      }),
      input("utilities", "money", {
        minimum: 0,
        maximum: 2000,
        default_fact_key: "housing.utilities_monthly",
      }),
      input("municipality", "municipality", {
        default_fact_key: "housing.municipality",
      }),
    ],
    what_changes: [
      item("benefit_amounts", "calculated"),
      item("report_housing_change_to_kela_housing_allowance", "your_action", {
        benefits: ["housing_allowance"],
        input: "moves",
        equals: true,
        source: source("938/2014", "20"),
      }),
      item("report_rent_decrease_to_kela_housing_allowance", "your_action", {
        benefits: ["housing_allowance"],
        input: "moves",
        equals: false,
        source: source("938/2014", "20"),
      }),
    ],
    confirm_fact_keys: [
      "housing.rent_monthly",
      "housing.utilities_monthly",
      "housing.municipality",
    ],
  },
  household_change: {
    version: 1,
    inputs: [
      month("from_month"),
      input("adults", "integer", {
        minimum: 1,
        maximum: 10,
        default_fact_key: "household.adults",
      }),
      input("children", "integer", {
        minimum: 0,
        maximum: 10,
        default_fact_key: "household.children",
      }),
      input("others_income", "money", {
        minimum: 0,
        maximum: 20000,
        default_fact_key: "household.others_income_monthly_gross",
      }),
    ],
    what_changes: [
      item("benefit_amounts", "calculated"),
      item("report_household_change_to_kela_housing_allowance", "your_action", {
        benefits: ["housing_allowance"],
        source: source("938/2014", "20"),
      }),
      item("report_change_to_kela_yleistuki", "your_action", {
        benefits: ["yleistuki"],
        source: source("48/2026", "22"),
      }),
    ],
    confirm_fact_keys: [
      "household.adults",
      "household.children",
      "household.others_income_monthly_gross",
    ],
  },
};

/** `GET /v1/catalog`: the four types with their specs (the rest of the catalog is empty). */
export const catalog: S["CatalogView"] = {
  document_types: [],
  scenario_types: [
    { code: "take_job", spec: specs.take_job },
    { code: "job_ends", spec: specs.job_ends },
    { code: "move_or_rent_change", spec: specs.move_or_rent_change },
    { code: "household_change", spec: specs.household_change },
  ],
  draft_types: [],
  onboarding: { version: 1, sections: [] },
};

const money = (cents: number): S["MoneyValue"] => ({
  type: "money",
  value: { cents, currency: "EUR" },
});

/** The facts each type's confirmation writes, as its result resolves them. */
export const changes: Record<S["ScenarioType"], S["ScenarioChangeView"][]> = {
  take_job: [
    {
      fact_key: "income.earned_monthly_gross",
      mode: "set",
      value: money(160000),
      first_month: "2026-12-01",
      months: 3,
      restore_month: "2027-03-01",
    },
    {
      fact_key: "situation.main",
      mode: "set",
      value: { type: "code", value: "full_time_work" },
      first_month: "2026-12-01",
      months: null,
      restore_month: null,
    },
  ],
  job_ends: [
    {
      fact_key: "income.earned_monthly_gross",
      mode: "set",
      value: money(0),
      first_month: "2026-12-01",
      months: 6,
      restore_month: null,
    },
    {
      fact_key: "situation.main",
      mode: "set",
      value: { type: "code", value: "unemployed" },
      first_month: "2026-12-01",
      months: null,
      restore_month: null,
    },
  ],
  move_or_rent_change: [
    {
      fact_key: "housing.rent_monthly",
      mode: "set",
      value: money(95000),
      first_month: "2026-12-01",
      months: null,
      restore_month: null,
    },
    {
      fact_key: "housing.utilities_monthly",
      mode: "set",
      value: money(8000),
      first_month: "2026-12-01",
      months: null,
      restore_month: null,
    },
    {
      fact_key: "housing.municipality",
      mode: "set",
      value: { type: "code", value: "091" },
      first_month: "2026-12-01",
      months: null,
      restore_month: null,
    },
  ],
  household_change: [
    {
      fact_key: "household.adults",
      mode: "set",
      value: { type: "integer", value: 2 },
      first_month: "2026-12-01",
      months: null,
      restore_month: null,
    },
    {
      fact_key: "household.children",
      mode: "set",
      value: { type: "integer", value: 0 },
      first_month: "2026-12-01",
      months: null,
      restore_month: null,
    },
    {
      fact_key: "household.others_income_monthly_gross",
      mode: "set",
      value: money(200000),
      first_month: "2026-12-01",
      months: null,
      restore_month: null,
    },
  ],
};

const fact = (
  key: string,
  value: S["FactItem"]["value"],
  category: S["FactCategory"],
  n: number,
): S["FactItem"] => ({
  id: `0190a000-0000-7000-8000-00000000f${String(n).padStart(3, "0")}`,
  key,
  category,
  value,
  unit: null,
  periodic: key.startsWith("income."),
  provenance: "user",
  source_id: null,
  valid_from: null,
  valid_to: null,
  status: "confirmed",
  supersedes_id: null,
  created_at: "2026-10-01T00:00:00Z",
  updated_at: "2026-10-01T00:00:00Z",
  actions: [],
});

/** `GET /v1/file`: the facts the forms take their defaults from. Earned income is 0. */
export const file: S["FileView"] = {
  facts: [
    fact("income.earned_monthly_gross", money(0), "income", 1),
    fact("housing.rent_monthly", money(78050), "housing", 2),
    fact("housing.utilities_monthly", money(6000), "housing", 3),
    fact("housing.municipality", { type: "code", value: "837" }, "housing", 4),
    fact("household.adults", { type: "integer", value: 1 }, "household", 5),
    fact("household.children", { type: "integer", value: 0 }, "household", 6),
  ],
};

/** `GET /v1/me`: the form takes its months from `today`, the server's day, not the browser's. */
export const me = {
  locale: "en",
  plain_language: false,
  email_reminders: false,
  onboarding: { catalog_version: 1, missing_required: [] },
  today: "2026-11-11",
} as const;
