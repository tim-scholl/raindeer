// @vitest-environment node
import { base64url } from "jose";
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { LOCALE_COOKIE } from "@/i18n/locale";
import { LOGIN_COOKIE } from "@/lib/session/cookie";

import { GET } from "./route";

const startLogin = vi.hoisted(() => vi.fn());
vi.mock("@/lib/session/oidc", () => ({ startLogin }));

const login = (query: string, headers: Record<string, string> = {}) =>
  GET(new NextRequest(`http://localhost:3100/auth/login${query}`, { headers }));

beforeEach(() => {
  vi.stubEnv(
    "RAINDEER_WEB_SESSION_KEY",
    base64url.encode(crypto.getRandomValues(new Uint8Array(32))),
  );
  startLogin.mockReset();
  startLogin.mockResolvedValue({
    url: new URL("http://localhost:8080/realms/raindeer/auth"),
    login: { verifier: "v", state: "s", returnTo: "/now" },
  });
});

describe("login", () => {
  it("redirects to Keycloak and keeps the login state in a cookie", async () => {
    const response = await login("?returnTo=/drafts");
    expect(response.headers.get("location")).toBe(
      "http://localhost:8080/realms/raindeer/auth",
    );
    expect(response.cookies.get(LOGIN_COOKIE)?.value).toBeTruthy();
    expect(startLogin).toHaveBeenCalledWith("/drafts", {
      locale: "fi",
      register: false,
    });
  });

  it("passes the app's language on: the locale cookie first", async () => {
    await login("", {
      cookie: `${LOCALE_COOKIE}=sv`,
      "accept-language": "en",
    });
    expect(startLogin).toHaveBeenCalledWith("/now", {
      locale: "sv",
      register: false,
    });
  });

  it("passes the browser's language on before a cookie exists", async () => {
    await login("", { "accept-language": "en-GB,en;q=0.9" });
    expect(startLogin).toHaveBeenCalledWith("/now", {
      locale: "en",
      register: false,
    });
  });

  it("starts on the registration page with register=1, and only then", async () => {
    await login("?register=1");
    expect(startLogin).toHaveBeenLastCalledWith("/now", {
      locale: "fi",
      register: true,
    });
    await login("?register=yes");
    expect(startLogin).toHaveBeenLastCalledWith("/now", {
      locale: "fi",
      register: false,
    });
  });
});
