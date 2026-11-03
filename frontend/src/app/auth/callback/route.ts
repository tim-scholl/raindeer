import createClient from "openapi-fetch";
import { NextResponse, type NextRequest } from "next/server";

import type { paths } from "@/lib/api/schema";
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

/**
 * The deal screen comes first until the required onboarding is done; the session doesn't know
 * a first sign-in, `GET /v1/me` knows what is missing. An unreachable API falls through.
 */
async function landing(session: Session, returnTo: string): Promise<string> {
  const { data } = await api
    .GET("/v1/me", {
      headers: { authorization: `Bearer ${session.accessToken}` },
    })
    .catch(() => ({ data: undefined }));
  return data?.onboarding.missing_required.length ? "/welcome" : returnTo;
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

  const response = NextResponse.redirect(
    new URL(await landing(session, login.returnTo), appOrigin),
  );
  response.cookies.set(SESSION_COOKIE, await seal(session), cookieOptions);
  response.cookies.delete({ name: LOGIN_COOKIE, path: "/" });
  return response;
}
