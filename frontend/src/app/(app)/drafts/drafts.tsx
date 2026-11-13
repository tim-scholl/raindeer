"use client";

import { useQuery } from "@tanstack/react-query";
import { FilePen, FilePlus } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState } from "react";

import { useValueFormat } from "@/components/objects/format";
import { DueDate } from "@/components/objects/values";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHead } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { IconTile } from "@/components/ui/icon-tile";
import { PageHeader } from "@/components/ui/page-header";
import { StatusChip } from "@/components/ui/status-chip";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap, useCommand } from "@/lib/api/use-command";

import { DRAFT_ICON, STATUS_ICON, STATUS_TONE } from "./draft-icon";

type S = components["schemas"];

export const statuses: S["DraftStatus"][] = [
  "drafting",
  "ready",
  "submitted",
  "awaiting",
  "answered",
];

export const field =
  "min-h-11 rounded-[10px] border border-input bg-card px-4 aria-invalid:border-destructive disabled:opacity-50";

/**
 * `GET /v1/drafts` by status, after Drafts.dc.html and M_Drafts.dc.html; a new draft of a
 * catalog type. The detail is its own page (`/drafts/{id}`).
 */
export function Drafts() {
  const t = useTranslations("drafts");
  const tErrors = useTranslations("errors");
  const query = useQuery({
    queryKey: ["drafts"],
    queryFn: () => unwrap(api.GET("/v1/drafts")),
  });
  const drafts = query.data?.drafts;
  return (
    <div className="motion-stagger flex flex-col gap-6">
      <PageHeader band title={t("title")} description={t("intro")} />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-5 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-6">
          {!drafts ? (
            query.isError ? (
              <p role="alert">{tErrors(errorKey(query.error))}</p>
            ) : (
              <PageSkeleton label={t("loading")} />
            )
          ) : drafts.length === 0 ? (
            <EmptyState
              icon={FilePen}
              title={t("empty.title")}
              description={t("empty.description")}
            />
          ) : (
            statuses.map((status) => {
              const group = drafts.filter((draft) => draft.status === status);
              return (
                group.length > 0 && (
                  <Group key={status} status={status} drafts={group} />
                )
              );
            })
          )}
        </div>
        <NewDraft />
      </div>
    </div>
  );
}

/** A status's drafts: a region named by its status, the count beside the heading. */
function Group({
  status,
  drafts,
}: {
  status: S["DraftStatus"];
  drafts: S["DraftItem"][];
}) {
  const id = useId();
  const tObjects = useTranslations("objects");
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <div className="flex items-center gap-3">
        <IconTile icon={STATUS_ICON[status]} size="sm" />
        <h2 id={id} className="type-section">
          {tObjects(`draftStatus.${status}`)}
        </h2>
        {/* Decoration: a list announces how many items it has. */}
        <span
          aria-hidden
          className="rounded-full bg-muted px-2 py-0.5 text-xs font-semibold text-muted-foreground tabular-nums"
        >
          {drafts.length}
        </span>
      </div>
      <ul className="flex flex-col gap-3">
        {drafts.map((draft) => (
          <li key={draft.id}>
            <DraftItem draft={draft} />
          </li>
        ))}
      </ul>
    </section>
  );
}

/** A draft in its group: one link to it, the whole card the target. */
function DraftItem({ draft }: { draft: S["DraftItem"] }) {
  const t = useTranslations("drafts");
  const tObjects = useTranslations("objects");
  const format = useValueFormat();
  return (
    <Card
      interactive
      className="relative w-full flex-row items-start gap-3 p-card"
    >
      <IconTile icon={DRAFT_ICON[draft.type]} tone="neutral" />
      <div className="flex min-w-0 grow flex-col gap-2 text-sm text-muted-foreground">
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
          <h3 className="type-item text-foreground">
            <Link
              href={`/drafts/${draft.id}`}
              // Stretched over the card, so the whole card opens the draft.
              className="outline-none after:absolute after:inset-0 after:rounded-2xl focus-visible:after:ring-3 focus-visible:after:ring-ring/50"
            >
              {tObjects(`draftType.${draft.type}`)}
            </Link>
          </h3>
          <StatusChip tone={STATUS_TONE[draft.status]}>
            {tObjects(`draftStatus.${draft.status}`)}
          </StatusChip>
        </div>
        <p>
          {t(`letterLanguage.${draft.language}`)} ·{" "}
          {tObjects("entry.updated", {
            date: format.timestamp(draft.updated_at),
          })}
        </p>
        {draft.reply_due && (
          // The origin's button above the stretched link: it opens its own drawer.
          <p className="flex flex-wrap items-center gap-x-2 [&_button]:relative">
            {t("status.replyDue")}{" "}
            <DueDate
              due={draft.reply_due}
              of={{ type: "draft", id: draft.id }}
            />
          </p>
        )}
      </div>
    </Card>
  );
}

/** `create_draft` of a type that starts from nothing (the others from their source); opens it. */
function NewDraft() {
  const t = useTranslations("drafts");
  const tObjects = useTranslations("objects");
  const tErrors = useTranslations("errors");
  const id = useId();
  const router = useRouter();
  const catalog = useQuery({
    queryKey: ["catalog"],
    queryFn: () => unwrap(api.GET("/v1/catalog")),
  });
  const [type, setType] = useState<S["DraftType"] | "">("");
  const command = useCommand("create_draft");
  return (
    <Card role="region" aria-labelledby={id}>
      <CardHead
        icon={FilePlus}
        title={t("new.title")}
        titleId={id}
        className="items-center"
      />
      <CardContent>
        <label className="flex flex-col gap-1 text-sm font-medium">
          {t("new.type")}
          <select
            value={type}
            onChange={(event) => setType(event.target.value as S["DraftType"])}
            className={field}
            disabled={!catalog.data}
          >
            <option value="">{t("fields.choose")}</option>
            {catalog.data?.draft_types
              .filter(({ spec }) => spec?.sources.length === 0)
              .map(({ code }) => (
                <option key={code} value={code}>
                  {tObjects(`draftType.${code}`)}
                </option>
              ))}
          </select>
        </label>
        <Button
          className="w-fit"
          // Pending or done, a second click would start a second draft.
          disabled={!type || command.isPending || command.isSuccess}
          onClick={() =>
            type &&
            command.mutate(
              { type },
              {
                onSuccess: (result) => {
                  const draft = result.objects.find((o) => o.type === "draft");
                  if (draft) router.push(`/drafts/${draft.id}`);
                },
              },
            )
          }
        >
          {t("new.start")}
        </Button>
        {(catalog.isError || command.isError) && (
          <p role="alert" className="text-sm text-destructive">
            {tErrors(errorKey(catalog.error ?? command.error))}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
