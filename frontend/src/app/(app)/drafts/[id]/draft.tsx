"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, FileText, Milestone, TriangleAlert } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";

import { DueDate, Timestamp } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { PageHeader } from "@/components/ui/page-header";
import { Button } from "@/components/ui/button";
import { StatusChip } from "@/components/ui/status-chip";
import { StepCircle, type StepCircleState } from "@/components/ui/step-circle";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { ApiError, errorKey, unwrap, useCommand } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { STATUS_TONE } from "../draft-icon";
import { statuses } from "../drafts";
import { DraftCard } from "./draft-card";
import { Fields } from "./fields";

type S = components["schemas"];

const POLL_MS = 5000;

/**
 * `GET /v1/drafts/{id}` after Drafts.dc.html (desktop) and M_Drafts.dc.html (mobile): its fields
 * as the catalog spec types them, its text, its status steps and its downloads. The user sends
 * it themselves; rAIndeer never does.
 */
export function Draft({ id }: { id: string }) {
  const t = useTranslations("drafts.detail");
  const tErrors = useTranslations("errors");
  const query = useQuery({
    queryKey: ["drafts", id],
    queryFn: () =>
      unwrap(
        api.GET("/v1/drafts/{draft_id}", {
          params: { path: { draft_id: id } },
        }),
      ),
    // The drafter is a worker job (ADR-0025): poll until it is done.
    refetchInterval: (query) =>
      query.state.data?.text_status === "preparing" ? POLL_MS : false,
  });
  const catalog = useQuery({
    queryKey: ["catalog"],
    queryFn: () => unwrap(api.GET("/v1/catalog")),
  });
  const draft = query.data;
  // The fields need the spec: without it, choices, limits and "required" would be missing.
  if (!draft || !catalog.data)
    return query.isError || catalog.isError ? (
      <p role="alert">{tErrors(errorKey(query.error ?? catalog.error))}</p>
    ) : (
      <PageSkeleton label={t("loading")} />
    );
  const spec =
    catalog.data.draft_types.find((entry) => entry.code === draft.type)?.spec ??
    null;
  return <DraftView draft={draft} spec={spec} />;
}

function DraftView({
  draft,
  spec,
}: {
  draft: S["DraftDetail"];
  spec: S["DraftSpecView"] | null;
}) {
  const t = useTranslations("drafts");
  const tObjects = useTranslations("objects");
  const editable = draft.actions.includes("update_draft_fields");
  return (
    <div className="motion-stagger flex flex-col gap-6">
      <Link href="/drafts" className="w-fit text-sm">
        {t("detail.back")}
      </Link>
      <PageHeader
        band
        eyebrow={t(`letterLanguage.${draft.language}`)}
        title={tObjects(`draftType.${draft.type}`)}
        description={t("intro")}
      />
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-5">
          <Fields draft={draft} spec={spec} editable={editable} />
          <Text draft={draft} editable={editable} />
        </div>
        <div className="flex min-w-0 flex-col gap-5">
          <Status draft={draft} />
          <Export draftId={draft.id} missing={draft.pdf_missing_characters} />
          {draft.actions.includes("discard_draft") && (
            <Discard draftId={draft.id} />
          )}
        </div>
      </div>
    </div>
  );
}

/** An inline confirmation's state; `close` returns focus to `opener` once it is enabled again. */
function useConfirm() {
  const [confirming, setConfirming] = useState(false);
  const opener = useRef<HTMLButtonElement>(null);
  const refocus = useRef(false);
  // Every render: the opener stays disabled while its command is pending.
  useEffect(() => {
    if (refocus.current && opener.current && !opener.current.disabled) {
      opener.current.focus();
      refocus.current = false;
    }
  });
  const close = () => {
    refocus.current = true;
    setConfirming(false);
  };
  return { confirming, open: () => setConfirming(true), close, opener };
}

const isUnavailable = (error: unknown) =>
  error instanceof ApiError && error.status === 501;

/** A refused command: a 501 (the drafter, export and discard until phase 7) reads as unavailable. */
export function CommandError({ error }: { error: unknown }) {
  const t = useTranslations("drafts");
  const tErrors = useTranslations("errors");
  if (!error) return null;
  return isUnavailable(error) ? (
    <p className="text-sm text-muted-foreground">{t("unavailable")}</p>
  ) : (
    <p role="alert" className="text-sm text-destructive">
      {tErrors(errorKey(error))}
    </p>
  );
}

