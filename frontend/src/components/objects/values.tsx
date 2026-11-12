import { useTranslations } from "next-intl";

import type { components } from "@/lib/api/schema";
import { ProvenanceBadge } from "@/components/provenance/provenance-badge";

import { useValueFormat } from "./format";

type S = components["schemas"];

export function Amount({
  value,
  unit,
}: {
  value: S["Money"];
  unit?: S["SlotUnit"] | null;
}) {
  return (
    <span className="whitespace-nowrap">
      {useValueFormat().amount(value, unit)}
    </span>
  );
}

export function DateValue({ value }: { value: string }) {
  return (
    <time dateTime={value} className="whitespace-nowrap">
      {useValueFormat().date(value)}
    </time>
  );
}

export function Timestamp({ value }: { value: string }) {
  return <time dateTime={value}>{useValueFormat().timestamp(value)}</time>;
}

export function Period({ value }: { value: S["DatePeriod"] }) {
  return <span>{useValueFormat().period(value)}</span>;
}

/**
 * A due date with the API's days remaining in calm words; the badge opens `of`'s origin.
 * `showWhen={false}` leaves the words out, where a chip beside it says them (an entry's row).
 */
export function DueDate({
  due,
  of,
  showWhen = true,
}: {
  due: S["DueDate"];
  of?: S["ObjectRef"];
  showWhen?: boolean;
}) {
  const t = useTranslations("objects.due");
  const days = due.days_remaining;
  const when =
    days === 0
      ? t("today")
      : days > 0
        ? t("in", { days })
        : t("ago", { days: -days });
  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
      <span>
        <DateValue value={due.value} />
        {showWhen && <> · {when}</>}
      </span>
      <ProvenanceBadge kind={due.provenance} of={of} />
    </span>
  );
}
