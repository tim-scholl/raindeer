import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { example } from "./example";

const repo = join(import.meta.dirname, "../../../..");

describe("the landing page's example", () => {
  it("is the TEST persona's golden decision", () => {
    const golden = JSON.parse(
      readFileSync(
        join(
          repo,
          "evals/golden/extraction/aleksi-housing-allowance-revised.json",
        ),
        "utf8",
      ),
    ) as {
      persona: string;
      extraction: {
        decision_date: string;
        appeal: { period_days: number };
        periods: { period: unknown; amount: unknown }[];
      };
    };
    expect(golden.persona).toBe("aleksi");
    const { decision_date, appeal, periods } = golden.extraction;
    expect(example.decision.decisionDate).toBe(decision_date);
    expect([example.decision.before, example.decision.now]).toEqual(
      periods.map(({ period, amount }) => ({ period, amount })),
    );
    expect(example.deadline.periodDays).toBe(appeal.period_days);
  });

  it("has the deadline engine's golden result for that decision", () => {
    const cases = readFileSync(
      join(repo, "backend/tests/engines/deadlines/cases/golden.yaml"),
      "utf8",
    );
    // The case's block, up to the next case: no YAML parser in the frontend's dependencies.
    const block = cases
      .split(/^- id: /m)
      .find((entry) =>
        entry.startsWith("golden-aleksi-housing-allowance-revised\n"),
      );
    expect(block).toBeDefined();
    expect(block).toContain(`due_date: ${example.deadline.dueDate}\n`);
    expect(block).toContain(`served_on: ${example.deadline.servedOn}\n`);
  });
});
