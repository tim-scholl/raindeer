"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FilePlus } from "lucide-react";
import { useMessages, useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useId, useState, type DragEvent } from "react";

import { buttonVariants } from "@/components/ui/button";
import { api } from "@/lib/api/client";
import { ApiError, errorKey, unwrap } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

// What the API accepts (ADR-0015). iOS converts a HEIC photo to JPEG for such an input.
const ACCEPT = "application/pdf,image/jpeg,image/png";

/**
 * Sends one file to `POST /v1/uploads`; a duplicate opens the document already there. `status` is
 * what the live region says, `problem` a refusal in words.
 */
function useUpload() {
  const t = useTranslations("documents.upload");
  const tErrors = useTranslations("errors");
  const refusals = useMessages().documents.upload.error;
  const router = useRouter();
  const queryClient = useQueryClient();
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

  const error = upload.error;
  const problem = several
    ? t("oneAtATime")
    : error instanceof ApiError && Object.hasOwn(refusals, error.code)
      ? t(`error.${error.code as keyof typeof refusals}`)
      : error && tErrors(errorKey(error));
  const status = upload.isPending
    ? t("uploading")
    : upload.isSuccess && !upload.data.duplicate
      ? t("added")
      : "";
  return { pending: upload.isPending, send, status, problem };
}

/** The file input inside its label, styled as a button; the label is its name. */
function FileButton({
  label,
  hint,
  upload,
  icon = false,
  className,
}: {
  label: string;
  hint?: string;
  upload: ReturnType<typeof useUpload>;
  icon?: boolean;
  className?: string;
}) {
  const t = useTranslations("documents.upload");
  return (
    <label
      className={buttonVariants({
        className: cn(
          "has-[:focus-visible]:ring-[3px] has-[:focus-visible]:ring-ring/50",
          className,
        ),
      })}
      aria-disabled={upload.pending}
      style={upload.pending ? { opacity: 0.6 } : undefined}
    >
      {icon && <FilePlus aria-hidden />}
      {upload.pending ? t("uploading") : label}
      <input
        type="file"
        accept={ACCEPT}
        aria-describedby={hint}
        disabled={upload.pending}
        className="sr-only"
        onChange={(event) => {
          upload.send(event.target.files);
          // The same file can be chosen again after a refusal.
          event.target.value = "";
        }}
      />
    </label>
  );
}

/** What the upload says: mounted throughout, so screen readers announce what it comes to say. */
function UploadMessages({ upload }: { upload: ReturnType<typeof useUpload> }) {
  return (
    <>
      <p role="status" className="text-sm">
        {upload.status}
      </p>
      {upload.problem && (
        <p role="alert" className="text-sm text-destructive">
          {upload.problem}
        </p>
      )}
    </>
  );
}

/** Upload by file picker or drag and drop: the Documents page's drop zone. */
export function Upload() {
  const t = useTranslations("documents.upload");
  const upload = useUpload();
  const [dragging, setDragging] = useState(false);

  function drop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    if (!upload.pending) upload.send(event.dataTransfer.files);
  }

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
      <FileButton
        label={t("choose")}
        hint="upload-hint"
        upload={upload}
        className="self-start"
      />
      <UploadMessages upload={upload} />
    </section>
  );
}

/** The same upload as one button, for a page header (Now's primary action). */
export function UploadButton() {
  const t = useTranslations("documents.upload");
  const upload = useUpload();
  const hint = useId();
  return (
    // Capped, so a long refusal wraps instead of pushing the header's other actions aside.
    <div className="flex max-w-xs flex-col gap-1">
      <FileButton label={t("title")} hint={hint} upload={upload} icon />
      <p id={hint} className="sr-only">
        {t("formats")}
      </p>
      <UploadMessages upload={upload} />
    </div>
  );
}
