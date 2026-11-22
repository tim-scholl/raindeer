# Showcase runbook

How to run the rAIndeer showcase for an audience: the setup, the script, the reset, what to do
when a step fails, switching to the replay, and a phone. Tasks 9.4 (`docs/tasks/phase-9.md`) and
L.1 and L.2 (`docs/tasks/showcase-live.md`), ADR-0027 and its amendments.

The showcase runs on the **live stack**. The replayed demo runs beside it as a standby, for when
the spend should stop (owner, 2026-11-22). Each runs in its own terminal and browser profile:

| | Live stack (default) | Replayed demo (standby) |
| --- | --- | --- |
| Start | `just live` | `just demo` |
| Address | `http://localhost:3200` | `http://localhost:3100` |
| Models | Every call live, reading documents too; costs money | Replayed from recordings, free |
| Date | Fixed: 5 October 2026 | Fixed: 5 October 2026 |
| Accounts | `aino.testi`, `eero.testi`, `anna.testi`, `iida.testi`, and new sign-ups | `aino.testi`, `eero.testi`, `anna.testi`, `iida.testi` |
| Typing | Anything, with TEST letters | Only the script's texts, in its order |

The script is the Aleksi story (`frontend/e2e/aleksi.spec.ts`), a TEST persona, on the demo clock
**5 October 2026, 09:00** on both stacks. On the live stack the showcase models (Sonnet 5.5,
verified by Haiku 5.5) write every answer and read every document as it happens. On the replay
every agent answer was recorded once on the same models and is replayed from
`evals/fixtures/llm/demo/`, intake from `evals/fixtures/llm/intake/`; a replayed run sends
nothing to a model and costs nothing.

Replay answers only what was recorded: the same documents, the same answers, the same typed
text, in the same order. The script below is that order. Navigating, opening a screen, switching
an explanation's mode or the phone width and downloading are free; typing anything else, or
changing the case file in another order before the two questions, makes the next agent answer
fail as unavailable.

## Three stages

The demo shows the app at three stages of use (task 9.8):

| Stage | Signed in as | What it shows |
| --- | --- | --- |
| 1. A new file | `aino.testi`, after `just demo-reset` | The landing page, the deal screen and onboarding, an empty Now (steps 1 to 4) |
| 2. A first setup | `aino.testi`, after the script | Two documents read, the decision explained, the appeal deadline tracked, the appeal submitted, the income finding, one What if answer (steps 5 to 22) |
| 3. A file in use for months | `eero.testi`, seeded at start | Aleksi's file from April to October: what the other two can't show (below) |

The third stage is Aleksi again, as his file would look after half a year of use; the script
doesn't change it. A fourth account, `anna.testi`, holds another TEST persona, Jari, for what
Aleksi's documents can't show: social assistance paid (below). A fifth, `iida.testi`, holds Iida,
a student whose study grant may be recovered (the student pack, below). `just live` and
`just demo` seed all three before they start, each in its own database, and `just demo-reset`
seeds them again (`evals/personas/late/aleksi.yaml`,
`evals/personas/jari.yaml`, and `evals/personas/iida.yaml` with her study grant months in
`evals/personas/study_aid/iida.yaml`, through the commands, no model call).

## Setup

Once, before the day:
- The main checkout (not a worktree) on `main` (until phase 13 is merged:
  `phase-13/quick-wins`), with `infra/compose/.env` and the frontend's `.env` in place. `just demo` refuses to run from a worktree: Compose keeps the
  data in `data/` beside the compose file, and a worktree's is empty.
- The realm `raindeer` with the test users `aino.testi@example.com`, `eero.testi@example.com`,
  `anna.testi@example.com` and `iida.testi@example.com` (`docs/owner-checklist.md`). Their password is `KEYCLOAK_TEST_USER_PASSWORD` in
  `infra/compose/.env`; keep it in the password manager for the sign-in. For the live stack its
  `raindeer-web` client also accepts `http://localhost:3200` (done 2026-11-21).
- Chrome or Chromium: the document's page shows the PDF in the browser's own viewer.
- The two documents to upload, from `evals/fixtures/documents/`:
  `aleksi-housing-allowance-revised.pdf` (the decision) and `aleksi-payslip-2026-09.pdf`.

