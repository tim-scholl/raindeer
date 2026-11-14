// The landing page's example cards (ADR-0030): the synthetic TEST persona Aleksi's housing
// allowance decision. The extraction values are those of
// evals/golden/extraction/aleksi-housing-allowance-revised.json; the deadline is the deadline
// engine's golden case for that decision (backend/tests/engines/deadlines/cases/golden.yaml).
// example.test.ts holds them to both files. Nothing here is computed or real (AGENTS.md rules 1, 5).
import type { components } from "@/lib/api/schema";

type S = components["schemas"];

export const example = {
  decision: {
    decisionDate: "2026-09-15",
    before: {
      period: { start: "2026-08-01", end: "2026-08-31" },
      amount: { cents: 45500, currency: "EUR" },
    },
    now: {
      period: { start: "2026-09-01", end: "2027-04-30" },
      amount: { cents: 41200, currency: "EUR" },
    },
  },
  deadline: {
    dueDate: "2026-10-23",
    servedOn: "2026-09-23",
    periodDays: 30,
  },
} satisfies {
  decision: {
    decisionDate: string;
    before: { period: S["DatePeriod"]; amount: S["Money"] };
    now: { period: S["DatePeriod"]; amount: S["Money"] };
  };
  deadline: { dueDate: string; servedOn: string; periodDays: number };
};
