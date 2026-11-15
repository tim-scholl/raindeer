"use client";

import type { DataMessagePartProps } from "@assistant-ui/react";
import { useTranslations } from "next-intl";

import { Claims } from "@/components/objects/claims";
import type { components } from "@/lib/api/schema";
import type { ChatDataTypes } from "@/lib/chat/transport";

import { EstimateCard, EstimateNotice } from "./estimate";
import { ObjectCards } from "./object-card";
import { SimulationCard } from "./simulation";

type S = components["schemas"];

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
  // The decision chat's answers hold none; one written before ADR-0033 lacks the lists.
  const simulations: S["ChatAnswer"]["simulations"] = data.simulations ?? [];
  const estimates: S["ChatAnswer"]["estimates"] = data.estimates ?? [];
  return (
    <div className="flex flex-col gap-3">
      {data.referral && <p>{t("referral", { code: data.referral.code })}</p>}
      <Claims claims={data.claims} />
      {data.removed_claims > 0 && (
        <p className="text-xs text-muted-foreground">
          {t("removed", { count: data.removed_claims })}
        </p>
      )}
      {simulations.map((simulation) => (
        <SimulationCard key={simulation.id} simulation={simulation} />
      ))}
      {estimates.map((estimate) => (
        <EstimateCard
          key={estimate.id}
          estimate={estimate}
          simulations={simulations}
        />
      ))}
      {estimates.length > 0 && <EstimateNotice />}
      <ObjectCards objects={data.objects} />
    </div>
  );
}
