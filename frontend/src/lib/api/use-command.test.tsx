import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, errorKey, useCommand } from "./use-command";

// openapi-fetch takes `globalThis.fetch` when the client is created, at import.
const fetchMock = vi.hoisted(() => {
  const mock = vi.fn<(request: Request) => Promise<Response>>();
  globalThis.fetch = mock as unknown as typeof fetch;
  return mock;
});

const UUID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const DEADLINE = "019a3c10-0000-7000-8000-000000000002";

function setup(name: "track_deadline" | "discard_draft" = "track_deadline") {
  const queryClient = new QueryClient();
  const invalidate = vi.spyOn(queryClient, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  const { result } = renderHook(() => useCommand(name), {
    wrapper,
  });
  return { result, invalidate };
}

const ok = () =>
  Response.json({
    event_id: "019a3c10-0000-7000-8000-000000000009",
    replayed: false,
    objects: [],
  });

describe("useCommand", () => {
  beforeEach(() => fetchMock.mockReset());

  it("sends a new idempotency key per action and invalidates the views", async () => {
    fetchMock.mockImplementation(async () => ok());
    const { result, invalidate } = setup();

    await act(() => result.current.mutateAsync({ deadline_id: DEADLINE }));
    await act(() => result.current.mutateAsync({ deadline_id: DEADLINE }));

    const requests = fetchMock.mock.calls.map(([request]) => request);
    expect(requests.map((r) => [r.method, new URL(r.url).pathname])).toEqual([
      ["POST", "/api/v1/commands/track_deadline"],
      ["POST", "/api/v1/commands/track_deadline"],
    ]);
    const keys = requests.map((r) => r.headers.get("idempotency-key"));
    expect(keys[0]).toMatch(UUID);
    expect(keys[1]).toMatch(UUID);
    expect(keys[0]).not.toBe(keys[1]);
    expect(await requests[0].json()).toEqual({ deadline_id: DEADLINE });
    expect(invalidate).toHaveBeenCalledTimes(2);
  });

  it.each([
    [
      409,
      { detail: "invalid_transition" },
      "invalid_transition",
      "invalid_transition",
    ],
    [
      422,
      { detail: [{ loc: ["body", "deadline_id"], msg: "x" }] },
      "invalid_input",
      "invalid_input",
    ],
    // A command's refusal names its type: the first one's message (8.15b places each).
    [
      422,
      {
        detail: [
          { loc: ["body", "fields", "own_words"], type: "too_long" },
          { loc: ["body", "fields"], type: "total_too_long" },
        ],
      },
      "too_long",
      "too_long",
    ],
    [
      422,
      { detail: [{ loc: ["body", "fields"], type: "string_type" }] },
      "invalid_input",
      "invalid_input",
    ],
    [
      409,
      { detail: "proposal_outdated" },
      "proposal_outdated",
      "proposal_outdated",
    ],
    [403, { detail: "some_new_code" }, "some_new_code", "unknown"],
    [502, { detail: "api_unavailable" }, "api_unavailable", "api_unavailable"],
    [502, "Bad Gateway", "unknown", "unknown"],
  ])("maps %i to the %s message", async (status, body, code, key) => {
    fetchMock.mockImplementation(async () =>
      typeof body === "string"
        ? new Response(body, { status })
        : Response.json(body, { status }),
    );
    const { result, invalidate } = setup();

    const error = await act(() =>
      result.current
        .mutateAsync({ deadline_id: DEADLINE })
        .catch((e: unknown) => e),
    );

    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ status, code });
    expect(errorKey(error)).toBe(key);
    expect(invalidate).not.toHaveBeenCalled();
  });

  it("keeps a 422's problems with their places and types", async () => {
    const problems = [
      { loc: ["body", "fields", "own_words"], type: "too_long" },
      { loc: ["body", "fields"], type: "total_too_long" },
    ];
    fetchMock.mockImplementation(async () =>
      Response.json({ detail: problems }, { status: 422 }),
    );
    const { result } = setup();
    const error = await act(() =>
      result.current
        .mutateAsync({ deadline_id: DEADLINE })
        .catch((e: unknown) => e),
    );
    expect(error).toMatchObject({ code: "too_long", problems });
  });

  it("marks the views stale after a discard without loading them, since the draft is gone", async () => {
    fetchMock.mockImplementation(async () =>
      Response.json({ event_id: "e", replayed: false, objects: [] }),
    );
    const { result, invalidate } = setup("discard_draft");
    await act(() => result.current.mutateAsync({ draft_id: DEADLINE }));
    expect(invalidate).toHaveBeenCalledWith({ refetchType: "none" });
  });

  it("names any other failure unknown", () => {
    expect(errorKey(new TypeError("Failed to fetch"))).toBe("unknown");
  });
});
