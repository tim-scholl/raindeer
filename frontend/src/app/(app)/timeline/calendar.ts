import type { TimelineEntry } from "./timeline-items";

type View = { entries: TimelineEntry[] };

/** An entry's title in the user's language, as the Timeline's rows have it. */
export type EntryTitle = (entry: TimelineEntry) => string;

const encoder = new TextEncoder();

/**
 * The entries with a date to add to a calendar, confirmed ones only: a tracked deadline (not
 * proposed, done, missed or dismissed), an obligation's next due date, and a draft whose reply is
 * awaited (submitted or awaiting).
 */
export function calendarEntries(view: View): TimelineEntry[] {
  return view.entries.filter((entry) => {
    switch (entry.kind) {
      case "deadline":
        return entry.status === "tracked";
      case "obligation":
        return true;
      case "draft_reply":
        return entry.status === "submitted" || entry.status === "awaiting";
    }
  });
}

/**
 * The day after a served date, by calendar arithmetic on its parts: UTC midnights, so no zone or
 * daylight saving shifts it. The result is DTEND of an all-day event, not a deadline.
 */
export function nextDay(date: string): string {
  const [year, month, day] = date.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + 1))
    .toISOString()
    .slice(0, 10);
}

/** RFC 5545 3.3.11: backslash, semicolon, comma and line breaks. */
export function escapeText(text: string): string {
  return text
    .replace(/\\/g, "\\\\")
    .replace(/;/g, "\\;")
    .replace(/,/g, "\\,")
    .replace(/\r\n|\r|\n/g, "\\n");
}

const LINE_OCTETS = 75;

/**
 * RFC 5545 3.1: a line longer than 75 octets continues on the next, which starts with a space.
 * Counted in UTF-8 octets, cut between characters, never inside one.
 */
export function foldLine(line: string): string {
  const parts: string[] = [];
  let part = "";
  let used = 0;
  for (const char of line) {
    const size = encoder.encode(char).length;
    if (used + size > LINE_OCTETS) {
      parts.push(part);
      // The continuation's leading space takes an octet.
      part = " ";
      used = 1;
    }
    part += char;
    used += size;
  }
  parts.push(part);
  return parts.join("\r\n");
}

const compactDate = (date: string) => date.replace(/-/g, "");

/** `20261005T070809Z`: the moment in UTC, to the second. */
const stamp = (at: Date) =>
  at
    .toISOString()
    .replace(/\.\d+Z$/, "Z")
    .replace(/[-:]/g, "");

const UID_TYPE = {
  deadline: "deadline",
  obligation: "obligation",
  draft_reply: "draft",
} as const;

function event(entry: TimelineEntry, title: EntryTitle, stampedAt: string) {
  return [
    "BEGIN:VEVENT",
    // From the object, so the next download updates the event instead of adding one.
    `UID:${UID_TYPE[entry.kind]}-${entry.id}@raindeer`,
    `DTSTAMP:${stampedAt}`,
    `DTSTART;VALUE=DATE:${compactDate(entry.due.value)}`,
    `DTEND;VALUE=DATE:${compactDate(nextDay(entry.due.value))}`,
    `SUMMARY:${escapeText(title(entry))}`,
    "END:VEVENT",
  ];
}

/**
 * The calendar file (RFC 5545) for `view`: one all-day event per entry of `calendarEntries`, at
 * the due date as served, with no alarm. `now` is the download time.
 */
export function calendarFile(view: View, title: EntryTitle, now: Date): string {
  const stampedAt = stamp(now);
  const lines = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//rAIndeer//Timeline//EN",
    ...calendarEntries(view).flatMap((entry) => event(entry, title, stampedAt)),
    "END:VCALENDAR",
  ];
  return lines.map(foldLine).join("\r\n") + "\r\n";
}
