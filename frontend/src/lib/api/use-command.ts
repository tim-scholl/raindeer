import {
  useMutation,
  useQueryClient,
  type MutateOptions,
} from "@tanstack/react-query";

import type errors from "@/messages/en/errors.json";

import { api } from "./client";
import type { paths } from "./schema";

type CommandPath = Extract<keyof paths, `/v1/commands/${string}`>;
export type CommandName = CommandPath extends `/v1/commands/${infer Name}`
  ? Name
  : never;
type Operation<N extends CommandName> = paths[`/v1/commands/${N}`]["post"];
export type CommandInput<N extends CommandName> =
  Operation<N>["requestBody"]["content"]["application/json"];
export type CommandOutput<N extends CommandName> =
  Operation<N>["responses"][200]["content"]["application/json"];

export type ErrorKey = keyof typeof errors;

/** Where and what kind of problem a 422 names (`{"detail": [{loc, type}]}`); never the value. */
export type Problem = { loc: (string | number)[]; type: string };

/**
 * A refused command: the HTTP status, the API's error code (`{"detail": code}`) and, for a 422,
 * its problems.
 */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly problems: Problem[] = [],
  ) {
    super(code);
    this.name = "ApiError";
  }
}

const knownCodes = new Set<string>([
  "invalid_input",
  "actor_not_permitted",
  "not_found",
  "invalid_transition",
  "idempotency_conflict",
  "not_implemented",
  // The BFF's proxy when the API doesn't answer (`api/v1/[...path]/route.ts`).
  "api_unavailable",
  "proposal_outdated",
  // 422 types of `create_draft` and `update_draft_fields` (ADR-0008 amendment 2026-11-04).
  "no_spec",
  "not_allowed",
  "missing",
  "not_in_force",
  "wrong_appeal_route",
  "benefit_not_covered",
  "needs_a_decision",
  "no_appeal_route",
  "not_offered",
  "unknown_field",
  "slot_field",
  "too_long",
  "unknown_code",
  "total_too_long",
  "agent_choice_only",
  "outdated_draft",
] satisfies ErrorKey[]);

/** The `errors` message for a failed command; `unknown` for anything the API didn't name. */
export function errorKey(error: unknown): ErrorKey {
  return error instanceof ApiError && knownCodes.has(error.code)
    ? (error.code as ErrorKey)
    : "unknown";
}

/** The `errors` message for one problem of a 422; `invalid_input` for a type without one. */
export const problemKey = (problem: Problem): ErrorKey =>
  knownCodes.has(problem.type) ? (problem.type as ErrorKey) : "invalid_input";

/**
 * The API's error code from a refusal's status and parsed body; a 422 lists its problems
 * (`[{loc, type}]`), named by the first one's type when it has a message.
 */
export function errorCode(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | undefined)?.detail;
  if (typeof detail === "string") return detail;
  if (status !== 422) return "unknown";
  const [first] = problems(body);
  return first ? problemKey(first) : "invalid_input";
}

function problems(body: unknown): Problem[] {
  const detail = (body as { detail?: unknown } | undefined)?.detail;
  return Array.isArray(detail)
    ? detail.filter(
        (p): p is Problem =>
          Array.isArray(p?.loc) && typeof p?.type === "string",
      )
    : [];
}

/** An `api` call's data, or an `ApiError` thrown for TanStack Query when the API refused it. */
export async function unwrap<T>(
  request: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await request;
  if (!response.ok)
    throw new ApiError(
      response.status,
      errorCode(response.status, error),
      problems(error),
    );
  return data as T;
}

/**
 * Runs command `name` (ADR-0008). Each `mutate` call is one user action with its own idempotency
 * key, kept across retries of that action; a success invalidates every view, since a command can
 * change any of them, except after `delete_account`.
 */
export function useCommand<N extends CommandName>(name: N) {
  const queryClient = useQueryClient();
  const mutation = useMutation({
    mutationFn: async ({
      input,
      key,
    }: {
      input: CommandInput<N>;
      key: string;
    }) => {
      // openapi-fetch can't narrow a path built from a generic name; the types above hold it.
      const post = api.POST as unknown as (
        path: string,
        init: {
          body: unknown;
          params: { header: { "idempotency-key": string } };
        },
      ) => Promise<{
        data?: CommandOutput<N>;
        error?: unknown;
        response: Response;
      }>;
      return unwrap(
        post(`/v1/commands/${name}`, {
          body: input,
          params: { header: { "idempotency-key": key } },
        }),
      );
    },
    // After a deletion the session ends: a refetch would register its subject again (ADR-0009).
    // A discarded draft's detail answers 404: the views go stale, loaded when shown again.
    onSuccess: () =>
      name === "delete_account"
        ? undefined
        : queryClient.invalidateQueries(
            name === "discard_draft" ? { refetchType: "none" } : undefined,
          ),
  });
  type Options = MutateOptions<
    CommandOutput<N>,
    Error,
    { input: CommandInput<N>; key: string }
  >;
  return {
    ...mutation,
    mutate: (input: CommandInput<N>, options?: Options) =>
      mutation.mutate({ input, key: crypto.randomUUID() }, options),
    mutateAsync: (input: CommandInput<N>, options?: Options) =>
      mutation.mutateAsync({ input, key: crypto.randomUUID() }, options),
  };
}
