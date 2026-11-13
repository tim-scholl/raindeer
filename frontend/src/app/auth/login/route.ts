import { NextResponse, type NextRequest } from "next/server";

import { LOCALE_COOKIE, pickLocale } from "@/i18n/locale";
import { cookieOptions, LOGIN_COOKIE, seal } from "@/lib/session/cookie";
import { startLogin } from "@/lib/session/oidc";
import { safeReturnTo } from "@/lib/session/session";

const LOGIN_MAX_AGE = 300;

/**
 * Starts Keycloak's authorization code flow with PKCE and state (ADR-0026), in the language the
 * app's pages are in; `register=1` opens the registration page first (ADR-0030).
 */
export async function GET(request: NextRequest) {
  const params = request.nextUrl.searchParams;
  const { url, login } = await startLogin(
    safeReturnTo(params.get("returnTo")),
    {
      locale: pickLocale(
        request.headers.get("accept-language"),
        request.cookies.get(LOCALE_COOKIE)?.value,
      ),
      register: params.get("register") === "1",
    },
  );
  const response = NextResponse.redirect(url);
  response.cookies.set(LOGIN_COOKIE, await seal(login, LOGIN_MAX_AGE), {
    ...cookieOptions,
    maxAge: LOGIN_MAX_AGE,
  });
  return response;
}
