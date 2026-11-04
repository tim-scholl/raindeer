import { NextResponse, type NextRequest } from "next/server";

import { cookieOptions, LOGIN_COOKIE, seal } from "@/lib/session/cookie";
import { startLogin } from "@/lib/session/oidc";
import { safeReturnTo } from "@/lib/session/session";

const LOGIN_MAX_AGE = 300;

/** Starts Keycloak's authorization code flow with PKCE and state (ADR-0026). */
export async function GET(request: NextRequest) {
  const { url, login } = await startLogin(
    safeReturnTo(request.nextUrl.searchParams.get("returnTo")),
  );
  const response = NextResponse.redirect(url);
  response.cookies.set(LOGIN_COOKIE, await seal(login, LOGIN_MAX_AGE), {
    ...cookieOptions,
    maxAge: LOGIN_MAX_AGE,
  });
  return response;
}