/** The drafter's text (`generate_draft_text`, a worker job), the body and its translation. */
function Text({
  draft,
  editable,
}: {
  draft: S["DraftDetail"];
  editable: boolean;
}) {
  const t = useTranslations("drafts.text");
  const command = useCommand("generate_draft_text");
  const drafted = draft.field_details.some((f) => f.kind === "drafted");
  const status = draft.text_status;
  // The write button leaves the page once the text is preparing: the heading takes focus, so
  // it doesn't fall to the body.
  const heading = useRef<HTMLHeadingElement>(null);
  return (
    <DraftCard icon={FileText} title={t("title")} titleRef={heading}>
      {status === "preparing" && (
        <p role="status" className="text-muted-foreground">
          {t("preparing")}
        </p>
      )}
      {status === "failed" && (
        <p className="text-muted-foreground">{t("failed")}</p>
      )}
      {draft.removed_claims > 0 && (
        <p className="text-sm text-muted-foreground">
          {t("removed", { count: draft.removed_claims })}
        </p>
      )}
      {draft.body ? (
        <Letter text={draft.body} />
      ) : (
        <p className="text-muted-foreground">{t("empty")}</p>
      )}
      {draft.translation && (
        <>
          <h3 className="type-item">{t("translation")}</h3>
          <Letter text={draft.translation} />
        </>
      )}
      {editable && drafted && (status === "none" || status === "failed") && (
        <div className="flex flex-col gap-2">
          <Button
            variant="outline"
            className="w-fit"
            // Done, the refetch shows it preparing; a 501 won't change on a retry.
            disabled={
              command.isPending ||
              command.isSuccess ||
              isUnavailable(command.error)
            }
            onClick={() =>
              command.mutate(
                { draft_id: draft.id },
                { onSuccess: () => heading.current?.focus() },
              )
            }
          >
            {t("write")}
          </Button>
          <CommandError error={command.error} />
        </div>
      )}
    </DraftCard>
  );
}

function Letter({ text }: { text: string }) {
  return (
    <div className="rounded-[10px] bg-secondary px-4 py-3 leading-relaxed break-words whitespace-pre-wrap">
      {text}
    </div>
  );
}

/** The lifecycle as steps; one button per status the API lists in `next_statuses`. */
function Status({ draft }: { draft: S["DraftDetail"] }) {
  const t = useTranslations("drafts.status");
  const tObjects = useTranslations("objects");
  const command = useCommand("advance_draft_status");
  const { confirming, open, close, opener } = useConfirm();
  const stepped = useRef(false);
  // Closed once the new status renders: earlier, focus would land on a button it removes.
  useEffect(() => {
    if (stepped.current) close();
    stepped.current = false;
  }, [draft.status]); // eslint-disable-line react-hooks/exhaustive-deps
  const advance = (status: S["DraftStatus"]) => {
    // Set before sending: the refetch can render before the mutation's callbacks run.
    stepped.current = true;
    command.mutate({ draft_id: draft.id, status });
  };
  const currentIndex = statuses.indexOf(draft.status);
  return (
    <DraftCard
      icon={Milestone}
      title={t("title")}
      aside={
        <StatusChip tone={STATUS_TONE[draft.status]}>
          {tObjects(`draftStatus.${draft.status}`)}
        </StatusChip>
      }
    >
      <ol aria-label={t("steps")} className="flex flex-col gap-1">
        {statuses.map((status, index) => {
          const state: StepCircleState =
            index < currentIndex
              ? "done"
              : index === currentIndex
                ? "next"
                : "later";
          return (
            <li
              key={status}
              aria-current={state === "next" ? "step" : undefined}
              className={cn(
                "flex flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border p-2 text-sm",
                state === "next"
                  ? "border-brand bg-brand-subtle"
                  : "border-transparent",
              )}
            >
              <StepCircle number={index + 1} state={state} />
              <span
                data-slot="step-label"
                className={cn(
                  state === "later"
                    ? "text-muted-foreground"
                    : "font-medium text-foreground",
                )}
              >
                {tObjects(`draftStatus.${status}`)}
              </span>
              {/* The circle is decoration: the state in words beside it. */}
              {state !== "later" && (
                <StatusChip tone={state === "done" ? "success" : "info"}>
                  {t(state === "done" ? "step.done" : "step.current")}
                </StatusChip>
              )}
            </li>
          );
        })}
      </ol>
      {draft.submitted_at && (
        <p className="flex flex-wrap items-center gap-x-2 text-sm">
          {t.rich("submittedAt", {
            date: () => <Timestamp value={draft.submitted_at!.value} />,
          })}
          <ProvenanceBadge kind={draft.submitted_at.provenance} />
        </p>
      )}
      {draft.reply_due && (
        <p className="flex flex-col gap-1 text-sm">
          <span className="font-medium">{t("replyDue")}</span>
          <DueDate due={draft.reply_due} of={{ type: "draft", id: draft.id }} />
        </p>
      )}
      {confirming ? (
        <Confirm
          text={t("confirmSubmit")}
          yes={t("confirmSubmitYes")}
          cancel={t("cancel")}
          disabled={command.isPending}
          onYes={() => advance("submitted")}
          onCancel={() => close()}
        />
      ) : (
        draft.next_statuses.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {/* The API never lists `discarded` here: `discard_draft` discards. */}
            {draft.next_statuses
              .filter((status) => status !== "discarded")
              .map((status, index) => (
                <Button
                  // By position, so after a step focus lands on the next step's button.
                  key={index}
                  ref={
                    status === "submitted" ||
                    (index === 0 && !draft.next_statuses.includes("submitted"))
                      ? opener
                      : undefined
                  }
                  variant={status === "drafting" ? "outline" : "default"}
                  disabled={command.isPending}
                  // rAIndeer never sends: the user confirms they sent it themselves.
                  onClick={() =>
                    status === "submitted" ? open() : advance(status)
                  }
                >
                  {t(`advance.${status}`)}
                </Button>
              ))}
          </div>
        )
      )}
      <CommandError error={command.error} />
    </DraftCard>
  );
}

