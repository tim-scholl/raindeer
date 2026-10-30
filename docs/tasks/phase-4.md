# Phase 4 — Deadline engine

Goal: a reviewed decision gets its appeal deadline from a pure engine (deemed service per delivery
channel, appeal window per decision type, Finnish holidays), sourced in a table the owner signs
off; the user tracks it, adds recurring obligations, and gets reminders in the app and by email
(Mailpit) at 14, 7, 3 and 1 days. Deadlines past their date are marked missed; a submitted data
request gets its reply date.
Spec: `docs/implementation-plan.md` → Phase 4, Data model v1 (deadlines, obligations,
notifications), Command layer, Three flows (reminders); `docs/product-concept.md` → User flow
(first Now view: "Deadline found"), Object model, Backend and orchestration.
Decisions: ADR-0005, ADR-0006, ADR-0008, ADR-0010, ADR-0011, ADR-0016, ADR-0018 (engine,
calendar, rules table, appeal deadlines), ADR-0019 (obligations, reminders, email).
Branch: `phase-4/deadline-engine`, from `main` after the phase 3 merge (PR #5). One developer
(Parke, the phase's owner): one branch for the phase, `STATUS.md` updated on it, `/end-session`
unchanged.

Phase done when:
- [x] At least 40 table-driven deadline cases pass (`backend/tests/engines/deadlines/cases/`),
  covering every delivery method, every estimate assumption, weekends, each fixed and movable
  holiday, Christmas and Midsummer Eve, and year boundaries; each case states its derivation —
  45 cases in six files, coverage checked from the results (`test_deadlines_cases.py`, task 4.3)
- [x] Each golden Kela decision, reviewed through `review_document`, gets one proposed deadline
  and one `deadline_found` card with the date the signed-off table gives; the yleistuki and
  toimeentulotuki letters as estimates naming their assumptions, and the housing allowance
  letters too (`letter_period_only`) while the test letters name a reconsideration (task 4.3
  notes; integration test on the recorded phase 3 fixtures) —
  `test_a_reviewed_golden_kela_decision_gets_its_deadline` (`test_phase4_flow.py`, the five
  letters) checks each date and its assumptions against the test's own list and against
  `cases/golden.yaml`; the table (`TABLE_VERSION` "2026-10-17") signed off unchanged 2026-10-17
- [x] A tracked deadline and an active obligation get in-app and email reminders at 14, 7, 3 and
  1 days at 09:00 Helsinki; the emails arrive in Mailpit, in CI too, and hold no authority,
  benefit, amount or name; dismissing or completing cancels the rest (integration test with an
  injected clock) — `test_phase4_flow` passes locally against Mailpit (the yleistuki deadline
  and the income report get all four in both channels, the report's across the end of summer
  time; completing the revised letter's deadline cancels its 3- and 1-day reminders; each email
  is the Finnish template's text, with no authority, benefit, name or amount, in any case);
  dismissing is `test_commands_reminders.py` (dismiss and complete, task 4.6); in CI too:
  run 39053968395 on `9047162` passed its 7 tests with the Mailpit service (2026-10-17)
- [x] A tracked deadline past its date becomes `missed` and leaves the inbox; a user can still
  complete it (tests) — `test_phase4_flow` (the yleistuki deadline: still open until midnight in
  Helsinki on its due date, missed after it, gone from Now's count and reminders, then completed), and task 4.10's
  command and job tests
- [x] A `data_request` draft moved to `submitted` gets its `reply_due` from the table (tests) —
  `test_deadlines_replies.py`, `test_commands_drafts.py` and the timeline and Now query tests
  (task 4.11)
- [x] No model call anywhere in the deadline path; `engines/` is pure (an import test from 4.2:
  no database, HTTP, model client or clock) and every write goes through a command (tests) —
  `test_engines_pure.py`; nothing in the review's deadline step, the reminder and daily jobs
  imports the model client; in `test_phase4_flow` only intake gets model answers and every step
  writes exactly the expected command events with their actors
- [x] The rules table (delivery, appeal windows, deadline holidays, reply dates) with its sources
  and the email texts are signed off by the owner under "Needs owner review" in `STATUS.md` —
  signed off 2026-10-17, all approved as written, with the agent's choices in 4.5, 4.7 and 4.9
- [x] ADR-0018 and ADR-0019 accepted by the owner (2026-10-16; ADR-0018 with the `holidays`
  package for the dates)
- [x] `just lint test` and CI green; mypy strict covers `raindeer.notifications.*`; owner ran
  `just migrate` (migration 0006) — `just lint test` green (3837 backend, task 4.12); mypy strict
  lists `raindeer.notifications.*` (`backend/pyproject.toml`); migration 0006 run 2026-10-26 (with 0007);
  CI run 39053968395 on `9047162`: `backend` (3818 passed, 19 skipped: the `keycloak`-marked
  tests and the storage and auth tests that need local services, as before) and `frontend` green

Who runs what: no task needs the models. 4.8 and 4.12 need the dev stack (`just up`: Keycloak,
Mailpit); 4.8 needs the owner to re-import the realm and set the notifier secret. The owner signs
off the legal rules (4.2, 4.3, 4.11) before the phase closes; a lawyer's review comes before
staging (implementation plan, risks), not in this phase.

Not in this phase:
- obligations derived from decisions, employment services letters or life events, and
  `confirm_life_event` → phase 6 (with the rules engine);
- mapping the table's text sources to corpus section versions → phase 5; showing cited claims to
  users (AGENTS.md rule 7) → phase 7;
- recomputing stored deadlines after a table change; a "rule change" finding for them → later
  (ADR-0018);
- SMS and push reminders, a real email provider with TLS and authentication → staging / phase 9;
- reminders for draft reply dates; per-occurrence completion of obligations → later;
- frontend screens and i18n strings for the new finding fields and reminders → phase 8;
- the parked agent-proposal items (duplicate proposals to track one deadline) → phase 7.

Order: 4.1 and 4.2 in parallel → 4.3 (needs 4.2), 4.4 and 4.8 (need 4.1) → 4.5 and 4.11 (need
4.3) → 4.6 (needs 4.4, 4.5) → 4.7 → 4.9 (needs 4.6, 4.7, 4.8) → 4.10 → 4.12.
One developer works them in this order on one branch; "Parallel: yes" marks tasks whose
contracts are fixed by 4.1 and that touch disjoint files, if a second worktree is ever used.

---

## 4.1 Domain and schema changes for deadlines, obligations and reminders
Status: done (owner ran `just migrate`, 0006, 2026-10-26)
Depends on: phase 3 merged; owner: ADR-0018 and ADR-0019 accepted (done 2026-10-16)
Suggested model: opus high

- Domain: `DeadlineKind.APPEAL`; `DeadlineAssumption` enum (`sent_date_from_decision_date`,
  `shortest_delivery`, `letter_period_differs`, `letter_period_only`) and an `assumptions` tuple
  on `DeadlineFoundPayload`; deadline lifecycle `missed` → `done` (pair tests updated);
  `Notification.lead_days` (0–14); `email_reminders` preference on the user model.
- Recurrence validation in the domain: the restricted RRULE grammar of ADR-0019 as a
  constrained string type on `Obligation.recurrence` (pure parsing of the key/value grammar, no
  dateutil here), plus `dtstart` for the first due date.
- Migration 0006: partial unique index on deadlines `(user_id, source_decision_id, kind)` where
  the decision is set; notifications `lead_days` and unique `(user_id, object_type, object_id,
  channel, send_at)`, index `(status, send_at)` for the scan; obligations `dtstart`;
  `users.email_reminders` (NULL on a tombstone, like the other preferences). Repositories,
  export bundle (`schema_version` "3") and views follow.
- `update_preferences` accepts `email_reminders`.

Files: `backend/src/raindeer/domain/**`, `backend/src/raindeer/db/**` (migration
`0006_deadlines.py`), `backend/src/raindeer/commands/update_preferences.py`,
`backend/src/raindeer/queries/**`, `backend/openapi.json`, tests

Done when:
- [x] Lifecycle pair tests include `missed` → `done`; the RRULE type accepts the ADR's subset and
  refuses `COUNT`, `UNTIL`, times, `FREQ=DAILY` and unknown keys (table of cases)
- [x] Migration 0006 up, down and up on a fresh database; the metadata-driven export and deletion
  tests cover the new columns without being listed
- [x] A second deadline of the same kind for one decision, and a duplicate notification, are
  refused by the database (tests)
- [x] `just lint test` green; `backend/openapi.json` regenerated; owner ran `just migrate` (0006,
  2026-10-26, with 0007)

Notes:
- Owner-approved assumptions (2026-10-16, planning of this task):
  - RRULE grammar (`domain/recurrence.py`): `FREQ=WEEKLY|MONTHLY` required; `INTERVAL` 1–12
    without a sign or leading zero; `BYDAY` weekly only, a comma list of `MO`…`SU` without
    ordinals; `BYMONTHDAY` monthly only, a comma list of 1–28 or -1; no duplicate keys or values;
    uppercase only; key order free; the text is stored as written. `parse_recurrence` returns a
    `RecurrenceRule` for the engine (4.4).
  - `Obligation`: a monthly rule without `BYMONTHDAY` needs `dtstart` on day 1–28 (dateutil
    would skip months without that day). That `dtstart` is an occurrence of the rule is checked
    by 4.4/4.7, not here.
  - `register_user` always sets `email_reminders` on; only `update_preferences` changes it.
  - `Notification.lead_days` 0–14 is checked in the domain only (no database CHECK, like the
    other columns).
  - Migration 0006 backfills: `notifications.lead_days` 0, `obligations.dtstart` from `next_due`
    or the Helsinki date of `created_at`, `users.email_reminders` true except on tombstones.
    Nothing created obligations or notifications before; the users backfill is tested.
- Tests changed because the behaviour changed: `complete_deadline` on a missed deadline now
  succeeds (`test_commands_deadlines.py`) and the timeline offers it (`test_queries_timeline.py`);
  the decision view test seeded two deadlines of the same kind on one decision and now uses
  three kinds (`test_queries_documents.py`).
- Export `schema_version` "3": `user.email_reminders`, `obligations[].dtstart`,
  `notifications[].lead_days`, `deadline_found` `assumptions`.
- For 4.6 and 4.9: the notifications unique key includes cancelled rows, so scheduling the same
  object, channel and time again must skip on conflict (or reuse the row), not insert.
- Reviewer: nothing blocking; the empty Notes and the untested backfill fixed; nits left (the
  recurrence is parsed twice on `Obligation`; `ExportedUser` lists its fields by hand).

---

## 4.2 Finnish calendar and period counting
Status: done
Depends on: owner: ADR-0018 accepted, `holidays` approved (both done 2026-10-16); no shared files
with 4.1 except `backend/pyproject.toml` and `uv.lock`
Suggested model: opus high
Parallel: yes (with 4.1, then 4.4 and 4.8)

- Tests first. `engines/deadlines/calendar.py`: `finnish_holidays(year)` for 1992–2100 (owner, 2026-10-16; was 1991) from
  `holidays.Finland` (ADR-0018 amendment), refusing other years; `holidays` added as a runtime
  dependency, capped at the minor version; `is_deadline_holiday(day)` with the list of
  ADR-0018 (Saturdays, Sundays, public holidays, Independence Day, May Day, Christmas Eve,
  Midsummer Eve); `next_business_day(day)`; `add_days(day, n)` that doesn't count the start day.
- Sources as `LegalSource` text (statute, section, Finlex URL, checked on) for the day list and
  the counting rule; the exact day list read from 150/1930 on Finlex and recorded in Notes.
- The package's dates checked against an independent published list for 2026–2030 (named in
  Notes) and written out in the test, so an upgrade that moves a date fails; a test that the
  package returns every day the 150/1930 list needs (the eves included) and nothing outside it.
  Hypothesis: `next_business_day` is never a deadline holiday and never earlier than its input.
- A purity test for `raindeer.engines.*`: imports only the standard library, `raindeer.domain`,
  pydantic, `holidays` and (from 4.4) `dateutil`; no `date.today()`, `datetime.now()` or `time` calls
  (AGENTS.md rule 8).

Files: `backend/src/raindeer/engines/deadlines/calendar.py`,
`backend/src/raindeer/engines/deadlines/sources.py`, `backend/tests/engines/deadlines/**`,
`backend/tests/engines/test_engines_pure.py`, `backend/pyproject.toml`, `backend/uv.lock`

Done when:
- [x] Holiday dates for 2026–2030 match the named published list (test with the list written out)
- [x] Rolling tests: each holiday and eve, a Saturday, a Sunday, a holiday followed by a weekend,
  Christmas to New Year across the year boundary
- [x] Hypothesis properties above pass; a year outside 1992–2100 raises
- [x] The purity test passes and fails on a hand mutation (an engine importing `raindeer.db`)
- [x] The day list, the counting rule and their sources are listed under "Needs owner review"
- [x] `just lint test` green

Notes:
- Sources (read 2026-10-16): 150/1930 on Finlex (https://www.finlex.fi/fi/laki/ajantasa/1930/19300150;
  the new finlex.fi pages render the text with JavaScript, so it was read from the page source).
  § 2: "Jos ajanmääräyksenä on jokin määrä päiviä nimitetyn päivän jälkeen, niin tätä päivää ei
  lueta määräaikaan." § 5 (as amended by 358/1966): "Kun määräpäivä tai määräajan viimeinen päivä
  on pyhäpäivä, itsenäisyyspäivä, vapunpäivä, joulu- tai juhannusaatto tahi arkilauantai, saa
  tehtävän toimittaa ensimmäisenä arkipäivänä sen jälkeen." Both quoted in `sources.py`.
- The day list: "pyhäpäivä" isn't defined in 150/1930. The Almanac Office of the University of
  Helsinki (almanakka.helsinki.fi, "Liputus- ja juhlapäivät") gives pyhäpäivät as the church
  holidays under the church act (kirkkolaki) plus Sundays: uudenvuodenpäivä, loppiainen,
  pitkäperjantai, pääsiäispäivä, toinen pääsiäispäivä, helatorstai, helluntai, juhannuspäivä,
  pyhäinpäivä, joulupäivä, tapaninpäivä. With § 5's own days (itsenäisyyspäivä, vappu,
  juhannusaatto, jouluaatto) that is the engine's 15 names, plus Saturdays and Sundays. Not on the
  list: Easter Saturday (a Saturday anyway), May Day Eve, New Year's Eve, flag days. The church
  act's section wasn't read on Finlex (inference from the Almanac Office's summary).
- Independent list for 2026–2030: timeanddate.no, "Merkedager i Finland" 2026–2030 (public
  holidays, the de facto holidays Midsummer Eve and Christmas Eve, Easter Day and Whit Sunday),
  cross-checked with the Nager.Date public holiday API for FI. Both match `holidays.Finland` 0.106
  on every date; the dates are written out in `test_deadlines_calendar.py`.
- Supported years 1992–2100 instead of 1991–2100 (owner, 2026-10-16; ADR-0018 amendment): the
  Almanac Office and fi.wikipedia put Ascension Day 1973–1991 on the Saturday before; the package
  has 1991 on the Thursday.
- Found by the per-year test: the package joins two holidays on one day into one name
  (`"Helatorstai; Vappu"`, Thursday 1 May 2008, the only such day in 1992–2100). Matched by name,
  that day would have counted as a business day; `holiday_names` splits the name first.
- `is_deadline_holiday` looks the year up before checking the weekday, so a weekend outside the
  range raises too. `add_days` refuses a negative count (4.4 counts reminders backwards itself);
  `next_business_day` returns the day itself when a deadline can end on it.
- `holidays` 0.106: typed (`py.typed`), but `Finland.__init__` has no annotations, hence one
  `type: ignore[no-untyped-call]`. Not strictly "no I/O" (reviewer): it reads its own bundled files,
  its version from package metadata at import (which loads `socket`; no connection is made) and
  the `FI.mo` translation catalogue once per year built (`@cache`d); no network, environment or
  clock. Recorded in the ADR-0018 amendment for the owner. The runtime purity check lists `http.client`,
  `urllib.request`, `httpx` and the other layers, not `socket`. It depends on `python-dateutil`,
  already in the lock.
- Purity: `tests/engines/test_engines_pure.py` (allowlist with `holidays` and `dateutil`, no `time`,
  `secrets` or `threading`; no `today()`, `now()`, `utcnow()`, `fromtimestamp()` calls; a fresh
  interpreter imports every engine and checks no other layer or HTTP client is loaded).
  `tests/domain/test_domain_purity.py` now checks `domain/` only (deviation: not in the task's
  files; its allowlist would otherwise have to admit `holidays` for `domain/` too). Hand mutation
  (2026-10-16): `import raindeer.db` and `date.today()` appended to `calendar.py` failed both the
  AST and the runtime test; reverted.

---

## 4.3 Delivery and appeal rules table, appeal deadlines and the 40 cases
Status: done
Depends on: 4.2
Suggested model: opus xhigh

- Tests first: the YAML case files in `backend/tests/engines/deadlines/cases/` (inputs, expected
  due date, kind, rule ids, assumptions, a one-line derivation) and their runner.
- `engines/deadlines/rules.py`: `TABLE_VERSION`, delivery rules per authority and
  `DeliveryMethod` (was per method; ADR-0018 amendment, notes), appeal windows per (authority,
  benefit, appeal type) for Kela housing allowance, yleistuki and toimeentulotuki, each with its `LegalSource`, read from Finlex and Kela's
  published appeal instructions, the check date recorded.
- `engines/deadlines/appeal.py`: `appeal_deadline(decision, today) -> AppealDeadline |
  NoDeadline` as ADR-0018 steps 1–5: conservative sending date and delivery, table window against
  the letter's days, roll-forward, kind, assumptions, `rule_inputs` (every input, table version).
  A due date before `today`, a decision without appeal instructions or without any date gives
  `NoDeadline` with a reason code.
- Hypothesis: a later sending date never gives an earlier due date; an estimate is never later
  than the due date with any filled-in value for the missing input; the due date is never a
  deadline holiday.

Files: `backend/src/raindeer/engines/deadlines/{rules,appeal}.py`,
`backend/tests/engines/deadlines/**`

Done when:
- [x] At least 40 cases pass (with 4.2's), covering every delivery method, each assumption,
  weekends, each fixed and movable holiday, the eves, a service day on a holiday (not rolled),
  and periods crossing the year end (e.g. a letter posted in late November or December) — 45
  cases in `cases/*.yaml`; the coverage is checked from the results
  (`test_deadlines_cases.py`)
- [x] The five golden Kela decisions are cases of their own, with the dates the table gives
  (Aleksi's housing allowance revision: electronic on 16.9.2026 → served 23.9. (Kela's 7th day;
  the draft had 19.9.) → 23.10.2026; Sanna's: post on 4.9. → 11.9. → Sunday 11.10. → 12.10.2026;
  Mikael's: post on 12.6. → 19.6. → Sunday 19.7. → 20.7.2026; Aleksi's yleistuki: no sending date,
  decided 8.5. → estimate 15.6.2026; Jari's: no delivery method, sent 29.9. → estimate
  29.10.2026), confirmed by the owner's sign-off of the table (2026-10-17). The three housing allowance
  letters and the yleistuki letter are `letter_period_only` estimates while the letters name a
  reconsideration (notes)
- [x] Property tests above pass (plus: any decision gives a result, never an error)
- [x] The table (rules, values, sources, check dates) is listed under "Needs owner review"; the
  product concept's "23 October" for Aleksi is right after all: Kela's electronic decisions are
  served on the 7th day (planning had it as assuming post)
- [x] `just lint test` green (3348 backend)

Notes:
- Owner decisions (2026-10-16, planning of this task), after the sources were read:
  - Delivery rules per authority and method (ADR-0018 amendment): Kela's act (731/2001 § 20 a)
    deems a decision served on the 7th day by post and, departing from 13/2003 § 19, electronically
    too. General rules for other authorities: post 7 (434/2003 § 59), electronic 3 (13/2003 § 19),
    handed over 0 (434/2003 § 60(2)).
  - The table follows the acts: housing allowance and yleistuki are a valitus (938/2014
    §§ 34–35, 48/2026 §§ 35–36), toimeentulotuki a reconsideration (1412/1997 § 24, 434/2003
    § 49 c), 30 days each. The golden letters (3.3) name a reconsideration for housing allowance
    and yleistuki, so they get no row: same dates, as estimates. Fixing the letters isn't phase 4's (owner: the test documents
    belong to another developer); recorded under "Later / parked ideas" in `STATUS.md`.
  - Handing over stays a candidate for a missing method for Kela too (Jari: 29.10., not 5.11.).
- Sources: read 2026-10-16 from the consolidated texts on finlex.fi. The pages render with React
  server components; the section texts were taken from the page source (the 4.2 notes). Kela's
  pages agree (37 days from posting or sending the electronic decision). 731/2001 § 20 a(2) still
  refers to 13/2003 § 19(2); the 3rd-day rule it sets aside is now § 19(3). Changes in force
  1.1.2027 in the acts read don't touch the cited sections; HE 67/2026 (Kela procedures from
  1.1.2027) wasn't read. Rows have no effective dates.
- `sources.py` changed too (not in Files): the legal sources stay together with 4.2's.
- Engine: `rule_id` is the window's rule (a row or `appeal.letter_period`), `delivery_rule_id` and
  the intermediate values (`sent_on`, `served_on`, `period_days`, `last_day`) are on the result;
  `rule_inputs` holds every input as given (nulls kept), the values used, the delivery rule id and
  `TABLE_VERSION`, not `today` (it decides only whether there is a deadline). `NoDeadline` reasons:
  `no_appeal_instructions`, `no_date`, `past_due` (with the date it had), `outside_calendar` (a
  last day outside 1992–2100, so the calendar never raises). A due date on today is a deadline.
  A sending date before the decision date is used as given (earlier, so never late).
- Cases: 45 in six files (golden, delivery, assumptions, holidays, year end, no deadline). A case
  is in force when it has an authority, a benefit and a decision date, else proposed; `today`
  defaults to the decision date. The derivations were computed in a scratch script on 4.2's
  calendar, then checked by hand. Each case also asserts the service day.
- Hand mutations (2026-10-16), each failed tests, then reverted: Kela electronic on the 3rd day
  (11 failed), the longer period wins (5), the service day rolled (9), a due date on today past
  (1), the start day counted (30).
- An estimate is early only where the engine chose the stand-in: a missing date or method, or a
  letter's period capped by a table row. Without a row the letter's days are trusted (reviewer;
  ADR-0018 amendment corrects its Consequences line). Dates or days past `date.max` give
  `outside_calendar` instead of an `OverflowError` (the domain bounds neither).
- Reviewer: nothing blocking; recomputed all 45 cases independently. Fixed: the "never late"
  wording, the overflow, the never-an-error property now varies authority, benefit and every date,
  the board's name in 938/2014 § 34 noted, ADR wording.
- For 4.5: store `rule_id`, `rule_inputs` and the assumptions (`DeadlineFoundPayload`); a
  `NoDeadline` creates nothing. Only decisions in force reach the engine there, so authority and
  benefit are set.

---

## 4.4 Recurrence and reminder schedule engines
Status: done
Depends on: 4.1; owner: `python-dateutil` approved as a direct runtime dependency (ADR-0019; done
2026-10-16)
Suggested model: sonnet high
Parallel: yes (with 4.2, 4.8)

- Tests first. `engines/deadlines/recurrence.py` over `dateutil.rrule`: `next_occurrence(rule,
  dtstart, after)` and `occurrences(rule, dtstart, between)` as dates, for the ADR-0019 subset
  only; month ends with `BYMONTHDAY=-1`.
- `engines/deadlines/reminders.py`: `reminder_times(due_date, now)` → (lead days, send time in
  UTC) for 14, 7, 3, 1 days at 09:00 Europe/Helsinki, skipping times already past; DST changes
  covered.
- `python-dateutil` and `types-python-dateutil` added, capped at the minor version.

Files: `backend/src/raindeer/engines/deadlines/{recurrence,reminders}.py`,
`backend/pyproject.toml`, `backend/uv.lock`, `backend/tests/engines/deadlines/**`

Done when:
- [x] Recurrence table tests: weekly with `BYDAY`, every second week, monthly on the 15th, monthly
  on the last day across February and a leap year, the first occurrence on `dtstart` itself
- [x] Reminder tests: all four times for a far due date, only those not yet past close to it,
  none when the 1-day reminder has passed, correct UTC across the March and October clock
  changes
- [x] `just lint test` green

Notes:
- Recurrence takes the parsed `RecurrenceRule` (`domain.recurrence`) and builds the `rrule` field
  by field (no `rrulestr`), weeks from Monday (`wkst=MO`). `next_occurrence` is strictly after
  `after`, as dateutil's `after(inc=False)`: the first occurrence is `next_occurrence(rule,
  dtstart, dtstart - 1 day)`. `occurrences` includes both ends of `between`. A `dtstart` off the
  rule isn't an occurrence (first is the next matching day); `INTERVAL` counts from `dtstart`'s
  week or month. A bare `FREQ=MONTHLY` from after the 28th is refused, as the `Obligation` model
  does (dateutil would skip the months without that day).
- Reminders: `reminder_times(due_date, now)` → `Reminder(lead_days, send_at)` in UTC, earliest
  first; a time equal to `now` is kept, a naive `now` refused. 2026 clock changes tested on both
  change days (29 March, 25 October).
- `zoneinfo` added to the engine purity allowlist (owner, 2026-10-17): tz data, no clock.
  `python-dateutil>=2.9.0.post0,<2.10`, `types-python-dateutil>=2.9.0.20260807,<2.10`.
- Reviewer: flagged bare MONTHLY after the 28th as blocking (already refused by the domain model
  since 4.1; now in the engine too, with tests); added a case that pins the Monday week start;
  replaced a reminder case that didn't test the Helsinki/UTC hour. Noted: `ZoneInfo` needs system
  tz data (`tzdata` is locked for Windows only) — a slim worker image must have it (parked).
- For 4.7: a first due date off the rule gives a `next_due` other than the date typed; the
  command should refuse it or show it.

---

## 4.5 Propose appeal deadlines on decision review
Status: done
Depends on: 4.3
Suggested model: opus high

- Tests first. Helper `_deadlines.propose_for_decisions(ctx, decisions)`: runs
  `appeal_deadline` for each decision `review_document` confirms (including one superseded at
  once), creates a `proposed` deadline (rule id, rule inputs, source decision) and a
  `deadline_found` finding (`attention`; payload with due date, source decision, assumptions;
  `related_objects` the deadline and the decision). `NoDeadline` creates nothing; its reason is
  logged as a code only.
- `review_document` calls it after settling revisions; its result lists the new objects.
- The Now card and `/v1/decisions/{id}` show the deadline and its assumptions (estimate or not);
  `/v1/provenance/deadline/{id}` shows rule id, table version and inputs.

Files: `backend/src/raindeer/commands/{_deadlines,review_document}.py`,
`backend/src/raindeer/queries/{now,decisions,provenance,_items}.py`, `backend/openapi.json`, tests

Done when:
- [x] A reviewed golden decision gets exactly one proposed deadline and one card; reviewing is
  idempotent (replay creates nothing new); a dismissed decision gets none (tests) — one per
  letter (notes); `test_commands_propose_deadlines.py`, the five golden letters with 4.3's dates
- [x] A decision whose due date has passed gets no deadline; an estimate's card lists its
  assumptions (tests)
- [x] `track_deadline` on the new deadline clears the card as in phase 1 (test; also through
  `/v1/now` in `test_queries_now.py`)
- [x] `just lint test` green (3601 backend); `backend/openapi.json` regenerated

Notes:
- Owner decisions (2026-10-17, planning of this task):
  - One deadline per letter, not per decision row (ADR-0018 amendment): Aleksi's golden revised
    housing allowance letter has two period rows, which would give two deadlines and two cards
    with one date. Each confirmed row's date is computed, the earliest wins; on a tie the row in
    force last (latest period start; a row without a period last) is `source_decision_id`. The
    card's `related_objects` list the deadline and every confirmed row of the letter (a
    dismissed row isn't on it). `/v1/decisions/{id}` shows a deadline sourced from any row of
    the same document.
  - The engine puts the assumptions into `rule_inputs` (`"assumptions"`), so the views read them
    from the deadline (`DeadlineEntry.assumptions` in the decision view, timeline and Now); no
    column. `appeal.py` changed (not in Files).
- Reviewer's should-fix, decided by the agent (Needs owner review): when any row of a letter is
  `past_due`, the letter gets no deadline (another row's later date would be late for it).
  Before, the past row was skipped. Rows differ only where the user corrected one.
- `NoDeadline` is logged as `deadline_not_proposed` with the reason code only (test asserts the
  whole log entry). Only `past_due` and `no_appeal_instructions` can reach it from a review: a
  decision in force has a decision date, and `outside_calendar` needs dates the extraction
  refuses.
- Provenance of a deadline: `source_object` is its source decision; `rule` gives `rule_id`,
  `table_version` (None for a deadline made without the table) and the inputs. View schemas
  must be typed (`test_no_view_schema_accepts_untyped_values`), so inputs are `str | int |
  list[str] | None` and a stored input of another shape isn't shown. An unknown stored
  assumption is skipped rather than failing the views.
- Tests changed because the behaviour changed: the two-period review test and the phase 3 flow
  now see a `deadline_found` card (the flow: Aleksi's revision due 23.10.2026; the yleistuki
  letter's date had passed at the review); the decision view test's "other" decision moved to
  another document; provenance and timeline dicts gained `rule` and `assumptions`.
- Hand mutations (2026-10-17), each failed tests, then reverted: the past-due guard removed and
  the tie-break reversed (4 failed).
- Left as is: the decision view lists every decision to find one document's rows (a
  `list_for_document` repository method would be tidier; reviewer nit).
- For 4.6: `track_deadline` on these deadlines is where reminders get scheduled; `ctx.today` is
  the Helsinki date the engine got.

---

## 4.6 Schedule and cancel reminders for deadlines
Status: done
Depends on: 4.4, 4.5
Suggested model: sonnet high

- Tests first. `commands/_reminders.py`: `schedule(ctx, object_ref, due_date)` creates the
  `in_app` and `email` notifications for each remaining lead time (idempotent by the unique key);
  `cancel(ctx, object_ref)` cancels the object's scheduled ones.
- `track_deadline` schedules; `dismiss_deadline` and `complete_deadline` cancel (phase 1 note).
- Timeline and the deadline in `/v1/now` show the next reminder date.

Files: `backend/src/raindeer/commands/{_reminders,_deadlines}.py`,
`backend/src/raindeer/queries/**`, tests

Done when:
- [x] Tracking 30 days ahead creates 8 notifications (4 lead times × 2 channels); tracking 5 days
  ahead creates 4; dismissing or completing cancels every scheduled one and leaves sent ones
  (tests) — `test_commands_reminders.py`: `test_tracking_schedules_the_reminders_still_ahead`
  (exact times, across the 25 October clock change), `test_resolving_cancels_the_reminders_not_yet_sent`
- [x] An agent's proposal to track schedules nothing until the user accepts it (test) —
  `test_an_agents_proposal_to_track_schedules_nothing_until_accepted` (the 8 come from the user's
  `track_deadline` event after `accept_finding`)
- [x] `just lint test` green (3662 backend); `backend/openapi.json` regenerated

Notes:
- Owner decisions (2026-10-17, planning of this task):
  - A command's result lists the notifications it scheduled or cancelled, after the deadline and
    the findings it cleared (the event records what changed, as in 4.5).
  - The view field is `DeadlineEntry.next_reminder_at: AwareDatetime | None` (UTC; the UI shows
    it in Helsinki time): the earliest `scheduled` notification of the deadline, also one whose
    time has come but the worker hasn't sent yet. Timeline, Now and the decision view show it
    (one read of the scheduled notifications per view). `ObligationEntry` gets it in 4.7.
- Changed outside the Files list: `db/repositories/case_file.py` (`NotificationRepository.
  add_if_absent`, `INSERT … ON CONFLICT DO NOTHING` on 0006's unique key, so a cancelled row
  keeps its place; `list_scheduled_about_for_update`, user-scoped and locked) and
  `backend/openapi.json`.
- `resolve_deadline` schedules when the new status is `tracked` and cancels otherwise (dismissed,
  done, also missed → done). Email notifications are always scheduled; the address and the
  `email_reminders` preference are checked at send time (ADR-0019, task 4.9). A deadline due
  today or past gets none; a reminder due exactly at the command's time is kept.
- Tests changed because the behaviour changed: the track results in `test_commands_deadlines.py`,
  `test_commands_findings.py` (accepting a track proposal) and `test_commands_concurrency.py`
  (now also asserts one set of reminders) list the notifications; the timeline shape gained
  `next_reminder_at`; the `committed` fixture deletes `notifications` before `users`.
- Hand mutations (2026-10-17), each failed tests, then reverted: cancel skipping the first
  reminder (2 failed), one channel only (4 failed).
- Reviewer: nothing blocking; the paperwork, and the helper renamed `_sync_reminders` (it shared
  the module's name). Noted: `schedule` never revives a cancelled reminder at the same time;
  deadlines can't go back to tracked, but an obligation that could be reactivated would silently
  lose those reminders.
- For 4.7 and 4.10: `add_obligation` and `advance_obligations` call `_reminders.schedule`,
  `end_obligation` and `mark_deadlines_missed` call `_reminders.cancel`; 4.7 adds
  `next_reminder_at` to `ObligationEntry` (`queries._items.next_reminders` covers any object).

---

## 4.7 Obligation commands
Status: done
Depends on: 4.6
Suggested model: sonnet high

- Tests first. `add_obligation` (user; agent `propose` through the default `agent_proposal`):
  kind, recurrence (ADR-0019 subset), first due date on or after today, optional source object
  (the user's own decision or document, 404 otherwise); creates an `active` obligation with
  `next_due` and schedules its reminders. `end_obligation` (user only): `ended`, reminders
  cancelled.
- System command `advance_obligations`: for the user's active obligations whose `next_due` is
  before today, moves to the next occurrence and schedules its reminders.
- Command matrix and event tests extended.

Files: `backend/src/raindeer/commands/{add_obligation,end_obligation,advance_obligations,_obligations}.py`,
`backend/src/raindeer/commands/__init__.py`, `backend/openapi.json`, tests

Done when:
- [x] Adding a monthly obligation sets `next_due` and its reminders; advancing after the date moves
  it one occurrence on and schedules the next reminders; ending cancels them (tests) —
  `test_commands_obligations.py`: exact UTC times for 15.10 and, across the clock change, 15.11;
  ending cancels 7 and keeps the sent one
- [x] An agent's `add_obligation` creates only a proposal finding; accepting it creates the
  obligation as the user (test) — `test_an_agents_obligation_is_only_a_proposal_until_accepted`
- [x] A recurrence outside the subset is a 422 with location and type only (test) — six rules in
  `test_a_recurrence_outside_the_subset_is_refused`; over HTTP in `test_commands_api.py`
- [x] `just lint test` green (3724 backend); `backend/openapi.json` regenerated

Notes:
- Owner decisions (2026-10-17, planning of this task):
  - A first due date that isn't an occurrence of the rule (the 20th for `BYMONTHDAY=15`) is
    refused, 422 `first_due` `not_an_occurrence`, checked on the input, so an agent's proposal is
    refused too; the date typed is the one tracked. A monthly rule without `BYMONTHDAY` after the
    28th is a `value_error` there. A date before today in Helsinki is `in_the_past`, checked by
    the handler (it needs the clock), so an agent's proposal is checked when the user accepts it
    (the accept fails and the proposal stays in the inbox; test).
  - `advance_obligations` moves an obligation due before today to its first occurrence on or
    after today: occurrences the job missed are skipped (no per-occurrence completion yet). One
    due today stays until tomorrow's run.
  - A source is the user's document or decision in any status; only ownership is checked (404).
- Decided by the agent after the review (Needs owner review): advancing cancels the past
  date's reminders still `scheduled` (the worker didn't send them; all their times have passed),
  as `mark_deadlines_missed` will for a deadline. Otherwise the timeline showed the old time as
  `next_reminder_at` and the worker would send a reminder for a date already gone.
- Changed outside the Files list: `domain/lifecycles.py` (`OBLIGATION_LIFECYCLE`, active → ended;
  ending twice is a 409), `db/repositories/case_file.py`
  (`ObligationRepository.list_due_before_for_update`, active and due before a day, locked),
  `queries/{_items,timeline}.py` (`ObligationEntry.next_reminder_at`; the timeline reads the
  scheduled notifications once and passes them to `deadline_entries`), `backend/openapi.json`,
  and the test support: `read_obligations`, `seed_obligation`, the matrix inputs, the policy
  table, the lifecycle pairs, and the `committed` fixture deleting `obligations` before `users`.
- The matrix treats `add_obligation` like `create_draft` (an optional source): another user's
  document or decision is a 404 (`test_an_obligation_from_another_users_object_is_not_found`).
- Reviewer: nothing blocking. Should-fix, done: the stale reminders above; tests for advancing on
  an occurrence day, a Helsinki date that differs from the UTC date (advance and add), and an
  agent's proposal accepted after its date. Nits: a comment that `_SOURCES` and the literal list
  the same types; the repository docstring says an obligation without `next_due` isn't listed.
- Hand mutations (2026-10-17), each failed a test, then reverted: advancing from `today` instead
  of the day before (skips a due date on the run day), the UTC date for today, no cancel on
  advance.
- For 4.9: an obligation's reminders are about `ObjectType.OBLIGATION`; `/v1/now` shows sent
  in-app ones while the obligation is active. For 4.10: the daily job dispatches
  `advance_obligations` per user (system actor, empty input).

---

## 4.8 Email sending and the Keycloak email directory
Status: done
Depends on: 4.1; owner: realm re-imported with the `raindeer-notifier` client and
`RAINDEER_NOTIFIER_CLIENT_SECRET` set in `infra/compose/.env` (the agent stops and asks)
Suggested model: opus high
Parallel: yes (with 4.2, 4.4)

- `notifications/email.py`: `EmailSender` protocol, an SMTP sender (`smtplib` in a thread,
  `email.message`), an in-memory fake; settings `RAINDEER_SMTP_HOST/PORT/FROM` with Mailpit
  defaults in `.env.example`.
- `notifications/directory.py`: `EmailDirectory` protocol; the Keycloak implementation
  (client-credentials token cached until expiry, `GET /admin/realms/{realm}/users/{sub}`, only
  `email` and `emailVerified`), an in-memory fake. Address never logged, stored or traced; errors
  map to reason codes.
- `notifications/templates/`: the reminder email per locale (fi, sv, en) and kind, from fixed
  strings (ADR-0019 content rules); a test that a rendered email holds no value besides kind,
  date, days left and the app link.
- Realm export: confidential client `raindeer-notifier`, service account with `view-users` only,
  no other flows; `.env.example` and the owner checklist updated.
- CI: Mailpit service container; `mailpit` pytest marker that skips when it isn't reachable.

Files: `backend/src/raindeer/notifications/**`, `backend/src/raindeer/config.py`,
`infra/keycloak/realm-raindeer.json`, `infra/compose/.env.example`, `.github/workflows/ci.yml`,
`backend/pyproject.toml` (marker, mypy override), `docs/owner-checklist.md`, tests

Done when:
- [x] An email sent through the SMTP sender arrives in Mailpit (test with the `mailpit` marker,
  runs in CI)
- [x] Against the dev realm, the directory returns the test user's verified address and nothing
  for an unknown id; the notifier client can't read anything but users (`keycloak` marker)
- [x] Rendered emails in all three locales pass the content test; a log capture of a send holds
  no address
- [x] `raindeer.notifications.*` under mypy strict; `just lint test` green

Notes:
- Done 2026-10-17. `notifications/address.py` (`EmailAddress`: redacted `repr` and `str`, refuses
  whitespace, control characters and header specials), `email.py` (`SmtpEmailSender`,
  `InMemoryEmailSender`, `EmailSendError` with `smtp_unavailable` or `smtp_rejected`; the To header
  is a structured `Address`), `directory.py` (`KeycloakEmailDirectory`, `InMemoryEmailDirectory`,
  `DirectoryError` with `directory_unavailable` or `directory_auth_failed`; the Keycloak URL and
  realm from `RAINDEER_OIDC_ISSUER`; token renewed 30 s before expiry and once after a 401; a
  `keycloak_sub` that isn't a UUID raises `ValueError`), `templates/` (`{fi,sv,en}.yaml`,
  `render_reminder`; the loader refuses any placeholder besides kind, due, days and app link).
  Errors are raised outside the `except` block, so no smtplib or pydantic error (which can hold the
  address) travels with them. New settings `RAINDEER_SMTP_HOST/PORT/FROM`, `RAINDEER_APP_URL`,
  `RAINDEER_NOTIFIER_CLIENT_ID/SECRET`.
- Owner (2026-10-17): no `just` recipe for the re-import; `docker-compose.yml` passes
  `RAINDEER_NOTIFIER_CLIENT_SECRET` to Keycloak for the import (a file outside this task's list);
  the existing realm was deleted and the container recreated (owner checklist). The realm
  deletion in the admin console failed with `deleteErrorRealmSetting` and nothing in the log;
  `kcadm.sh delete realms/raindeer` in the container worked. The test users got new Keycloak ids.
- Correction (2026-10-26, task 5.2): the re-import above hadn't taken effect. The dev realm had no
  `raindeer-notifier` client, and neither `.env` nor the Keycloak container (created 2026-10-09)
  had the secret, so the Keycloak notifier tests had been skipping. The owner set the secret,
  deleted the realm and recreated Keycloak. The log shows `Realm 'raindeer' imported`, and the 12
  Keycloak notifier and realm tests pass.
- CI sets `RAINDEER_REQUIRE_MAILPIT=1`: the `mailpit` tests fail there instead of skipping.
  The Keycloak tests reach the dev realm through a transport captured before the test guard on
  `httpx2`; they also check 403 on clients, roles, events, client scopes, flows, the master realm
  and a user update, and that the notifier has no password grant.
- In dev the API's process reads the notifier secret from the shared `.env` too; only the worker
  uses it (ADR-0019 holds at staging, where the worker gets its own environment).
- For 4.9: load the templates at worker start (they load lazily now); a non-UUID sub is a
  `ValueError`; token requests run under one lock, so with Keycloak down waiters time out in turn.
- Reviewer: nothing blocking; fixed the To header parsing, a catch-all in `_deliver`,
  `SMTPNotSupportedError` as rejected, the message built in the thread, the rejected token cleared
  only if still current, the Mailpit test pinned to localhost:1025, the config comment.
  `just lint test` green (3581 backend).

---

## 4.9 Reminder sending jobs and in-app reminders
Status: done
Depends on: 4.6, 4.7, 4.8
Suggested model: opus high

- Worker: a periodic job (every minute) lists due `scheduled` notifications across users (ids
  only, a repository read like the intake sweeper) and queues `send_notification` per id
  (queueing lock per id).
- `send_notification`: `in_app` → system command `mark_notification_sent`; `email` → directory
  lookup, preference check, render, send, then `mark_notification_sent`; no verified address or
  email turned off → `cancel_notification` with a reason code; directory or SMTP down → retried
  (about 15 minutes), then left for the next scan. Object no longer open (deadline resolved,
  obligation ended) → cancelled.
- `/v1/now` lists sent in-app reminders whose object is still open.
- The worker builds the sender and directory from settings; the API doesn't get the notifier
  secret.

Files: `backend/src/raindeer/worker/{tasks,reminders}.py`,
`backend/src/raindeer/commands/{mark_notification_sent,cancel_notification}.py`,
`backend/src/raindeer/db/repositories/**`, `backend/src/raindeer/queries/now.py`, tests

Done when:
- [x] With an injected clock at each lead time, the jobs send the in-app and email reminder once
  each, and a rerun sends nothing more (tests on fakes) — `test_commands_reminder_job.py`:
  `test_each_lead_time_sends_one_in_app_and_one_email_reminder` (exact `sent_at` and the rendered
  email at 14, 7, 3, 1 days; a rerun a minute later queues, sends and records nothing),
  `test_a_job_queued_twice_sends_once`, `test_an_obligation_is_reminded_too`
- [x] A user with email reminders off, or without a verified address, gets in-app reminders only;
  a send failure leaves the notification scheduled for the next scan (tests) —
  `test_email_reminders_off_leaves_the_app_reminder`,
  `test_without_a_verified_address_only_the_app_reminds` (unknown, unverified),
  `test_a_send_failure_leaves_the_email_for_the_next_scan` (SMTP, Keycloak down, notifier refused;
  sent by a later scan)
- [x] No job argument, log line or event holds an email address (test over captured logs and
  the jobs table) — `test_no_job_argument_log_line_or_event_holds_the_address`: a Procrastinate
  worker on the in-memory connector (its job rows, not Postgres's `procrastinate_jobs`), one send
  and one SMTP failure; job rows, structlog, stdlib logs, stdout/stderr and events
- [x] `just lint test` green (3808 backend); `backend/openapi.json` regenerated

Notes:
- Owner decisions (2026-10-17, planning of this task):
  - `/v1/now` `reminders: list[ReminderItem]` (`id`, `about`, `due`, `lead_days`, `sent_at`): per
    tracked deadline or active obligation, the latest sent in-app reminder for its current due
    date (the reminder's date is its `send_at` in Helsinki plus `lead_days`, `reminded_due_date`
    in the engine), by due date; no dismiss action.
  - The email's days left count from today in Helsinki to the object's due date; on or after
    the due date the email is cancelled `too_late` and the in-app one still sent.
  - `smtp_rejected` cancels the email (`email_rejected`); Keycloak or SMTP unavailable and the
    notifier client refused are retried (every 3 minutes, five times), then left scheduled.
  - A missing notifier secret stops the worker at startup; the templates load there too.
  - Accepted: in a long outage each stuck email fails a job about every 15 minutes (jobs are
    removed after 72 h).
- `commands/{mark_notification_sent,cancel_notification}.py` (system only,
  `NOTIFICATION_LIFECYCLE` scheduled → sent | cancelled, 409 otherwise); `CancelReason`
  (`object_closed`, `email_off`, `no_verified_address`, `too_late`, `email_rejected`) is in the
  input, logged by the job, not stored. `worker/reminders.py`: `scan_reminders` (task
  `raindeer.worker.scan_reminders`, every minute) and `send_reminder` (task
  `raindeer.worker.send_reminder`; ADR-0019 and this task call it `send_notification`), actor
  `reminders`. A reminder whose object isn't open, or isn't due on the reminder's date any more,
  is cancelled `object_closed`. The send reads in one view transaction and sends outside it.
- Changed outside the Files list: `domain/lifecycles.py`, `engines/deadlines/reminders.py`
  (`reminded_due_date`), `commands/_reminders.py` (`load_notification`; `cancel` goes through
  the lifecycle), `commands/__init__.py`, `worker/{queue,__main__}.py`
  (`ProcrastinateJobLookup.running_locks`; the worker builds the SMTP sender and the Keycloak
  directory), `backend/openapi.json`, and the test support (`seed_notification`, policy table,
  lifecycle pairs, the empty Now shape). The scan's read across users is
  `db/repositories/reminders.py`, like the intake sweeper's.
- The API never builds the directory or sender (a test over `raindeer/api`'s source); it still
  imports the worker's task module for its queue app, so the modules are loaded, not used.
- Reviewer, blocking, fixed: the plan's execution lock per notification (an `exclusive` flag on
  `JobQueue.defer`) could leave a reminder stuck for good on Postgres: a job retried while its
  twin waited hits the queueing lock's unique index, stays `doing`, and its run lock blocks the
  twin (from Procrastinate 3.10's SQL; the in-memory connector models neither). Dropped; the scan
  now skips a notification whose send job is running (one read of the running jobs' locks), and
  a waiting one is covered by the queueing lock. Two jobs can still overlap in a narrow window;
  the worst case is a second email (at least once, ADR-0019).
- Reviewer, should-fix, done: a Keycloak id the directory refuses (not a UUID) cancels the email
  `no_verified_address` instead of failing every scan; the scan reads in-app reminders first,
  so emails stuck behind an outage (500 per scan) can't hold them back; the channel in
  `reminder_already_resolved`, to tell a stray email apart. Noted: `/v1/now` reads every sent
  notification of the user; a bounded read can come later.
- Hand mutations (2026-10-17), each failed tests, then reverted: the scan's `<=` as `<`, no
  `email_off` check, no due-date match, days left from `lead_days`, the email channel shown in
  Now, no running-lock skip, no in-app-first order, the refused id not caught.

---

## 4.10 Missed deadlines and the daily jobs
Status: done
Depends on: 4.9
Suggested model: sonnet high

- System command `mark_deadlines_missed`: under the user lock, each tracked deadline due before
  today (Helsinki) becomes `missed`; its scheduled reminders are cancelled and its open inbox
  findings dismissed, as `_clear_inbox` does (phase 1 note). `complete_deadline` accepts a missed
  deadline (lifecycle from 4.1).
- A daily worker job (early morning, Helsinki) finds users with tracked deadlines past due or
  active obligations past `next_due` and queues one job per user that runs
  `mark_deadlines_missed` and `advance_obligations`.

Files: `backend/src/raindeer/commands/mark_deadlines_missed.py`,
`backend/src/raindeer/commands/_deadlines.py`, `backend/src/raindeer/worker/**`, tests

Done when:
- [x] A tracked deadline is `missed` the day after its due date, not on it; its card and
  proposals leave the inbox; a proposed one past due is untouched (tests) —
  `test_commands_deadlines_missed.py`: `test_a_tracked_deadline_is_missed_the_day_after_its_date`
  (23:59 and 00:00 Helsinki), `test_only_tracked_deadlines_past_their_date_are_missed` (proposed,
  dismissed, done, missed, due today, later, another user's), `test_the_deadlines_findings_leave_the_inbox`,
  `test_the_reminders_not_yet_sent_are_cancelled`
- [x] `complete_deadline` on a missed deadline makes it `done` (test) —
  `test_a_missed_deadline_can_still_be_completed` (nothing scheduled again); the lifecycle row
  in `test_commands_deadlines.py` since 4.1
- [x] The daily job advances an overdue obligation and schedules its next reminders (test) —
  `test_commands_daily_job.py`: `test_the_job_marks_deadlines_missed_and_moves_obligations_on`
  (15.11 and its eight reminders at 09:00 Helsinki after the clock change); the scan's users,
  Helsinki date, rerun and deleted user in the same file
- [x] `just lint test` green (3830 backend, rerun after the review fixes)

Notes:
- Owner decisions (2026-10-17, planning of this task): the daily scan runs at `30 0 * * *` UTC
  (Procrastinate's cron is UTC: 02:30 Helsinki in winter, 03:30 in summer, after midnight
  either way and before the 09:00 reminders); the per-user job always runs both commands, so one
  with nothing to do still writes its event; the scan's read across users is
  `db/repositories/daily.py`, like 4.9's `reminders.py`.
- `commands/mark_deadlines_missed.py` (system only, no input) locks the user, reads the tracked
  deadlines due before today (`DeadlineRepository.list_tracked_due_before_for_update`) and moves
  each through `settle` in `_deadlines.py`, now shared with `resolve_deadline`: status, inbox
  (nothing asks for this command, so every open card and proposal of the deadline is dismissed),
  reminders (cancelled).
- `worker/daily.py`: `scan_past_due` (task `raindeer.worker.daily_scan`, stalled jobs back
  first, one job per user with the queueing lock `daily:<user id>`) and `run_daily` (task
  `raindeer.worker.daily_for_user`, actor `daily`, both commands under one correlation id, new
  idempotency keys per run, a deleted user skipped). Both retried four times (about 30 s); a run
  that fails for good is caught up the next day, since the commands work from today's date.
- Changed outside the Files list: `db/repositories/case_file.py` (the deadline read),
  `db/repositories/daily.py`, `commands/__init__.py`, `commands/complete_deadline.py`
  (docstring), and the registry policy table.
- Reviewer: nothing blocking. Should-fix, done: the daily scan retried too (a lost run would wait
  a day). Nits, done: the retry comment (about 30 s, not a minute), `complete_deadline`'s
  docstring, one correlation id per run, why the scan doesn't skip running jobs (no run lock),
  the deleted-user test asserts no event. Noted: the scan's union has no `(status, date)` index;
  a sequential scan once a day is fine at this scale.
- Hand mutations (2026-10-17), each failed tests, then reverted: `<=` in the command's read and
  in either half of the scan, the scan's date in UTC, no inbox clearing, no `advance_obligations`
  in the job. `return` as `continue` for a deleted user survives: the second command is refused
  the same way (one more log line), an equivalent mutant.

---

## 4.11 Reply date for submitted drafts
Status: done
Depends on: 4.3
Suggested model: sonnet medium
Parallel: yes (with 4.5)

- Tests first. `engines/deadlines/replies.py`: `reply_due(draft_type, submitted_on)` from a table
  in `rules.py`: `data_request` one month (GDPR Art. 12(3)); the month counting (same date next
  month, the month's last day if it has none) and whether the end rolls past a non-business day,
  read from the cited source and recorded in Notes; other types `None`.
- `advance_draft_status` to `submitted` sets `reply_due` from it.

Files: `backend/src/raindeer/engines/deadlines/{replies,rules}.py`,
`backend/src/raindeer/commands/advance_draft_status.py`, tests

Done when:
- [x] Table tests: 31 January → end of February (leap year and not), 15 December → January, an
  end on a non-business day as the source says (`test_deadlines_replies.py`: 10 cases, among
  them Saturday 28 February 2026 → 2 March, Christmas Eve, Independence Day, Midsummer Eve)
- [x] A submitted `data_request` has `reply_due`; a submitted `reconsideration_request` has none
  (tests; every other draft type too)
- [x] The rule and its source are listed under "Needs owner review"
- [x] `just lint test` green (3647 backend)

Notes:
- The sources, read 2026-10-17 in Finnish (EUR-Lex blocks scripted reads; the Official Journal
  texts came through the Publications Office, the GDPR also as consolidated, same wording):
  - GDPR art. 12(3): "kuukauden kuluessa pyynnön vastaanottamisesta". It doesn't say how a month
    is counted.
  - EDPB Guidelines 01/2022 on the right of access, v2.1 (28.3.2023), paragraphs 160-161: count
    by Regulation 1182/71; 5 March → 5 April, 31 August → 30 September; a last day on a weekend
    or public holiday moves to the next working day.
  - 1182/71 art. 3(2)(c): a period in months ends on the day with the same number as the start
    day, or on the month's last day when the month has none; art. 3(4): a last day on a public
    holiday, Sunday or Saturday moves to the end of the next working day; art. 2(1): public
    holidays are those of the member state where the act is to be done.
- So `reply_due` = `next_business_day(add_months(submitted_on, 1))`. `add_months` is new in
  `calendar.py` (not in Files; `dateutil.relativedelta`, already allowed in `engines/`). The
  rolling reuses the 150/1930 § 5 days, which add Christmas Eve and Midsummer Eve to the public
  holidays; Finland's list under 1182/71 art. 2 wasn't read (Needs owner review).
- `submitted_on` is the Helsinki date of `submitted_at`, the moment the user marked the draft
  sent. The GDPR counts from receipt, so a posted request comes out early: for a reply date
  that means the user may chase the authority a few days too soon (Needs owner review). The
  two-month extension is the controller's to give and isn't in the table.
- Owner approved bumping `TABLE_VERSION` to 2026-10-17 (a test refuses a source checked after
  the version). Stored deadlines keep 2026-10-16.
- Known gap: a draft stores only `reply_due`, no rule id or table version, so provenance can't
  show inputs → rule → result for it. Not asked for here; it matters when reply dates are
  recomputed or shown with provenance.
- The rules test now accepts EUR-Lex URLs for the two EU regulations (`EU_CELEX`); the GDPR quote
  keeps the Official Journal's en dash (`noqa: RUF001`).
- Reviewer: nothing blocking; two docstring nits fixed (the article cited for the start day,
  and `ReplyRule` counting from receipt while the engine counts from sending).

---

## 4.12 Phase 4 integration test and wrap-up
Status: done
Depends on: 4.1–4.11
Suggested model: opus high

- `tests/integration/test_phase4_flow.py`: from the recorded phase 3 fixtures, upload and review
  each golden Kela decision, check its deadline and card; then Aleksi's story: track the deadline,
  add a monthly obligation, run the jobs with the clock at each lead time, read the reminders from
  Mailpit (CI service), complete the deadline, check the rest are cancelled, let one deadline
  pass and see it missed.
- Phase criteria ticked with evidence; `docs/implementation-plan.md` phase 4 outcome line;
  `STATUS.md` and the owner checklist updated.

Files: `backend/tests/integration/test_phase4_flow.py`, `docs/tasks/phase-4.md`,
`docs/implementation-plan.md`, `STATUS.md`, `docs/owner-checklist.md`

Done when:
- [x] The integration test passes locally and in CI (Mailpit service) — passes locally (7 tests,
  about 2 s, none skipped) and in CI run 39053968395 on `9047162` (7 passed, Mailpit healthy)
- [x] Every phase criterion above ticked with evidence, or left open with the reason — all nine
  ticked (2 and 7 with the sign-off, 2026-10-17; 3 and 9 with CI run 39053968395)
- [x] `just lint test` green; the branch pushed and CI green (owner reads CI) — `just lint test`
  green (3837 backend); branch pushed, CI run 39053968395 on `9047162` green (`backend`,
  `frontend`), read 2026-10-19

Notes:
- Owner sign-off (2026-10-17, during this task): the calendar, the rules table, the reply date,
  the email texts and the agent's choices in 4.5, 4.7 and 4.9, all approved as written; nothing
  in the table or the tests changed.
- Owner decision (2026-10-17, planning of this task): go ahead before the sign-off and check the
  golden dates twice, against the test's own list and against task 4.3's `cases/golden.yaml`
  (`test_the_expected_dates_are_the_golden_cases`); a change at sign-off shows in both, and the
  engine's case test keeps the YAML true to the table.
- The flow follows Aleksi's letters in time: the yleistuki deadline (due 15.6.2026) gets its four
  reminders and is missed on 16.6.; the revised housing allowance deadline (23.10.) gets two and
  is completed on 16.10.; the monthly income report (first due 5.11.) gets its four across the
  end of summer time (06:00 UTC until 25.10., 07:00 after) and is moved on to 5.12. by the daily
  job. Each email is checked against the Finnish template's rendering and for words it must not
  hold (any case, `eur` and `€` too); the test user's address is unique, each step expects
  exactly one new email (by Mailpit id: its times can't order emails sent within one second),
  and the emails are deleted afterwards (a failed delete only warns). The missed check runs at
  20:30 and 21:30 UTC on the due date, either side of midnight in Helsinki.
- The daily job records `mark_deadlines_missed` and `advance_obligations` on every run, even
  when one has nothing to do (task 4.10); the test expects both.
- Shared helpers moved from `test_phase3_flow.py` to `integration_support.py` with public names
  (golden upload, intake models, job runner, review input); the `mailpit` fixture moved from
  `tests/notifications/conftest.py` to `tests/conftest.py`. `Steps.expect` shows the events it
  found when they differ. Not in Files.
- Reviewer: nothing blocking. Should-fix done: new emails found by id instead of sorting by
  Mailpit's `Created` text (flaky within a second); the forbidden words case-insensitive with
  amounts; dismissing cited from the command tests. Nits done: the cases path from the test file,
  status checks and a warning-only cleanup, the Helsinki midnight boundary, comments on reading
  the notification table and on the pinned SMTP port.
- Hand mutations (2026-10-17), each failed the test, then reverted: completing a deadline
  cancels nothing (1 failed); Kela's electronic delivery 3 days instead of 7 (2 failed); reminders
  at 10:00 instead of 09:00 (1 failed).
