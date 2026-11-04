// @vitest-environment node
import { base64url } from "jose";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { seal, unseal } from "./cookie";

const session = {
  accessToken: "access",
  refreshToken: "refresh",
  expiresAt: 1_800_000_000,
};

const newKey = () =>
  base64url.encode(crypto.getRandomValues(new Uint8Array(32)));

beforeEach(() => {
  vi.stubEnv("RAINDEER_WEB_SESSION_KEY", newKey());
});

describe("session cookie", () => {
  it("round-trips encrypted", async () => {
    const value = await seal(session);
    expect(value).not.toContain("access");
    expect(value.split(".")).toHaveLength(5); // compact JWE
    expect(await unseal(value)).toMatchObject(session);
  });

  it("is refused when tampered with", async () => {
    const value = await seal(session);
    const parts = value.split(".");
    const ciphertext = base64url.decode(parts[3]);
    ciphertext[0] ^= 1;
    parts[3] = base64url.encode(ciphertext);
    expect(await unseal(parts.join("."))).toBeNull();
  });

  it("is refused under another key", async () => {
    const value = await seal(session);
    vi.stubEnv("RAINDEER_WEB_SESSION_KEY", newKey());
    expect(await unseal(value)).toBeNull();
  });

  it("is refused after its expiry", async () => {
    const value = await seal(session, 60);
    vi.useFakeTimers({ now: Date.now() + 61_000 });
    try {
      expect(await unseal(value)).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("reads nothing from a missing or malformed cookie", async () => {
    expect(await unseal(undefined)).toBeNull();
    expect(await unseal("not-a-jwe")).toBeNull();
  });

  it("refuses a key that isn't 32 bytes", async () => {
    vi.stubEnv("RAINDEER_WEB_SESSION_KEY", "c2hvcnQ");
    await expect(seal(session)).rejects.toThrow("RAINDEER_WEB_SESSION_KEY");
  });
});
