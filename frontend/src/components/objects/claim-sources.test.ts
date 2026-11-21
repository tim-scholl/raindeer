import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import type { components } from "@/lib/api/schema";

import {
  numberSources,
  originsOf,
  sameSentence,
  spacedParts,
  withoutRepeatedLead,
} from "./claim-sources";

type S = components["schemas"];
type Claim = S["ClaimView"];

const read = (name: string) =>
  JSON.parse(
    readFileSync(
      join(import.meta.dirname, "../../../../docs/api/examples", name),
      "utf8",
    ),
  ) as S["ExplanationView"];

const ready = read("explanation-ready.json").modes!;
// Recorded on the dev stack: plain language's first sentence is the headline, word for word.
const recorded = read("explanation-recorded.json").modes!;

const text = (value: string): S["TextRun"] => ({ type: "text", text: value });
const slot = (
  name: string,
  ref: string | null = null,
  provenance: S["ProvenanceKind"] = "document",
): S["ResolvedSlot"] => ({
  type: "slot",
  slot: name,
  ref,
  value: { type: "integer", value: 30 },
  unit: null,
  provenance,
});
const section = (id: string, asOf = "2026-09-01"): S["LegalCitationView"] => ({
  type: "section_version",
  citation_id: `c-${id}`,
  section_version_id: id,
  statute_id: "938/2014",
  section_key: id,
  label: `${id} §`,
  heading: null,
  language: "fin",
  as_of: asOf,
});
const claim = (
  parts: Claim["parts"],
  citations: Claim["citations"] = [],
): Claim => ({ kind: "case", parts, citations });

describe("numberSources", () => {
  it("numbers each source once, in the order the claims cite them", () => {
    const decision = { type: "object", object: { type: "decision", id: "d" } };
    const claims = [
      claim([text("A.")], [section("17"), decision as Claim["citations"][0]]),
      claim([text("B.")], [section("34")]),
      // The same section on the same day, and the same object: the numbers they already have.
      claim([text("C.")], [section("17"), decision as Claim["citations"][0]]),
      claim([text("D.")], [{ type: "catalog", entry: "referral.tax" }]),
    ];
    const { sources, marks } = numberSources(claims);
    expect(sources.map((source) => source.type)).toEqual([
      "section_version",
      "object",
      "section_version",
      "catalog",
    ]);
    expect(marks).toEqual([[1, 2], [3], [1, 2], [4]]);
  });

  it("keeps a section cited as in force on another day apart", () => {
    const { sources, marks } = numberSources([
      claim([text("A.")], [section("17", "2026-09-01")]),
      claim([text("B.")], [section("17", "2027-01-01")]),
    ]);
    expect(sources).toHaveLength(2);
    expect(marks).toEqual([[1], [2]]);
  });

  it("gives a claim citing one source twice one mark", () => {
    const { marks } = numberSources([
      claim([text("A.")], [section("17"), section("17")]),
    ]);
    expect(marks).toEqual([[1]]);
  });
});

describe("sameSentence", () => {
  it("holds the recorded headline and plain language's first sentence the same", () => {
    expect(
      sameSentence(recorded.headline, recorded.plain_language.claims[0]),
    ).toBe(true);
  });

  it("ignores spaces, case and the closing full stop", () => {
    expect(
      sameSentence(
        claim([text("Kela  grants "), slot("decision.amount"), text(".")]),
        claim([text("kela grants"), slot("decision.amount")]),
      ),
    ).toBe(true);
  });

  it.each([
    ["other words", claim([text("Kela pays "), slot("decision.amount")])],
    ["another value", claim([text("Kela grants "), slot("decision.period")])],
    [
      "the same value of another object",
      claim([text("Kela grants "), slot("decision.amount", "other")]),
    ],
    [
      "more after it",
      claim([
        text("Kela grants "),
        slot("decision.amount"),
        text(" for a year."),
      ]),
    ],
  ])("tells %s apart", (_, other) => {
    expect(
      sameSentence(
        claim([text("Kela grants "), slot("decision.amount")]),
        other,
      ),
    ).toBe(false);
  });
});

