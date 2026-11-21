// Test fixtures for the lineage, in the shape of `GET /v1/benefits/{id}/lineage` and typed by
// `schema.d.ts`: a schema change breaks the typecheck here. Synthetic values only (AGENTS.md
// rule 5).
import type { components } from "@/lib/api/schema";

type S = components["schemas"];

export const ids = {
  benefit: "019a5e00-0000-7000-8000-0000000000b1",
  decisionDocument: "019a5e00-0000-7000-8000-0000000000c1",
  leaseDocument: "019a5e00-0000-7000-8000-0000000000c2",
  decision: "019a5e00-0000-7000-8000-0000000000d1",
  rent: "019a5e00-0000-7000-8000-0000000000f1",
  oldRent: "019a5e00-0000-7000-8000-0000000000f2",
  municipality: "019a5e00-0000-7000-8000-0000000000f3",
  maxCostsSection: "019a5e00-0000-7000-8000-000000000a01",
  groupSection: "019a5e00-0000-7000-8000-000000000a02",
  finding: "019a5e00-0000-7000-8000-0000000000e1",
};

export const nodeIds = {
  decisionDocument: `document:${ids.decisionDocument}`,
  leaseDocument: `document:${ids.leaseDocument}`,
  answer: `source:${ids.municipality}`,
  decision: `decision:${ids.decision}`,
  rent: `fact:${ids.rent}`,
  oldRent: `fact:${ids.oldRent}`,
  municipality: `fact:${ids.municipality}`,
  maxCostsSection: `section:${ids.maxCostsSection}`,
  groupSection: `section:${ids.groupSection}`,
  uncited: "section:938/2014:52",
  parameter:
    "parameter:housing_allowance.max_costs.group_2.persons_1:2026-01-01",
  external: "external:https://example.test/kela-housing",
  group: "step:1:housing_allowance.municipality_group",
  maxCosts: "step:2:housing_allowance.max_costs",
  payable: "step:3:housing_allowance.payable",
  amount: "amount",
  reproduction: `reproduction:${ids.decision}`,
  finding: `finding:${ids.finding}`,
};

const money = (cents: number): S["Money"] => ({ cents, currency: "EUR" });

const event = (
  command: string,
  actor_kind: S["ActorKind"],
  created_at: string,
  suffix: string,
): S["ProvenanceEvent"] => ({
  event_id: `019a5e00-0000-7000-8000-00000000${suffix}`,
  command,
  actor_kind,
  actor_name: null,
  created_at,
});

const decisionSummary: S["DecisionSummary"] = {
  id: ids.decision,
  document_id: ids.decisionDocument,
  authority: "kela",
  benefit: "housing_allowance",
  decision_date: { value: "2026-09-12", provenance: "document" },
  status: "active",
};

/**
 * A housing allowance paid by a decision (the amount is the decision's, the steps an estimate
 * beside it), with a fact from a lease, a corrected one before it, an onboarding answer, the
 * law and a rule value, and a reproduction that differs with its open finding.
 */
