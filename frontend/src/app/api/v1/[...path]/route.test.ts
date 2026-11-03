// @vitest-environment node
import { base64url } from "jose";
import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { SESSION_COOKIE, seal, unseal } from "@/lib/session/cookie";

import { GET, POST } from "./route";

const refresh = vi.hoisted(() => vi.fn());
vi.mock("@/lib/session/oidc", () => ({ refresh }));

const fetchMock = vi.fn<(url: URL, init: RequestInit) => Promise<Response>>();
const APP = "http://localhost:3100";

const session = (secondsLeft: number) => ({
  accessToken: "access-token",
  refreshToken: "refresh-token",
  expiresAt: Math.floor(Date.now() / 1000) + secondsLeft,
});

async function request(
  path: string,
  init: {
    method?: string;
    headers?: Record<string, string>;
    body?: BodyInit;
  } = {},
  secondsLeft: number | null = 200,
) {
  const headers = new Headers(init.headers);
  if (secondsLeft !== null)
    headers.set(
      "cookie",
      `${SESSION_COOKIE}=${await seal(session(secondsLeft))}; other=1`,
    );
  return new NextRequest(new URL(path, APP), {
    method: init.method ?? "GET",
    headers,
    body: init.body,
    duplex: "half",
  } as ConstructorParameters<typeof NextRequest>[1]);
}

const forwarded = () => {
  const [url, init] = fetchMock.mock.calls[0];
  return { url: String(url), init, headers: new Headers(init.headers) };
};

beforeEach(() => {
  vi.stubEnv(
    "RAINDEER_WEB_SESSION_KEY",
    base64url.encode(crypto.getRandomValues(new Uint8Array(32))),
  );
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockReset();
  fetchMock.mockResolvedValue(new Response("{}", { status: 200 }));
  refresh.mockReset();
});

