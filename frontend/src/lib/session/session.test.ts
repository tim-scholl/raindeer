// @vitest-environment node
import { base64url } from "jose";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { seal, unseal, type Session } from "./cookie";
import { freshSession, needsRefresh, safeReturnTo } from "./session";

const refresh = vi.hoisted(() =>
  vi.fn<(session: Session) => Promise<Session>>(),
);
vi.mock("./oidc", () => ({ refresh }));

const now = () => Math.floor(Date.now() / 1000);
const session = (secondsLeft: number): Session => ({
  accessToken: "access",
  refreshToken: "refresh",
  expiresAt: now() + secondsLeft,
});

beforeEach(() => {
  vi.stubEnv(
    "RAINDEER_WEB_SESSION_KEY",
    base64url.encode(crypto.getRandomValues(new Uint8Array(32))),
  );
  refresh.mockReset();
});

describe("needsRefresh", () => {
  it("refreshes under 30 s left", () => {
    expect(needsRefresh(session(29))).toBe(true);
    expect(needsRefresh(session(-5))).toBe(true);
    expect(needsRefresh(session(31))).toBe(false);
  });
});

describe("freshSession", () => {
  it("keeps a token with time left", async () => {
    const current = session(200);
    expect(await freshSession(await seal(current))).toEqual({
      session: expect.objectContaining(current),
    });
    expect(refresh).not.toHaveBeenCalled();
  });

  it("refreshes a token about to expire and seals the new session", async () => {
    const next = { ...session(300), accessToken: "new" };
    refresh.mockResolvedValue(next);
    const fresh = await freshSession(await seal(session(10)));
    expect(refresh).toHaveBeenCalledWith(
      expect.objectContaining({ refreshToken: "refresh" }),
    );
    expect(fresh?.session).toEqual(next);
    expect(await unseal(fresh?.sealed)).toMatchObject(next);
  });

  it("is signed out when the refresh fails", async () => {
    refresh.mockRejectedValue(new Error("invalid_grant"));
    vi.spyOn(console, "warn").mockImplementation(() => {});
    expect(await freshSession(await seal(session(10)))).toBeNull();
  });

  it("is signed out without a cookie", async () => {
    expect(await freshSession(undefined)).toBeNull();
  });
});

describe("safeReturnTo", () => {
  it.each([
    ["/drafts?id=1", "/drafts?id=1"],
    [null, "/now"],
    ["", "/now"],
    ["https://evil.example/", "/now"],
    ["//evil.example/", "/now"],
    ["/\\evil.example/", "/now"],
    ["/\t/evil.example/", "/now"],
    ["/\n/evil.example/", "/now"],
    ["/\r\\evil.example", "/now"],
    ["/.//evil.example/", "/now"],
    ["/..//evil.example", "/now"],
    ["/%2e//evil.example", "/now"],
    ["/a/..//evil.example", "/now"],
    ["/a/../drafts", "/drafts"],
  ])("%s → %s", (value, expected) => {
    expect(safeReturnTo(value)).toBe(expected);
  });
});
