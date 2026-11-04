import { readFileSync } from "node:fs";
import { join } from "node:path";

import type { components } from "@/lib/api/schema";

type S = components["schemas"];

const read = (name: string): unknown =>
  JSON.parse(
    readFileSync(
      join(import.meta.dirname, "../../../../docs/api/examples", name),
      "utf8",
    ),
  );

/** Recorded `GET /v1/documents/{id}` per extracted type, awaiting the review (task 8.7b). */
export const documents = {
  payslip: read("document-payslip.json"),
  incomes_register_extract: read("document-incomes-register-extract.json"),
  invoice: read("document-invoice.json"),
  rental_agreement: read("document-rental-agreement.json"),
  kela_decision: read("document-kela-decision.json"),
} as Record<string, S["DocumentDetail"]>;

/** The Kela decision's proposed row, `GET /v1/decisions/{id}`. */
export const decision = read("decision-proposed.json") as S["DecisionDetail"];
