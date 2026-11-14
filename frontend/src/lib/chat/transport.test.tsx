// Replays ADR-0023's example streams (docs/api/examples/chat-*.sse) through the pinned AI SDK
// and assistant-ui, to confirm the stream's framing for phase 7 (task 8.3).
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { useChat } from "@ai-sdk/react";
import {
  AssistantRuntimeProvider,
  MessagePrimitive,
  ThreadPrimitive,
  type DataMessagePartProps,
} from "@assistant-ui/react";
import { useAISDKRuntime } from "@assistant-ui/react-ai-sdk";
import {
  act,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  createChatTransport,
  type ChatDataTypes,
  type ChatUIMessage,
} from "./transport";

const fetchMock =
  vi.fn<(url: string, init: RequestInit) => Promise<Response>>();
vi.stubGlobal("fetch", fetchMock);

const UUID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
const DECISION = {
  type: "decision",
  id: "019a3c10-0000-7000-8000-000000000001",
} as const;
const THREAD = "019a3c10-0000-7000-8000-000000000005";
const EXAMPLES = join(import.meta.dirname, "../../../../docs/api/examples");
const QUESTION = "TEST Mihin mennessä voin valittaa?";

function stream(name: "answer" | "referral" | "error") {
  const sse = readFileSync(join(EXAMPLES, `chat-${name}.sse`));
  return new Response(sse, {
    headers: {
      "content-type": "text/event-stream",
      "x-vercel-ai-ui-message-stream": "v1",
    },
  });
}

function sent(call: number) {
  const [url, init] = fetchMock.mock.calls[call];
  return {
    url,
    headers: new Headers(init.headers),
    body: JSON.parse(init.body as string) as Record<string, unknown>,
  };
}

function setup() {
  const onData = vi.fn();
  const transport = createChatTransport({ locale: "fi", context: DECISION });
  const { result } = renderHook(() =>
    useChat<ChatUIMessage>({ transport, onData }),
  );
  return { result, onData };
}

describe("the chat stream on the pinned AI SDK", () => {
  beforeEach(() => fetchMock.mockReset());

  it("sends the API's body and an idempotency key, and reads an answer", async () => {
    fetchMock.mockImplementation(async () => stream("answer"));
    const { result, onData } = setup();

    await act(() => result.current.sendMessage({ text: QUESTION }));
    await waitFor(() => expect(result.current.status).toBe("ready"));

    const request = sent(0);
    expect(request.url).toBe("/api/v1/chat");
    expect(request.body).toEqual({
      context: DECISION,
      message: QUESTION,
      locale: "fi",
      agent: "chat",
    });
    expect(request.headers.get("idempotency-key")).toMatch(UUID);

    // Transient parts reach onData only; the rest stay on the message.
    const seen = onData.mock.calls.map(([part]) => part.type);
    expect(seen).toEqual(
      expect.arrayContaining([
        "data-user-message",
        "data-status",
        "data-tool",
        "data-answer",
      ]),
    );
    expect(onData).toHaveBeenCalledWith(
      expect.objectContaining({
        type: "data-user-message",
        data: expect.objectContaining({ thread_id: THREAD }),
        transient: true,
      }),
    );
    const answer = result.current.messages[1];
    expect(answer.id).toBe("019a3c10-0000-7000-8000-000000000007");
    expect(answer.role).toBe("assistant");
    expect(answer.parts.map((part) => part.type)).toEqual([
      "data-tool",
      "data-tool",
      "data-tool",
      "data-answer",
    ]);
    const tools = answer.parts.filter((part) => part.type === "data-tool");
    expect(tools.map((part) => [part.id, part.data.name])).toEqual([
      ["call-1", "get_decision"],
      ["call-2", "list_deadlines"],
      ["call-3", "get_section"],
    ]);
    const last = answer.parts.at(-1);
    expect(last?.type === "data-answer" && last.data.kind).toBe("answer");
  });

  it("sends the next question to the thread from data-user-message, with a new key", async () => {
    fetchMock.mockImplementation(async () => stream("answer"));
    const { result, onData } = setup();

    await act(() => result.current.sendMessage({ text: QUESTION }));
    await waitFor(() => expect(result.current.status).toBe("ready"));
    const userMessage = onData.mock.calls.find(
      ([part]) => part.type === "data-user-message",
    )?.[0];
    const threadId = (userMessage.data as ChatDataTypes["user-message"])
      .thread_id;
    await act(() =>
      result.current.sendMessage(
        { text: "TEST Entä sitten?" },
        { body: { thread_id: threadId } },
      ),
    );
    await waitFor(() => expect(result.current.status).toBe("ready"));

    expect(sent(1).body).toMatchObject({
      thread_id: THREAD,
      message: "TEST Entä sitten?",
    });
    expect(sent(1).headers.get("idempotency-key")).not.toBe(
      sent(0).headers.get("idempotency-key"),
    );
  });

  it("resends a question with its key and body, thread included", async () => {
    fetchMock.mockImplementation(async () => stream("answer"));
    const { result } = setup();

    await act(() => result.current.sendMessage({ text: QUESTION }));
    await waitFor(() => expect(result.current.status).toBe("ready"));
    await act(() => result.current.regenerate());
    await waitFor(() => expect(result.current.status).toBe("ready"));
    await act(() =>
      result.current.sendMessage(
        { text: "TEST Entä sitten?" },
        { body: { thread_id: THREAD } },
      ),
    );
    await waitFor(() => expect(result.current.status).toBe("ready"));
    await act(() => result.current.regenerate());
    await waitFor(() => expect(result.current.status).toBe("ready"));

    expect(sent(1).headers.get("idempotency-key")).toBe(
      sent(0).headers.get("idempotency-key"),
    );
    expect(sent(1).body).toEqual(sent(0).body);
    expect(sent(3).headers.get("idempotency-key")).toBe(
      sent(2).headers.get("idempotency-key"),
    );
    expect(sent(3).body).toEqual({
      thread_id: THREAD,
      context: DECISION,
      message: "TEST Entä sitten?",
      locale: "fi",
      agent: "chat",
    });
  });

  it("reads a referral", async () => {
    fetchMock.mockImplementation(async () => stream("referral"));
    const { result } = setup();

    await act(() => result.current.sendMessage({ text: QUESTION }));
    await waitFor(() => expect(result.current.status).toBe("ready"));

    const parts = result.current.messages[1].parts;
    expect(parts).toEqual([
      expect.objectContaining({
        type: "data-answer",
        data: expect.objectContaining({
          kind: "referral",
          referral: { code: "legal_aid" },
        }),
      }),
    ]);
  });

  it("ends a failed turn with the error's code", async () => {
    fetchMock.mockImplementation(async () => stream("error"));
    const { result } = setup();

    await act(() => result.current.sendMessage({ text: QUESTION }));
    await waitFor(() => expect(result.current.status).toBe("error"));

    expect(result.current.error?.message).toBe("model_unavailable");
  });
});

