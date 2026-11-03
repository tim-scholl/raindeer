// @vitest-environment node
import { base64url } from "jose";
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SESSION_COOKIE, seal } from "@/lib/session/cookie";

import { proxy } from "./proxy";

beforeEach(() => {
  vi.stubEnv(
    "RAINDEER_WEB_SESSION_KEY",
    base64url.encode(crypto.getRandomValues(new Uint8Array(32))),
  );
});

const visit = (cookie?: string) =>
  proxy(
    new NextRequest("http://localhost:3100/drafts?id=1", {
      headers: cookie ? { cookie: `${SESSION_COOKIE}=${cookie}` } : {},
    }),
  );

describe("proxy", () => {
  it("lets a signed-in visit through", async () => {
    const cookie = await seal({
      accessToken: "a",
      refreshToken: "r",
      expiresAt: 0, // expired tokens are the API proxy's to refresh
    });
    const response = await visit(cookie);
    expect(response.headers.get("x-middleware-next")).toBe("1");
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
});