Before each showcase:
1. Stop `just api` and `pnpm dev` (ports 8100 and 3100) and any `just worker`: a second worker
   would take the agents' jobs. `just live` and `just demo` refuse to start while a port is taken.
   Check the gateway's mapping and balance ("The live stack").
2. `just live` from the main checkout, in a first terminal. It starts the services, prepares and
   migrates its database `raindeer_live`, seeds `eero.testi`'s, `anna.testi`'s and `iida.testi`'s
   files, builds the frontend (a minute or two) and prints `demo ready: http://localhost:3200`.
   It keeps running in that terminal; Ctrl-C stops its processes (the services stay up).
3. `just demo` in a second terminal, the standby. It runs `just migrate`, checks the realm,
   seeds the same three files in its own database, starts the API, the worker and the frontend in
   replay, and prints `demo ready: http://localhost:3100`.
4. Warm up and check the standby, in a third terminal, once `just demo` has printed `demo ready`
   (with `RAINDEER_E2E_REUSE_SERVER=1` the checks only use a running frontend and stop at once if
   none answers; the live stack is a production build and needs no warm-up):
   `RAINDEER_E2E_REUSE_SERVER=1 just e2e aleksi --project=default`.
   The story runs once against the same frontend in about two minutes, so Next has compiled
   every page before the audience sees one. It ends by deleting the account. Then
   `RAINDEER_E2E_REUSE_SERVER=1 just e2e late-stage --project=default` checks `eero.testi`'s and
   `anna.testi`'s files in a few seconds, and
   `RAINDEER_E2E_REUSE_SERVER=1 just e2e student --project=default` checks `iida.testi`'s (the
   Now card, the Benefits card, the preview and the What if block); they only read, so the files
   stay as seeded.
5. `just demo-reset`: it resets both stacks. Open `http://localhost:3200` in a **new private
   window** of one Chrome profile, and keep `http://localhost:3100` ready in a **second
   profile**, never both in the same one (both stacks use the same session cookie).

From a stopped stack the setup takes about seven minutes: `just live` two to three, `just demo`
about 40 seconds to `demo ready`, the warm-up about two minutes, the reset a few seconds. The
script itself takes about fifteen minutes on the replay and longer live (each answer up to a
minute), the third stage and social assistance a few each.

## The script

Use English throughout: the recording is in English, and the explanation and the chat answer in
the UI's language. If the landing page isn't in English, switch it with the language switch
before signing in.

On the live stack the table is a guide: type freely; readings and answers differ from the table
and from run to run. The chat may answer without proposing to track the deadline (step 10): then
press "Track deadline" on the decision's page instead of Accept. On the replay, type the texts
exactly as written, in this order.