export const lineage: S["LineageView"] = {
  benefit_id: ids.benefit,
  benefit_code: "housing_allowance",
  status: "paid",
  month: "2026-09-01",
  rules_version: "2026-11-10",
  reason: null,
  trace_reason: null,
  assumptions: ["no_assets"],
  nodes: [
    {
      id: nodeIds.decisionDocument,
      kind: "source",
      source: "document",
      object: { type: "document", id: ids.decisionDocument },
      document_type: "kela_decision",
      event: null,
    },
    {
      id: nodeIds.leaseDocument,
      kind: "source",
      source: "document",
      object: { type: "document", id: ids.leaseDocument },
      document_type: "rental_agreement",
      event: null,
    },
    {
      id: nodeIds.answer,
      kind: "source",
      source: "onboarding_answer",
      object: { type: "fact", id: ids.municipality },
      document_type: null,
      event: event("answer_onboarding", "user", "2026-08-20T09:30:00Z", "0e01"),
    },
    {
      id: nodeIds.decision,
      kind: "decision",
      object: { type: "decision", id: ids.decision },
      decision: decisionSummary,
      origin: event(
        "record_extraction",
        "system",
        "2026-09-14T08:00:00Z",
        "0e02",
      ),
      confirmed_by: event(
        "review_document",
        "user",
        "2026-09-15T10:00:00Z",
        "0e03",
      ),
    },
    {
      id: nodeIds.rent,
      kind: "fact",
      object: { type: "fact", id: ids.rent },
      key: "housing.rent_monthly",
      value: { type: "money", value: money(78_000) },
      status: "confirmed",
      provenance: "document",
      valid_from: null,
      valid_to: null,
      origin: event("correct_fact", "user", "2026-09-02T12:00:00Z", "0e04"),
      confirmed_by: event(
        "correct_fact",
        "user",
        "2026-09-02T12:00:00Z",
        "0e04",
      ),
    },
    {
      id: nodeIds.oldRent,
      kind: "fact",
      object: { type: "fact", id: ids.oldRent },
      key: "housing.rent_monthly",
      value: { type: "money", value: money(75_000) },
      status: "superseded",
      provenance: "document",
      valid_from: null,
      valid_to: null,
      origin: event(
        "record_extraction",
        "system",
        "2026-09-01T08:00:00Z",
        "0e05",
      ),
      confirmed_by: null,
    },
    {
      id: nodeIds.municipality,
      kind: "fact",
      object: { type: "fact", id: ids.municipality },
      key: "housing.municipality",
      value: { type: "code", value: "837" },
      status: "confirmed",
      provenance: "user",
      valid_from: "2026-08-01",
      valid_to: null,
      origin: event(
        "answer_onboarding",
        "user",
        "2026-08-20T09:30:00Z",
        "0e01",
      ),
      confirmed_by: event(
        "answer_onboarding",
        "user",
        "2026-08-20T09:30:00Z",
        "0e01",
      ),
    },
    {
      id: nodeIds.groupSection,
      kind: "section",
      section_version_id: ids.groupSection,
      statute_id: "938/2014",
      section_key: "10",
      label: "10 §",
    },
    {
      id: nodeIds.group,
      kind: "step",
      code: "housing_allowance.municipality_group",
      position: 1,
      inputs: [
        {
          name: "municipality",
          value: { value: { type: "code", value: "837" }, provenance: "user" },
          sources: [{ type: "fact", id: ids.municipality }],
        },
      ],
      result: {
        value: { type: "code", value: "group_2" },
        provenance: "calculated",
      },
    },
    {
      id: nodeIds.maxCostsSection,
      kind: "section",
      section_version_id: ids.maxCostsSection,
      statute_id: "938/2014",
      section_key: "9",
      label: "9 §",
    },
    {
      id: nodeIds.parameter,
      kind: "parameter",
      name: "housing_allowance.max_costs.group_2.persons_1",
      value: "447",
      unit: "eur",
      valid_from: "2026-01-01",
      valid_to: null,
      source: { kind: "corpus", section_version_id: ids.maxCostsSection },
      assumed_unchanged: false,
    },
    {
      id: nodeIds.maxCosts,
      kind: "step",
      code: "housing_allowance.max_costs",
      position: 2,
      inputs: [
        {
          name: "municipality_group",
          value: {
            value: { type: "code", value: "group_2" },
            provenance: "calculated",
          },
          sources: [],
        },
      ],
      result: {
        value: { type: "money", value: money(44_700) },
        provenance: "calculated",
      },
    },
    {
      id: nodeIds.uncited,
      kind: "section",
      section_version_id: null,
      statute_id: "938/2014",
      section_key: "52",
      label: null,
    },
    {
      id: nodeIds.external,
      kind: "external_source",
      title: "Kela: Housing allowance, benefit guideline",
      url: "https://example.test/kela-housing",
      page_url: null,
      published: "2026-07-09",
      read_on: "2026-11-10",
    },
    {
      id: nodeIds.payable,
      kind: "step",
      code: "housing_allowance.payable",
      position: 3,
      inputs: [
        {
          name: "rent",
          value: {
            value: { type: "money", value: money(78_000) },
            provenance: "document",
          },
          sources: [{ type: "fact", id: ids.rent }],
        },
        {
          name: "max_costs",
          value: {
            value: { type: "money", value: money(44_700) },
            provenance: "calculated",
          },
          sources: [],
        },
      ],
      result: {
        value: { type: "money", value: money(15_715) },
        provenance: "calculated",
      },
    },
    {
      id: nodeIds.amount,
      kind: "amount",
      object: { type: "benefit", id: ids.benefit },
      benefit_code: "housing_allowance",
      status: "paid",
      amount_monthly: { value: money(41_200), provenance: "document" },
      period: {
        value: { start: "2026-09-01", end: "2027-08-31" },
        provenance: "document",
      },
    },
    {
      id: nodeIds.reproduction,
      kind: "reproduction",
      decision: { type: "decision", id: ids.decision },
      month: "2026-09-01",
      per_day: false,
      decision_amount: { value: money(41_200), provenance: "document" },
      calculated_amount: { value: money(15_715), provenance: "calculated" },
      differs: true,
      missing: [],
    },
    {
      id: nodeIds.finding,
      kind: "finding",
      object: { type: "finding", id: ids.finding },
      finding_kind: "calculation_differs",
      severity: "attention",
      status: "new",
    },
  ],
  edges: [
    edge(nodeIds.decisionDocument, nodeIds.decision, "source_of"),
    edge(nodeIds.leaseDocument, nodeIds.rent, "source_of"),
    edge(nodeIds.leaseDocument, nodeIds.oldRent, "source_of"),
    edge(nodeIds.oldRent, nodeIds.rent, "replaced_by"),
    edge(nodeIds.answer, nodeIds.municipality, "source_of"),
    edge(nodeIds.municipality, nodeIds.group, "input_of", "municipality"),
    { ...edge(nodeIds.groupSection, nodeIds.group, "rule_of"), subsection: 3 },
    edge(nodeIds.maxCostsSection, nodeIds.parameter, "states"),
    edge(nodeIds.parameter, nodeIds.maxCosts, "parameter_of"),
    edge(nodeIds.group, nodeIds.maxCosts, "input_of", "municipality_group"),
    {
      ...edge(nodeIds.groupSection, nodeIds.maxCosts, "rule_of"),
      subsection: 1,
    },
    edge(nodeIds.rent, nodeIds.payable, "input_of", "rent"),
    edge(nodeIds.maxCosts, nodeIds.payable, "input_of", "max_costs"),
    edge(nodeIds.uncited, nodeIds.payable, "rule_of"),
    edge(nodeIds.external, nodeIds.payable, "rule_of"),
    edge(nodeIds.payable, nodeIds.amount, "estimate_of"),
    edge(nodeIds.decision, nodeIds.amount, "decided"),
    edge(nodeIds.decision, nodeIds.reproduction, "compared"),
    edge(nodeIds.rent, nodeIds.reproduction, "recomputed_from"),
    edge(nodeIds.reproduction, nodeIds.finding, "raised"),
  ],
};

