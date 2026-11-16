"use client";

import { useChat } from "@ai-sdk/react";
import {
  AssistantRuntimeProvider,
  MessagePrimitive,
  ThreadPrimitive,
} from "@assistant-ui/react";
import { useAISDKRuntime } from "@assistant-ui/react-ai-sdk";
import { useQuery } from "@tanstack/react-query";
import { APICallError } from "ai";
import { MessageSquare, SendHorizontal } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useId, useRef, useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { CardHead } from "@/components/ui/card";
import {
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import type { Locale } from "@/i18n/locale";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { ApiError, errorCode, errorKey, unwrap } from "@/lib/api/use-command";
import {
  createChatTransport,
  type ChatDataTypes,
  type ChatUIMessage,
} from "@/lib/chat/transport";

import { ChatActionsProvider, type ChatActions } from "./actions";
import { Answer, ToolCall } from "./answer";

type S = components["schemas"];

// The stream's own error codes (ADR-0023): the turn is stored as failed under its key.
const turnErrors = ["agent_failed", "model_unavailable", "budget_exceeded"];

// A network error once; an HTTP status won't change on a retry.
const historyRetry = (count: number, error: unknown) =>
  !(error instanceof ApiError) && count < 1;

/**
 * The chat about the object in view (Decision.dc.html): a side panel on wide screens, a sheet
 * behind a button otherwise. It continues the object's latest thread, when there is one.
 *
 * The What if page's assistant is the same panel with `agent="what_if"` (ADR-0033): no context,
 * the latest What if thread, and `onOpenForm` for a catalog simulation's "Open in the form".
 */
export function ChatPanel({
  agent = "chat",
  context,
  onOpenForm,
}: {
  agent?: S["ChatAgent"];
  context?: S["ChatContext"];
  /** Opens the simulation's form; false when it can't (the sheet then stays open). */
  onOpenForm?: (simulation: S["CatalogSimulationView"]) => boolean;
}) {
  const t = useTranslations("chat");
  const threads = useQuery({
    queryKey: context
      ? ["chat-threads", context.type, context.id]
      : ["chat-threads", agent],
    queryFn: () =>
      unwrap(
        api.GET("/v1/chat/threads", {
          // The decision's chat asks as it always did, by its object.
          params: {
            query: context
              ? { context_type: context.type, context_id: context.id }
              : { agent },
          },
        }),
      ),
    // A refusal (501 until 7.13) starts an empty chat; retrying it would only hide the panel.
    retry: historyRetry,
  });
  // The contract doesn't order the list (ADR-0023).
  const latest = threads.data?.threads.toSorted((a, b) =>
    b.last_message_at.localeCompare(a.last_message_at),
  )[0];
  const thread = useQuery({
    queryKey: ["chat-thread", latest?.id],
    queryFn: () =>
      unwrap(
        api.GET("/v1/chat/threads/{thread_id}", {
          params: { path: { thread_id: latest!.id } },
        }),
      ),
    enabled: !!latest,
    retry: historyRetry,
  });
  // No history (or the routes refuse, 501 until task 7.13) starts an empty chat.
  const settled =
    threads.isError ||
    (threads.isSuccess && (!latest || thread.isSuccess || thread.isError));
  // Latched: a later refetch (a new first thread, a command's invalidation) must not unmount
  // the chat mid-turn; it reads its history once.
  const [ready, setReady] = useState(false);
  if (settled && !ready) setReady(true);
  if (!ready) return <p role="status">{t("loading")}</p>;
  return (
    <Chat
      key={context ? `${context.type}-${context.id}` : agent}
      agent={agent}
      context={context}
      onOpenForm={onOpenForm}
      threadId={thread.data?.id}
      history={thread.data ? answeredTurns(thread.data) : []}
    />
  );
}

/** A stored thread as `useChat` messages: answered turns only, a failed one is left out. */
function answeredTurns(thread: S["ChatThreadDetail"]): ChatUIMessage[] {
  const messages: ChatUIMessage[] = [];
  thread.messages.forEach((message, index) => {
    const question = thread.messages[index - 1];
    if (message.role !== "assistant" || !message.answer || !question?.text)
      return;
    messages.push(
      {
        id: question.id,
        role: "user",
        parts: [{ type: "text", text: question.text }],
      },
      {
        id: message.id,
        role: "assistant",
        parts: [{ type: "data-answer", id: "answer", data: message.answer }],
      },
    );
  });
  return messages;
}

const questionText = (message: ChatUIMessage) =>
  message.parts.map((part) => (part.type === "text" ? part.text : "")).join("");

type Conversation = {
  title: string;
  /** The log's first line, which is the empty state of a new chat. */
  intro: string;
  busy: boolean;
  status: ChatDataTypes["status"]["status"] | undefined;
  problem: { text: string; retry: () => void } | undefined;
  ask: (text: string) => void;
};

function Chat({
  agent,
  context,
  onOpenForm,
  threadId: storedThread,
  history,
}: {
  agent: S["ChatAgent"];
  context: S["ChatContext"] | undefined;
  onOpenForm: ((simulation: S["CatalogSimulationView"]) => boolean) | undefined;
  threadId: string | undefined;
  history: ChatUIMessage[];
}) {
  const t = useTranslations("chat");
  const tErrors = useTranslations("errors");
  const locale = useLocale() as Locale;
  // One transport per chat, so a resent question keeps its idempotency key.
  const [transport] = useState(() =>
    createChatTransport({ locale, context, agent }),
  );
  const [threadId, setThreadId] = useState(storedThread);
  const [status, setStatus] = useState<Conversation["status"]>();
  const chat = useChat<ChatUIMessage>({
    transport,
    messages: history,
    onData: (part) => {
      if (part.type === "data-user-message") setThreadId(part.data.thread_id);
      if (part.type === "data-status") setStatus(part.data.status);
    },
  });
  const runtime = useAISDKRuntime(chat);
  const busy = chat.status === "submitted" || chat.status === "streaming";

  const ask = (text: string) => {
    setStatus(undefined);
    void chat.sendMessage({ text }, { body: { thread_id: threadId } });
  };
  // A cut-off stream or a refused request is sent again under its key (the API replays or
  // runs it); a failed turn replays as failed under its key, so it's asked again under a new one.
  const resend = () => {
    setStatus(undefined);
    void chat.regenerate();
  };
  const askAgain = () => {
    const index = chat.messages.findLastIndex((m) => m.role === "user");
    const question = chat.messages[index];
    chat.setMessages(chat.messages.slice(0, index));
    ask(questionText(question));
  };

  const last = chat.messages.at(-1);
  const answered =
    last?.role === "assistant" &&
    last.parts.some((part) => part.type === "data-answer");
  let problem: Conversation["problem"];
  if (chat.error && APICallError.isInstance(chat.error)) {
    const code = errorCode(
      chat.error.statusCode ?? 0,
      parse(chat.error.responseBody),
    );
    problem = {
      text: tErrors(errorKey(new ApiError(chat.error.statusCode ?? 0, code))),
      retry: resend,
    };
  } else if (chat.error && turnErrors.includes(chat.error.message)) {
    problem = {
      text: t(`error.${chat.error.message as "agent_failed"}`),
      retry: askAgain,
    };
  } else if (chat.error || (chat.status === "ready" && last && !answered)) {
    problem = { text: t("error.cutOff"), retry: resend };
  }

  const conversation: Conversation = {
    title: context ? t("title", { type: context.type }) : t("whatIf.title"),
    intro: agent === "what_if" ? t("whatIf.intro") : t("intro"),
    busy,
    status,
    problem,
    ask,
  };
  // "Open in the form" leaves the bottom sheet, which would cover the form it opens.
  const [sheetOpen, setSheetOpen] = useState(false);
  const leaving = useRef(false);
  const actions: ChatActions = {
    openInForm:
      onOpenForm &&
      ((simulation) => {
        // The page answers whether it opened a form; if not, the sheet and its focus stay.
        if (!onOpenForm(simulation)) return;
        if (sheetOpen) {
          leaving.current = true;
          setSheetOpen(false);
        }
      }),
  };
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <ChatActionsProvider value={actions}>
        {/* The shared card's surface on an aside: a complementary region named by its title. */}
        <aside
          aria-label={conversation.title}
          data-slot="card"
          className="sticky top-10 hidden h-[calc(100dvh-5rem)] flex-col gap-3 rounded-2xl border border-border bg-card pb-4 text-card-foreground shadow-xs xl:flex"
        >
          <CardHead
            icon={MessageSquare}
            title={conversation.title}
            className="items-center"
          />
          <div className="flex min-h-0 grow flex-col gap-3 px-card">
            <ConversationView {...conversation} />
          </div>
        </aside>
        <div className="sticky bottom-[calc(4.25rem+env(safe-area-inset-bottom))] md:bottom-4 xl:hidden">
          <Sheet open={sheetOpen} onOpenChange={setSheetOpen}>
            <SheetTrigger asChild>
              <button
                type="button"
                className="surface-float flex min-h-12 w-full items-center gap-2.5 rounded-full border border-border px-2 font-medium text-foreground shadow-md"
              >
                <span
                  aria-hidden
                  className="flex size-8 shrink-0 items-center justify-center rounded-full bg-brand-subtle text-brand-subtle-foreground"
                >
                  <MessageSquare className="size-4" />
                </span>
                {conversation.title}
              </button>
            </SheetTrigger>
            <SheetContent
              side="bottom"
              closeLabel={t("close")}
              // The intro is the log's first line; a description would read it twice.
              aria-describedby={undefined}
              // The form it opened takes the focus, not the button that opened the sheet.
              onCloseAutoFocus={(event) => {
                if (!leaving.current) return;
                leaving.current = false;
                event.preventDefault();
              }}
              // By side, as the sheet sets `h-auto`: a long thread scrolls in the log, and the
              // title and close button stay on screen.
              className="gap-3 rounded-t-3xl px-5 pt-5 pb-6 data-[side=bottom]:h-[85dvh]"
            >
              <SheetHeader className="p-0 pr-14">
                <SheetTitle>{conversation.title}</SheetTitle>
              </SheetHeader>
              <ConversationView {...conversation} />
            </SheetContent>
          </Sheet>
        </div>
      </ChatActionsProvider>
    </AssistantRuntimeProvider>
  );
}

