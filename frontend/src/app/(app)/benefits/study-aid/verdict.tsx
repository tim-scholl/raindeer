"use client";

import { useFormatter, useTranslations } from "next-intl";

import { useValueFormat } from "@/components/objects/format";
import { DateValue } from "@/components/objects/values";
import type { components } from "@/lib/api/schema";

type S = components["schemas"];

/**
 * What a year's figures mean: what Kela would recover, or that nothing is recovered, and which
 * months to cancel and which to return by the return date. Every amount, month and date is the
 * API's. `live` announces a change (a preview that was just recalculated).
 */
export function Verdict({
  result,
  returnBy,
  live = false,
}: {
  result: S["StudyAidResultView"];
  returnBy: string;
  live?: boolean;
}) {
  const t = useTranslations("benefits.studyAid.verdict");
  const list = useFormatter();
  const format = useValueFormat();
  const recovered = result.recovery?.months.length ?? 0;
  const giveUp = result.give_up?.months ?? [];
  const months = (action: S["GiveUpAction"]) =>
    list.list(
      giveUp
        .filter((m) => m.action === action)
        .map((m) => format.month(m.month)),
      { type: "conjunction" },
    );
  const cancel = giveUp.some((m) => m.action === "cancel");
  const giveBack = giveUp.some((m) => m.action === "return");
  return (
    <div className="flex flex-col gap-2">
      <p aria-live={live ? "polite" : undefined} className="font-medium">
        {result.recovery && recovered > 0
          ? t("recover", {
              amount: format.amount(result.recovery.total.value),
              count: recovered,
            })
          : t("safe")}
      </p>
      {recovered > 0 && giveUp.length > 0 && (
        <div className="flex flex-col gap-1 text-secondary-foreground">
          <p>{t("giveUp", { count: giveUp.length })}</p>
          {cancel && <p>{t("cancel", { months: months("cancel") })}</p>}
          {giveBack && (
            <p>
              {t.rich("return", {
                months: months("return"),
                date: () => <DateValue value={returnBy} />,
              })}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