| # | Do | The screen shows |
| --- | --- | --- |
| 1 | Open `http://localhost:3200` (the replay: 3100) | The landing page, "Know what you're entitled to.", with the example cards of Aleksi's decision |
| 2 | Sign in, as `aino.testi@example.com` | Keycloak's sign-in page in the app's design |
| 3 | On the deal screen, keep English and press Continue | What rAIndeer does and doesn't do; the language and plain-language preferences |
| 4 | Answer onboarding with Aleksi's answers (below), skipping the last question (a large one-off expense) | Twelve questions, one at a time with a progress bar, then the checklist "Bring your documents" |
| 5 | Upload documents, choose `aleksi-housing-allowance-revised.pdf`, open it from the list ("Kela decision", "Ready for your review") | The document being read, then "Your review" beside the original PDF |
| 6 | Send the review | "Reviewed", "Review saved.", and two decisions read from the letter, one for each period (August, and from September) |
| 7 | Now | The dashboard with "Deadline found: …", the appeal deadline the letter gives; below it two "Our calculation differs from the decision" cards (talking point below) |
| 8 | On the deadline card, Open the decision | The decision's values, each with its origin, and "If you disagree" |
| 9 | Explain this decision; try Easy language and Legal detail; open a § mark | The explanation in three modes, each value marked with its origin and source; the law section in a sheet, whose "Open in Finlex" opens today's text on finlex.fi at that section |
| 10 | In "Ask about this decision", type exactly: `Can you track the appeal deadline of this decision for me?` and Ask | The answer on the appeal time, with "Mentioned in this answer": "An assistant suggests tracking a deadline", Accept and Dismiss. It ends "One statement was left out because its source couldn't be checked.": the verifier at work |
| 11 | Accept | "Accepted: the deadline is now tracked."; the deadline, 23 October 2026, shows "Mark done" |
| 12 | Draft request | The appeal draft, "Letter in Finnish" |
| 13 | In "In your own words", type exactly: `TEST Tulot on arvioitu liian suuriksi.` and Save | The field saved: Save greys out, with no message |
| 14 | Write the text | "Writing the text…", then the letter's Finnish text; DOCX and PDF downloads |
| 15 | Mark as ready, I've submitted it, Yes, I sent it myself | "You marked it submitted on …": rAIndeer never sends anything itself |
| 16 | Documents, Add a document, choose `aleksi-payslip-2026-09.pdf`, open it, Send the review | The payslip read and reviewed: the earned income the What if engine starts from |
| 17 | Now (reload once if the card isn't there yet) | A new finding, "Your income doesn't match the decision": for September 2026 the decision assumes €1,650.00, the payslip shows €812.50. A rule found it, no AI (talking point below) |
| 18 | Benefits | Aleksi's benefits and their status. General support shows "Not relevant": he receives it, but this file has no general support decision yet, and a benefit shows as paid only from its decision (the third stage's file has it) |
| 19 | What if; in "Ask what if", type exactly: `If I got a full-time job at 1,600 euros a month from November for three months?` and Ask | The assistant's answer with the engine's simulation "I take a job" |
| 20 | Show the calculation, then Open in the form | The calculation step by step; the form "I take a job" prefilled: 1,600 a month, from November 2026, three months |
| 21 | Timeline, Drafts | The appeal deadline on the axis with a link to the decision; the appeal under "Submitted" |
| 22 | Account, Your file; a value's "Show where this comes from" | The file by category; the provenance drawer of a value |
| 23 | (optional) Account, Settings, Suomi, Save; Lataa tietosi; delete the account with `POISTA` | The app in Finnish, the data export, the deletion ending on the Finnish landing page |

Talking point for step 17: rAIndeer compares each decision's income basis with the incomes the
user has confirmed, month by month, by a plain rule; no model reads or decides it. Aleksi would
report the change to Kela, and rAIndeer can draft that report: the third stage shows it submitted. The
payslip is for August's work but paid in September: income counts in the month it is paid.

Talking point for step 7: the rules recompute each decision on its own basis, and the two cards
show where they come out differently: for September €0.00 against the decision's €412.00, for
August €262.50 against €455.00. The decision is what applies. Benefits, "The decision recomputed
for September 2026", shows the working: the rent counted up to €447.00 a month for one person in
Tampere's group, and the €1,650.00 income the letter states. The letter is a TEST document, so its
amounts needn't add up; the point is that rAIndeer shows a difference with its working rather
than hiding it.

Aleksi's onboarding answers (`evals/personas/aleksi.yaml`), as the screen words them:

| # | Question | Answer |
| --- | --- | --- |
| 1 | How many adults live in your household | 1 |
| 2 | How many children | 0 |
| 3 | What kind of home | A rental home |
| 4 | Rent per month | 780.00 |
| 5 | Water, heating and similar charges | 25.00 |
| 6 | Municipality | Tampere |
| 7 | Main situation | Unemployed |
| 8 | Since when | 1 May 2026 |
| 9 | Receive yleistuki | Yes |
| 10 | Receive housing allowance | Yes |
| 11 | Receive toimeentulotuki | No |
| 12 | A large one-off expense | Skip |

The phone layout (360 px) can be shown at any point with the browser's device toolbar: the chat
and the What if assistant become sheets behind a button.

## The third stage

After the script, or instead of its second half: sign out from the account menu (Keycloak asks
"Do you want to sign out?": Sign out again) or open another private window, and sign in as
`eero.testi@example.com`. Sign-in goes straight to Now: the file
has been in use since April. Use English, as in the script.

