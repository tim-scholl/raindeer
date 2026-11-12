// @vitest-environment node
import { base64url } from "jose";
import { unstable_doesMiddlewareMatch } from "next/experimental/testing/server";
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SESSION_COOKIE, seal } from "@/lib/session/cookie";

import { config, proxy } from "./proxy";

beforeEach(() => {
  vi.stubEnv(
    "RAINDEER_WEB_SESSION_KEY",
    base64url.encode(crypto.getRandomValues(new Uint8Array(32))),
  );
});

const visit = (cookie?: string, path = "/drafts?id=1") =>
  proxy(
    new NextRequest(`http://localhost:3100${path}`, {
      headers: cookie ? { cookie: `${SESSION_COOKIE}=${cookie}` } : {},
    }),
  );

const signedIn = () =>
  seal({
    accessToken: "a",
    refreshToken: "r",
    expiresAt: 0, // expired tokens are the API proxy's to refresh
  });

describe("proxy", () => {
  it("lets a signed-in visit through", async () => {
    const response = await visit(await signedIn());
    expect(response.headers.get("x-middleware-next")).toBe("1");
  });

  // The landing page (ADR-0030): public signed out, Now signed in.
  it.each([undefined, "tampered"])(
    "shows the landing page to a signed-out visit (%s)",
    async (cookie) => {
      const response = await visit(cookie, "/");
      expect(response.headers.get("x-middleware-next")).toBe("1");
    },
  );

  it("sends a signed-in visit of the landing page to Now", async () => {
    const response = await visit(await signedIn(), "/?from=x");
    expect(response.status).toBe(307);
    expect(response.headers.get("location")).toBe("http://localhost:3100/now");
  });

  it.each([undefined, "tampered"])(
    "sends a signed-out visit (%s) to sign in",
    async (cookie) => {
      const response = await visit(cookie);
      expect(response.status).toBe(307);
      expect(response.headers.get("location")).toBe(
        "http://localhost:3100/auth/login?returnTo=%2Fdrafts%3Fid%3D1",
      );
    },
  );

  it.each([
    ["/", true],
    ["/now", true],
    ["/offline", false],
    ["/offlinex", true],
    ["/offline/x", true],
    // Development only (404 in a production build), and it holds no data.
    ["/styleguide", false],
    ["/styleguide/transition/a", false],
    ["/styleguides", true],
    ["/sw.js", false],
    ["/manifest.webmanifest", false],
    ["/icons/icon-192.png", false],
    ["/api/v1/me", false],
  ])("%s goes through the proxy: %s", (url, matches) => {
    expect(unstable_doesMiddlewareMatch({ config, url })).toBe(matches);
  });
});
