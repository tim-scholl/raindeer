import { NextResponse, type NextRequest } from "next/server";

import { appOrigin, SESSION_COOKIE, unseal } from "@/lib/session/cookie";

/**
 * Signed-out page visits go to sign-in. Only a valid cookie is checked: the API proxy
 * refreshes the token, and a refresh that fails there answers 401, which the client turns into
 * sign-in.
 */
export async function proxy(request: NextRequest) {
  if (await unseal(request.cookies.get(SESSION_COOKIE)?.value))
    return NextResponse.next();
  const login = new URL("/auth/login", appOrigin);
  const { pathname, search } = request.nextUrl;
  login.searchParams.set("returnTo", pathname + search);
  return NextResponse.redirect(login);
}

export const config = {
  // Pages only: not the API proxy (which would buffer bodies), auth routes or static files.
  matcher: ["/((?!api/|auth/|_next/|.*\\.[a-z0-9]+$).*)"],
};
