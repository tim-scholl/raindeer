import { origin } from "@/components/provenance/origin";
import type { components } from "@/lib/api/schema";

type S = components["schemas"];
type Fact = S["FactItem"];

/**
 * A row of the file: one value, or a key recorded month by month (`periodic`, ADR-0016) with its
 * months, from two months on. A series row's `id` comes from its key, so a corrected month (a new fact) keeps the row
 * and its open table.
 */
export type FileRow =
  | { kind: "value"; id: string; key: string; toCheck: boolean; fact: Fact }
  | {
      kind: "series";
      id: string;
      key: string;
      toCheck: boolean;
      /** The newest month's value: the confirmed one, else the one to check. */
      shown: Fact;
      /** Newest month first; in a month, the value to check before the confirmed one. */
      months: Fact[];
    };

const toCheck = (fact: Fact) => fact.status === "proposed";

// "YYYY-MM-DD" sorts as text; a periodic fact always has its month.
function newestFirst(a: Fact, b: Fact): number {
  const month = (b.valid_from ?? "").localeCompare(a.valid_from ?? "");
  return month !== 0 ? month : Number(toCheck(b)) - Number(toCheck(a));
}

/** The facts of one category as rows: those with a value to check first, then the API's order. */
export function fileRows(facts: Fact[]): FileRow[] {
  const series = new Map<string, Fact[]>();
  const order: (Fact | string)[] = [];
  for (const fact of facts) {
    if (!fact.periodic) order.push(fact);
    else if (series.has(fact.key)) series.get(fact.key)!.push(fact);
    else {
      series.set(fact.key, [fact]);
      order.push(fact.key);
    }
  }
  const value = (fact: Fact): FileRow => ({
    kind: "value",
    id: fact.id,
    key: fact.key,
    toCheck: toCheck(fact),
    fact,
  });
  const rows = order.map((entry): FileRow => {
    if (typeof entry !== "string") return value(entry);
    // One month is a value with its period: a table of one would repeat it.
    if (series.get(entry)!.length === 1) return value(series.get(entry)![0]);
    const months = series.get(entry)!.toSorted(newestFirst);
    const newest = months.filter((m) => m.valid_from === months[0].valid_from);
    return {
      kind: "series",
      id: `series:${entry}`,
      key: entry,
      toCheck: months.some(toCheck),
      shown: newest.find((m) => !toCheck(m)) ?? newest[0],
      months,
    };
  });
  // `toSorted` is stable: the API's order holds within each part.
  return rows.toSorted((a, b) => Number(b.toCheck) - Number(a.toCheck));
}

export type FileSummary = {
  total: number;
  toCheck: number;
  /** The origins the file's values have, in the legend's order (`origin`). */
  origins: { kind: S["ProvenanceKind"]; count: number }[];
};

/** What the header says the file holds: every value and every month, by origin. */
export function fileSummary(facts: Fact[]): FileSummary {
  const kinds = Object.keys(origin) as S["ProvenanceKind"][];
  return {
    total: facts.length,
    toCheck: facts.filter(toCheck).length,
    origins: kinds
      .map((kind) => ({
        kind,
        count: facts.filter((fact) => fact.provenance === kind).length,
      }))
      .filter(({ count }) => count > 0),
  };
}