describe("API proxy", () => {
  it("forwards to the API with the bearer token and without Cookie", async () => {
    fetchMock.mockResolvedValue(
      Response.json(
        { detail: "not_found" },
        { status: 404, headers: { "set-cookie": "x=1", server: "uvicorn" } },
      ),
    );
    const response = await GET(
      await request("/api/v1/now?limit=5", {
        headers: { accept: "application/json", "x-forwarded-for": "1.2.3.4" },
      }),
    );

    const { url, headers } = forwarded();
    expect(url).toBe("http://127.0.0.1:8100/v1/now?limit=5");
    expect(headers.get("authorization")).toBe("Bearer access-token");
    expect(headers.get("accept")).toBe("application/json");
    expect(headers.has("cookie")).toBe(false);
    expect(headers.has("x-forwarded-for")).toBe(false);
    expect(response.status).toBe(404);
    expect(await response.json()).toEqual({ detail: "not_found" });
    expect(response.headers.get("content-type")).toBe("application/json");
    expect(response.headers.has("set-cookie")).toBe(false);
    expect(response.headers.has("server")).toBe(false);
  });

  it("refuses a POST from a foreign or missing Origin", async () => {
    for (const headers of [{ origin: "https://evil.example" }, {}] as Record<
      string,
      string
    >[]) {
      const response = await POST(
        await request("/api/v1/commands/track_deadline", {
          method: "POST",
          headers,
          body: "{}",
        }),
      );
      expect(response.status).toBe(403);
    }
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("lets a HEAD through without Origin", async () => {
    const response = await GET(
      await request("/api/v1/now", { method: "HEAD" }),
    );
    expect(response.status).toBe(200);
    expect(forwarded().init.method).toBe("HEAD");
  });

  it("streams a multipart body unchanged, with the idempotency key", async () => {
    const form = new FormData();
    const bytes = crypto.getRandomValues(new Uint8Array(4096));
    form.append(
      "file",
      new Blob([bytes], { type: "application/pdf" }),
      "a.pdf",
    );
    const encoded = new Request(APP, { method: "POST", body: form });
    const contentType = encoded.headers.get("content-type")!;
    const body = new Uint8Array(await encoded.arrayBuffer());

    await POST(
      await request("/api/v1/documents", {
        method: "POST",
        headers: {
          origin: APP,
          "content-type": contentType,
          "idempotency-key": "019a3c10-0000-7000-8000-000000000001",
        },
        body: new Blob([body]).stream(),
      }),
    );

    const { init, headers } = forwarded();
    expect(init.method).toBe("POST");
    expect(init.body).toBeInstanceOf(ReadableStream);
    expect(headers.get("content-type")).toBe(contentType);
    expect(headers.get("idempotency-key")).toBe(
      "019a3c10-0000-7000-8000-000000000001",
    );
    const sent = new Uint8Array(
      await new Response(init.body as ReadableStream).arrayBuffer(),
    );
    expect(sent).toEqual(body);
  });

  it("streams the response before the API has finished", async () => {
    const encoder = new TextEncoder();
    fetchMock.mockResolvedValue(
      new Response(
        new ReadableStream({
          start(controller) {
            controller.enqueue(encoder.encode("data: first\n\n"));
            // left open: a buffering proxy would never answer
          },
        }),
        { headers: { "content-type": "text/event-stream" } },
      ),
    );
    const response = await GET(await request("/api/v1/chat/stream"));
    const reader = response.body!.getReader();
    const { value } = await reader.read();
    expect(new TextDecoder().decode(value)).toBe("data: first\n\n");
    expect(response.headers.get("content-type")).toBe("text/event-stream");
    await reader.cancel();
  });

  it("passes the download's nosniff header through", async () => {
    fetchMock.mockResolvedValue(
      new Response("%PDF", {
        headers: {
          "content-type": "application/pdf",
          "content-disposition": 'attachment; filename="a.pdf"',
          "x-content-type-options": "nosniff",
        },
      }),
    );
    const response = await GET(await request("/api/v1/documents/1/file"));
    expect(response.headers.get("x-content-type-options")).toBe("nosniff");
    expect(response.headers.get("content-disposition")).toContain("a.pdf");
  });

  it("keeps responses out of the browser's cache unless the API says otherwise", async () => {
    const response = await GET(await request("/api/v1/file"));
    expect(response.headers.get("cache-control")).toBe("no-store");
    fetchMock.mockResolvedValue(
      new Response("{}", {
        headers: { "cache-control": "private, max-age=60" },
      }),
    );
    const cached = await GET(await request("/api/v1/catalog"));
    expect(cached.headers.get("cache-control")).toBe("private, max-age=60");
  });

  it("answers 502 when the API can't be reached", async () => {
    fetchMock.mockRejectedValue(new TypeError("fetch failed"));
    const response = await GET(await request("/api/v1/now"));
    expect(response.status).toBe(502);
    expect(await response.json()).toEqual({ detail: "api_unavailable" });
  });

  it("answers 401 without a session", async () => {
    const response = await GET(await request("/api/v1/now", {}, null));
    expect(response.status).toBe(401);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("answers 401 and clears the cookie when the refresh fails", async () => {
    refresh.mockRejectedValue(new Error("invalid_grant"));
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const response = await GET(await request("/api/v1/now", {}, 10));
    expect(response.status).toBe(401);
    expect(response.headers.get("set-cookie")).toMatch(
      new RegExp(`^${SESSION_COOKIE}=;.*Expires=Thu, 01 Jan 1970`),
    );
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("uses and stores a refreshed token", async () => {
    refresh.mockResolvedValue({ ...session(300), accessToken: "new-token" });
    const response = await GET(await request("/api/v1/now", {}, 10));
    expect(forwarded().headers.get("authorization")).toBe("Bearer new-token");
    const cookie = response.headers.get("set-cookie")!;
    expect(cookie).toMatch(/HttpOnly/i);
    expect(cookie).toMatch(/SameSite=lax/i);
    const value = cookie.slice(SESSION_COOKIE.length + 1, cookie.indexOf(";"));
    expect(await unseal(value)).toMatchObject({ accessToken: "new-token" });
  });
});
