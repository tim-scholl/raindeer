import { NextResponse, type NextRequest } from "next/server";

import { appOrigin, SESSION_COOKIE, unseal } from "@/lib/session/cookie";

/**
 * Signed-out page visits go to sign-in, except `/`, the public landing page, which a signed-in
 * visit skips for Now (ADR-0030). Only a valid cookie is checked: the API proxy refreshes the
 * token, and a refresh that fails there answers 401, which the client turns into sign-in.
 */
export async function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const signedIn = !!(await unseal(request.cookies.get(SESSION_COOKIE)?.value));
  if (pathname === "/")
    return signedIn
      ? NextResponse.redirect(new URL("/now", appOrigin))
      : NextResponse.next();
  if (signedIn) return NextResponse.next();
  const login = new URL("/auth/login", appOrigin);
  login.searchParams.set("returnTo", pathname + search);
  return NextResponse.redirect(login);
}

export const config = {
  // Pages only: not the API proxy (which would buffer bodies), auth routes, static files, the
  // offline page, which the service worker precaches, or the component page and the pages under
  // it, which have no data and exist in development only (each layout there answers 404 in a
  // production build, which is what makes skipping sign-in safe).
  matcher: [
    "/((?!api/|auth/|_next/|offline$|styleguide$|styleguide/|.*\\.[a-z0-9]+$).*)",
  ],
};
