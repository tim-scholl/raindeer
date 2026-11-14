"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FilePlus, FileUp } from "lucide-react";
import { useMessages, useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";

import { buttonVariants } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { api } from "@/lib/api/client";
import { ApiError, errorKey, unwrap } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

// What the API accepts (ADR-0015). iOS converts a HEIC photo to JPEG for such an input.
const ACCEPT = "application/pdf,image/jpeg,image/png";

/**
 * Sends one file to `POST /v1/uploads`; a duplicate opens the document already there. `status` is
 * what the live region says, `problem` a refusal in words.
 */
export function useUpload() {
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

export type Upload = ReturnType<typeof useUpload>;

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
  upload: Upload;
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
function UploadMessages({ upload }: { upload: Upload }) {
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

/**
 * A file dragged anywhere over the window: `dragging` while it's over, `onFiles` when dropped.
 * Only a drag carrying files counts, so dragging text or a link changes nothing.
 */
export function usePageDrop(onFiles: (files: FileList | null) => void) {
  const [dragging, setDragging] = useState(false);
  const latest = useRef(onFiles);
  useLayoutEffect(() => {
    latest.current = onFiles;
  });
  useEffect(() => {
    // dragenter and dragleave fire for every element crossed: count them to know when it's out.
    let depth = 0;
    const files = (event: globalThis.DragEvent) =>
      Array.from(event.dataTransfer?.types ?? []).includes("Files");
    const enter = (event: globalThis.DragEvent) => {
      if (!files(event)) return;
      depth += 1;
      setDragging(true);
    };
    // Without it the browser opens the file in place of the page.
    const over = (event: globalThis.DragEvent) => {
      if (files(event)) event.preventDefault();
    };
    const leave = (event: globalThis.DragEvent) => {
      if (!files(event)) return;
      depth = Math.max(0, depth - 1);
      if (depth === 0) setDragging(false);
    };
    const drop = (event: globalThis.DragEvent) => {
      if (!files(event)) return;
      event.preventDefault();
      depth = 0;
      setDragging(false);
      latest.current(event.dataTransfer?.files ?? null);
    };
    const listeners = [
      ["dragenter", enter],
      ["dragover", over],
      ["dragleave", leave],
      ["drop", drop],
    ] as const;
    for (const [name, listener] of listeners)
      window.addEventListener(name, listener);
    return () => {
      for (const [name, listener] of listeners)
        window.removeEventListener(name, listener);
    };
  }, []);
  return dragging;
}

/** The large drop box of an empty list: what's missing, the formats, and the file picker. */
export function UploadBox({ upload }: { upload: Upload }) {
  const t = useTranslations("documents");
  return (
    <EmptyState
      icon={FileUp}
      title={t("list.empty")}
      description={<span id="upload-hint">{t("upload.hint")}</span>}
      action={
        <FileButton
          label={t("upload.choose")}
          hint="upload-hint"
          upload={upload}
        />
      }
      className="border-2 bg-card"
    />
  );
}

/** The upload as a page header's button, with what it says under it. */
export function UploadAction({ upload }: { upload: Upload }) {
  const t = useTranslations("documents.upload");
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

/** The upload button with an upload of its own, for a page that has no other (Now's header). */
export function UploadButton() {
  return <UploadAction upload={useUpload()} />;
}
