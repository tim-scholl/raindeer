"use client";

import { useQuery } from "@tanstack/react-query";
import { CalendarDays, Download } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type Ref } from "react";

import {
  TimelineEntryCard,
  useEntryTitle,
} from "@/components/objects/entry-cards";
import { useValueFormat } from "@/components/objects/format";
import { DateValue } from "@/components/objects/values";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { FilterChips } from "@/components/ui/filter-chips";
import { LeavingList, type ListEntry } from "@/components/ui/leaving-list";
import { PageHeader } from "@/components/ui/page-header";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";
import { cn } from "@/lib/utils";

import { calendarEntries, calendarFile } from "./calendar";
import { DecisionEventRow, DocumentEventRow, useItemTitle } from "./event-rows";
import {
  LANE_DOT,
  laneCounts,
  splitAtToday,
  timelineItems,
  type Lane,
  type TimelineItem,
} from "./timeline-items";
import { TimelineStrip } from "./timeline-strip";

// The past shows its latest entries; the earlier ones open on request (owner, task 10.8).
const PAST_SHOWN = 5;

/**
 * `GET /v1/timeline` as an axis, after Timeline.dc.html: the past above today, what is coming
 * below it, each entry and event at the date the API gives it, months as marks.
 */
export function Timeline() {
  const t = useTranslations("timeline");
  const tErrors = useTranslations("errors");
  const query = useQuery({
    queryKey: ["timeline"],
    queryFn: () => unwrap(api.GET("/v1/timeline")),
  });
  const view = query.data;
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        eyebrow={
          view &&
          t.rich("today", { date: () => <DateValue value={view.today} /> })
        }
        title={t("title")}
        description={t("intro")}
        actions={
          view && view.entries.length + view.events.length > 0 ? (
            <CalendarDownload view={view} />
          ) : undefined
        }
      />
      {!view ? (
        query.isError ? (
          <p role="alert">{tErrors(errorKey(query.error))}</p>
        ) : (
          <PageSkeleton label={t("loading")} />
        )
      ) : view.entries.length + view.events.length === 0 ? (
        <EmptyState
          icon={CalendarDays}
          title={t("empty.title")}
          description={t("empty.description")}
          className="max-w-3xl"
        />
      ) : (
        <Overview view={view} />
      )}
    </div>
  );
}

/**
 * The one-off download of the confirmed dates as a calendar file, built here from the view the
 * page shows. Without such a date the button gives way to a line saying so.
 */
function CalendarDownload({
  view,
}: {
  view: components["schemas"]["TimelineView"];
}) {
  const t = useTranslations("timeline.calendar");
  const title = useEntryTitle();
  if (calendarEntries(view).length === 0)
    return <p className="text-sm text-muted-foreground">{t("empty")}</p>;
  const download = () => {
    const blob = new Blob([calendarFile(view, title, new Date())], {
      type: "text/calendar;charset=utf-8",
    });
    // The same way the draft export saves its file.
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "raindeer-calendar.ics";
    link.click();
    // Revoked in the same task, Firefox and Safari can drop the download.
    setTimeout(() => URL.revokeObjectURL(link.href), 0);
  };
  return (
    <Button variant="outline" onClick={download}>
      <Download aria-hidden />
      {t("download")}
    </Button>
  );
}

/** The filter, the strip and the axis. */
function Overview({ view }: { view: components["schemas"]["TimelineView"] }) {
  const t = useTranslations("timeline");
  const title = useItemTitle();
  const items = timelineItems(view);
  const counts = laneCounts(items);
  const [filter, setFilter] = useState<Lane | "all">("all");
  // With one lane the filter would only repeat "All"; once the chosen lane is empty (its last
  // deadline dismissed) all are shown again, as on Documents.
  const filtering = counts.length > 1;
  const shown =
    filtering && counts.some(({ lane }) => lane === filter) ? filter : "all";
  if (shown !== filter) setFilter(shown);
  const filtered =
    shown === "all" ? items : items.filter((item) => item.lane === shown);
  const { past, coming } = splitAtToday(filtered, view.today);

  // A new axis per filter (below): when the filter is reset because its lane emptied, the row
  // that had the focus is gone with the old axis, so today's row takes it. A chip the user
  // picked keeps it.
  const mounted = useRef(false);
  useEffect(() => {
    if (!mounted.current) {
      mounted.current = true;
      return;
    }
    if (document.activeElement === document.body) focusToday();
  }, [shown]);

  const [expanded, setExpanded] = useState(false);
  const hidden = expanded ? 0 : Math.max(0, past.length - PAST_SHOWN);
  // An entry to focus once the earlier ones are on screen: a dot's, or the first earlier one.
  const focusAfterReveal = useRef<string | null>(null);
  useEffect(() => {
    if (!expanded || !focusAfterReveal.current) return;
    focusItem(focusAfterReveal.current);
    focusAfterReveal.current = null;
  }, [expanded]);
  const reveal = (id: string) => {
    focusAfterReveal.current = id;
    setExpanded(true);
  };

  return (
    <div className="motion-stagger flex flex-col gap-6">
      {filtering && (
        <FilterChips
          label={t("filter")}
          value={shown}
          onValueChange={setFilter}
          options={[
            { value: "all", label: t("all"), count: items.length },
            ...counts.map(({ lane, count }) => ({
              value: lane,
              label: t(`lane.${lane}`),
              count,
            })),
          ]}
        />
      )}
      <TimelineStrip
        items={filtered}
        lanes={counts
          .map(({ lane }) => lane)
          .filter((lane) => shown === "all" || lane === shown)}
        today={view.today}
        title={title}
        onPick={(id) => {
          const index = past.findIndex((item) => item.id === id);
          if (index !== -1 && index < hidden) reveal(id);
          else focusItem(id);
        }}
      />
      <div className="flex max-w-3xl flex-col gap-3">
        {hidden > 0 && (
          <Button
            variant="outline"
            className="w-fit"
            onClick={() => reveal(past[0].id)}
          >
            {t("earlier", { count: hidden })}
          </Button>
        )}
        {/* A new axis per filter: a filtered-out row isn't one that leaves. */}
        <Axis
          key={shown}
          past={past.slice(hidden)}
          revealed={
            expanded
              ? new Set(
                  past
                    .slice(0, Math.max(0, past.length - PAST_SHOWN))
                    .map((item) => item.id),
                )
              : new Set()
          }
          coming={coming}
          today={view.today}
          title={title}
        />
      </div>
    </div>
  );
}

