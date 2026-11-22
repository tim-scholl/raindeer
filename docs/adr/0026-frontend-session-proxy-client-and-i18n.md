# ADR-0026: Frontend session, API proxy, generated client and i18n

- Status: Accepted (owner, 2026-11-02)
- Date: 2026-10-30

## Context

ADR-0003 makes Next.js a backend-for-frontend (BFF): it holds the browser session from Keycloak
and forwards the access token to FastAPI, which validates it as a resource server (ADR-0010).
The realm already has the confidential web client `raindeer-web` (authorization code + PKCE,
redirect `http://localhost:3100/*`), access tokens live 300 seconds. The plan names TanStack
Query and openapi-typescript for data, but no OIDC library, session store, i18n library or
frontend test libraries beyond Vitest, Playwright and axe-core. Findings are rendered from kind
and payload through i18n files (ADR-0011). The frontend is still the phase 0 scaffold; its
`package.json` carries a stray `cn` package (the house `cn` lives in `src/lib/utils.ts`).

## Decision

**Session (BFF).**
- `openid-client` (v6) runs the authorization code flow with PKCE and `state` against Keycloak
  as the confidential client `raindeer-web`; the client secret is a server-only environment
  variable, the existing `KEYCLOAK_WEB_CLIENT_SECRET` (`.env.example` already names it). No discovery at request time beyond
  the library's cached issuer metadata.
- The session is an encrypted, `HttpOnly`, `Secure` (except on `localhost`), `SameSite=Lax`
  cookie holding the access token, refresh token and expiry, encrypted with `jose` (JWE, `dir`
  + `A256GCM`) under `RAINDEER_WEB_SESSION_KEY`. The ID token isn't kept; logout uses Keycloak's
  end-session endpoint with `client_id` and `post_logout_redirect_uri`. If the cookie exceeds
  4 KB the task splits it into numbered chunks; no server-side session store.
- The BFF refreshes the access token when less than 30 seconds remain. A failed refresh clears
  the cookie and sends the user to sign in.
- Tokens never reach browser JavaScript and are never logged.

**API proxy.**
- One route handler, `app/api/v1/[...path]/route.ts`, forwards every `/api/v1/*` request to the
  API (`RAINDEER_API_URL`, default `http://127.0.0.1:8100`) with `Authorization: Bearer`, and
  streams request and response bodies unchanged (uploads, the document file download, the
  phase 7 SSE stream). It forwards only the headers the API needs and strips `Cookie`.
- Mutating requests (`POST`) are refused with 403 unless `Origin` equals the app's origin (CSRF,
  on top of `SameSite=Lax`).
- The API's status codes and error bodies pass through; the UI maps them.

**Client and data.**
- `openapi-typescript` generates types from the committed `backend/openapi.json` into
  `src/lib/api/schema.d.ts` (generated, committed, checked for drift in `just lint`);
  `openapi-fetch` is the typed client, pointed at `/api/v1`. No hand-written request types.
- TanStack Query holds server state. Every command goes through one `useCommand` hook that sends
  a fresh idempotency key per user action and invalidates the views after success. The views'
  `actions` lists decide which buttons an object shows; the UI doesn't re-derive them.

**i18n.**
- `next-intl` without locale routing: the locale comes from the user's preference
  (`GET /v1/me`, task 8.1), falling back to the browser's `Accept-Language` among `fi`, `sv`,
  `en`, then `fi`. Messages live in `src/messages/<locale>/<area>.json`, one file per screen area,
  so parallel tasks don't edit one file. A Vitest test fails when a key exists in one locale and
  not the others.
- Numbers, amounts and dates are formatted with `Intl` in the active locale (`fi-FI`, `sv-FI`,
  `en-FI`); values come from the API as engines produced them.

**Tests.** Vitest with `jsdom`, Testing Library and `axe-core` for components; Playwright with
`@axe-core/playwright` for end-to-end flows against the local stack.

**Dependencies** (owner approval needed; versions pinned in the task that adds them):
runtime `openid-client`, `jose`, `openapi-fetch`, `@tanstack/react-query`, `next-intl`; later
`@serwist/next` (8.12) and `@assistant-ui/react` with the AI SDK (`ai`, `@ai-sdk/react`;
pinned in 8.3, where phase 7's stream framing, ADR-0023, is confirmed against them, and used in
8.13); dev `openapi-typescript`, `jsdom`, `@testing-library/react`,
`@testing-library/user-event`, `axe-core`, `@playwright/test`, `@axe-core/playwright`. The stray
`cn` package is removed.