function parse(body: string | undefined): unknown {
  try {
    return JSON.parse(body ?? "");
  } catch {
    return undefined;
  }
}

/** The thread, progress, error and composer; the user keeps focus, new answers are announced. */
function ConversationView({ intro, busy, status, problem, ask }: Conversation) {
  const t = useTranslations("chat");
  const inputId = useId();
  const input = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState("");
  // Focus goes back to the question, whatever the user pressed; answers are announced.
  const submit = (event: FormEvent) => {
    event.preventDefault();
    input.current?.focus();
    const text = draft.trim();
    if (!text || busy) return;
    ask(text);
    setDraft("");
  };
  return (
    <>
      {/* `log` is a polite live region: the verified answer arrives whole and is announced. */}
      <div
        role="log"
        className="flex min-h-0 grow flex-col gap-4 overflow-y-auto"
      >
        <p className="leading-relaxed">{intro}</p>
        <ThreadPrimitive.Messages
          components={{ UserMessage, AssistantMessage }}
        />
      </div>
      <p role="status" className="text-sm text-muted-foreground empty:hidden">
        {busy ? t(`status.${status ?? "thinking"}`) : ""}
      </p>
      {problem && !busy && (
        <div className="flex items-center justify-between gap-3">
          <p role="alert" className="text-sm text-destructive">
            {problem.text}
          </p>
          <Button
            variant="outline"
            onClick={() => {
              input.current?.focus();
              problem.retry();
            }}
          >
            {t("retry")}
          </Button>
        </div>
      )}
      {/* One bar: the question and its button; the bar shows the focus ring of the field. */}
      <form
        onSubmit={submit}
        className="flex items-center gap-2 rounded-full border border-input bg-card p-1 ps-4 transition-[border-color,box-shadow] duration-(--motion-fast) ease-standard focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/50"
      >
        <label htmlFor={inputId} className="sr-only">
          {t("question")}
        </label>
        <input
          id={inputId}
          ref={input}
          type="text"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          maxLength={2000}
          autoComplete="off"
          className="h-10 min-w-0 grow bg-transparent text-sm outline-none"
        />
        <Button type="submit" className="rounded-full">
          <SendHorizontal aria-hidden />
          {t("send")}
        </Button>
      </form>
      <p className="text-xs text-muted-foreground">{t("disclosure")}</p>
    </>
  );
}

function UserMessage() {
  const t = useTranslations("chat");
  return (
    <MessagePrimitive.Root className="motion-enter max-w-[85%] self-end rounded-2xl rounded-ee-md bg-brand-subtle px-3.5 py-2.5 text-sm text-brand-subtle-foreground">
      <span className="sr-only">{t("you")} </span>
      <MessagePrimitive.Parts />
    </MessagePrimitive.Root>
  );
}

function AssistantMessage() {
  const t = useTranslations("chat");
  return (
    <MessagePrimitive.Root className="motion-enter flex flex-col gap-2">
      <span className="sr-only">{t("answer")}</span>
      <MessagePrimitive.Parts
        components={{ data: { by_name: { tool: ToolCall, answer: Answer } } }}
      />
    </MessagePrimitive.Root>
  );
}
