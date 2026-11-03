// @vitest-environment node
import { NextRequest } from "next/server";
import { describe, expect, it, vi } from "vitest";

import { SESSION_COOKIE } from "@/lib/session/cookie";

import { POST } from "./route";

const logoutUrl = vi.hoisted(() => vi.fn());
vi.mock("@/lib/session/oidc", () => ({ logoutUrl }));

const logout = (origin: string) =>
  POST(
    new NextRequest("http://localhost:3100/auth/logout", {
      method: "POST",
      headers: { origin, cookie: `${SESSION_COOKIE}=x` },
    }),
  );

describe("logout", () => {
  it("clears the session and goes to Keycloak's end-session endpoint", async () => {
    logoutUrl.mockResolvedValue(
      new URL("http://localhost:8080/realms/raindeer/logout"),
    );
    const response = await logout("http://localhost:3100");
    expect(response.status).toBe(303);
    expect(response.headers.get("location")).toBe(
      "http://localhost:8080/realms/raindeer/logout",
    );
    expect(response.headers.get("set-cookie")).toMatch(
      new RegExp(`^${SESSION_COOKIE}=;`),
    );
  });

  it("still clears the session when Keycloak can't be reached", async () => {
    logoutUrl.mockRejectedValue(new TypeError("fetch failed"));
    const response = await logout("http://localhost:3100");
    expect(response.headers.get("location")).toBe("http://localhost:3100/");
    expect(response.headers.get("set-cookie")).toMatch(
      new RegExp(`^${SESSION_COOKIE}=;`),
    );
  });

  it("refuses a foreign Origin", async () => {
    expect((await logout("https://evil.example")).status).toBe(403);
  });
});
