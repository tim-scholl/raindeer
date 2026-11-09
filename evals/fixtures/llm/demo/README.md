# Demo agent cassettes (ADR-0027, amendment 2026-11-08)

The agents' answers for the demo stack, recorded on the Aleksi story (`frontend/e2e/aleksi.spec.ts`)
on the demo instant 2026-10-05 09:00. Each process writes its own cassette:

- `api.json`: the chat's calls (the API)
- `worker.json`: the explanations, the drafter's texts and their verification (the worker)

`just demo-up` replays them with the intake cassettes in `../intake/`; nothing is sent to a model.

## Recording

Needs the full local stack (`just up`, Keycloak), the gateway's keys in `infra/compose/.env` and a
key holder present: the agents' calls are live and cost money (well under 1 USD for one run on the
development mapping). Intake still replays.

```sh
just demo-record                 # terminal 1: API and worker, agents live
just e2e aleksi                  # terminal 2: the story, once (Playwright starts the frontend)
```

Each process rewrites its cassette from its first call in a run, so one run of the story replaces
both. Stop the stack, start `just demo-up` and run the story again: it must pass with nothing sent
to a model.

Record again after a change to the story's steps, an agent's prompt or the demo instant: the
requests no longer match and the agents fail as unavailable. CI doesn't run the stack, so it
doesn't notice.
