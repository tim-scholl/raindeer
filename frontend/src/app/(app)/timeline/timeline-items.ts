import type { components } from "@/lib/api/schema";

type S = components["schemas"];
type View = S["TimelineView"];
export type TimelineEntry = View["entries"][number];
export type TimelineEvent = View["events"][number];

/** The strip's rows and the filter's chips, in this order. */
export const LANES = [
  "deadline",
  "obligation",
  "reply",
  "decision",
  "document",
] as const;
export type Lane = (typeof LANES)[number];

/** A lane's dot on the strip and the rail; the lane's name beside it tells it, not the colour. */
export const LANE_DOT: Record<Lane, string> = {
  deadline: "bg-warning-foreground",
  obligation: "bg-info-foreground",
  reply: "bg-brand",
  decision: "bg-foreground",
  document: "bg-muted-foreground",
};

/** An entry or an event on the axis, at the date the API gives it. */
export type TimelineItem = {
  id: string;
  lane: Lane;
  date: string;
  item: TimelineEntry | TimelineEvent;
};

const LANE_OF: Record<(TimelineEntry | TimelineEvent)["kind"], Lane> = {
  deadline: "deadline",
  obligation: "obligation",
  draft_reply: "reply",
  decision: "decision",
  document: "document",
};

function dateOf(item: TimelineEntry | TimelineEvent): string {
  switch (item.kind) {
    case "decision":
      return item.decision_date.value;
    case "document":
      return item.received_on;
    default:
      return item.due.value;
  }
}

/**
 * The view's events and entries as one list by date. Each comes sorted from the API; on the same
 * day an event (something that happened) stands before an entry (something to do).
 */
export function timelineItems(view: View): TimelineItem[] {
  const toItem = (item: TimelineEntry | TimelineEvent): TimelineItem => ({
    id: item.id,
    lane: LANE_OF[item.kind],
    date: dateOf(item),
    item,
  });
  // A stable sort keeps the API's order within a day.
  return [...view.events.map(toItem), ...view.entries.map(toItem)].sort(
    (a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0),
  );
}

/** Before today is the past; today's items are still coming. */
export function splitAtToday(items: TimelineItem[], today: string) {
  return {
    past: items.filter((item) => item.date < today),
    coming: items.filter((item) => item.date >= today),
  };
}

export function laneCounts(items: TimelineItem[]) {
  return LANES.map((lane) => ({
    lane,
    count: items.filter((item) => item.lane === lane).length,
  })).filter(({ count }) => count > 0);
}

const monthKey = (date: string) => date.slice(0, 7);

/** "2026-09" to "2026-10": every month from the first item's to the last's, today's included. */
export function monthsAcross(items: TimelineItem[], today: string): string[] {
  const keys = [...items.map((item) => monthKey(item.date)), monthKey(today)];
  const first = keys.reduce((a, b) => (a < b ? a : b));
  const last = keys.reduce((a, b) => (a > b ? a : b));
  const months: string[] = [];
  let [year, month] = first.split("-").map(Number);
  for (;;) {
    const key = `${year}-${String(month).padStart(2, "0")}`;
    months.push(key);
    if (key === last) return months;
    [year, month] = month === 12 ? [year + 1, 1] : [year, month + 1];
  }
}

const dayNumber = (date: string) =>
  Date.parse(`${date}T00:00:00Z`) / 86_400_000;

function daysIn(month: string): number {
  const [year, number] = month.split("-").map(Number);
  return new Date(Date.UTC(year, number, 0)).getUTCDate();
}

/**
 * Where `date` sits across `months`, from 0 to 1, at the middle of its day: the strip's layout,
 * never a value shown.
 */
export function position(date: string, months: string[]): number {
  const start = dayNumber(`${months[0]}-01`);
  const total = months.reduce((sum, month) => sum + daysIn(month), 0);
  return (dayNumber(date) - start + 0.5) / total;
}
