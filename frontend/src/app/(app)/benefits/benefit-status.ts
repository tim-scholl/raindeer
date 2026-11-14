import type { StatusTone } from "@/components/ui/status-chip";
import type { components } from "@/lib/api/schema";

type S = components["schemas"];

/** A benefit status's chip tone, the same on Benefits and Now. */
export const BENEFIT_STATUS_TONE: Record<S["BenefitStatus"], StatusTone> = {
  paid: "success",
  changed: "info",
  maybe_eligible: "warning",
  ended: "neutral",
  not_relevant: "neutral",
};
