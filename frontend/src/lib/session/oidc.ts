import * as client from "openid-client";

import type { Locale } from "@/i18n/locale";

import { appOrigin, type LoginState, type Session } from "./cookie";

const issuer =
  process.env.RAINDEER_OIDC_ISSUER ?? "http://localhost:8080/realms/raindeer";
const CLIENT_ID = "raindeer-web";
/** Keycloak's account console: the sign-in account, which deleting the case file keeps. */
export const accountConsoleUrl = `${issuer}/account`;
const redirectUri = `${appOrigin}/auth/callback`;

let configuration: Promise<client.Configuration> | undefined;

// Discovered once per process; a failure (Keycloak not up yet) is retried on the next call.
function oidc(): Promise<client.Configuration> {
  if (!configuration) {
    const secret = process.env.KEYCLOAK_WEB_CLIENT_SECRET;
    if (!secret) throw new Error("KEYCLOAK_WEB_CLIENT_SECRET is not set");
    configuration = client.discovery(
      new URL(issuer),
      CLIENT_ID,
      secret,
      undefined,
      // The local realm is plain HTTP (http://localhost:8080).
      issuer.startsWith("http:")
        ? { execute: [client.allowInsecureRequests] }
        : undefined,
    );
    configuration.catch(() => (configuration = undefined));
  }
  return configuration;
}

function toSession(
  tokens: client.TokenEndpointResponse & client.TokenEndpointResponseHelpers,
  previousRefreshToken?: string,
): Session {
  const refreshToken = tokens.refresh_token ?? previousRefreshToken;
  if (!refreshToken) throw new Error("no refresh token");
  return {
    accessToken: tokens.access_token,
    refreshToken,
    expiresAt: Math.floor(Date.now() / 1000) + (tokens.expiresIn() ?? 0),
  };
}

export type LoginOptions = { locale: Locale; register: boolean };

/**
 * What the credential pages are asked for (ADR-0030): the app's language (`ui_locales`) and, for
 * a sign-up, the registration page first (`prompt=create`, Keycloak 26).
 */
export function loginParameters({
  locale,
  register,
}: LoginOptions): Record<string, string> {
  return register
    ? { ui_locales: locale, prompt: "create" }
    : { ui_locales: locale };
}

/** Keycloak's authorization URL and the login state to keep until the callback. */
export async function startLogin(
  returnTo: string,
  options: LoginOptions,
): Promise<{ url: URL; login: LoginState }> {
  const verifier = client.randomPKCECodeVerifier();
  const state = client.randomState();
  const url = client.buildAuthorizationUrl(await oidc(), {
    redirect_uri: redirectUri,
    scope: "openid",
    code_challenge: await client.calculatePKCECodeChallenge(verifier),
    code_challenge_method: "S256",
    state,
    ...loginParameters(options),
  });
  return { url, login: { verifier, state, returnTo } };
}

/** Exchanges the callback's code for tokens, checking the state and the PKCE verifier. */
export async function finishLogin(
  callbackUrl: URL,
  login: LoginState,
): Promise<Session> {
  const tokens = await client.authorizationCodeGrant(
    await oidc(),
    callbackUrl,
    { pkceCodeVerifier: login.verifier, expectedState: login.state },
  );
  return toSession(tokens);
}

export async function refresh(session: Session): Promise<Session> {
  const tokens = await client.refreshTokenGrant(
    await oidc(),
    session.refreshToken,
  );
  return toSession(tokens, session.refreshToken);
}

/** Keycloak's end-session URL; without the ID token, Keycloak asks the user to confirm. */
export async function logoutUrl(): Promise<URL> {
  return client.buildEndSessionUrl(await oidc(), {
    client_id: CLIENT_ID,
    post_logout_redirect_uri: `${appOrigin}/`,
  });
}
