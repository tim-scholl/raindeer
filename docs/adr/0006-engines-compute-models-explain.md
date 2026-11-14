# ADR-0006: Engines compute, models extract, explain and draft

- Status: Accepted
- Date: 2026-09-25

## Context

In this domain the worst failure is a confidently wrong euro amount or deadline. Language models
are good at reading documents and explaining in plain language, and unreliable at arithmetic,
date rules and legal parameters.

## Decision

- Amounts, eligibility and dates come only from deterministic engines: the rules engine
  (versioned parameters with effective dates and Finlex citations) and the deadline engine
  (delivery rules and appeal windows in a sourced table, Finnish holiday calendar).
- Models fill validated schemas (extraction), explain, and draft text inside controlled templates.
- A model-written number is never stored or shown. The verifier rejects answers containing
  numbers that don't match engine output or the parameter table.
- Engines are pure functions over domain objects, tested with tables of cases.
- Legal rules and benefit parameters need owner review against their source before use.

## Consequences

More upfront work encoding rules, but every number is traceable, testable and explainable
("inputs → rule → result"). The rules-engine framework (OpenFisca vs. plain Python) is decided
in a time-boxed spike in phase 6.

## Alternatives considered

- Letting models compute with retrieved rules as context: faster to build, not trustworthy
  enough for benefit amounts and legal deadlines.

## Amendments

**2026-11-14 — One exception: AI estimates in the What if assistant (owner).** "A model-written
number is never stored or shown" has one exception, in ADR-0033: where no engine covers an
amount, the What if assistant's model may compute it as a structured estimate, recomputed by
code and by a second model, labelled as an AI estimate and stored only in the chat message.
Dates, deadlines and everything an engine computes stay with the engines.
