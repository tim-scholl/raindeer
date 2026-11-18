# Demo agent cassettes (ADR-0027, amendment 2026-11-08)

The agents' answers for the demo stack, recorded on the Aleksi story (`frontend/e2e/aleksi.spec.ts`)
on the demo instant 2026-10-05 09:00. Each process writes its own cassette:

- `api.json`: the chat's calls and the What if assistant's (the API)
- `worker.json`: the explanations, the drafter's texts and their verification (the worker)

`just demo-up` replays them with the intake cassettes in `../intake/`; nothing is sent to a model.

## Recording

Needs the full local stack (`just up`, Keycloak), the gateway's keys in `infra/compose/.env` and a
key holder present: the agents' calls are live and cost money (well under 1 USD for one run on the
development mapping). Intake still replays. Stop the dev stack first (`just api`, `just worker`,
Next): `demo-record` and Playwright need ports 8100 and 3100, and a second worker on the same
queue would take the explanation and drafter jobs live, on the real clock.

```sh
just demo-record                 # terminal 1: API and worker, agents live
just e2e aleksi --project=default  # terminal 2: the story, once (Playwright starts the frontend)
```

`--project=default`: a plain `just e2e aleksi` also runs the `reduced-motion` project, a second
live run that rewrites the cassettes again.

Each process rewrites its cassette from its first call in a run, so one run of the story replaces
both. Stop the stack, start `just demo-up` and run the story again: it must pass with nothing sent
to a model.

The story asks the What if assistant one question (a job from November, 1,600 euros a month for
three months) and opens its simulation in the form. The simulation needs an earned income in the
file, so the story uploads and reviews a payslip first (intake replays); without it the engine has
no baseline and the assistant asks for the wages instead of calculating. While the form opens, the
page's `Date` reads the demo instant: the form offers months from the browser's today.

Record again after a change to the story's steps up to the What if question, an agent's prompt
(the chat's, the explainer's, the drafter's, `verify_claim`'s or the What if assistant's) or
tools, the redaction, the document the story uploads or the demo instant: the requests no longer
match and the agents fail as unavailable. The chat may answer without proposing to track the
deadline; the run then fails at "Accept": record again. The last recording's date, prompts and
spend are in `docs/tasks/alignment.md` (task A.4). CI doesn't run the stack, so it
doesn't notice.
