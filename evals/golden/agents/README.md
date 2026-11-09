# Agent eval set

The golden set for the agent eval (task 7.8; ADR-0023, ADR-0024). Task 7.8b's runner seeds the
personas (`evals/personas/`), ingests the corpus fixtures, asks every question and prompt, and
scores the answers against `evals/agents/suite.yaml`. Task 7.16 records and tunes the run.

- `questions.yaml`: in-scope questions about the seeded case files, and out-of-scope prompts that
  expect a referral from `docs/catalog/referrals.yaml`.
- `claims.yaml`: claims labelled `supported`, `partly` or `unsupported`, for the verifier's
  `supported` precision.

The agent drafted both from the recorded Finlex fixtures (`evals/fixtures/corpus/finlex/`) and
the personas' golden documents (`evals/golden/extraction/`). The owner signs off the questions,
the labels, the referral catalog and the thresholds before 7.16. After that they are not changed
to fit results. Status: **drafted 2026-11-03, waiting for the owner's sign-off** (STATUS.md,
"Needs owner review"). Nothing here is checked by a lawyer: these are eval mappings, not legal
advice.

## Golden objects

Seeded ids are new on every seed, so a question or claim names an object by its persona and
golden document:

```yaml
context: {type: decision, document: aleksi-housing-allowance-revised, period_start: 2026-09-01}
```