| Screen | What to show |
| --- | --- |
| Now | No income mismatch: he accepted it and reported the change in September, which the story's step 17 leads up to. The attention list holds the two "Our calculation differs" cards for the housing allowance and the data request being drafted; the benefits paid; the latest documents |
| Timeline | April to October on the strip, the earlier entries behind "Show … earlier entries"; the appeal deadline of 23 October marked done |
| Benefits | General support and the housing allowance, each checked against its decision |
| What if | Two saved scenarios: a full-time job from November for three months, and a cheaper flat from December; open one for its months |
| Drafts | The change report on his income, submitted on 19 September; the appeal, submitted on 30 September; a data request to Kela for the data behind the income estimate, still a draft (its letter is whole: no model writes any of it) |
| Your file | Sixteen values from documents and from him, nothing waiting to be checked; a value's "Show where this comes from" |

On the replay, no agent answer was recorded on this file, so Explain, the chat, the What if
assistant and "Write the text" answer "unavailable"; on the live stack they answer live. The submitted appeal's "Demand" and "Grounds" are empty for the same
reason: a model writes them. Opening screens, the decision, a document, a scenario and the
downloads is free. Changing the file (accepting a card, moving a draft) keeps the change until
the next `just demo-reset`.

## Social assistance

Sign in as `anna.testi@example.com` (another private window, or after signing out). Her file is
Jari's, a TEST persona in Helsinki, unemployed, with five documents from 29 August to 3 October,
shown in English:

| Screen | What to show |
| --- | --- |
| Benefits | Social assistance paid, 312.45 euros for October, from his Kela decision; the housing allowance "Maybe eligible", an estimate |
| Now | "You may be entitled to housing allowance", the rules' estimate as a card; the reconsideration deadline of the social assistance decision under "Coming up" |
| Documents | Two invoices, a payslip, the decision and the Incomes Register extract, all reviewed |

On the replay, the same limits as the third stage: no agent answer was recorded on this file.

## The student pack

