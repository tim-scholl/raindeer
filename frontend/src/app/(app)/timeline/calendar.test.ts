import { describe, expect, it } from "vitest";

import type { components } from "@/lib/api/schema";
import { messages } from "@/test-utils";

import {
  calendarEntries,
  calendarFile,
  escapeText,
  foldLine,
  nextDay,
} from "./calendar";

type S = components["schemas"];
type Entry = S["TimelineView"]["entries"][number];

const deadline = (
  id: string,
  status: S["DeadlineStatus"],
  value = "2026-10-23",
): S["DeadlineEntry"] => ({
  kind: "deadline",
  id,
  deadline_kind: "appeal",
  status,
  due: { value, provenance: "calculated", days_remaining: 3 },
  source_decision_id: null,
  assumptions: [],
  next_reminder_at: null,
  actions: [],
});
const obligation: S["ObligationEntry"] = {
  kind: "obligation",
  id: "o1",
  obligation_kind: "income_reporting",
  recurrence: "FREQ=MONTHLY;BYMONTHDAY=5",
  source: null,
  due: { value: "2026-11-05", provenance: "calculated", days_remaining: 3 },
  next_reminder_at: null,
};
const reply = (id: string, status: S["DraftStatus"]): S["DraftReplyEntry"] => ({
  kind: "draft_reply",
  id,
  draft_type: "reconsideration_request",
  status,
  due: { value: "2026-11-20", provenance: "calculated", days_remaining: 3 },
});

const view = (entries: Entry[]): S["TimelineView"] => ({
  today: "2026-10-05",
  entries,
  events: [],
});

const now = new Date("2026-10-05T07:08:09.123Z");
const key = (entry: Entry) => entry.kind;
const lines = (text: string) => text.split("\r\n");

describe("calendarEntries", () => {
  it("takes only a tracked deadline of the deadlines", () => {
    const statuses: S["DeadlineStatus"][] = [
      "proposed",
      "tracked",
      "dismissed",
      "done",
      "missed",
    ];
    const picked = calendarEntries(
      view(statuses.map((status) => deadline(`d-${status}`, status))),
    );
    expect(picked.map((entry) => entry.id)).toEqual(["d-tracked"]);
  });

  it("takes only a submitted or awaiting draft of the replies", () => {
    const statuses: S["DraftStatus"][] = [
      "drafting",
      "ready",
      "submitted",
      "awaiting",
      "answered",
      "discarded",
    ];
    const picked = calendarEntries(
      view(statuses.map((status) => reply(`r-${status}`, status))),
    );
    expect(picked.map((entry) => entry.id)).toEqual([
      "r-submitted",
      "r-awaiting",
    ]);
  });

  it("takes an obligation's next due date", () => {
    expect(calendarEntries(view([obligation]))).toEqual([obligation]);
  });

  it("takes none from a timeline without entries", () => {
    expect(calendarEntries(view([]))).toEqual([]);
  });
});

describe("calendarFile", () => {
  const file = calendarFile(
    view([
      deadline("d1", "tracked"),
      deadline("d2", "done"),
      obligation,
      reply("r1", "awaiting"),
    ]),
    key,
    now,
  );

  it("is a VCALENDAR in version 2.0 with a PRODID, CRLF lines, ending in one", () => {
    expect(file.endsWith("END:VCALENDAR\r\n")).toBe(true);
    expect(file.replace(/\r\n/g, "")).not.toMatch(/[\r\n]/);
    const all = lines(file);
    expect(all.slice(0, 3)).toEqual([
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      "PRODID:-//rAIndeer//Timeline//EN",
    ]);
    expect(all.at(-2)).toBe("END:VCALENDAR");
  });

  it("has one all-day event per entry taken, and no alarm", () => {
    expect(file.match(/BEGIN:VEVENT/g)).toHaveLength(3);
    expect(file.match(/END:VEVENT/g)).toHaveLength(3);
    expect(file).not.toMatch(/VALARM/);
  });

  it("puts the due date as served in DTSTART and the next day in DTEND", () => {
    const all = lines(file);
    expect(all).toContain("DTSTART;VALUE=DATE:20261023");
    expect(all).toContain("DTEND;VALUE=DATE:20261024");
    expect(all).toContain("DTSTART;VALUE=DATE:20261105");
    expect(all).toContain("DTEND;VALUE=DATE:20261106");
    expect(all).toContain("DTSTART;VALUE=DATE:20261120");
    expect(all).toContain("DTEND;VALUE=DATE:20261121");
  });

  it("stamps the download time in UTC, to the second", () => {
    expect(lines(file).filter((line) => line.startsWith("DTSTAMP"))).toEqual(
      Array(3).fill("DTSTAMP:20261005T070809Z"),
    );
  });

  it("gives each object a UID from its type and id, the same on every download", () => {
    const uids = lines(file).filter((line) => line.startsWith("UID:"));
    expect(uids).toEqual([
      "UID:deadline-d1@raindeer",
      "UID:obligation-o1@raindeer",
      "UID:draft-r1@raindeer",
    ]);
    const later = calendarFile(
      view([deadline("d1", "tracked")]),
      key,
      new Date("2027-01-01T00:00:00Z"),
    );
    expect(lines(later)).toContain("UID:deadline-d1@raindeer");
  });

  it.each([
    ["en", "Appeal", "Report your income", "Reconsideration request"],
    ["fi", "Valitus", "Tulojen ilmoittaminen", "Oikaisuvaatimus"],
    ["sv", "Besvär", "Anmäl dina inkomster", "Begäran om omprövning"],
  ] as const)(
    "titles the events from the Timeline's keys in %s",
    (locale, a, o, r) => {
      const objects = messages[locale].objects;
      const title = (entry: Entry) =>
        entry.kind === "deadline"
          ? objects.deadlineKind[entry.deadline_kind]
          : entry.kind === "obligation"
            ? objects.obligationKind[entry.obligation_kind]
            : objects.draftType[entry.draft_type];
      const text = calendarFile(
        view([deadline("d1", "tracked"), obligation, reply("r1", "awaiting")]),
        title,
        now,
      );
      expect(lines(text).filter((line) => line.startsWith("SUMMARY:"))).toEqual(
        [`SUMMARY:${a}`, `SUMMARY:${o}`, `SUMMARY:${r}`],
      );
    },
  );
});

