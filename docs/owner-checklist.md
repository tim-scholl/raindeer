# Owner checklist

Steps only the owner can do: accounts, hardware, secrets, test data, decisions.
Tick items here so agents can see what's available. Never paste secrets into this file.

## Repository and dev machine (before task 0.1)

- [x] Private Git repository created, `main` protected, Actions enabled
- [x] Two Claude Docs exported as Markdown to `docs/product-concept.md` and `docs/implementation-plan.md`
- [x] Installed: Docker with Compose, Git, uv, Python 3.12, Node 22 LTS, pnpm, just
- [x] Claude Code installed; project trusted so `.claude/settings.json` applies
- [x] Hook scripts executable: `chmod +x .claude/hooks/*.sh`

## Phase 1 decisions (before task 1.1)

- [x] ADR-0008 (command framework), ADR-0009 (encryption and deletion) and ADR-0010 (API authentication) accepted or amended

## Models on Unraid (before phase 2)

- [ ] Exact Ollama tag per role alias recorded in `docs/local-environment.md`
- [ ] Ollama configured: `OLLAMA_HOST`, `OLLAMA_CONTEXT_LENGTH` (e.g. 32768), `OLLAMA_KEEP_ALIVE`, `OLLAMA_MAX_LOADED_MODELS`
- [ ] vLLM reranker: model name, port and endpoint recorded; one test request works
- [ ] OCR engine: endpoint, input and output format recorded; tested on one sample PDF
- [ ] Unraid reachable only from the LAN or a Tailscale tailnet, with a stable hostname
- [ ] From the dev machine: Ollama `/api/tags`, one `/v1/chat/completions` call and one rerank call succeed

## Secrets (after task 0.3 creates `.env.example`)

- [ ] `.env` created: database passwords, `LITELLM_MASTER_KEY`, Keycloak admin password, Langfuse secrets, 32-byte app master key
- [ ] All of them stored in a password manager; `.env` never committed

## First start (end of phase 0)

- [ ] `just up` runs; Keycloak, LiteLLM admin UI and Mailpit open
- [ ] Langfuse project and API keys created and added to `.env`
- [ ] Logged in with the Keycloak test user
- [ ] Open WebUI connected to LiteLLM

## Test data (before phase 3)

- [ ] 15–20 synthetic documents covering catalog v1, each marked TEST, fictional names, identity codes from the test range (individual number 900–999)
- [ ] Expected extraction written by hand for each (the golden set)
- [ ] Optional: own real documents, kept in `evals/private/` (git-ignored), never committed
- [ ] 10–15 reference calculations from Kela's online calculators (inputs, outputs, date)

## Decisions along the way

- [ ] End of phase 2: model per alias, from the smoke and quality tests
- [ ] End of the phase 6 spike: OpenFisca or plain Python rules
- [ ] Before staging: cloud provider, FTN broker test account, domain, DPIA, legal review
