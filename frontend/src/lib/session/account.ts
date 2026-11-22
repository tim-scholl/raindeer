import { decodeJwt } from "jose";
import { cookies } from "next/headers";

import { SESSION_COOKIE, unseal } from "./cookie";

/** Who is signed in, as the shell and Settings show it; never stored or sent anywhere. */
export type SignedIn = {
  /** The first name for the side bar, e.g. "Aino". */
  givenName: string;
  /** The full name, e.g. "Aino Testi". */
  name: string;
  email: string | null;
};

const text = (value: unknown) =>
  typeof value === "string" && value.trim() ? value.trim() : null;

/**
 * The names from the access token's `profile` and `email` claims. The ID token isn't kept
 * (ADR-0026) and `GET /v1/me` serves no name, but Keycloak puts the same claims in the access
 * token. Decoded, not verified: the token comes from our own sealed cookie.
 */
export function signedInAs(accessToken: string): SignedIn | null {
  let claims: Record<string, unknown>;
  try {
    claims = decodeJwt(accessToken);
  } catch {
    return null;
  }
  const email = text(claims.email);
  const name = text(claims.name) ?? text(claims.given_name);
  // No name: the email stands in for it, and isn't shown a second time.
  if (!name)
    return email ? { givenName: email, name: email, email: null } : null;
  return { givenName: text(claims.given_name) ?? name, name, email };
}

/** The account of the session cookie on this request; null when signed out. */
export async function currentAccount(): Promise<SignedIn | null> {
  const session = await unseal((await cookies()).get(SESSION_COOKIE)?.value);
  return session ? signedInAs(session.accessToken) : null;
}
