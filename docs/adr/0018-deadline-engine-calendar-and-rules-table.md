# ADR-0018: Deadline engine — calendar, sourced rules table and appeal deadlines

- Status: Accepted
- Date: 2026-10-16 (accepted 2026-10-16, with the holiday package instead of an own
  calendar; see Amendments)
- Amends: ADR-0008 (deadline lifecycle `missed` → `done`; new system command; reply date on
  submission), the plan's data model (deadlines)

## Context

Phase 4 turns a reviewed decision's sending date, delivery method and appeal instructions into a
deadline, and computes the reply date of a submitted draft. ADR-0006 says dates come only from a
deterministic engine over a sourced table with the Finnish holiday calendar; AGENTS.md rules 1
and 8 say the engine is pure and models never produce a date.

What phase 1–3 left:
- `Deadline` (kind, due date, rule id, rule inputs, source decision) and the user commands
  `track_deadline`, `dismiss_deadline`, `complete_deadline` exist (ADR-0008, 2026-09-30); nothing
  creates a deadline yet. `DeadlineKind` has no kind for a valitus (`AppealType.APPEAL`).
- Decisions become active only through `review_document` (ADR-0016), so the engine never sees an
  unreviewed date. `sent_date` and `delivery_method` may still be missing after the review: the
  golden yleistuki letter has no sending date, the toimeentulotuki letter no delivery method.
- Phase 1 notes ask for a system command that marks deadlines missed and clears the inbox, and
  `drafts.reply_due` waits for "the deadline engine".

Owner decisions (2026-10-16, phase 4 planning):
- Finnish public holiday dates from the maintained `holidays` package (owner, 2026-10-16, at
  acceptance; replaces the earlier choice of an own implementation).
- Legal sources are cited as text in the table (statute number, section, Finlex URL, the date it
  was checked); linking them to corpus section versions comes with phase 5. Showing cited claims
  to users (AGENTS.md rule 7) is phase 7's concern.
