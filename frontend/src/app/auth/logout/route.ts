import { NextResponse, type NextRequest } from "next/server";

import { appOrigin, SESSION_COOKIE } from "@/lib/session/cookie";
import { logoutUrl } from "@/lib/session/oidc";
import { forbidden, sameOrigin } from "@/lib/session/session";

/**
 * Clears the session and ends Keycloak's through its end-session endpoint (ADR-0026). With
 * Keycloak unreachable, the app's session still ends.
 */
export async function POST(request: NextRequest) {
  if (!sameOrigin(request)) return forbidden();
  const target = await logoutUrl().catch(() => new URL("/", appOrigin));
  const response = NextResponse.redirect(target, 303);
  response.cookies.delete({ name: SESSION_COOKIE, path: "/" });
  return response;
}
