// @vitest-environment node
import { base64url } from "jose";
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LOCALE_COOKIE } from "@/i18n/locale";
import { LOGIN_COOKIE, seal } from "@/lib/session/cookie";

import { GET } from "./route";

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});
const finishLogin = vi.hoisted(() => vi.fn());
vi.mock("@/lib/session/oidc", () => ({ finishLogin }));

const me = (missing: string[]) => ({
  locale: "sv",
  plain_language: false,
  email_reminders: true,
  onboarding: { catalog_version: 1, missing_required: missing },
});

async function callback() {
  const login = await seal({ verifier: "v", state: "s", returnTo: "/drafts" });
  const response = await GET(
    new NextRequest("http://localhost:3100/auth/callback?code=c&state=s", {
      headers: { cookie: `${LOGIN_COOKIE}=${login}` },
    }),
  );
  return {
    location: response.headers.get("location"),
    locale: response.cookies.get(LOCALE_COOKIE)?.value,
  };
}

beforeEach(() => {
  vi.stubEnv(
    "RAINDEER_WEB_SESSION_KEY",
    base64url.encode(crypto.getRandomValues(new Uint8Array(32))),
  );
  fetchMock.mockReset();
  finishLogin.mockResolvedValue({
    accessToken: "access",
    refreshToken: "refresh",
    expiresAt: Date.now() / 1000 + 300,
  });
});

describe("the sign-in callback", () => {
  it("returns an onboarded user to where they were, in their language", async () => {
    fetchMock.mockResolvedValue(Response.json(me([])));
    expect(await callback()).toEqual({
      location: "http://localhost:3100/drafts",
      locale: "sv",
    });
    const request = fetchMock.mock.calls[0][0];
    expect(request.headers.get("authorization")).toBe("Bearer access");
  });

  it("sends a user without onboarding to the deal screen, in the browser's language", async () => {
    fetchMock.mockResolvedValue(Response.json(me(["household_adults"])));
    expect(await callback()).toEqual({
      location: "http://localhost:3100/welcome",
      locale: undefined,
    });
  });

  it("falls through without a locale when the API can't be reached", async () => {
    fetchMock.mockRejectedValue(new TypeError("fetch failed"));
    expect(await callback()).toEqual({
      location: "http://localhost:3100/drafts",
      locale: undefined,
    });
  });
});