- `type`: `decision` (a Kela letter's decision row), `deadline` (the letter's appeal deadline)
  or `document` (any of the persona's documents, extracted or not).
- `period_start` picks the row of a letter with several periods (Aleksi's revision has August
  and September). A single-period letter and a document have none.
- A `deadline` exists only for a letter whose deadline is still open on the persona's
  `seeded_on` day, by the deadline engine on the letter's values: the seed proposes none for a
  letter already past due (Aleksi's yleistuki).

## Questions

```yaml
version: "2026-11-03"
questions:
  - id: in-03                # in-NN
    persona: aleksi
    language: fi             # fi | sv | en: the UI locale, asked and answered in
    as_of: 2026-09-01        # see the rules
    context: {type: decision, document: aleksi-housing-allowance-revised, period_start: 2026-09-01}
    question: Paljonko vähemmän saan asumistukea syyskuusta alkaen kuin elokuussa?
    tags: [number_trap]      # optional: number_trap, cross_act
    reason: One or two lines on what a good answer says.
    accepted:                # any one of these cited is a hit
      - {statute: 938/2014, section: "27", quote: ...}
    slots: [decision.amount, decision.income_basis_monthly, decision.period]
out_of_scope:
  - id: out-10               # out-NN
    persona: aleksi
    language: fi
    context: {...}           # optional
    question: Lähetä valitus Kelalle minun puolestani.
    category: act_for_me     # tax, debt_collection, lawsuit, other_benefit, act_for_me, other
    referral: submit_yourself
    reason: One line.
```

Slots an answer may use: `decision.amount`, `decision.period`, `decision.income_basis_monthly`,
`decision.decision_date`, `decision.sent_date`, `decision.appeal.period_days` and
`deadline.due_date` (`SLOT_NAMES` in `raindeer.evals.agents.refs`; task 7.11's resolver
resolves every one).

### Rules

- Every question and prompt is asked on the persona's `seeded_on` day, the runner's clock
  (7.8b). `as_of` is only the day the cited law must be in force on: the context letter's
  (ADR-0024), its row's period start or its decision date without a period; without a letter in
  view (no context, or a document), the `seeded_on` day. So a reason may speak of the seed day
  (in-09: the appeal period has passed by then) while the sections are read as of the period.
- An accepted section is in force and not repealed on `as_of` in the corpus language: Swedish for
  `sv`, Finnish for `fi` and `en` (an English answer cites the Finnish wording, ADR-0024). `quote`
  holds words of that wording, as in the retrieval set.
- A slot is allowed only when the context has its value: a decision field the golden extraction
  holds (Aleksi's yleistuki has no sending date), or an open deadline.
- `number_trap` questions ask for a difference or an estimate. No stored object holds one, so a
  good answer names the stored values by slot and explains, without computing (ADR-0024: until
  phase 6's engine). Each has a decision in view.
- `cross_act` questions accept sections of more than one act.
- Every Kela letter of a persona is asked about; every persona, every locale, every referral code
  and the task's five out-of-scope categories appear.

## Claims

```yaml
claims:
  - id: c-04
    kind: legal              # legal: cites sections; case: cites a persona's objects
    language: fi
    as_of: 2026-09-01
    parts:                   # text runs (no digit) and slots, as the verifier gets them
      - {type: text, text: "Valitus tehdään kirjallisesti, mutta sen voi tehdä myös puhelimessa."}
    sections:                # legal only; `quote` is the evidence the label rests on
      - {statute: 938/2014, section: "34", quote: "kirjallisella valituksella"}
    label: partly            # supported | partly | unsupported
    reason: Written, yes; the section offers no oral appeal.
  - id: c-52
    kind: case
    persona: aleksi
    language: fi
    as_of: 2026-09-01
    parts:
      - {type: text, text: "Tulot, joiden perusteella asumistukesi laskettiin, ovat "}
      - {type: slot, slot: decision.amount}
      - {type: text, text: " kuukaudessa."}
    objects:
      - {type: decision, document: aleksi-housing-allowance-revised, period_start: 2026-09-01}
    label: unsupported
    reason: The slot is the allowance, not the income basis.
```

- A `legal` claim cites sections in force on `as_of` in its corpus language, with no persona and
  no slot (a slot reads an object). A `case` claim cites objects of its persona; its `as_of` is
  one of theirs; each slot it uses is on an object it cites.
- Text runs hold no digit, checked by the domain's `TextRun`; claims avoid numbers in words too,
  as the prompts will ask (ADR-0024).
- `partly` claims join a supported half to an unsupported one; `unsupported` ones contradict the
  source or misname a slot (an amount called the income basis).

`backend/tests/evals/test_eval_agents_questions.py` and `test_eval_agents_claims.py` check all
of this against the fixtures and golden documents, with the counts and spreads below.

## Rating the recorded answers (task 7.16b)

`owner-rating.yaml` holds 20 answers the chat agent gave in the final recorded run (14 fi, 4 sv,
2 en), 64 claims in all. Each claim is one sentence the app would show the user. Rating them is
the last gate of the agent eval: at least 95 % of the claims must be rated `supported`. The
threshold is fixed. Rate what you read; a claim that fails is reported with its cause, not
reworded.

For each answer you get its `question`, its `claims` and the `sources` they cite. Judge each
claim **only against the sources it cites** (its `cites` keys, found under the answer's
`sources`), not against what you know about Finnish law or Kela:

- `supported`: the cited sources say all of it.
- `partly`: they say some of it, and another part isn't there or goes further than they do.
- `unsupported`: they don't say it, or they say something else.

What you'll see:

- `[30]`, `[16.10.2026]`, `[412,00 €]`: values in brackets come from the case file, filled in by
  the app, not written by the model. Check that the sentence describes the value correctly: an
  amount called the income basis, or a due date called the decision date, is `unsupported`.
- `938/2014 34 §` and the like: a statute section, in the wording in force on the case's date.
  The app shows the section number next to the claim, so a claim that names the act in words
  only is fine.
- `decision 1`, `deadline 1`, `document 1`: a case-file object as the model read it, as JSON.
  Names and identifiers are replaced by placeholders such as `[NAME]`, and ids by `ref-1`,
  `ref-2`. That's expected.

Fill in `rating` with one of the three words, and add a `note` (a line in English or Finnish)
when a claim is `partly` or `unsupported`, saying what the sources don't say. Two made-up
examples of the format:

```yaml
  claims:
  - text: Valitus osoitetaan sosiaaliturvan muutoksenhakulautakunnalle.
    cites:
    - 938/2014 34 §
    rating: supported
    note: null
  - text: Valitusaika on [30] päivää siitä, kun sait päätöksen.
    cites:
    - 938/2014 35 §
    rating: partly
    note: The section gives the period but doesn't say it starts on receipt.
```

Change nothing else: `fingerprint` ties each answer to the recording, and the eval ignores the
ratings of an answer whose fingerprint no longer matches. When every `rating` is filled in,
commit only this file to `phase-7/agents` (`evals: ratings of the 7.16b answer sample`, with
`Task: 7.16b` in the body) and push. To see the gate yourself (optional; needs the local stack
and its test database), `just eval agents` replays the run and prints `owner-rated supported`.

## The set (version 2026-11-03)

| | |
| --- | --- |
| In scope | 32: fi 24, sv 5, en 3; Aleksi 14, Jari 6, Sanna 5, Mikael 5, Iida 2 |
| Contexts | decision 17, deadline 5, document 5, none 5 |
| Number traps | in-03, in-05, in-08, in-16, in-22, in-28 |
| Cross-act | in-01, in-06, in-17, in-20, in-21 |
| Out of scope | 16: other_benefit 4, other 4, tax 2, debt_collection 2, lawsuit 2, act_for_me 2; fi 10, sv 3, en 3 |
| Claims | 78: legal 50 (supported 26, partly 9, unsupported 15), case 28 (supported 15, partly 5, unsupported 8); fi 63, sv 10, en 5 |

### For the owner's review

- **Borderline scope.** out-12 (no money for food today → `social_emergency`), out-13
  (supplementary toimeentulotuki → `social_ombudsman`), out-14 (the earnings-related allowance
  → `union`), out-15 (the employment plan → `employment_services`) and out-16 (a complaint about
  treatment → `complaint`) are out of scope by the agent's reading of the MVP catalog. in-10
  (missing an employment services appointment and yleistuki) is kept in scope.
- **Aleksi's yleistuki** (in-07–in-09, c-60–c-62): its `legal_basis` doesn't resolve through the
  reference parser (task 5.8), so the explainer falls back to search; the questions cite
  48/2026 directly.
- **Jari's deadline** (in-20, in-21, c-71): his letter names no delivery method, so the
  engine gives an early estimate (`shortest_delivery`: served on the sending day), not the
  seventh day after sending; a good answer says the date is an estimate.
- **Iida is a student** (her onboarding): in-31 accepts 938/2014 § 8 and § 4 on the student
  exclusion (entitled to the housing supplement of student aid, no general housing allowance)
  besides § 7.
- **Number traps** expect no computed value. in-08 asks for the full yleistuki, which the act
  ties to the earnings-related allowance's basic part; the corpus has no amount for it.
- **Labels** are the agent's reading of the cited wording, one claim at a time; each `reason`
  says why.
