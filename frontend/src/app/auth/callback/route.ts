import createClient from "openapi-fetch";
import { NextResponse, type NextRequest } from "next/server";

import { LOCALE_COOKIE, localeCookieOptions } from "@/i18n/locale";
import type { components, paths } from "@/lib/api/schema";
import {
  appOrigin,
  cookieOptions,
  LOGIN_COOKIE,
  SESSION_COOKIE,
  seal,
  unseal,
  type LoginState,
  type Session,
} from "@/lib/session/cookie";
import { finishLogin } from "@/lib/session/oidc";

const api = createClient<paths>({
  baseUrl: process.env.RAINDEER_API_URL ?? "http://127.0.0.1:8100",
});

/** The user's preferences and onboarding state; undefined when the API is unreachable. */
async function me(
  session: Session,
): Promise<components["schemas"]["MeView"] | undefined> {
  const { data } = await api
    .GET("/v1/me", {
      headers: { authorization: `Bearer ${session.accessToken}` },
    })
    .catch(() => ({ data: undefined }));
  return data;
}

export async function GET(request: NextRequest) {
  const login = await unseal<LoginState>(
    request.cookies.get(LOGIN_COOKIE)?.value,
  );
  // Expired or missing (an old tab, a replayed URL): start again.
  if (!login) return NextResponse.redirect(new URL("/auth/login", appOrigin));

  let session: Session;
  try {
    const { pathname, search } = request.nextUrl;
    session = await finishLogin(new URL(pathname + search, appOrigin), login);
  } catch (error) {
    // The name only: openid-client's messages can quote the token response.
    console.warn("sign-in failed:", (error as Error).name);
    return NextResponse.redirect(new URL("/auth/error", appOrigin));
  }

  // The deal screen comes first until the required onboarding is done; the session doesn't know
  // a first sign-in, `GET /v1/me` knows what is missing. An unreachable API falls through.
  const profile = await me(session);
  const onboarding = Boolean(profile?.onboarding.missing_required.length);
  const response = NextResponse.redirect(
    new URL(onboarding ? "/welcome" : login.returnTo, appOrigin),
  );
  response.cookies.set(SESSION_COOKIE, await seal(session), cookieOptions);
  // A new user's locale is the API's default until the deal screen asks; the browser's meanwhile.
  if (profile && !onboarding)
    response.cookies.set(LOCALE_COOKIE, profile.locale, localeCookieOptions);
  response.cookies.delete({ name: LOGIN_COOKIE, path: "/" });
  return response;
}
