"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState } from "react";

import { useValueFormat } from "@/components/objects/format";
import { DueDate } from "@/components/objects/values";
import { PageTitle } from "@/components/shell/page-title";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap, useCommand } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

type S = components["schemas"];

export const statuses: S["DraftStatus"][] = [
  "drafting",
  "ready",
  "submitted",
  "awaiting",
  "answered",
];

const card = "rounded-[14px] border border-border bg-card";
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
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        <PageTitle>{t("title")}</PageTitle>
        <p className="max-w-2xl text-secondary-foreground">{t("intro")}</p>
      </header>
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-5 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <div className="flex flex-col gap-5">
          {!drafts ? (
            query.isError ? (
              <p role="alert">{tErrors(errorKey(query.error))}</p>
            ) : (
              <p role="status">{t("loading")}</p>
            )
          ) : drafts.length === 0 ? (
            <p className={cn(card, "p-6 text-secondary-foreground")}>
              {t("empty")}
            </p>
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
    <section aria-labelledby={id} className={cn(card, "px-6 pt-5 pb-2")}>
      <h2 id={id} className="pb-2 font-heading text-xl font-medium">
        {tObjects(`draftStatus.${status}`)}
      </h2>
      {drafts.map((draft) => (
        <DraftRow key={draft.id} draft={draft} />
      ))}
    </section>
  );
}

function DraftRow({ draft }: { draft: S["DraftItem"] }) {
  const t = useTranslations("drafts");
  const tObjects = useTranslations("objects");
  const format = useValueFormat();
  return (
    <article className="flex flex-col gap-1 border-t border-border py-3 text-sm text-muted-foreground">
      <h3 className="text-[15px] font-medium">
        <Link href={`/drafts/${draft.id}`}>
          {tObjects(`draftType.${draft.type}`)}
        </Link>
      </h3>
      <p>
        {tObjects("entry.updated", {
          date: format.timestamp(draft.updated_at),
        })}
      </p>
      <p>{t(`letterLanguage.${draft.language}`)}</p>
      {draft.reply_due && (
        <p className="flex flex-wrap items-center gap-x-2">
          {t("status.replyDue")}{" "}
          <DueDate due={draft.reply_due} of={{ type: "draft", id: draft.id }} />
        </p>
      )}
    </article>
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
    <section
      aria-labelledby={id}
      className={cn(card, "flex flex-col gap-3 px-6 pt-5 pb-5")}
    >
      <h2 id={id} className="font-heading text-xl font-medium">
        {t("new.title")}
      </h2>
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
    </section>
  );
}
