import {
  Banknote,
  File,
  FileSpreadsheet,
  Folder,
  House,
  Landmark,
  Mail,
  Receipt,
  ReceiptText,
  Wallet,
  type LucideIcon,
} from "lucide-react";

import type { components } from "@/lib/api/schema";

type S = components["schemas"];
type Doc = S["DocumentItem"];

/** The groups of the Documents list, in the order they're shown. */
export const KINDS = [
  "letters",
  "income",
  "housing",
  "expenses",
  "other",
] as const;
export type Kind = (typeof KINDS)[number];

const KIND_OF: Record<S["DocumentType"], Kind> = {
  kela_decision: "letters",
  employment_services_letter: "letters",
  incomes_register_extract: "income",
  payslip: "income",
  rental_agreement: "housing",
  invoice: "expenses",
  receipt: "expenses",
  // Failed before a type was known (one being read has no kind yet, `kindOf`).
  unclassified: "other",
};

export const TYPE_ICON: Record<S["DocumentType"], LucideIcon> = {
  kela_decision: Landmark,
  employment_services_letter: Mail,
  incomes_register_extract: FileSpreadsheet,
  payslip: Banknote,
  rental_agreement: House,
  invoice: Receipt,
  receipt: ReceiptText,
  unclassified: File,
};

export const KIND_ICON: Record<Kind, LucideIcon> = {
  letters: Landmark,
  income: Wallet,
  housing: House,
  expenses: Receipt,
  other: Folder,
};

/** Intake hasn't finished with `document`: its view is refetched until it has. */
export const processing = (document?: Doc) =>
  document?.status === "received" || document?.status === "parsing";

/** The document's group; none yet while it is read without a type. */
export const kindOf = (document: Doc): Kind | null =>
  document.type === "unclassified" && processing(document)
    ? null
    : KIND_OF[document.type];

/** Stored, of a type intake doesn't read (ADR-0016): not a failure a retry could help. */
export const notRead = (document: Pick<Doc, "status" | "failure_reason">) =>
  document.status === "failed" &&
  document.failure_reason === "unsupported_type";

/** Being read, waiting for the review, or failed with a retry to offer. */
export const needsYou = (document: Doc) =>
  processing(document) ||
  document.status === "extracted" ||
  (document.status === "failed" && document.actions.length > 0);

const newestFirst = (a: Doc, b: Doc) =>
  Date.parse(b.received_at) - Date.parse(a.received_at);

/**
 * The list as shown: what needs the user on top, the rest by kind; each document once, newest
 * first, no group without documents. `filter` narrows both to one kind; a document whose kind
 * isn't known yet (being read) shows under every filter, so a new upload is never hidden.
 */
export function arrange(documents: Doc[], filter: Kind | "all") {
  const shown = documents
    .filter((document) => {
      const kind = kindOf(document);
      return filter === "all" || kind === null || kind === filter;
    })
    .sort(newestFirst);
  const rest = shown.filter((document) => !needsYou(document));
  return {
    top: shown.filter(needsYou),
    groups: KINDS.map((kind) => ({
      kind,
      documents: rest.filter((document) => kindOf(document) === kind),
    })).filter((group) => group.documents.length > 0),
  };
}

/**
 * How many documents each kind has, top ones included; kinds without any are left out, and so
 * is a document whose kind isn't known yet.
 */
export function kindCounts(documents: Doc[]) {
  return KINDS.map((kind) => ({
    kind,
    count: documents.filter((document) => kindOf(document) === kind).length,
  })).filter((entry) => entry.count > 0);
}
