"use client";

import type { DataMessagePartProps } from "@assistant-ui/react";
import { useTranslations } from "next-intl";

import { Claims } from "@/components/objects/claims";
import type { ChatDataTypes } from "@/lib/chat/transport";

import { ObjectCards } from "./object-card";

/** A tool call as the stream reports it: its name only, never its arguments (ADR-0023). */
export function ToolCall({
  data,
}: DataMessagePartProps<ChatDataTypes["tool"]>) {
  const t = useTranslations("chat");
  return (
    <p className="text-xs text-muted-foreground">
      {t("tool", { name: data.name })}
    </p>
  );
}

/**
 * The verified answer (ADR-0024): its claims with their values and citations, or the referral
 * alone for an out-of-scope question, then the objects it names.
 */
export function Answer({
  data,
}: DataMessagePartProps<ChatDataTypes["answer"]>) {
  const t = useTranslations("chat");
  return (
    <div className="flex flex-col gap-3">
      {data.referral && <p>{t("referral", { code: data.referral.code })}</p>}
      <Claims claims={data.claims} />
      {data.removed_claims > 0 && (
        <p className="text-xs text-muted-foreground">
          {t("removed", { count: data.removed_claims })}
        </p>
      )}
      <ObjectCards objects={data.objects} />
    </div>
  );
}