Sign in as `iida.testi@example.com` (another private window, or after signing out). Her file is
Iida's, a TEST persona in Helsinki, a student, shown in English: nine documents from 2024 to
28 September (five of them can't be read, on purpose) and eight months of study grant and
housing supplement in 2026, 575.38 euros a month in January to April and September to December
(task 12.5, phase 12; Kela's rules of the annual income limit, ADR-0034). The demo clock is
5 October, so October is the current month and November and December are planned. Every figure is
worked out by the rules engine from Kela's published limits; no model writes any of it, and no
agent answer is needed. Once on a dev database seeded before phase 12, run
`just corpus-sync --parameters` before `just demo`: it adds Kela's four `study_aid.*` limits, and
without them none of the screens below shows the study grant.

| Screen | What to show |
| --- | --- |
| Now | "Your earnings may pass the study grant limit for 2026": income counted for the year is projected at 27,400.00 euros, 5,036.00 over the limit of 22,364.00; Kela would recover 1,855.60 euros for 3 months of grant. The three months to give up (December and November to cancel, October to return) and the return date, April 30, 2027, with Track deadline and Dismiss. Track the deadline to show it under "Coming up" (it stays tracked until the next reset) |
| Benefits | The "Study grant income limit" card: income counted so far 18,400.00, the limit for 8 months of aid, 4,338.00 left to earn with the tolerance, the bar and the month table with each value's badge; "How the limit for 2026 was calculated" shows the steps and Kela's pages as sources |
| Benefits, What if | Move the pay slider for the months not yet recorded (arrow keys) from 3,000.00 down to 1,500.00: Kela would recover 618.53 euros for one month instead. "Try the suggested months" leaves nothing to recover |
| What if | "I take a job" at 1,500 euros a month, full time, from October for three months, replacing her current job: the result shows the "Study grant income limit" block with the same 618.53 |
| Edit the months | "Edit the months with study grant" changes the file and keeps the change until the next reset: leave it for the audience's questions, not the script |

On the replay, no agent answer was recorded on this file either. The card does not
model income from abroad, the special rules for the year studies start or end, or months with
only a student loan (the card says so); the figures are Kela's rules, not a decision of Kela's.

## Quick wins

Four small features of phase 13 that need no model and no recording (`docs/tasks/phase-13.md`;
`frontend/e2e/quick-wins.spec.ts` walks the first three, read-only). They work on the files
above; use English. The corpus must be synced on the dev database (`just corpus-sync`), or the
law's sections have no wording to open.

| Where to click | What to say |
| --- | --- |
| `eero.testi`: Benefits, the housing allowance card, "How we know this" | "Every amount can be traced back." The graph runs left to right: his Kela letter and answers, the facts in his file with who confirmed them and when, the law (938/2014) and the rule values, the calculation steps, the amount, and last the decision checked. The housing allowance is the decision's amount (412.00 euros); our own calculation differs, which is why "Show the finding" opens the card from Now. Hover or tab to a box to light up what feeds it; on a phone the columns stack and each box says in words what it comes from |
| `anna.testi`: Benefits, "Social assistance", "Our calculation for October 2026", then the link "1412/1997, section 9" | The sheet lists every wording of the section, and by default compares with the previous one: underlined text was added, struck-through text was removed, in the law's own words. "We show what the law says, not what it means for you" |
| The same, "1412/1997, section 7 a" | "A newer wording applies from" 1 December 2026: this is the wording in force on the demo day, and "See what changed" shows the next one. The picker compares any two wordings |
| `anna.testi`: Timeline, "Download calendar (.ics)" | One file, `raindeer-calendar.ics`, with the dates she has confirmed: the tracked deadline, any active obligation and any reply awaited, as all-day events without alarms. Each event has a stable UID, so calendars that support updates can match them. Proposed deadlines are left out on purpose |
| A file with a failed document (`iida.testi`: Now, the attention list), "Dismiss" | The document leaves Now but stays on Documents with its Retry; a new failure shows on Now again. This writes: do it last and reset after. Don't press Retry in a replayed demo, no intake answer was recorded for it |

The lineage and the diffs read the file and the corpus, so they need no model on either stack. The graph covers benefit amounts only; deadlines and the study grant have no
lineage yet.

## Reset between runs

`just demo-reset` resets each stack that runs, the live one (8200) and the replay (8100): it
deletes `aino.testi`'s case file through the API's `delete_account` command, then seeds
`eero.testi`'s, `anna.testi`'s and `iida.testi`'s files again in that stack's database (hers with
her study grant months). Accounts signed up on the live stack are kept. Close the private window
and open a new one, so no session is left; the next run starts at the landing page with an empty
file. Step 23 deletes the account too; the reset then finds nothing left, which is fine.

## If a step fails

| What you see | Why, and what to do |
| --- | --- |
| `just demo` stops with `demo: this is a git worktree` or `Postgres runs on …` | It was started from another checkout than the stack's. Run it from the main checkout |
| `demo: no token for aino.testi` | Keycloak isn't up or the realm or its user is missing (`docs/owner-checklist.md`) |
| `demo: seeding eero.testi@example.com: …`, `anna.testi@example.com: …` or `iida.testi@example.com: …`, for example `Keycloak refused the token request` | The realm has no such user, or another password: that file can't be seeded (`docs/owner-checklist.md`) |
| `demo: worker: 2 workers on the queue` | Another worker runs (`just worker`): stop it and start `just demo` again |
| `demo: port 8100 is taken` (or 3100, 8200, 3200) | `just api`, `pnpm dev` or an earlier demo or live stack still runs: stop it |
| `demo-reset: neither stack runs` | Start `just live` (or `just demo`) first |
| `demo: api: …` or `frontend: …` after three minutes | Look at the terminal's log; the frontend's is the file `just demo` names when it starts (`raindeer-demo-next.log` in the temporary folder) |
| `demo: a process stopped; the demo is down` | The API, the worker or the frontend exited: its error is in the terminal (or the frontend's log). Start `just demo` again |
| An agent's answer fails ("unavailable", or the letter "couldn't be written") | The request differs from the recording: a typed text, an onboarding answer or an earlier step. Don't ask again: a chat sends its earlier questions with each new one, so after one miss every later question in that thread misses too. Reset and start again from step 1, typing the question by hand and asking once, or show it on the live stack |
| A document stays "Being read" or fails | Only the two documents above are recorded for intake. Reset and start again |
| `RAINDEER_E2E_REUSE_SERVER=1, but nothing answers at http://localhost:3100` | The check ran before the demo was ready, or the demo is down: start `just demo`, wait for `demo ready`, run the check again |
| A page is slow the first time | Next compiles it on first visit: run the warm-up (setup step 4) before the audience |
| 3100 shows another account than the one you signed in with | The same browser profile signed in on 3200 too: the stacks share the session cookie. Sign out, close the window, and use a separate profile for 3200 |
| `live: the frontend build failed` | Its log is `raindeer-live-next.log` in the temporary folder; a stale `.next/dev/types` after a branch switch is the usual cause: delete that folder and start `just live` again |
| Keycloak says "Invalid parameter: redirect_uri" on 3200 | The `raindeer-web` client doesn't accept 3200 yet (`docs/owner-checklist.md`, the live stack's item) |
| Every live answer or reading fails | The gateway's budget or the provider's balance may have run out ("The live stack"): switch to the replay |

## Switching to the replay

When the spend should stop, carry on in the second profile on `http://localhost:3100`; nothing
needs restarting. The stacks have separate databases, so what was done on 3200 isn't there:

- The script starts again from step 1 on `aino.testi`, with the texts typed exactly: the replay
  answers only in the script's order.
- `eero.testi`, `anna.testi`, `iida.testi` and the quick wins look the same on both; only the
  agents' answers on those files are missing on the replay.

`just demo-live` (the replay's stack with the agents live, intake still replayed) still exists,
but the live stack does its job and more.

## The live stack

Everything is live on it: the agents and the reading of documents call the showcase models, on
its own database `raindeer_live` (tasks L.1 and L.2, `docs/tasks/showcase-live.md`).

- **Its own browser profile.** Both stacks use the same session cookie on `localhost`, so in
  one profile, signing in on one signs you in on the other as the same account.
- **Accounts.** The four demo users, seeded as on the replay; anyone can **sign up** on its
  sign-in page for a new, empty file. The account menu shows who is signed in.
- **Only TEST letters, uploaded by the presenter**: `evals/fixtures/documents/`, or letters made
  up for the day. Scans and photos go unredacted to the approved OCR model (zero data
  retention, ADR-0017); everything else goes redacted to the other hosted models. Sign-up is
  open: never let a visitor upload a real letter.
- **The date is fixed** at 5 October 2026, as on the replay, so the story's deadlines and the
  seeded files read as in this runbook; a letter made up for the day should be dated around it.
- **It costs money**: every reading and every answer is a live call. Before the day, check that
  the gateway runs the showcase mapping (`docker inspect raindeer-litellm-1` mounts
  `config.showcase.yaml`, `docs/local-environment.md`) and read its spend page and the Anthropic
  balance (prepaid, no auto-reload). The story's agent answers cost about 0.3 USD when they were
  recorded (task 9.4), one scanned payslip read at most 0.01 USD (task L.1): keep a few dollars of
  balance, and read the spend after the day. Both stacks share the one gateway and budget.

Readings and answers can take up to a minute. After the event `raindeer_live` can be dropped by
hand. If the first start was cut short while syncing the corpus, drop `raindeer_live` and start
again.

## On an Android phone

Chrome on the phone reaches the Mac's ports as `localhost` over USB, so sign-in works unchanged
(Keycloak accepts only `localhost` addresses; the Mac's network address breaks it).

1. Once: on the phone, Developer options, USB debugging on; on the Mac,
   `brew install android-platform-tools`.
2. Connect the cable, unlock the phone and allow the Mac ("Always allow from this computer").
   `adb devices` then lists the phone as `device`; `unauthorized` means the prompt wasn't
   accepted: replug with the phone unlocked.
3. Forward the ports, again after each reconnect:

   ```bash
   adb reverse tcp:3200 tcp:3200
   adb reverse tcp:3100 tcp:3100
   adb reverse tcp:8080 tcp:8080
   ```

4. Open `http://localhost:3200` (the replay: 3100) in Chrome on the phone. Use one stack at a
   time there, or sign out before switching: the phone's Chrome shares the session cookie too.
   Android Chrome has no PDF viewer, so a document's page offers "Open the original" in place of
   the PDF beside the review.

## Recording again

The committed cassettes are the recording on the showcase mapping (ADR-0027, amendment
2026-11-18). A change to the story's steps, an agent's prompt or tools, the redaction, the
uploaded documents or the demo instant means recording again, on the showcase mapping:
`evals/fixtures/llm/demo/README.md`.