/** Takes the focus (and the scroll) to an entry on the axis, or to today's row. */
function focusItem(id: string) {
  document.querySelector<HTMLElement>(`[data-timeline-item="${id}"]`)?.focus();
}

function focusToday() {
  document.querySelector<HTMLElement>("[aria-current='date']")?.focus();
}

const TODAY = "today";
type Row = TimelineItem | typeof TODAY;

/**
 * The axis: one ordered list of month marks and rows, today among them. Flat, so a row alone in
 * its month leaves (its mark with it) like any other, the focus going to today.
 */
function Axis({
  past,
  revealed,
  coming,
  today,
  title,
}: {
  past: TimelineItem[];
  revealed: Set<string>;
  coming: TimelineItem[];
  today: string;
  title: (item: TimelineItem) => string;
}) {
  const t = useTranslations("timeline");
  const format = useValueFormat();
  const todayRow = useRef<HTMLDivElement>(null);
  const entries: ListEntry[] = [];
  let month = "";
  for (const row of [...past, TODAY, ...coming] as Row[]) {
    // Today's row falls in today's month.
    const rowMonth = (row === TODAY ? today : row.date).slice(0, 7);
    if (rowMonth !== month) {
      month = rowMonth;
      entries.push({
        key: `month-${month}`,
        node: (
          <h2 className="relative pt-2 pl-9 type-section first-letter:uppercase before:absolute before:top-[calc(50%+0.25rem)] before:left-[7px] before:size-[9px] before:-translate-y-1/2 before:rounded-sm before:bg-border">
            {format.month(`${month}-01`)}
          </h2>
        ),
      });
    }
    entries.push(
      row === TODAY
        ? { key: TODAY, node: <TodayRow ref={todayRow} today={today} /> }
        : {
            key: row.id,
            node: (
              <ItemRow
                item={row}
                title={title(row)}
                revealed={revealed.has(row.id)}
              />
            ),
          },
    );
  }
  return (
    <ol
      aria-label={t("list")}
      // The rail: one line down the left, under the dots.
      className="relative flex flex-col gap-2 before:absolute before:inset-y-3 before:left-[11px] before:w-px before:bg-border"
    >
      <LeavingList
        as="li"
        focusFallback={() => todayRow.current}
        entries={entries}
      />
    </ol>
  );
}

function TodayRow({ today, ref }: { today: string; ref: Ref<HTMLDivElement> }) {
  const t = useTranslations("timeline");
  return (
    <div
      ref={ref}
      tabIndex={-1}
      aria-current="date"
      className="grid grid-cols-[24px_minmax(0,1fr)] items-center gap-3 py-1 outline-none"
    >
      <span
        aria-hidden
        className="relative z-10 mx-auto size-4 rounded-full bg-brand ring-4 ring-brand-subtle"
      />
      <div className="flex items-center gap-3">
        <span className="rounded-full bg-brand-subtle px-2.5 py-0.5 text-sm font-semibold text-brand-subtle-foreground">
          {t("todayMark")}
        </span>
        <span className="text-sm text-muted-foreground">
          <DateValue value={today} />
        </span>
        <span aria-hidden className="h-0.5 grow rounded-full bg-brand" />
      </div>
    </div>
  );
}

/** An entry or an event on the rail: its dot, then its row in a card. */
function ItemRow({
  item,
  title,
  revealed,
}: {
  item: TimelineItem;
  title: string;
  revealed: boolean;
}) {
  const rowClass = "border-t-0 py-3";
  return (
    <div
      id={`entry-${item.id}`}
      data-timeline-item={item.id}
      tabIndex={-1}
      className={cn(
        "grid scroll-mt-24 grid-cols-[24px_minmax(0,1fr)] gap-3 rounded-2xl outline-none focus:ring-3 focus:ring-ring/50",
        revealed && "motion-enter",
      )}
    >
      <span
        aria-hidden
        className={cn(
          "relative z-10 mx-auto mt-[22px] size-3 rounded-full ring-4 ring-background",
          LANE_DOT[item.lane],
        )}
      />
      <Card className="px-4">
        {item.item.kind === "decision" ? (
          <DecisionEventRow
            event={item.item}
            title={title}
            className={rowClass}
          />
        ) : item.item.kind === "document" ? (
          <DocumentEventRow
            event={item.item}
            title={title}
            className={rowClass}
          />
        ) : (
          <TimelineEntryCard entry={item.item} className={rowClass} />
        )}
      </Card>
    </div>
  );
}
