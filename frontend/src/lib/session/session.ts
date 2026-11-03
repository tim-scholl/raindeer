import { NextResponse, type NextRequest } from "next/server";

import { appOrigin, seal, unseal, type Session } from "./cookie";
import { refresh } from "./oidc";

const REFRESH_MARGIN_S = 30;

export const needsRefresh = (session: Session) =>
  session.expiresAt - Date.now() / 1000 < REFRESH_MARGIN_S;

/**
 * The session sealed in `value`, refreshed when under 30 s are left (ADR-0026), with the new
 * cookie value in `sealed`; null when signed out or when the refresh failed.
 */
export async function freshSession(
  value: string | undefined,
): Promise<{ session: Session; sealed?: string } | null> {
  const session = await unseal(value);
  if (!session) return null;
  if (!needsRefresh(session)) return { session };
  try {
    const next = await refresh(session);
    return { session: next, sealed: await seal(next) };
  } catch (error) {
    // The name only: openid-client's messages can quote the token response.
    console.warn("session refresh failed:", (error as Error).name);
    return null;
  }
}

/** A path inside the app to return to after sign-in; anything else (another host) is `/now`. */
export function safeReturnTo(value: string | null): string {
  if (!value?.startsWith("/")) return "/now";
  // Resolved as the browser will: the URL parser drops tabs and newlines (`/\t/evil.example`),
  // and dot segments can leave a path starting `//` (`/.//evil.example`), another host when the
  // callback resolves it again.
  const url = new URL(value, appOrigin);
  return url.origin === appOrigin && !url.pathname.startsWith("//")
    ? url.pathname + url.search + url.hash
    : "/now";
}

/** CSRF check for mutating requests, on top of `SameSite=Lax` (ADR-0026). */
export const sameOrigin = (request: NextRequest) =>
  request.headers.get("origin") === appOrigin;

export const forbidden = () =>
  NextResponse.json({ detail: "forbidden_origin" }, { status: 403 });
