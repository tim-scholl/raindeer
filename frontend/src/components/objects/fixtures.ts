// Test fixtures in the API's response shapes, typed by `schema.d.ts`: a schema change breaks the
// typecheck here. Synthetic values only (AGENTS.md rule 5).
import type { components } from "@/lib/api/schema";

type S = components["schemas"];

const id = (n: number) =>
  `019a3c10-0000-7000-8000-${String(n).padStart(12, "0")}`;

export const ids = {
  decision: id(1),
  deadline: id(2),
  document: id(3),
  finding: id(4),
  fact: id(5),
  earlierFact: id(6),
  obligation: id(7),
  draft: id(8),
  sectionVersion: id(101),
};

const finding = (
  payload: S["FindingItem"]["payload"],
  overrides: Partial<S["FindingItem"]> = {},
): S["FindingItem"] => ({
  id: ids.finding,
  kind: payload.kind,
  severity: "attention",
  payload,
  title: null,
  body: null,
  related_objects: [],
  created_at: "2026-10-05T06:00:00Z",
  actions: ["accept_finding", "dismiss_finding"],
  actions_on: { type: "finding", id: ids.finding },
  ...overrides,
});

const eur = (cents: number): S["Money"] => ({ cents, currency: "EUR" });

/** One finding per kind, as `/v1/now` lists them. */
export const findings = {
  new_decision: finding({
    kind: "new_decision",
    decision: { type: "decision", id: ids.decision },
    benefit_code: "housing_allowance",
    amount_monthly: eur(41200),
    previous_amount_monthly: eur(45200),
  }),
  income_mismatch: finding({
    kind: "income_mismatch",
    period: { start: "2026-09-01", end: "2026-09-30" },
    expected: eur(145000),
    expected_source: { type: "decision", id: ids.decision },
    observed: eur(118000),
    observed_sources: [{ type: "document", id: ids.document }],
  }),
  deadline_found: finding(
    {
      kind: "deadline_found",
      deadline: { type: "deadline", id: ids.deadline },
      due_date: "2026-10-23",
      source_decision: { type: "decision", id: ids.decision },
      assumptions: ["shortest_delivery"],
    },
    {
      severity: "urgent",
      actions: ["track_deadline", "dismiss_deadline"],
      actions_on: { type: "deadline", id: ids.deadline },
    },
  ),
  possible_entitlement: finding({
    kind: "possible_entitlement",
    benefit_code: "yleistuki",
    estimated_monthly: eur(8330),
    rules_version: "2026-10-17",
  }),
  rule_change: finding({
    kind: "rule_change",
    rule_id: "housing_allowance_income_limit",
    rules_version: "2026-10-17",
    effective_from: "2027-01-01",
    affected: [{ type: "decision", id: ids.decision }],
  }),
  agent_proposal: finding({
    kind: "agent_proposal",
    agent: "intake",
    command: "track_deadline",
  }),
  document_review: finding(
    {
      kind: "document_review",
      document: { type: "document", id: ids.document },
      document_type: "payslip",
      values_to_check: 3,
      values_missing: 1,
    },
    { actions: [], actions_on: { type: "document", id: ids.document } },
  ),
  calculation_differs: finding(
    {
      kind: "calculation_differs",
      decision: { type: "decision", id: ids.decision },
      benefit_code: "housing_allowance",
      decision_amount: eur(41200),
      calculated_amount: eur(0),
      per_day: false,
      month: "2026-09-01",
      rules_version: "2026-11-10",
    },
    { severity: "info" },
  ),
  // Iida's file at the demo clock: three months to give up, the last of them already paid.
  income_limit_at_risk: finding(
    {
      kind: "income_limit_at_risk",
      year: 2026,
      counted_total: eur(2740000),
      limit: eur(2236400),
      excess: eur(503600),
      recovered_months: ["2026-12-01", "2026-11-01", "2026-10-01"],
      recovery_total: eur(185560),
      give_up: [
        { month: "2026-12-01", aid: eur(57538), action: "cancel" },
        { month: "2026-11-01", aid: eur(57538), action: "cancel" },
        { month: "2026-10-01", aid: eur(57538), action: "return" },
      ],
      return_by: "2027-04-30",
      deadline: { type: "deadline", id: ids.deadline },
      rules_version: "2026-11-21",
      provenance: "estimated",
    },
    {
      actions: ["track_deadline", "dismiss_deadline"],
      actions_on: { type: "deadline", id: ids.deadline },
    },
  ),
} satisfies Record<S["FindingKind"], S["FindingItem"]>;

