import { NextResponse, type NextRequest } from "next/server";

import { cookieOptions, SESSION_COOKIE } from "@/lib/session/cookie";
import { forbidden, freshSession, sameOrigin } from "@/lib/session/session";

const apiUrl = process.env.RAINDEER_API_URL ?? "http://127.0.0.1:8100";

// Only what the API reads. No content-length either way: bodies are streamed, and fetch may
// decompress a response.
const REQUEST_HEADERS = [
  "accept",
  "accept-language",
  "content-type",
  "idempotency-key",
  "last-event-id",
];
// Not `location`: the API's would name its own host.
const RESPONSE_HEADERS = [
  "content-type",
  "content-disposition",
  "cache-control",
  "retry-after",
  "x-content-type-options",
];

function pick(from: Headers, names: string[], into = new Headers()) {
  for (const name of names) {
    const value = from.get(name);
    if (value !== null) into.set(name, value);
  }
  return into;
}

/**
 * `/api/v1/*` → the API's `/v1/*` with the session's bearer token (ADR-0026). Not behind
 * `proxy.ts`, which would buffer request bodies (10 MB by default, uploads allow 20 MB), so the
 * refresh happens here.
 */
async function forward(request: NextRequest): Promise<Response> {
  // Next answers HEAD through GET.
  if (!["GET", "HEAD"].includes(request.method) && !sameOrigin(request))
    return forbidden();
  const fresh = await freshSession(request.cookies.get(SESSION_COOKIE)?.value);
  if (!fresh) {
    const response = NextResponse.json(
      { detail: "not_authenticated" },
      { status: 401 },
    );
    response.cookies.delete({ name: SESSION_COOKIE, path: "/" });
    return response;
  }

  const { pathname, search } = request.nextUrl;
  const upstream = await fetch(
    new URL(pathname.replace(/^\/api/, "") + search, apiUrl),
    {
      method: request.method,
      headers: pick(
        request.headers,
        REQUEST_HEADERS,
        new Headers({
          authorization: `Bearer ${fresh.session.accessToken}`,
        }),
      ),
      body: request.body,
      duplex: "half",
      redirect: "manual",
      signal: request.signal,
    } as RequestInit,
  ).catch(() => null);
  if (!upstream)
    return NextResponse.json({ detail: "api_unavailable" }, { status: 502 });

  const response = new NextResponse(upstream.body, {
    status: upstream.status,
    headers: pick(upstream.headers, RESPONSE_HEADERS),
  });
  // The case file stays out of the browser's HTTP cache too, unless the API says otherwise.
  if (!response.headers.has("cache-control"))
    response.headers.set("cache-control", "no-store");
  if (fresh.sealed)
    response.cookies.set(SESSION_COOKIE, fresh.sealed, cookieOptions);
  return response;
}

export { forward as GET, forward as POST };
