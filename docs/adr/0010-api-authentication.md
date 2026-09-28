# ADR-0010: API authentication with Keycloak access tokens

- Status: Accepted
- Date: 2026-09-28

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
