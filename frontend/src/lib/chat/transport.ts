import { DefaultChatTransport, type UIMessage } from "ai";

import type { components } from "@/lib/api/schema";
import type { Locale } from "@/i18n/locale";

type Schemas = components["schemas"];

/** `POST /v1/chat`'s data parts (ADR-0023), by name without the `data-` prefix. */
export type ChatDataTypes = {
  "user-message": Schemas["UserMessagePart"]["data"];
  status: Schemas["StatusPart"]["data"];
  tool: Schemas["ToolPart"]["data"];
  answer: Schemas["AnswerPart"]["data"];
};
export type ChatUIMessage = UIMessage<never, ChatDataTypes>;

/**
 * The AI SDK transport for `POST /v1/chat`: sends the API's body instead of the SDK's
 * `{messages}`, the thread from `sendMessage(…, { body: { thread_id } })`, and one idempotency
 * key per question, so resending a question (`regenerate`) replays the stored turn. Create one
 * per chat (memoised), or resends get new keys.
 */
export function createChatTransport({
  locale,
  context,
  agent = "chat",
}: {
  locale: Locale;
  context?: Schemas["ChatContext"];
  /** The What if assistant's thread takes no context (ADR-0033). */
  agent?: Schemas["ChatAgent"];
}) {
  // Per question: the request as first sent, so a resend (`regenerate`, which passes no body)
  // repeats it, thread included, under the same key.
  const sent = new Map<
    string,
    { key: string; request: Schemas["PostChatMessage"] }
  >();
  return new DefaultChatTransport<ChatUIMessage>({
    api: "/api/v1/chat",
    prepareSendMessagesRequest: ({ messages, body, headers }) => {
      const question = messages.findLast((message) => message.role === "user");
      if (!question) throw new Error("a chat turn needs a question");
      const { key, request } = sent.get(question.id) ?? {
        key: crypto.randomUUID(),
        request: {
          thread_id: (body as { thread_id?: string } | undefined)?.thread_id,
          context,
          message: question.parts
            .map((part) => (part.type === "text" ? part.text : ""))
            .join(""),
          locale,
          agent,
        },
      };
      sent.set(question.id, { key, request });
      return { body: request, headers: { ...headers, "idempotency-key": key } };
    },
  });
}
