"use client";

import { useTranslations } from "next-intl";
import { useId, useRef, useState } from "react";

import { field } from "@/app/(app)/drafts/drafts";
import { Section } from "@/components/objects/section";
import { Button } from "@/components/ui/button";
import { errorKey, useCommand } from "@/lib/api/use-command";
import { clearStartRecord } from "@/lib/start-record";
import { cn } from "@/lib/utils";

/**
 * The export (`export_case_file`, saved as JSON) and the deletion (`delete_account` after a typed
 * confirmation, then sign-out, ADR-0009); the sign-in account itself is Keycloak's.
 */
export function Account({ consoleUrl }: { consoleUrl: string }) {
  const t = useTranslations("settings.account");
  const tErrors = useTranslations("errors");
  const exportFile = useCommand("export_case_file");
  const remove = useCommand("delete_account");
  const [typed, setTyped] = useState("");
  const signOut = useRef<HTMLFormElement>(null);
  const id = useId();
  const word = t("confirmWord");
  const confirmed = typed.trim().toLocaleUpperCase() === word;

  function download() {
    exportFile.mutate(
      {},
      {
        onSuccess: ({ bundle }) => {
          const url = URL.createObjectURL(
            new Blob([JSON.stringify(bundle, null, 2)], {
              type: "application/json",
            }),
          );
          const link = document.createElement("a");
          link.href = url;
          link.download = "raindeer-case-file.json";
          link.click();
          setTimeout(() => URL.revokeObjectURL(url));
        },
      },
    );
  }

  return (
    <Section title={t("title")}>
      <div className="flex flex-col items-start gap-2 pb-3">
        <p className="text-sm text-muted-foreground">{t("exportHint")}</p>
        <Button
          variant="outline"
          disabled={exportFile.isPending}
          onClick={download}
        >
          {exportFile.isPending ? t("exporting") : t("export")}
        </Button>
        {exportFile.isError && (
          <p role="alert" className="text-sm text-destructive">
            {tErrors(errorKey(exportFile.error))}
          </p>
        )}
      </div>
      <form
        className="flex flex-col items-start gap-2 border-t border-border py-3"
        onSubmit={(event) => {
          event.preventDefault();
          if (confirmed)
            remove.mutate(
              { confirm: true },
              { onSuccess: () => signOut.current?.requestSubmit() },
            );
        }}
      >
        <h3 className="type-item">{t("deleteTitle")}</h3>
        <p className="text-sm">{t("deleteBody")}</p>
        <label htmlFor={id} className="text-sm">
          {t("confirmLabel", { word })}
        </label>
        <input
          id={id}
          type="text"
          autoComplete="off"
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
          aria-describedby={remove.isError ? `${id}-error` : undefined}
          className={cn(field, "w-48")}
        />
        {remove.isError && (
          <p
            id={`${id}-error`}
            role="alert"
            className="text-sm text-destructive"
          >
            {tErrors(errorKey(remove.error))}
          </p>
        )}
        <Button
          type="submit"
          variant="destructive"
          disabled={!confirmed || remove.isPending}
        >
          {remove.isPending ? t("deleting") : t("delete")}
        </Button>
      </form>
      {/* The logout route takes a same-origin POST (ADR-0026). */}
      <form
        ref={signOut}
        action="/auth/logout"
        method="post"
        onSubmit={clearStartRecord}
        hidden
      />
      <div className="flex flex-col items-start gap-1 border-t border-border py-3">
        <p className="text-sm text-muted-foreground">{t("signInAccount")}</p>
        <a href={consoleUrl}>{t("accountConsole")}</a>
      </div>
    </Section>
  );
}