- A missing sending date or delivery method gives a conservative estimate, not no deadline.
- Deadlines past their date are marked missed by a daily job; the draft reply date is in scope.
- The owner (phase 4's owner) signs off the rules; a lawyer's review comes before staging
  (implementation plan, risks).

## Decision

**Engine package.** `engines/deadlines/` is pure (no I/O, no clock, no model): today's date is
an argument. Modules: `calendar.py` (holidays and counting), `rules.py` (the sourced table),
`appeal.py` (appeal deadlines), `replies.py` (draft reply dates), `recurrence.py` and
`reminders.py` (ADR-0019). Results carry the rule id and the inputs used, so a deadline shows
"inputs → rule → result".

**Calendar.**
- `finnish_holidays(year)`: the public holiday dates from the `holidays` package
  (`holidays.Finland`, Finnish names), for years 1992–2100 (amended 2026-10-16, task 4.2;
  was 1991); outside that range the function
  refuses (no silent guess). The package is pinned to its minor version, as an upgrade can move a
  date; the 4.2 tests pin the dates for 2026–2030.
- `is_deadline_holiday(day)`: the days on which a deadline can't end, following the act on
  counting statutory periods (laki säädettyjen määräaikain laskemisesta 150/1930): Saturdays,
  Sundays, public holidays, Independence Day, May Day, Christmas Eve and Midsummer Eve. The exact
  list and its source are part of the table's owner review.
  The list is ours, not the package's: Saturdays and Sundays are added, and a test fails if the
  package stops returning any day the list needs (the eves included) or returns one it doesn't.
- `next_business_day(day)` rolls a last day forward past such days. A period counted in days
  starts the day after the event (the day of service isn't counted).

**Rules table.** Python data in `engines/deadlines/rules.py`, not YAML: the engine stays pure, the
table is typed and every change shows in a reviewed diff. One `TABLE_VERSION` (date string);
each rule has an id (`delivery.post`, `delivery.kela.electronic`,
`appeal.kela.toimeentulotuki.reconsideration`, …), its parameters and one or more `LegalSource`s
(statute, section, Finlex URL, checked on). A rule id plus `TABLE_VERSION` is stored on every
deadline; a later table version doesn't change stored deadlines.
- Delivery: the deemed day of service per authority and `DeliveryMethod` (amended 2026-10-16,
  task 4.3; was per method only): Kela post and electronic on the 7th day after sending; for other
  authorities post on the 7th, electronic on the 3rd, in person on the day itself. The deemed day
  isn't rolled forward; only the period's last day is.
- Appeal windows: per authority, benefit and appeal type (e.g. Kela, toimeentulotuki,
  reconsideration: 30 days from service). A combination without a row has no table window.

**Appeal deadline.** `appeal_deadline(decision, today)` for a decision with appeal instructions:
1. Sending date: `sent_date`; if missing, `decision_date` (the earliest it can have been sent),
   with the assumption `sent_date_from_decision_date`.
2. Service date: the delivery rule for `delivery_method`; if missing, the rule with the earliest
   service day, with the assumption `shortest_delivery`.
3. Window: the table's window for the decision. The letter's `period_days` (confirmed by the
   user in the review) is compared: if they differ, the earlier resulting date wins and the
   assumption `letter_period_differs` is recorded; with no table row, the letter's days are used
   (`letter_period_only`).
4. Due date: service date plus the window, rolled forward to the next business day.
5. Kind: `reconsideration_request` or the new `appeal`, from the appeal type.
The result lists its assumptions; a deadline with any assumption is an estimate, and the
`deadline_found` payload carries them so the card can say so. A due date before today gives no
deadline (the result says why). Every input and the table version go into `rule_inputs`.

**Where deadlines are created.** In `review_document`'s transaction, for each letter it
confirms decisions of (also a row superseded at once: an older decision can still be appealed;
amended 2026-10-17, task 4.5: per letter, not per row), through a shared helper in
`commands/_deadlines.py`: a `proposed` deadline and a `deadline_found` finding whose
`related_objects` list the deadline and the letter's confirmed rows (phase 1 notes). One deadline
per decision and kind (partial unique index). No job: the engine is pure and fast, and the card then appears
with the review's result. The deadline's origin is the review's event; its rule is the engine's.

**Missed deadlines.** A daily worker job dispatches the system command `mark_deadlines_missed`
per user that has tracked deadlines due before today (Helsinki): each becomes `missed`, its
scheduled reminders are cancelled and its open inbox findings are dismissed, like `_clear_inbox`.
A proposed deadline past its date stays proposed (the system doesn't decide for the user). The
lifecycle gains `missed` → `done`: `complete_deadline` on a missed deadline records that the user
acted after all.

**Draft reply date.** `advance_draft_status` to `submitted` sets `reply_due` from
`replies.reply_due(draft_type, submitted_on)` when the table has a rule for the type: for
`data_request`, one month (GDPR Art. 12(3)), counted and rolled as task 4.11 sets out from the
cited source. Other types stay empty. No reminder for a reply date in phase 4.

**Tests.** Table-driven cases in `backend/tests/engines/deadlines/cases/*.yaml`, each with its
inputs, the expected date and a one-line derivation; at least 40, covering every delivery method,
every assumption, weekends, each movable and fixed holiday, the eves, and year boundaries. Plus
Hypothesis properties (a due date is never a deadline holiday; a later sending date never gives
an earlier due date; an estimate is never later than the date with the true inputs).

## Consequences

Deadlines are reproducible from `rule_inputs` and the table version. An estimate can only be early,
never late, at the cost of an occasional earlier date than the law gives; the card says it's an
estimate. A table change needs owner sign-off and doesn't move stored deadlines; recomputing old
ones is a later decision. The table cites sources as text until phase 5's corpus exists; the
mapping to section versions is then a task of its own. Creating deadlines in `review_document`
makes that command larger; the helper keeps the rule in one place for later callers (an agent's
proposal, a rule change).

## Alternatives considered

- YAML table loaded at start: editable without code, but I/O near the engine and untyped.
- An own holiday implementation (Easter computus, date ranges for the movable Saturdays): no
  dependency, but code to get right that a maintained package already has (owner, 2026-10-16).
  The package's list still isn't the list of days a deadline can't end on, hence our own layer
  and its tests.
- No deadline when an input is missing: never wrong, but the user gets no warning for a letter
  without a sending date, the case where a warning matters most.
- The letter's `period_days` alone: simplest, but a misread or misprinted number would set the
  date; the table is the source, the letter a cross-check.
- A worker job after the review (as the income cross-check): a lag before the card appears, and
  nothing the job needs that the command lacks.
- Marking proposed deadlines missed too: the system would resolve a deadline the user never saw.

## Amendments

**2026-10-16 — holiday dates from the `holidays` package (owner, at acceptance).** The owner
prefers a maintained package to an own Easter and movable-holiday implementation. The engine
takes the dates from `holidays.Finland` and keeps its own list of days a deadline can't end on
(150/1930), checked against the package by tests. `holidays` is approved as a runtime dependency,
capped at the minor version, added in task 4.2; it does no I/O, so `engines/` stays pure.

**2026-10-16 — supported years from 1992 (owner, task 4.2).** The Almanac Office of the
University of Helsinki and fi.wikipedia both give Ascension Day on the Saturday before
(Easter + 34 days) for 1973–1991 and back on the Thursday from 1992; `holidays.Finland` 0.106 has
it on the Thursday already in 1991 (9 May instead of 4 May). Rather than patch the package for one
year no deadline will need, the calendar supports 1992–2100. Task 4.2 also found that the package
joins two holidays on one day into one name (`"Helatorstai; Vappu"`, 1 May 2008); the calendar
splits them before matching its list, and a test checks every year of the range. On "it does no
I/O" above: the package reads only its own bundled files, its version from package metadata at
import and its Finnish translation catalogue (`locale/fi/LC_MESSAGES/FI.mo`) once per year built
(cached); no network, environment or clock. Owner to confirm this reading of rule 8.

**2026-10-16 — delivery per authority; appeal windows as the acts give them (owner, task 4.3).**
Reading the sources in task 4.3 found two differences from the draft table:
- Kela's act (laki Kansaneläkelaitoksesta 731/2001 § 20 a) deems a benefit decision served on the
  7th day after sending, by post and, departing from 13/2003 § 19, electronically too. Delivery
  rules are therefore keyed by authority and method: Kela's own rules (`delivery.kela.post`,
  `delivery.kela.electronic`) and general ones for any authority without its own
  (`delivery.post`: hallintolaki 434/2003 § 59, 7th day; `delivery.electronic`: 13/2003 § 19, 3rd
  day; `delivery.in_person`: 434/2003 § 60, the day itself). A missing method takes the earliest
  rule of the decision's authority; handing over stays a candidate for Kela (owner), so it's the
  same day for every authority. Aleksi's revised housing allowance (electronic, sent 16.9.2026) is
  due 23.10.2026, as the product concept has it, not 19.10.
- Housing allowance and yleistuki decisions are appealed (valitus) to the social security appeals
  board through Kela (938/2014 §§ 34–35, 48/2026 §§ 35–36); only toimeentulotuki gets a
  reconsideration (1412/1997 § 24, 434/2003 § 49 c). 30 days from service each. The table has a
  row per appeal the act gives; the synthetic golden letters, which name a reconsideration for
  housing allowance and yleistuki, get no row and use their own days (`appeal.letter_period`,
  assumption `letter_period_only`: same dates, marked as estimates) until the letters are fixed
  (owner: the table follows the acts; the fix is parked in `STATUS.md` for the test documents'
  owner).

A deadline's `rule_id` is its window's rule (a table row or `appeal.letter_period`); the delivery
rule id, the values used and `TABLE_VERSION` go into `rule_inputs`. A `NoDeadline` gives its
reason: no appeal instructions, no date, past due, or a period ending outside the calendar's years.
Correcting the Consequences' "an estimate can only be early": that holds for a missing date or
method and wherever a table row caps the letter's period; without a row the letter's days are
trusted, and a letter overstating them gives a later date.

**2026-10-17 — one deadline per letter; assumptions stored with the inputs (owner, task 4.5).**
Intake stores one decision per period row of a letter (ADR-0016), and Aleksi's golden revised
housing allowance letter has two rows: a deadline per row would give two deadlines and two cards
with the same date for one letter. The review proposes one deadline per letter instead: each
confirmed row's date is computed, the earliest wins (rows differ only where the user corrected
one), and on a tie the row in force last (the latest-starting period) is `source_decision_id`.
The card's `related_objects` list the deadline and every confirmed row of the letter; the
decision view shows a deadline sourced from any row of the same letter. The engine also puts the
assumptions into `rule_inputs` (`"assumptions"`), so a stored deadline says it is an estimate
without its card and without a new column; the views read them from there. A deadline's
provenance shows its rule id, table version and inputs, and its source decision. When any row's
date has passed, the letter gets no deadline (a later row's date would be late for it; agent,
after review, for owner review).

**2026-11-03 — the golden letters name the acts' appeal route (task 7.5).** The housing allowance
and yleistuki letters now name a valitus to the appeals board, sent to Kela, so their deadlines
come from `appeal.kela.housing_allowance.appeal` and `appeal.kela.yleistuki.appeal` with the same
dates: the housing allowance ones exact, yleistuki's still an estimate for its missing sending
date. `appeal.letter_period` stays for letters that name a route the act doesn't give.
