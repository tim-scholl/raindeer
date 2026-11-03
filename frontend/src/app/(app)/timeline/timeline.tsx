"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useId } from "react";

import {
  TimelineEntryCard,
  type TimelineEntry,
} from "@/components/objects/entry-cards";
import { useValueFormat } from "@/components/objects/format";
import { DateValue } from "@/components/objects/values";
import { PageTitle } from "@/components/shell/page-title";
import { api } from "@/lib/api/client";
import { errorKey, unwrap } from "@/lib/api/use-command";

/**
 * `GET /v1/timeline` by month, after Timeline.dc.html. The view has no decisions or payments
 * for the prototype's lanes, so its entries are one list; the API sorts them by date.
 */
export function Timeline() {
  const t = useTranslations("timeline");
  const tErrors = useTranslations("errors");
  const query = useQuery({
    queryKey: ["timeline"],
    queryFn: () => unwrap(api.GET("/v1/timeline")),
  });
  const view = query.data;
  const months = new Map<string, TimelineEntry[]>();
  for (const entry of view?.entries ?? []) {
    const month = entry.due.value.slice(0, 7);
    months.set(month, [...(months.get(month) ?? []), entry]);
  }
  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-1">
        {view && (
          <span className="text-sm text-muted-foreground">
            {t.rich("today", { date: () => <DateValue value={view.today} /> })}
          </span>
        )}
        <PageTitle>{t("title")}</PageTitle>
        <p className="text-secondary-foreground">{t("intro")}</p>
      </header>
      {!view ? (
        query.isError ? (
          <p role="alert">{tErrors(errorKey(query.error))}</p>
        ) : (
          <p role="status">{t("loading")}</p>
        )
      ) : months.size === 0 ? (
        <p className="max-w-2xl rounded-[14px] border border-border bg-card p-6 text-secondary-foreground">
          {t("empty")}
        </p>
      ) : (
        <div className="flex max-w-3xl flex-col gap-5">
          {[...months].map(([month, entries]) => (
            <Month key={month} first={entries[0].due.value} entries={entries} />
          ))}
        </div>
      )}
    </div>
  );
}

function Month({
  first,
  entries,
}: {
  first: string;
  entries: TimelineEntry[];
}) {
  const id = useId();
  const format = useValueFormat();
  return (
    <section
      aria-labelledby={id}
      className="rounded-[14px] border border-border bg-card px-6 pt-5 pb-2"
    >
      <h2
        id={id}
        className="pb-3 font-heading text-xl font-medium first-letter:uppercase"
      >
        {format.month(first)}
      </h2>
      {entries.map((entry) => (
        <TimelineEntryCard key={entry.id} entry={entry} />
      ))}
    </section>
  );
}
