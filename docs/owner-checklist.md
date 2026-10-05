# Owner checklist

Steps only the owner can do: accounts, hardware, secrets, test data, decisions.
Tick items here so agents can see what's available. Never paste secrets into this file.

## Repository and dev machine (before task 0.1)

- [x] Private Git repository created, `main` protected, Actions enabled
- [x] After task 0.6: `main`'s branch protection requires the CI checks `backend` and `frontend` to pass (set up 2026-09-29)
- [x] Two Claude Docs exported as Markdown to `docs/product-concept.md` and `docs/implementation-plan.md`
- [x] Installed: Docker with Compose, Git, uv, Python 3.12, Node 22 LTS, pnpm, just
- [x] Claude Code installed; project trusted so `.claude/settings.json` applies
- [x] Hook scripts executable: `chmod +x .claude/hooks/*.sh`

## Phase 1 decisions (before task 1.1)

- [x] ADR-0008 (command framework), ADR-0009 (encryption and deletion) and ADR-0010 (API authentication) accepted or amended

## Model providers (before phase 2)

- [x] ADR-0012 reviewed and accepted (2026-09-29)
- [x] Data policy for hosted providers: interim rule decided with the other developers (2026-10-02, ADR-0012 amendment): only synthetic test data goes to hosted providers or shared services; phase 2 runs on local models
- [ ] Full data policy (ADR-0012's open question) before any real person's data goes to a hosted provider or a shared service
- [x] Provider (local or hosted) and model or tag per role alias recorded in `docs/local-environment.md` (2026-10-02; rerank unmapped until phase 5)
- [x] ADR-0013 (LLM client, record-and-replay, `raindeer-ocr`) and ADR-0014 (tracing, prompt versions) reviewed and accepted (2026-10-02)
- [ ] If local on Unraid: Ollama configured (`OLLAMA_CONTEXT_LENGTH`, e.g. 32768, `OLLAMA_KEEP_ALIVE`, `OLLAMA_MAX_LOADED_MODELS`); reranker and OCR engine endpoints recorded and tested once; stable hostname
- [ ] If hosted: accounts created, API keys in `.env` only, each provider's region, retention and training terms noted
- [ ] From the dev machine, through LiteLLM: one chat, one embedding and one rerank call succeed — chat (all six chat aliases), image and embedding succeeded 2026-10-02 (task 2.1); the client's embedding call needed `additional_drop_params` for `encoding_format` (task 2.8); rerank open: not mapped until phase 5

## Shared gateway (when the team switches to hosted providers; not for phase 2, ADR-0012 amendment 2026-10-02)

- [ ] Server chosen for LiteLLM (and Langfuse); exposure chosen from ADR-0012's options, so peers reach only the LiteLLM port
- [ ] One LiteLLM virtual key per developer, limited to `raindeer-*`; master key and provider keys stay on the server

## Secrets (after task 0.3 creates `.env.example`)

- [ ] `.env` created: database passwords, `LITELLM_MASTER_KEY`, Keycloak admin password, Langfuse secrets, 32-byte app master key
- [ ] All of them stored in a password manager; `.env` never committed

## First start (end of phase 0)

- [ ] `just up` runs; Keycloak, LiteLLM admin UI and Mailpit open
- [ ] `just up-full` runs; logged in to Langfuse (http://localhost:3000) and Open WebUI (http://localhost:3001) with the accounts from `.env` — the Langfuse project, its API keys and Open WebUI's LiteLLM connection are set up from `.env` on the first start (task 0.4)
- [ ] Logged in with the Keycloak test user

## Test data (before phase 3)

- [ ] 15–20 synthetic documents covering catalog v1, each marked TEST, fictional names, identity codes from the test range (individual number 900–999)
- [ ] Expected extraction written by hand for each (the golden set)
- [ ] Optional: own real documents, kept in `evals/private/` (git-ignored), never committed
- [ ] 10–15 reference calculations from Kela's online calculators (inputs, outputs, date)

## Decisions along the way

- [x] End of phase 2: model per alias, from the smoke and quality tests — 2026-10-05 (task 2.8): the dev mapping in `docs/local-environment.md` stays, as an MVP choice
- [ ] End of the phase 6 spike: OpenFisca or plain Python rules
- [ ] Before staging: cloud provider, FTN broker test account, domain, DPIA, legal review