/** An inline confirmation; focus moves to its "yes". */
function Confirm({
  text,
  yes,
  cancel,
  disabled,
  onYes,
  onCancel,
}: {
  text: ReactNode;
  yes: string;
  cancel: string;
  disabled: boolean;
  onYes: () => void;
  onCancel: () => void;
}) {
  const ref = useRef<HTMLButtonElement>(null);
  const id = useId();
  useEffect(() => ref.current?.focus(), []);
  return (
    <div
      role="group"
      aria-labelledby={id}
      className="flex flex-col gap-3 rounded-[10px] border border-border p-4"
    >
      <p id={id}>{text}</p>
      <div className="flex flex-wrap gap-2">
        <Button ref={ref} disabled={disabled} onClick={onYes}>
          {yes}
        </Button>
        <Button variant="outline" onClick={onCancel}>
          {cancel}
        </Button>
      </div>
    </div>
  );
}

const formats: S["ExportFormat"][] = ["docx", "pdf"];

/**
 * `GET /v1/drafts/{id}/export` as a download, named as the API names it. `missing` are the
 * letter's characters the PDF's font can't show (task 9.7): the DOCX leaves them to the reader's
 * fonts, so the note points there.
 */
function Export({ draftId, missing }: { draftId: string; missing: string[] }) {
  const t = useTranslations("drafts.export");
  const noteId = useId();
  const warned = missing.length > 0;
  const download = useMutation({
    mutationFn: async (format: S["ExportFormat"]) => {
      const result = await api.GET("/v1/drafts/{draft_id}/export", {
        params: { path: { draft_id: draftId }, query: { format } },
        parseAs: "blob",
      });
      const blob = await unwrap(Promise.resolve(result));
      const name =
        result.response.headers
          .get("content-disposition")
          ?.match(/filename="?([^";]+)"?/)?.[1] ?? `draft.${format}`;
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob as Blob);
      link.download = name;
      link.click();
      // Revoked in the same task, Firefox and Safari can drop the download.
      setTimeout(() => URL.revokeObjectURL(link.href), 0);
    },
  });
  return (
    <DraftCard icon={Download} title={t("title")}>
      <div className="flex flex-wrap gap-2">
        {formats.map((format) => (
          <Button
            key={format}
            variant="outline"
            disabled={download.isPending || isUnavailable(download.error)}
            onClick={() => download.mutate(format)}
            // The PDF's button carries the note, so it is heard before the download.
            aria-describedby={warned && format === "pdf" ? noteId : undefined}
          >
            {t(format)}
          </Button>
        ))}
      </div>
      {warned && (
        <p
          id={noteId}
          role="note"
          className="mt-3 flex gap-2 rounded-xl bg-warning px-3 py-2.5 text-sm text-warning-foreground"
        >
          <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
          <span>
            {t("missingCharacters", {
              count: missing.length,
              characters: missing.join(" "),
            })}
          </span>
        </p>
      )}
      <CommandError error={download.error} />
    </DraftCard>
  );
}

function Discard({ draftId }: { draftId: string }) {
  const t = useTranslations("drafts");
  const router = useRouter();
  const queryClient = useQueryClient();
  const command = useCommand("discard_draft");
  const { confirming, open, close, opener } = useConfirm();
  return (
    <div className="flex flex-col gap-2">
      {confirming ? (
        <Confirm
          text={t("discard.confirm")}
          yes={t("discard.yes")}
          cancel={t("status.cancel")}
          disabled={command.isPending}
          onYes={() =>
            command.mutate(
              { draft_id: draftId },
              {
                onSuccess: () => {
                  router.push("/drafts");
                  // Gone: Back to its page loads the 404 instead of the cached draft.
                  queryClient.removeQueries({
                    queryKey: ["drafts", draftId],
                    exact: true,
                  });
                },
                onError: () => close(),
              },
            )
          }
          onCancel={() => close()}
        />
      ) : (
        <Button
          ref={opener}
          variant="outline"
          className="w-fit"
          disabled={command.isPending || isUnavailable(command.error)}
          onClick={() => open()}
        >
          {t("discard.action")}
        </Button>
      )}
      <CommandError error={command.error} />
    </div>
  );
}