describe("nextDay", () => {
  it.each([
    ["2026-10-23", "2026-10-24"],
    ["2026-10-31", "2026-11-01"],
    ["2026-12-31", "2027-01-01"],
    ["2026-02-28", "2026-03-01"],
    ["2028-02-28", "2028-02-29"],
    ["2028-02-29", "2028-03-01"],
    ["2026-03-28", "2026-03-29"],
    ["2026-03-29", "2026-03-30"],
    ["2026-10-24", "2026-10-25"],
  ])("%s is followed by %s", (date, next) => {
    expect(nextDay(date)).toBe(next);
  });

  it("writes DTEND across a month and a year boundary", () => {
    const text = calendarFile(
      view([
        deadline("a", "tracked", "2026-10-31"),
        deadline("b", "tracked", "2026-12-31"),
      ]),
      key,
      now,
    );
    expect(lines(text)).toContain("DTEND;VALUE=DATE:20261101");
    expect(lines(text)).toContain("DTEND;VALUE=DATE:20270101");
  });
});

describe("escapeText", () => {
  it("escapes the backslash, the semicolon, the comma and a newline", () => {
    expect(escapeText("a\\b;c,d\ne\r\nf")).toBe("a\\\\b\\;c\\,d\\ne\\nf");
  });

  it("leaves other text as it is", () => {
    expect(escapeText("Päätös: Äänekoski")).toBe("Päätös: Äänekoski");
  });

  it("is applied to a title", () => {
    const text = calendarFile(
      view([deadline("d1", "tracked")]),
      () => "Reply; by mail, today\\",
      now,
    );
    expect(lines(text)).toContain("SUMMARY:Reply\\; by mail\\, today\\\\");
  });
});

const octets = (text: string) => new TextEncoder().encode(text).length;

describe("foldLine", () => {
  it("leaves a line of 75 octets as it is", () => {
    const line = "X".repeat(75);
    expect(foldLine(line)).toBe(line);
  });

  it("folds a longer line at 75 octets, each continuation starting with a space", () => {
    const line = "SUMMARY:" + "x".repeat(200);
    const parts = foldLine(line).split("\r\n");
    expect(parts.length).toBe(3);
    expect(parts.every((part) => octets(part) <= 75)).toBe(true);
    expect(octets(parts[0])).toBe(75);
    expect(parts.slice(1).every((part) => part.startsWith(" "))).toBe(true);
    // Unfolding restores the line.
    expect(foldLine(line).replace(/\r\n /g, "")).toBe(line);
  });

  it.each(["ä", "ö", "å", "Ä"])(
    "never splits the two-octet %s at the fold",
    (letter) => {
      // A letter's second octet would fall on octet 76 whatever the prefix is.
      for (let prefix = 70; prefix <= 76; prefix += 1) {
        const line = "x".repeat(prefix) + letter.repeat(40);
        const folded = foldLine(line);
        const parts = folded.split("\r\n");
        expect(parts.every((part) => octets(part) <= 75)).toBe(true);
        expect(folded.replace(/\r\n /g, "")).toBe(line);
        // Every part decodes without a replacement character.
        for (const part of parts) {
          const bytes = new TextEncoder().encode(part);
          expect(new TextDecoder("utf-8", { fatal: true }).decode(bytes)).toBe(
            part,
          );
        }
      }
    },
  );

  it("counts octets, not characters: 40 letters of two octets fold in one line of 37", () => {
    const parts = foldLine("ä".repeat(60)).split("\r\n");
    expect(parts[0]).toBe("ä".repeat(37));
    expect(octets(parts[0])).toBe(74);
    expect(parts[1]).toBe(" " + "ä".repeat(23));
  });

  it("keeps a character of four octets whole", () => {
    const line = "x".repeat(73) + "\u{1F384}".repeat(3);
    const parts = foldLine(line).split("\r\n");
    expect(parts[0]).toBe("x".repeat(73));
    expect(parts.every((part) => octets(part) <= 75)).toBe(true);
    expect(foldLine(line).replace(/\r\n /g, "")).toBe(line);
  });

  it("folds a long title in the file", () => {
    const text = calendarFile(
      view([deadline("d1", "tracked")]),
      () => "Päätöksen perustelujen pyyntö ".repeat(5),
      now,
    );
    expect(lines(text).every((line) => octets(line) <= 75)).toBe(true);
    const unfolded = text.replace(/\r\n /g, "");
    expect(unfolded).toContain(
      "SUMMARY:" + "Päätöksen perustelujen pyyntö ".repeat(5),
    );
  });
});
