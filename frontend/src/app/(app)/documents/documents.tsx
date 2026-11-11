"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import Link from "next/link";

import { useValueFormat } from "@/components/objects/format";
import { api } from "@/lib/api/client";
import { errorKey, unwrap } from "@/lib/api/use-command";
import { PageSkeleton } from "@/components/shell/page-skeleton";

import {
  DocumentName,
  DocumentStatus,
  POLL_MS,
  processing,
} from "./document-status";
import { Upload } from "./upload";

/** The upload and the user's documents, refetched while any is being read. */
export function Documents() {
  const t = useTranslations("documents.list");
  const tErrors = useTranslations("errors");
  const format = useValueFormat();
  const query = useQuery({
    queryKey: ["documents"],
    queryFn: () => unwrap(api.GET("/v1/documents")),
    refetchInterval: (query) =>
      query.state.data?.documents.some((d) => processing(d)) ? POLL_MS : false,
  });
  return (
    <div className="flex max-w-2xl flex-col gap-6">
      <Upload />
      {!query.data ? (
        query.isError ? (
          <p role="alert">{tErrors(errorKey(query.error))}</p>
        ) : (
          <PageSkeleton label={t("loading")} />
        )
      ) : query.data.documents.length === 0 ? (
        <p className="text-muted-foreground">{t("empty")}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {query.data.documents.map((document) => (
            <li
              key={document.id}
              className="flex flex-col gap-2 rounded-[10px] border border-border bg-card px-4 py-3"
            >
              <Link
                href={`/documents/${document.id}`}
                className="font-medium underline-offset-2 first-letter:uppercase hover:underline"
              >
                <DocumentName document={document} />
              </Link>
              <span className="text-sm text-muted-foreground">
                {t("received", {
                  date: format.timestamp(document.received_at),
                })}
              </span>
              <DocumentStatus document={document} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
