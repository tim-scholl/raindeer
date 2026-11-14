"use client";

import { useTranslations } from "next-intl";

import { useValueFormat } from "@/components/objects/format";
import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";

import {
  LANE_DOT,
  monthsAcross,
  position,
  type Lane,
  type TimelineItem,
} from "./timeline-items";

// Two dots closer than this share a row no longer: the next one moves a row down.
const MIN_GAP = 0.03;
const ROW_PX = 26;

/** Each item's row within its lane: dots too close to one before them stack below it. */
function stack(items: TimelineItem[], months: string[]) {
  const rowEnds: number[] = [];
  return items.map((item) => {
    const at = position(item.date, months);
    let row = rowEnds.findIndex((end) => at - end >= MIN_GAP);
    if (row === -1) row = rowEnds.length;
    rowEnds[row] = at;
    return { item, at, row };
  });
}

/**
 * The months across, a row per lane, a dot per item at its date and today as a line (from
 * 1024 px). A dot is a link to its entry; `onPick` takes it there, showing it first if hidden.
 */
export function TimelineStrip({
  items,
  lanes,
  today,
  title,
  onPick,
}: {
  items: TimelineItem[];
  lanes: Lane[];
  today: string;
  title: (item: TimelineItem) => string;
  onPick: (id: string) => void;
}) {
  const t = useTranslations("timeline");
  const format = useValueFormat();
  const months = monthsAcross(items, today);
  const todayAt = `${position(today, months) * 100}%`;
  const monthStarts = months.map((month, index) => ({
    month,
    // The first day's start, not its middle: where the month's line is drawn.
    left: `${(position(`${month}-01`, months) - position(`${months[0]}-01`, months)) * 100}%`,
    label: format.monthShort(
      `${month}-01`,
      index === 0 || month.endsWith("-01"),
    ),
  }));
  return (
    <nav aria-label={t("strip")} className="hidden lg:block">
      <Card className="grid grid-cols-[9rem_minmax(0,1fr)] gap-x-4 px-card py-4">
        <span aria-hidden />
        <div
          aria-hidden
          className="relative h-7 text-xs font-medium text-muted-foreground"
        >
          {monthStarts.map(({ month, left, label }) => (
            <span
              key={month}
              className="absolute top-1 pl-1.5"
              style={{ left }}
            >
              {label}
            </span>
          ))}
        </div>
        {lanes.map((lane) => {
          const dots = stack(
            items.filter((item) => item.lane === lane),
            months,
          );
          const rows = Math.max(1, ...dots.map(({ row }) => row + 1));
          return (
            <div key={lane} className="contents">
              <span className="flex items-center border-t border-border text-sm font-medium text-foreground">
                {t(`lane.${lane}`)}
              </span>
              <div
                className="relative border-t border-border"
                style={{ height: rows * ROW_PX + 12 }}
              >
                {monthStarts.map(({ month, left }) => (
                  <span
                    key={month}
                    aria-hidden
                    className="absolute inset-y-0 w-px bg-border"
                    style={{ left }}
                  />
                ))}
                <span
                  aria-hidden
                  className="absolute inset-y-0 w-0.5 -translate-x-1/2 bg-brand"
                  style={{ left: todayAt }}
                />
                {dots.map(({ item, at, row }) => (
                  <a
                    key={item.id}
                    href={`#entry-${item.id}`}
                    aria-label={t("dot", {
                      lane: t(`lane.${lane}`),
                      title: title(item),
                      date: format.date(item.date),
                    })}
                    onClick={(event) => {
                      event.preventDefault();
                      onPick(item.id);
                    }}
                    className="group absolute flex size-6 -translate-x-1/2 items-center justify-center rounded-full outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
                    style={{ left: `${at * 100}%`, top: row * ROW_PX + 6 }}
                  >
                    <span
                      className={cn(
                        "size-3 rounded-full ring-2 ring-card transition-transform duration-(--motion-fast) ease-standard group-hover:scale-125",
                        LANE_DOT[lane],
                      )}
                    />
                  </a>
                ))}
              </div>
            </div>
          );
        })}
        <span aria-hidden />
        <div aria-hidden className="relative h-6">
          <span
            className="absolute top-1 -translate-x-1/2 rounded-full bg-brand-subtle px-2 py-0.5 text-xs font-semibold text-brand-subtle-foreground"
            style={{ left: todayAt }}
          >
            {t("todayMark")}
          </span>
        </div>
      </Card>
    </nav>
  );
}
