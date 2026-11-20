import type { components } from "@/lib/api/schema";

type S = components["schemas"];
type Claim = S["ClaimView"];
export type Source = Claim["citations"][number];

/** One key per source: a section version cited as in force on one day, an object, an entry. */
function sourceKey(source: Source): string {
  switch (source.type) {
    case "section_version":
      return `section:${source.section_version_id}:${source.as_of}`;
    case "object":
      return `object:${source.object.type}:${source.object.id}`;
    case "catalog":
      return `catalog:${source.entry}`;
    case "calculation":
      return `calculation:${source.result_id}`;
  }
}

/**
 * The claims' sources, each once in the order first cited, and per claim the numbers (from 1) of
 * the sources it cites: the marks after each sentence and the list at the card's foot.
 */
export function numberSources(
  claims: Claim[],
  numbered: Source[] = [],
): {
  sources: Source[];
  marks: number[][];
} {
  // `numbered`: sources a card already lists, which keep their numbers.
  const sources: Source[] = [...numbered];
  const numbers = new Map<string, number>(
    numbered.map((source, index) => [sourceKey(source), index + 1]),
  );
  const marks = claims.map((claim) => {
    const own = new Set<number>();
    for (const source of claim.citations) {
      const key = sourceKey(source);
      let number = numbers.get(key);
      if (number === undefined) {
        sources.push(source);
        number = sources.length;
        numbers.set(key, number);
      }
      own.add(number);
    }
    return [...own];
  });
  return { sources, marks };
}

// A sentence as words and value slots: spaces collapsed, case and the closing stop ignored.
function sentence(claim: Claim): string {
  return claim.parts
    .map((part) =>
      part.type === "text" ? part.text : `\u0000${part.slot}@${part.ref}\u0000`,
    )
    .join("")
    .replace(/\s*\u0000\s*/g, "\u0000")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/[.!]$/, "")
    .trim()
    .toLowerCase();
}

/** Whether two claims say the same: the same words around the same values. */
export function sameSentence(a: Claim, b: Claim): boolean {
  return sentence(a) === sentence(b);
}

/**
 * The lead (the explanation's headline) and the claims after it, without a first claim that only
 * repeats the lead. A dropped claim's citations go to the lead, so none is lost (AGENTS.md rule 7).
 * Only an exact repeat goes: a near one may say something more.
 */
export function withoutRepeatedLead(
  lead: Claim,
  claims: Claim[],
): { lead: Claim; claims: Claim[] } {
  const [first, ...rest] = claims;
  if (!first || !sameSentence(lead, first)) return { lead, claims };
  const keys = new Set(lead.citations.map(sourceKey));
  return {
    lead: {
      ...lead,
      citations: [
        ...lead.citations,
        ...first.citations.filter((source) => !keys.has(sourceKey(source))),
      ],
    },
    claims: rest,
  };
}

const ORIGINS: S["ProvenanceKind"][] = [
  "document",
  "calculated",
  "estimated",
  "user",
  "unknown",
  "ai_estimate",
  "law",
];

/** The origins of the claims' values, each once, in the legend's order. */
export function originsOf(claims: Claim[]): S["ProvenanceKind"][] {
  const used = new Set(
    claims.flatMap((claim) =>
      claim.parts.flatMap((part) =>
        part.type === "slot" ? [part.provenance] : [],
      ),
    ),
  );
  return ORIGINS.filter((origin) => used.has(origin));
}

// A value needs no space after these, nor before the closing marks.
const OPENS = /[\s([{„“"'‘«]$/u;
const CLOSES = /^[\s.,;:!?)\]}%”"'’»…/\-–—]/u;

/**
 * The parts with a space between a value and the words it touches, where the model wrote none
 * (task 9.4: Sonnet 5.5 leaves the edges of its text parts bare, the Qwen recordings didn't).
 * Punctuation and a case ending such as Finnish ":n" stay on the value; two values that meet get
 * a space between them. Rendering only: the stored claim and its comparisons are unchanged.
 */
export function spacedParts(parts: Claim["parts"]): Claim["parts"] {
  const spaced: Claim["parts"] = [];
  for (const part of parts) {
    const previous = spaced.at(-1);
    if (part.type === "slot") {
      if (previous?.type === "slot") spaced.push({ type: "text", text: " " });
      else if (previous && previous.text && !OPENS.test(previous.text))
        spaced[spaced.length - 1] = { ...previous, text: `${previous.text} ` };
      spaced.push(part);
    } else if (
      previous?.type === "slot" &&
      part.text &&
      !CLOSES.test(part.text)
    ) {
      spaced.push({ ...part, text: ` ${part.text}` });
    } else {
      spaced.push(part);
    }
  }
  return spaced;
}