describe("the chat stream in assistant-ui", () => {
  beforeEach(() => fetchMock.mockReset());

  function Tool({ data }: DataMessagePartProps<ChatDataTypes["tool"]>) {
    return <p>tool {data.name}</p>;
  }
  function Answer({ data }: DataMessagePartProps<ChatDataTypes["answer"]>) {
    return <p>answer {data.kind}</p>;
  }
  function AssistantMessage() {
    return (
      <MessagePrimitive.Root>
        <MessagePrimitive.Parts
          components={{ data: { by_name: { tool: Tool, answer: Answer } } }}
        />
      </MessagePrimitive.Root>
    );
  }
  function UserMessage() {
    return (
      <MessagePrimitive.Root>
        <MessagePrimitive.Parts />
      </MessagePrimitive.Root>
    );
  }
  function Thread({
    send,
  }: {
    send: (chat: ReturnType<typeof useChat<ChatUIMessage>>) => void;
  }) {
    const chat = useChat<ChatUIMessage>({
      transport: createChatTransport({ locale: "fi", context: DECISION }),
    });
    const runtime = useAISDKRuntime(chat);
    return (
      <AssistantRuntimeProvider runtime={runtime}>
        <button onClick={() => send(chat)}>send</button>
        <ThreadPrimitive.Messages
          components={{ UserMessage, AssistantMessage }}
        />
      </AssistantRuntimeProvider>
    );
  }

  it("renders the data parts by name, without a custom runtime", async () => {
    fetchMock.mockImplementation(async () => stream("answer"));
    render(
      <Thread send={(chat) => void chat.sendMessage({ text: QUESTION })} />,
    );

    await act(async () => screen.getByRole("button", { name: "send" }).click());

    expect(await screen.findByText("answer answer")).toBeTruthy();
    expect(screen.getByText(QUESTION)).toBeTruthy();
    expect(screen.getAllByText(/^tool /).map((el) => el.textContent)).toEqual([
      "tool get_decision",
      "tool list_deadlines",
      "tool get_section",
    ]);
  });
});
