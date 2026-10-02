# ADR-0010: API authentication with Keycloak access tokens

- Status: Accepted
- Date: 2026-09-28
- Amended: 2026-09-30 (503 when the keys can't be fetched; internal JWKS URL; see Amendments)

## Context

Keycloak is the identity provider (FTN broker later, as a Keycloak identity provider). ADR-0003
makes Next.js a backend-for-frontend that holds the browser session and forwards the access token
to FastAPI. Phase 1 needs the API to validate those tokens and map them to case-file users. The
plan names no JWT library.

## Decision

- The API is a resource server. It accepts `Authorization: Bearer <access token>` and validates:
  - signature against the realm's JWKS, keys cached and refetched on an unknown `kid`
  - algorithm allowlist `RS256` only (rejects `none` and HMAC algorithms)
  - `iss` equal to the configured issuer; `aud` contains `raindeer-api`
  - `exp` and `nbf` with 30 seconds leeway; `sub` present
- Library: PyJWT with the `crypto` extra (its JWKS client), approved by the owner on 2026-09-28.
- Settings: `RAINDEER_OIDC_ISSUER`, `RAINDEER_OIDC_AUDIENCE`. Keycloak's issuer must be the same
  from the browser, the API container and tests; set Keycloak's hostname explicitly.
- Realm: an audience mapper adds `raindeer-api` to access tokens. The web client is confidential
  (authorization code + PKCE) because Next.js runs server-side. The dev realm also has two
  fictional test users and a dev-only client with direct access grants for tests and scripts;
  that client never exists in a production realm.
- User mapping: look up `users.keycloak_sub`. If none, dispatch `register_user` as the system
  actor (creates the user and the DEK). A unique constraint on `keycloak_sub` handles two first
  requests racing. No other claims (name, email, identity code) are stored.
- Agents never hold tokens; they run inside an authenticated user's request (actor `agent`,
  ADR-0008). Worker jobs act as `system` in-process, without tokens.
- Tokens and claims are never logged.

## Consequences

The API is stateless per request and works the same behind the BFF, in tests and from scripts.
Unit tests sign tokens with a locally generated key and a stub JWKS; one integration test runs
against the dev Keycloak. Token revocation takes effect only at expiry, so access tokens stay
short-lived (5 minutes or less, set in the realm).

## Alternatives considered

- Token introspection on every request: revocation is immediate, but every call depends on
  Keycloak being up and adds latency.
- joserfc or Authlib: more complete JOSE support than validation needs.
- Sessions in FastAPI: duplicates what the BFF already does.

## Amendments

**2026-09-30 — unreachable keys, JWKS URL and implementation details (owner-approved, task
1.5).**
- If the realm's signing keys are unavailable, the API answers 503 `auth_unavailable`, not
  401: the caller's token may be fine. That covers no answer, a body that isn't a JSON key set
  (e.g. a proxy's error page) and a key set without a usable signing key (`use: sig` or none,
  with a `kid`). After a failed fetch the API doesn't fetch again for 5 seconds and answers 503
  at once, so requests don't queue behind the fetch timeout (5 seconds) while Keycloak is down.
  A cached key set keeps serving until it expires; there is no stale fallback after that. Every other
  rejection is 401 `invalid_token` with `WWW-Authenticate: Bearer error="invalid_token"`; a
  missing or non-bearer `Authorization` header is 401 `not_authenticated`.
- `RAINDEER_OIDC_JWKS_URL` (optional) sets where the keys are fetched, for an API or worker in a
  container that can't reach the issuer's host. It defaults to Keycloak's
  `<issuer>/protocol/openid-connect/certs`; the `iss` check always uses `RAINDEER_OIDC_ISSUER`.
  No discovery document is read. The API refuses to start without the issuer, and an issuer
  with a trailing slash is refused (Keycloak's `iss` has none).
- The token header is checked before any key lookup: `alg` must be `RS256` and `kid` present,
  so `none` and HMAC tokens never cause a JWKS fetch. PyJWT's JWKS client caches the key set for
  5 minutes; an unknown `kid` forces one refetch, at most once per 30 seconds, so forged key ids
  can't make the API hammer Keycloak. A rotated key can therefore take up to 30 seconds to be
  accepted.
- Required claims: `exp`, `iss`, `aud` and a non-empty `sub`; `nbf` and `iat` are checked when
  present. Validation runs in a worker thread because the key fetch blocks.
- Logs carry only a fixed reason code (`expired`, `audience`, `unknown_key`, …; for 503
  `fetch_failed`, `retry_later`, `no_signing_keys`); the PyJWT exception, whose message can
  quote claims, is not chained.
- The audience mapper is set on each client (access tokens only), not as a realm client scope:
  a realm import that defines `clientScopes` replaces Keycloak's built-in scopes. The dev client
  is `raindeer-dev` (public, password grant only); `just token <user>` uses it.
- First sign-in dispatches `register_user` with the system actor `first_sign_in` and a fresh
  idempotency key; a racing registration fails on `uq_users_keycloak_sub`, and the dispatcher's
  retry replays the winner's result.
