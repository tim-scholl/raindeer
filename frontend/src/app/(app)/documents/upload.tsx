"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useMessages, useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useState, type DragEvent } from "react";

import { buttonVariants } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import { ApiError, errorKey, unwrap } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

// What the API accepts (ADR-0015). iOS converts a HEIC photo to JPEG for such an input.
const ACCEPT = "application/pdf,image/jpeg,image/png";

/** Upload by file picker or drag and drop; a duplicate opens the document already there. */
export function Upload() {
  const t = useTranslations("documents.upload");
  const tErrors = useTranslations("errors");
  const refusals = useMessages().documents.upload.error;
  const router = useRouter();
  const queryClient = useQueryClient();
  const [dragging, setDragging] = useState(false);
  const [several, setSeveral] = useState(false);
  const upload = useMutation({
    mutationFn: (file: File) =>
      unwrap(
        api.POST("/v1/uploads", {
          // openapi-typescript types a binary part as a string.
          body: { file: file as unknown as string },
          bodySerializer: (body) => {
            const form = new FormData();
            form.append("file", body.file);
            return form;
          },
        }),
      ),
    onSuccess: (result) => {
      void queryClient.invalidateQueries();
      if (result.duplicate) router.push(`/documents/${result.objects[0].id}`);
    },
  });

  function send(files: FileList | null) {
    setSeveral((files?.length ?? 0) > 1);
    if (files?.length === 1) upload.mutate(files[0]);
  }

  function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    if (!upload.isPending) send(event.dataTransfer.files);
  }

  const error = upload.error;
  const problem = several
    ? t("oneAtATime")
    : error instanceof ApiError && Object.hasOwn(refusals, error.code)
      ? t(`error.${error.code as keyof typeof refusals}`)
      : error && tErrors(errorKey(error));

  return (
    <section
      aria-labelledby="upload-title"
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={drop}
      className={cn(
        "flex flex-col gap-3 rounded-[10px] border border-dashed border-input bg-card p-5",
        dragging && "border-primary bg-primary/5",
      )}
    >
      <h2 id="upload-title" className="font-medium">
        {t("title")}
      </h2>
      <p id="upload-hint" className="text-sm text-muted-foreground">
        {t("hint")}
      </p>
      <label
        className={buttonVariants({
          className:
            "self-start has-[:focus-visible]:ring-[3px] has-[:focus-visible]:ring-ring/50",
        })}
        aria-disabled={upload.isPending}
        style={upload.isPending ? { opacity: 0.6 } : undefined}
      >
        {upload.isPending ? t("uploading") : t("choose")}
        <input
          type="file"
          accept={ACCEPT}
          aria-describedby="upload-hint"
          disabled={upload.isPending}
          className="sr-only"
          onChange={(event) => {
            send(event.target.files);
            // The same file can be chosen again after a refusal.
            event.target.value = "";
          }}
        />
      </label>
      {/* Mounted throughout, so screen readers announce what it comes to say. */}
      <p role="status" className="text-sm">
        {upload.isPending
          ? t("uploading")
          : upload.isSuccess && !upload.data.duplicate
            ? t("added")
            : ""}
      </p>
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
    </section>
  );
}