describe("withoutRepeatedLead", () => {
  it("drops a first sentence that repeats the lead, its citations moving to the lead", () => {
    const lead = claim(
      [text("Kela grants "), slot("decision.amount")],
      [section("17")],
    );
    const [first, ...rest] = [
      claim(
        [text("Kela grants "), slot("decision.amount"), text(".")],
        [section("17"), section("34")],
      ),
      claim([text("More.")], [section("22")]),
    ];
    const shown = withoutRepeatedLead(lead, [first, ...rest]);
    expect(shown.claims).toEqual(rest);
    expect(shown.lead.parts).toEqual(lead.parts);
    expect(shown.lead.citations).toEqual([section("17"), section("34")]);
  });

  it("drops the recorded explanation's repeat and leaves its other modes", () => {
    expect(
      withoutRepeatedLead(recorded.headline, recorded.plain_language.claims)
        .claims,
    ).toEqual(recorded.plain_language.claims.slice(1));
    for (const mode of ["easy_language", "legal_detail"] as const)
      expect(
        withoutRepeatedLead(recorded.headline, recorded[mode].claims).claims,
      ).toEqual(recorded[mode].claims);
  });

  it("keeps a first sentence that says something else, and a later repeat", () => {
    const claims = [ready.plain_language.claims[0], ready.headline];
    expect(withoutRepeatedLead(ready.headline, claims)).toEqual({
      lead: ready.headline,
      claims,
    });
  });

  it("keeps an empty mode empty", () => {
    expect(withoutRepeatedLead(ready.headline, [])).toEqual({
      lead: ready.headline,
      claims: [],
    });
  });
});

describe("originsOf", () => {
  it("lists each origin of the claims' values once, in a fixed order", () => {
    expect(
      originsOf([
        claim([slot("a", null, "user"), slot("b", null, "document")]),
        claim([text("No value.")]),
        claim([slot("c", null, "document"), slot("d", null, "calculated")]),
      ]),
    ).toEqual(["document", "calculated", "user"]);
  });
});

describe("spacedParts", () => {
  // The words around each value, as the parts would read; a value as [name].
  const read = (parts: Claim["parts"]) =>
    spacedParts(parts)
      .map((part) => (part.type === "text" ? part.text : `[${part.slot}]`))
      .join("");

  it("puts a space between a value and the words it touches (task 9.4)", () => {
    // As Sonnet 5.5 writes them: no space at the edges of a text part.
    expect(
      read([
        text("Kela granted housing allowance of"),
        slot("decision.amount"),
        text("for the period"),
        slot("decision.period"),
        text("."),
      ]),
    ).toBe(
      "Kela granted housing allowance of [decision.amount] for the period [decision.period].",
    );
  });

  it("adds no second space where the text has one", () => {
    // As the Qwen recordings were written.
    const parts = [
      text("Kela granted housing allowance of "),
      slot("decision.amount"),
      text(" for the period "),
      slot("decision.period"),
      text("."),
    ];
    expect(spacedParts(parts)).toEqual(parts);
  });

  it("keeps punctuation and a Finnish case ending on the value", () => {
    expect(
      read([
        text("Tuki ("),
        slot("decision.amount"),
        text("), ja"),
        slot("deadline.due_date"),
        text(":n jälkeen "),
        slot("x.a"),
        text(", "),
        slot("x.b"),
        text("; "),
        slot("x.c"),
        text("%"),
      ]),
    ).toBe(
      "Tuki ([decision.amount]), ja [deadline.due_date]:n jälkeen [x.a], [x.b]; [x.c]%",
    );
  });

  it("separates two values that meet, and leaves a value alone at the edges", () => {
    expect(read([slot("x.a"), slot("x.b")])).toBe("[x.a] [x.b]");
    expect(read([slot("x.a")])).toBe("[x.a]");
  });

  it("changes no text part in place", () => {
    const first = text("of");
    spacedParts([first, slot("x.a")]);
    expect(first.text).toBe("of");
  });
});