export const deadlineEntry: S["DeadlineEntry"] = {
  kind: "deadline",
  id: ids.deadline,
  deadline_kind: "reconsideration_request",
  status: "tracked",
  due: { value: "2026-10-23", provenance: "calculated", days_remaining: 18 },
  source_decision_id: ids.decision,
  assumptions: ["sent_date_from_decision_date"],
  next_reminder_at: "2026-10-16T06:00:00Z",
  actions: ["complete_deadline", "dismiss_deadline"],
};

export const obligationEntry: S["ObligationEntry"] = {
  kind: "obligation",
  id: ids.obligation,
  obligation_kind: "job_applications",
  recurrence: "FREQ=MONTHLY;BYMONTHDAY=-1",
  due: { value: "2026-10-31", provenance: "user", days_remaining: 26 },
  source: null,
  next_reminder_at: null,
};

export const draftReplyEntry: S["DraftReplyEntry"] = {
  kind: "draft_reply",
  id: ids.draft,
  draft_type: "data_request",
  status: "awaiting",
  due: { value: "2026-10-04", provenance: "calculated", days_remaining: -1 },
};

export const draftSummary: S["DraftSummary"] = {
  id: ids.draft,
  type: "reconsideration_request",
  status: "drafting",
  updated_at: "2026-10-04T12:30:00Z",
};

const event = (
  n: number,
  command: string,
  actor_kind: S["ActorKind"],
  created_at: string,
): S["ProvenanceEvent"] => ({
  event_id: id(200 + n),
  command,
  actor_kind,
  actor_name: null,
  created_at,
});

/** A fact read from a payslip by intake, then confirmed by the user. */
export const factFromDocument: S["ProvenanceView"] = {
  chain: [
    {
      type: "fact",
      id: ids.fact,
      status: "confirmed",
      value: { type: "money", value: eur(118000) },
      source: "document",
      source_object: { type: "document", id: ids.document },
      rule: null,
      origin: event(1, "record_extraction", "system", "2026-10-01T07:00:00Z"),
      history: [
        event(1, "record_extraction", "system", "2026-10-01T07:00:00Z"),
        event(2, "confirm_fact", "user", "2026-10-02T15:45:00Z"),
      ],
    },
  ],
};

/** A fact the user corrected, replacing their onboarding answer. */
export const factFromUser: S["ProvenanceView"] = {
  chain: [
    {
      type: "fact",
      id: ids.fact,
      status: "confirmed",
      value: { type: "money", value: eur(80000) },
      source: "correction",
      source_object: null,
      rule: null,
      origin: event(3, "correct_fact", "user", "2026-10-03T09:10:00Z"),
      history: [],
    },
    {
      type: "fact",
      id: ids.earlierFact,
      status: "superseded",
      value: { type: "money", value: eur(78000) },
      source: "onboarding_answer",
      source_object: null,
      rule: null,
      origin: event(4, "answer_onboarding", "user", "2026-09-30T18:00:00Z"),
      history: [
        event(4, "answer_onboarding", "user", "2026-09-30T18:00:00Z"),
        event(3, "correct_fact", "user", "2026-10-03T09:10:00Z"),
      ],
    },
  ],
};

export const sectionVersion: S["SectionVersionDetail"] = {
  id: ids.sectionVersion,
  statute_id: "938/2014",
  statute_title: "Laki yleisestä asumistuesta (TEST)",
  language: "fin",
  section_key: "34",
  label: "34 §",
  heading: "Muutoksenhaku",
  chapter_heading: null,
  subsections: ["Päätökseen saa hakea muutosta (TEST)."],
  valid_from: "2015-01-01",
  valid_to: null,
  temporary: false,
  repealed: false,
  validity_uncertain: false,
  superseded_at: null,
  finlex: {
    version_number: "20141201",
    eid: "sec_34",
    url: "https://opendata.finlex.fi/finlex/avoindata/v1/akn/fi/act/statute-consolidated/2014/938/fin@20141201",
    page_url: "https://www.finlex.fi/fi/lainsaadanto/2014/938#sec_34",
  },
};

/** A deadline the appeal rule computed from a decision, the decision's review its origin. */
export const deadlineFromRule = (ruleId: string): S["ProvenanceView"] => ({
  chain: [
    {
      type: "deadline",
      id: ids.deadline,
      status: "proposed",
      value: null,
      source: null,
      source_object: { type: "decision", id: ids.decision },
      rule: {
        rule_id: ruleId,
        table_version: "2026-10-17",
        inputs: {},
        sources: [],
      },
      origin: event(5, "review_document", "user", "2026-10-05T06:00:00Z"),
      history: [],
    },
  ],
});