## Consequences

The browser never holds a token; the API stays a plain resource server and sees every request
the same way as from tests and scripts. Every API call costs one extra hop through Next.js. The
cookie limits what the session may hold. Generated types follow `backend/openapi.json`, so a
backend change reaches the frontend as a regenerate-and-fix step; phases 7 and 8 both change
that generated file, and a conflict is resolved by regenerating it, never by hand.

## Alternatives considered

- Auth.js (NextAuth v5): Keycloak provider out of the box, but token refresh is hand-written in
  callbacks anyway, and it brings its own session and adapter model.
- Tokens in the browser (public client, SPA): simpler, but tokens become reachable from scripts;
  ADR-0003 chose the BFF.
- Calling FastAPI directly from the browser with CORS: needs the token in the browser.
- Locale in the URL (`/fi/now`): shareable links per language, but the language is a user
  preference stored in the case file, and links would carry it twice.
- Orval or openapi-react-query: generate hooks too; more generated surface than the one
  `useCommand` hook and a few query hooks need.

## Amendments

**2026-11-03 — `cn` stays; the assistant-ui AI SDK runtime is added (task 8.3, owner Parke).**
- The `cn` package isn't stray: `src/lib/utils.ts` re-exports it, and it replaces `clsx` with
  `tailwind-merge` (a later Tailwind class wins, as its test checks). Removing it would add those
  two packages instead; it stays.
- `@assistant-ui/react-ai-sdk` (runtime) is approved with the other assistant-ui and AI SDK
  packages: it holds `useAISDKRuntime`, which connects `useChat` to assistant-ui; without it the
  bridge is a hand-written external-store runtime.
- Versions are pinned exactly, about a week old at pinning (pnpm's release-age policy refuses
  anything newer than a day, and no exception is added): `ai` 7.0.154, `@ai-sdk/react`
  4.0.158, `@assistant-ui/react` 0.15.31, `@assistant-ui/react-ai-sdk` 1.4.20,
  `@tanstack/react-query` 5.105.0, `openapi-fetch` 0.17.0, `next-intl` 4.14.9, `openid-client`
  6.8.8, `jose` 6.2.13; dev `openapi-typescript` 7.13.0, `jsdom` 30.1.3,
  `@testing-library/react` 16.3.3, `@testing-library/user-event` 14.6.8, `axe-core` 4.14.0,
  `@playwright/test` 1.64.1, `@axe-core/playwright` 4.14.0. `@serwist/next` comes with 8.12.
- The client's base URL is `/api`: the generated paths already start with `/v1`, so requests go
  to the proxy's `/api/v1/*`.

**2026-11-03 — Serwist in configurator mode (task 8.12, owner Parke).**
- Next 16 builds with Turbopack, and `@serwist/next`'s next.config plugin is a webpack plugin
  (it would need `next build --webpack`). Serwist's configurator mode is used instead:
  `serwist.config.mjs` (`@serwist/next/config`) and `serwist build` after `next build`, which
  compiles `src/app/sw.ts` with esbuild into `public/sw.js` (git-ignored). `next.config.ts` is
  unchanged.
- Dependencies, all dev (build time only), pinned exactly: `@serwist/next` 9.5.13,
  `@serwist/cli` 9.5.13, `serwist` 9.5.13 and `esbuild` 0.28.2 (`@serwist/cli`'s peer; its
  install script stays off in `allowBuilds`, the platform binary comes as an optional package).
- The worker precaches the app shell only (the build's static files, `public/`, `/offline`) and
  caches nothing at runtime: Serwist's `defaultCache` would keep API and page responses, the
  case file, on the device. The API proxy answers `Cache-Control: no-store` when the API sends
  no `Cache-Control`, so the browser's HTTP cache doesn't keep them either.

**2026-11-22 — The signed-in name from the access token (task L.2, owner).**
- The account menu, the "More" sheet and Settings show who is signed in. The `(app)` layout
  reads the session cookie on the server and decodes the access token's `given_name`, `name` and
  `email` claims (`src/lib/session/account.ts`); only those three strings reach the client, the
  token doesn't, and nothing is logged. The ID token is still not kept, and `GET /v1/me` is
  unchanged.
- The claims come from Keycloak's default `profile` and `email` client scopes: the app asks only
  for `openid`, and `raindeer-web` sets no scopes of its own. Without a name the email stands in;
  without either the menu says "Account".