function edge(
  from_id: string,
  to_id: string,
  relation: S["LineageRelation"],
  input_name: string | null = null,
): S["LineageEdge"] {
  return { from_id, to_id, relation, input_name, subsection: null };
}

/** The values `lineage` shows in English, longest first (`expectOnlyValues`). */
export const lineageValuesEn = [
  "September 1, 2026 – August 31, 2027",
  "Kela: Housing allowance, benefit guideline",
  "September 15, 2026 at 1:00 PM",
  "September 1, 2026 at 11:00 AM",
  "September 2, 2026 at 3:00 PM",
  "August 20, 2026 at 12:30 PM",
  // The rule value's name, from its code (`persons_1`).
  "second group, 1 person",
  "938/2014, section 10",
  "938/2014, section 52",
  "938/2014, section 9",
  "September 12, 2026",
  "from August 1, 2026",
  "January 1, 2026",
  "November 10, 2026",
  "September 2026",
  "July 9, 2026",
  "Step 1",
  "Step 2",
  "Step 3",
  "€447.00",
  "€780.00",
  "€750.00",
  "€412.00",
  "€157.15",
  "837",
];

/**
 * A yleistuki the rules calculated from an onboarding answer only: the amount is the last
 * step's result.
 */
export const calculated: S["LineageView"] = {
  ...lineage,
  benefit_code: "yleistuki",
  assumptions: [],
  nodes: [
    lineage.nodes.find((node) => node.id === nodeIds.answer)!,
    lineage.nodes.find((node) => node.id === nodeIds.municipality)!,
    lineage.nodes.find((node) => node.id === nodeIds.group)!,
    {
      id: nodeIds.amount,
      kind: "amount",
      object: { type: "benefit", id: ids.benefit },
      benefit_code: "yleistuki",
      status: "paid",
      amount_monthly: { value: money(39_367), provenance: "calculated" },
      period: null,
    },
  ],
  edges: [
    edge(nodeIds.answer, nodeIds.municipality, "source_of"),
    edge(nodeIds.municipality, nodeIds.group, "input_of", "municipality"),
    edge(nodeIds.group, nodeIds.amount, "result_of"),
  ],
};

/** A benefit with no stored calculation: its reason, and the nodes it still has. */
export const noTrace: S["LineageView"] = {
  ...lineage,
  benefit_code: "toimeentulotuki",
  status: "maybe_eligible",
  month: null,
  reason: "no_trace",
  assumptions: [],
  nodes: [
    {
      id: nodeIds.amount,
      kind: "amount",
      object: { type: "benefit", id: ids.benefit },
      benefit_code: "toimeentulotuki",
      status: "maybe_eligible",
      amount_monthly: null,
      period: null,
    },
  ],
  edges: [],
};
