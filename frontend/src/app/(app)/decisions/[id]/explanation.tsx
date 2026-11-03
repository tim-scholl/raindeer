"use client";

import { useQuery } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";

import { Claim, Claims } from "@/components/objects/claims";
import { Button } from "@/components/ui/button";
import type { Locale } from "@/i18n/locale";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { ApiError, errorKey, unwrap, useCommand } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { Section } from "@/components/objects/section";

type S = components["schemas"];
type Mode = Exclude<keyof S["ExplanationModes"], "headline">;

const modes: Mode[] = ["plain_language", "easy_language", "legal_detail"];
const POLL_MS = 5000;

const isUnavailable = (error: unknown) =>
  error instanceof ApiError && error.status === 501;

/**
 * `GET /v1/decisions/{id}/explanation` (ADR-0024): the modes when ready, the request otherwise.
 * Until task 7.12 the route answers 501: the area stays empty, with nothing to read as one.
 */
export function Explanation({ decisionId }: { decisionId: string }) {
  const t = useTranslations("decision.explanation");
  const tErrors = useTranslations("errors");
  const locale = useLocale() as Locale;
  const query = useQuery({
    queryKey: ["explanation", decisionId, locale],
    queryFn: () =>
      unwrap(
        api.GET("/v1/decisions/{decision_id}/explanation", {
          params: { path: { decision_id: decisionId }, query: { locale } },
        }),
      ),
    refetchInterval: (query) =>
      query.state.data?.status === "preparing" ? POLL_MS : false,
    // A 501 won't change on a retry (until task 7.12); retrying only delays the empty area.
    retry: (count, error) => !isUnavailable(error) && count < 3,
  });
  const view = query.data;
  const unavailable = isUnavailable(query.error);
  return (
    <Section title={t("title")}>
      {unavailable ? (
        <div data-explanation="unavailable" className="min-h-12" />
      ) : query.isError ? (
        <p role="alert">{tErrors(errorKey(query.error))}</p>
      ) : !view ? null : view.status === "ready" && view.modes ? (
        <Modes modes={view.modes} />
      ) : view.status === "preparing" ? (
        <p role="status" className="pb-2 text-muted-foreground">
          {t("preparing")}
        </p>
      ) : (
        <Request decisionId={decisionId} failed={view.status === "failed"} />
      )}
    </Section>
  );
}

function Modes({ modes: explanation }: { modes: S["ExplanationModes"] }) {
  const t = useTranslations("decision.explanation");
  const [mode, setMode] = useState<Mode>("plain_language");
  const { claims, removed_claims } = explanation[mode];
  return (
    <div className="flex flex-col gap-4 pb-2">
      <div className="font-heading text-xl leading-snug">
        <Claim claim={explanation.headline} />
      </div>
      <div
        role="group"
        aria-label={t("modes.label")}
        className="flex w-fit flex-wrap gap-1 rounded-[11px] bg-secondary p-1"
      >
        {modes.map((id) => (
          <button
            key={id}
            type="button"
            aria-pressed={mode === id}
            onClick={() => setMode(id)}
            className={cn(
              "min-h-10 rounded-[9px] px-3.5 text-sm font-medium text-secondary-foreground",
              mode === id && "bg-card font-semibold text-foreground shadow-sm",
            )}
          >
            {t(`modes.${id}`)}
          </button>
        ))}
      </div>
      <Claims claims={claims} />
      {removed_claims > 0 && (
        <p className="text-sm text-muted-foreground">
          {t("removed", { count: removed_claims })}
        </p>
      )}
    </div>
  );
}

function Request({
  decisionId,
  failed,
}: {
  decisionId: string;
  failed: boolean;
}) {
  const t = useTranslations("decision.explanation");
  const tErrors = useTranslations("errors");
  const locale = useLocale() as Locale;
  const command = useCommand("request_explanation");
  return (
    <div className="flex flex-col gap-2 pb-2">
      <p className="text-muted-foreground">{t(failed ? "failed" : "none")}</p>
      <Button
        variant="outline"
        className="w-fit"
        // Done, the refetch shows it preparing; a second click would request it again.
        disabled={command.isPending || command.isSuccess}
        onClick={() => command.mutate({ decision_id: decisionId, locale })}
      >
        {t("request")}
      </Button>
      {command.isError && (
        <p role="alert" className="text-sm text-destructive">
          {tErrors(errorKey(command.error))}
        </p>
      )}
    </div>
  );
}
