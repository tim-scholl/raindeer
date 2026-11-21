"use client";

import { useTranslations } from "next-intl";

import { useValueFormat } from "@/components/objects/format";
import { Amount } from "@/components/objects/values";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";
import type { components } from "@/lib/api/schema";

type S = components["schemas"];

const th = "py-2 pl-3 text-left text-sm font-normal text-muted-foreground";
const td = "py-2 pl-3 align-top";

/** A value with where it comes from; the badge opens the fact it was read from when there is one. */
function Figure({
  value,
  fact,
}: {
  value: S["SourcedMoney"];
  fact?: S["ObjectRef"] | null;
}) {
  return (
    <span className="flex flex-col items-start gap-1">
      <Amount value={value.value} />
      <ProvenanceBadge kind={value.provenance} of={fact ?? undefined} />
    </span>
  );
}

/**
 * The year month by month: the grant, the pay and other income, and what Kela counts (ADR-0034,
 * 3), each with its provenance. A month before the clock's without a recorded pay is counted as
 * none, which the row says; a later month's pay is an estimate, which its badge says.
 */
export function MonthsTable({
  months,
  year,
}: {
  months: S["StudyAidMonthView"][];
  year: number;
}) {
  const t = useTranslations("benefits.studyAid.table");
  const format = useValueFormat();
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[34rem] text-[15px] tabular-nums">
        <caption className="sr-only">{t("caption", { year })}</caption>
        <thead>
          <tr>
            <th scope="col" className={th}>
              {t("month")}
            </th>
            <th scope="col" className={th}>
              {t("aid")}
            </th>
            <th scope="col" className={th}>
              {t("earned")}
            </th>
            <th scope="col" className={th}>
              {t("other")}
            </th>
            <th scope="col" className={th}>
              {t("counted")}
            </th>
          </tr>
        </thead>
        <tbody>
          {months.map((m) => (
            <tr key={m.month} className="border-t border-border">
              <th
                scope="row"
                className="py-2 pr-3 text-left align-top font-normal"
              >
                {format.month(m.month)}
                {m.given_up && (
                  <span className="block text-sm text-muted-foreground">
                    {t("givenUp")}
                  </span>
                )}
              </th>
              <td className={td}>
                {m.aid_status ? (
                  <>
                    <Figure value={m.aid} fact={m.aid_fact} />
                    <span className="text-sm text-muted-foreground">
                      {t(`status.${m.aid_status}`)}
                    </span>
                  </>
                ) : (
                  <span className="text-muted-foreground">{t("noAid")}</span>
                )}
              </td>
              <td className={td}>
                {m.earned_basis === "not_recorded" ? (
                  <>
                    <Amount value={m.earned.value} />
                    <span className="block text-sm text-muted-foreground">
                      {t("notRecorded")}
                    </span>
                  </>
                ) : (
                  <Figure value={m.earned} fact={m.earned_fact} />
                )}
              </td>
              <td className={td}>
                {m.other_fact ? (
                  <Figure value={m.other} fact={m.other_fact} />
                ) : (
                  <Amount value={m.other.value} />
                )}
              </td>
              <td className={td}>
                <Figure value={m.counted} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
