# ADR-0003: Custom Next.js frontend; Open WebUI only as an internal workbench

- Status: Accepted
- Date: 2026-09-25

## Context

The product is object-first: dashboard views of the case file, with chat as one channel scoped
to the object in view. Complete chat applications (Open WebUI, LibreChat, LobeChat) are
chat-first and conversation-centred, built for organisations' internal use, and would need a
deep fork. Open WebUI's licence (since v0.6.6) requires visible Open WebUI branding for
deployments above 50 users unless an enterprise licence is obtained.

## Decision

- Custom Next.js PWA (App Router, TypeScript, Tailwind, shadcn/ui), assembled from components:
  assistant-ui and the Vercel AI SDK for the chat panel, TanStack Query, a client generated from
  FastAPI's OpenAPI schema. Capacitor later for reliable push.
- Next.js holds no business logic. It renders pages and handles the browser session
  (backend-for-frontend for Keycloak login, forwarding the access token to FastAPI).
- Open WebUI runs internally (compose profile `workbench`) against LiteLLM and the chat endpoint,
  for testing and evaluation sessions only.

## Consequences

Full control over the dashboard, provenance display, accessibility and privacy model. The chat
panel is built from tested components rather than from scratch. The FastAPI chat stream must
match the AI SDK's stream format, via Pydantic AI's adapter or a small translating route handler.

## Alternatives considered

- Building on Open WebUI or LibreChat: saves the cheap part (chat), obstructs the expensive part
  (object views), plus licence and privacy-model mismatch.
- SvelteKit: equally backend-agnostic, but assistant-ui is React-only.
